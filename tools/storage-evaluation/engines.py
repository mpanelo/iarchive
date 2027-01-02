"""Local adapters. Only call with fresh synthetic fixture directories."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from setup import EXE, ROOT


def run(root, *args):
    # Do not inherit repository credentials, backend settings or shell profiles.
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG"}}
    result = subprocess.run(args, cwd=root, env=env, capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=120)
    if result.returncode:
        detail = (result.stdout + result.stderr).decode(errors="replace")
        raise RuntimeError(f"{Path(args[0]).name} exited {result.returncode}: {detail[-2000:]}")
    return result.stdout


class Plain:
    name = "plain"

    def __init__(self, root, repo):
        self.root, self.repo = root, repo
        self.path = root / repo

    def init(self):
        self.path.mkdir()

    def backup(self, tag):
        shutil.copytree(self.root / "batch", self.path / tag)

    def copy(self, tag):
        shutil.copytree(self.path / tag, self.root / "secondary" / tag)

    def read(self, tag, keys):
        return {key: (self.path / tag / key).read_bytes() for key in keys}


class Restic(Plain):
    name = "restic"

    def call(self, *args):
        return run(self.root, self.binary, "--no-cache", "--repo", self.repo,
                   "--password-file", self.repo + ".key", *args)

    def init(self):
        extra = ("--from-repo", "primary", "--from-password-file", "primary.key",
                 "--copy-chunker-params") if self.repo == "secondary" else ()
        self.call("init", "--repository-version", "2", *extra)

    def backup(self, tag):
        lines = self.call("backup", "--json", "--tag", tag, "batch").splitlines()
        if not lines or not json.loads(lines[-1]).get("snapshot_id"):
            raise ValueError("missing backup summary")

    def snapshot(self, tag):
        matches = [s["id"] for s in json.loads(self.call("snapshots", "--json"))
                   if s.get("tags") == [tag]]
        if len(matches) != 1:
            raise ValueError(f"missing or ambiguous snapshot {tag}")
        return matches[0]

    def copy(self, tag):
        dest = Restic(self.root, "secondary")
        dest.call("copy", "--from-repo", self.repo, "--from-password-file",
                  self.repo + ".key", self.snapshot(tag))
        dest.snapshot(tag)

    def check(self):
        self.call("check", "--read-data")

    def read(self, tag, keys):
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            # Restore one bounded batch. Limit selective recovery to the requested files.
            include = [arg for key in keys for arg in ("--include", "/batch/" + key)]
            self.call("restore", self.snapshot(tag), "--target", tmp, "--overwrite", "never", *include)
            folder = Path(tmp) / "batch"
            if {p.name for p in folder.iterdir()} != set(keys):
                raise ValueError("incorrect restore selection")
            return {key: (folder / key).read_bytes() for key in keys}


class Rustic(Plain):
    name = "rustic"
    binary = ROOT / "target" / "release" / ("storage-evaluation" + EXE)

    def call(self, action, tag="-", *args):
        run(self.root, self.binary, action, self.repo, tag, *args)

    def init(self):
        self.call("init")

    def backup(self, tag):
        self.call("backup", tag)

    def merge(self, tag, *sources):
        self.call("merge", tag, *sources)

    def copy(self, tag):
        self.call("copy", tag)

    def check(self):
        self.call("check")

    def read(self, tag, keys):
        output = self.root / "output"
        request = self.root / "request"
        output.mkdir()
        try:
            with request.open("x") as stream:
                stream.write("\n".join(keys))
            self.call("read", tag)
            return {key: (output / key).read_bytes() for key in keys}
        finally:
            request.unlink(missing_ok=True)
            shutil.rmtree(output)
