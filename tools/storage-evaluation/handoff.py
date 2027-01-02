"""Transfer only bounded synthetic repository files between runners in one run."""
import hashlib
import os
import platform
import re
import shutil
import stat

from setup import ROOT

BUNDLE = ROOT / "handoff"
HOST = {"Windows": "windows", "Darwin": "macos", "Linux": "ubuntu"}[platform.system()]
HEX = r"[0-9a-f]{64}"
PLAIN = re.compile(rf"(data-[12]/{HEX}|map-[123]/manifest\.json)")
PACKED = re.compile(rf"(config|(?:keys|index|snapshots)/{HEX}|data/[0-9a-f]{{2}}/{HEX})")


def binding(source):
    return f"synthetic-v1/{os.environ.get('GITHUB_RUN_ID', 'local')}/{source}"


def password(source, engine):
    # Deliberately public and reproducible. Never use for anything except fixtures.
    return hashlib.sha256(f"{binding(source)}/{engine}".encode()).hexdigest()


def validate(path, directory):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (not directory and info.st_nlink != 1)):
        raise ValueError("unsafe handoff entry")
    return info.st_size


def transfer(source, target, engine):
    """Copy into a new directory. Artifact downloads omit empty lock directories."""
    validate(source, True)
    pattern = PLAIN if engine == "plain" else PACKED
    target.mkdir()
    total = count = 0

    def visit(folder):
        nonlocal total, count
        for entry in folder.iterdir():
            count += 1
            relative = entry.relative_to(source)
            if count > 1024 or len(relative.parts) > 3:
                raise ValueError("oversized handoff")
            if stat.S_ISDIR(entry.lstat().st_mode):
                validate(entry, True)
                visit(entry)
                continue
            total += validate(entry, False)
            if total > 32 << 20 or not pattern.fullmatch(relative.as_posix()):
                raise ValueError("unexpected repository file")
            dest = target / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            with entry.open("rb") as src, dest.open("xb") as out:
                shutil.copyfileobj(src, out)

    visit(source)
    if engine != "plain":
        (target / "locks").mkdir()


def check_source(source):
    validate(BUNDLE, True)
    marker = BUNDLE / "source.txt"
    if validate(marker, False) > 128 or marker.read_bytes() != binding(source).encode():
        raise ValueError("wrong source OS or workflow run")
