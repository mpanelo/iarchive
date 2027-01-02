"""Install the pinned Restic CLI into this checkout for synthetic tests only."""
import bz2
import hashlib
import io
import platform
from pathlib import Path
import urllib.request
import zipfile

VERSION = "0.20.0"
# https://github.com/restic/restic/releases/download/v0.20.0/SHA256SUMS
PINS = {
    "darwin_amd64": "21f0070ef2bc6f3da2e33c070628e3e026e5237ba5fcddb1f9e0e8cabdd809d5",
    "darwin_arm64": "0962c515acd9fb6937a658e9d8505200f72a6a0c6a2d334c0290b8002377dfb7",
    "linux_amd64": "0ccd9fa7885074a24603b051e01bf9bd8b5e45d6a1791e9d9887e9e9372107f7",
    "linux_arm64": "1188daded239bccb5952a01d2ad33e77a0d3dc34f9d9fc1e7fdda618d44938ef",
    "windows_amd64": "bba9061c3dce081701ab353ec8cb73a78be73b71a538aad560f2d1067602b7fe",
}
ROOT = Path(__file__).resolve().parent
EXE = ".exe" if platform.system() == "Windows" else ""


def restic():
    arch = platform.machine().lower()
    target = platform.system().lower() + "_" + {"x86_64": "amd64", "aarch64": "arm64"}.get(arch, arch)
    if target not in PINS:
        raise RuntimeError(f"No pinned Restic build for {target}")
    name = f"restic_{VERSION}_{target}"
    archive = name + (".zip" if EXE else ".bz2")
    folder = ROOT / "target"
    if folder.is_symlink() or folder.is_junction():
        raise RuntimeError("Unsafe tool directory")
    folder.mkdir(exist_ok=True)
    cache = folder / archive
    if not cache.exists():
        url = f"https://github.com/restic/restic/releases/download/v{VERSION}/{archive}"
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(64 << 20)
        if hashlib.sha256(data).hexdigest() != PINS[target]:
            raise ValueError("Unexpected Restic download")
        with cache.open("xb") as out:
            out.write(data)
    if cache.is_symlink() or not cache.is_file():
        raise ValueError("Invalid archive path")
    data = cache.read_bytes()
    if hashlib.sha256(data).hexdigest() != PINS[target]:
        raise ValueError("Unexpected Restic archive")
    if EXE:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            binary = package.read(name + EXE)
    else:
        binary = bz2.decompress(data)
    path = folder / (name + EXE)
    if not path.exists():
        with path.open("xb") as out:
            out.write(binary)
        path.chmod(0o700)
    if path.is_symlink() or not path.is_file() or path.read_bytes() != binary:
        raise ValueError("Unexpected Restic executable")
    return path


if __name__ == "__main__":
    print(restic())
