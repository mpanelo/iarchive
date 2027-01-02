"""Bounded synthetic experiment. No user-supplied paths or cloud access."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import platform
import random
import secrets
import shutil
import tempfile
from time import perf_counter

import handoff
from engines import Plain, Restic, Rustic
from setup import restic


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def payload(index, generation):
    # Ten duplicate resources, one changed edit. Roles model relationships, not codecs.
    seed = index - 80 if index >= 90 else index
    if index == 1 and generation >= 2:
        seed = 101
    return random.Random(seed).randbytes(262144 if index == 3 else 65536)


def inventory(generation):
    rows = []
    for index in range(100):
        data = payload(index, generation)
        asset = {1: 0, 3: 2}.get(index, index)
        rows.append(dict(resource=index, asset=asset, master=asset, name=f"photo-{index % 17}",
                         role={1: "edit", 3: "motion", 4: "unknown"}.get(index, "original"),
                         relationship="unknown" if index == 4 else "observed",
                         version=2 if index == 1 and generation >= 2 else 1,
                         albums=["a", "b"] if asset == 2 and generation < 3 else ["a"],
                         state="absent" if asset == 5 and generation == 3 else "observed",
                         size=len(data), sha256=digest(data)))
    return rows


def restore(reader, generation, selected=None):
    # This function has no access to the source inventory, catalog or prior manifests.
    raw = reader.read(f"map-{generation}", ["manifest.json"])["manifest.json"]
    doc = json.loads(raw)
    require(doc["schema"] == 1 and doc["generation"] == generation, "wrong snapshot")
    rows = doc["resources"]
    require(len(rows) == len({r["resource"] for r in rows}) == 100, "resource count")
    require(set(doc["locations"]) == {r["sha256"] for r in rows}, "incomplete map")
    groups = defaultdict(dict)
    recovered = {}
    for row in rows:
        if selected is not None and row["asset"] != selected:
            continue
        key = row["sha256"]
        require(len(key) == 64 and all(c in "0123456789abcdef" for c in key), "invalid content ID")
        tag = doc["locations"][key]
        require(tag in {"data-1", "data-2", "union-2"}, "unknown batch")
        groups[tag][key] = row["size"]
    require(groups, "empty selection")
    for tag, sizes in groups.items():
        objects = reader.read(tag, sorted(sizes))
        for key, size in sizes.items():
            data = objects[key]
            require(len(data) == size and digest(data) == key, "restored content mismatch")
            recovered[key] = (len(data), digest(data))
    return rows, recovered


def check_restore(reader, generation, expected, selected=None):
    rows, recovered = restore(reader, generation, selected)
    require(rows == expected, "metadata differs from original inventory")
    wanted = [r for r in expected if selected is None or r["asset"] == selected]
    require(set(recovered) == {r["sha256"] for r in wanted}, "wrong selection")
    for row in wanted:
        require(recovered[row["sha256"]] == (row["size"], row["sha256"]), "original mismatch")


def stored(path):
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def write_batch(writer, tag, files):
    stage = writer.root / "batch"
    stage.mkdir()
    for name, content in files:
        with (stage / name).open("xb") as stream:
            stream.write(content)
    size = stored(stage)
    writer.backup(tag)
    shutil.rmtree(stage)
    return size


def put_snapshot(writer, generation, rows, locations):
    start = perf_counter()
    missing = {}
    for row in rows:
        if row["sha256"] not in locations:
            missing[row["sha256"]] = row["resource"]
    tag = f"data-{generation}"
    staged = 0
    if missing:
        staged = write_batch(writer, tag, ((k, payload(i, generation)) for k, i in missing.items()))
        locations.update(dict.fromkeys(missing, tag))
    if generation == 2 and isinstance(writer, Rustic):
        # Only content-addressed files enter the union, never mutable catalog names.
        writer.merge("union-2", "data-1", "data-2")
        locations.update(dict.fromkeys(locations, "union-2"))
        tag = "union-2"
    current = {r["sha256"]: locations[r["sha256"]] for r in rows}
    doc = dict(schema=1, generation=generation, resources=rows, locations=current)
    meta = f"map-{generation}"
    manifest_size = write_batch(writer, meta, [("manifest.json", json.dumps(doc).encode())])
    copied = perf_counter()
    if missing:
        writer.copy(tag)
    writer.copy(meta)
    return dict(generation=generation, new_objects=len(missing), media_staged=staged,
                manifest_bytes=manifest_size, primary_bytes=stored(writer.path),
                secondary_bytes=stored(writer.root / "secondary"),
                ingest_seconds=round(copied-start, 3), copy_seconds=round(perf_counter()-copied, 3))


def fixture(path):
    path.mkdir()
    (path / "fixture").write_text("synthetic-only")


def create(engine, expected, src, isolated, export):
    fixture(src)
    for name in ("primary", "secondary"):
        if engine != Plain:
            key = secrets.token_hex(24)
            if export and name == "secondary":
                key = handoff.password(handoff.HOST, engine.name)
            (src / (name + ".key")).write_text(key)
        engine(src, name).init()
    writer = engine(src, "primary")
    locations = {}
    for generation, rows in expected.items():
        sample = put_snapshot(writer, generation, rows, locations)
        require(sample["new_objects"] == {1: 90, 2: 1, 3: 0}[generation], "unexpected staging")
        print(engine.name, json.dumps(sample), flush=True)
    (src / "secondary").rename(isolated / "secondary")
    if engine != Plain:
        (src / "secondary.key").rename(isolated / "secondary.key")


def evaluate(engine, expected, *, export=False, source=None):
    with tempfile.TemporaryDirectory(prefix="ia study ") as directory:
        base = Path(directory).resolve()
        src, isolated = base / "origin", base / "recovery"
        fixture(isolated)
        secondary = isolated / "secondary"
        if source:
            handoff.transfer(handoff.BUNDLE / engine.name, secondary, engine.name)
            if engine != Plain:
                (isolated / "secondary.key").write_text(handoff.password(source, engine.name))
        else:
            create(engine, expected, src, isolated, export)
            shutil.rmtree(src)
        verify(engine, expected, isolated)
        if export:
            handoff.transfer(secondary, handoff.BUNDLE / engine.name, engine.name)
        corrupt(engine(isolated, "secondary"), expected[1][0]["sha256"])


def verify(engine, expected, isolated):
    readers = [engine] if engine == Plain else [engine, Rustic if engine == Restic else Restic]
    for adapter in readers:
        reader = adapter(isolated, "secondary")
        start = perf_counter()
        if engine != Plain:
            reader.check()
        mid = perf_counter()
        for generation, rows in expected.items():
            check_restore(reader, generation, rows)
        check_restore(reader, 3, expected[3], selected=2)
        print(engine.name, "read by", adapter.name, "3 inventories + selective pair OK",
              "check_s", round(mid-start, 3), "restore_s", round(perf_counter()-mid, 3), flush=True)


def corrupt(reader, shared):
    # Damage a single file only after all clean reads, in this temporary fixture.
    if type(reader) is Plain:
        path = reader.path / "data-1" / shared
        reason = "restored content mismatch"
    else:
        path = max((p for p in (reader.path / "data").rglob("*") if p.is_file()),
                   key=lambda p: p.stat().st_size)
        reason = "check found errors" if isinstance(reader, Rustic) else path.name[:8]
    # Restic packs may be read-only. Keep the original outside the test repository.
    saved = reader.root / "undamaged"
    path.rename(saved)
    with saved.open("rb") as source, path.open("xb") as target:
        target.write(bytes([source.read(1)[0] ^ 1]))
        shutil.copyfileobj(source, target)
    try:
        if type(reader) is Plain:
            restore(reader, 1)
        else:
            reader.check()
    except (RuntimeError, ValueError) as exc:
        if reason not in str(exc):
            raise
        print(reader.name, "corruption rejected", flush=True)
        return
    raise ValueError("undetected corruption")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--export", action="store_true")
    mode.add_argument("--restore-from", choices=["windows", "macos", "ubuntu"])
    args = parser.parse_args()
    print(platform.system(), platform.machine(), flush=True)
    if args.restore_from:
        handoff.check_source(args.restore_from)
        print("Restoring synthetic repositories from", args.restore_from, flush=True)
    if args.export:
        handoff.BUNDLE.mkdir()
    Restic.binary = restic()
    originals = {g: inventory(g) for g in (1, 2, 3)}
    for candidate in (Plain, Rustic, Restic):
        evaluate(candidate, originals, export=args.export, source=args.restore_from)
    if args.export:
        (handoff.BUNDLE / "source.txt").write_bytes(handoff.binding(handoff.HOST).encode())
