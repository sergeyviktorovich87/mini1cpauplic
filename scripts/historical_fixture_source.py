"""Pin the verified alpha34 predecessor for historical-schema acceptance fixtures.

Alpha35 introduces fields absent from historical 0020/0021/0022 schemas. Run
fixture writes through the exact previous package's ORM and API, never the
current ORM against incompatible schemas. Guards under test remain alpha35's.
"""
import hashlib
import os
import re
from pathlib import Path, PurePosixPath

ALPHA34_RUNTIME = "224c51bfb348af8e0bc47d2c1fc9215e0897f977f3ca70347b71ee29d5fb3edf"


def historical_fixture_source():
    value = os.environ.get("MINI_PREVIOUS_SOURCE")
    if not value:
        raise ValueError("exact alpha34 predecessor source is required for historical-schema tests")
    root = Path(value).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("invalid predecessor source")
    manifest = root / "MANIFEST.sha256"
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("invalid predecessor manifest")
    raw = manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ALPHA34_RUNTIME:
        raise ValueError("historical fixture predecessor manifest differs from exact alpha34")
    seen = set()
    for row in raw.decode("utf-8").splitlines():
        if not re.fullmatch(r"[a-f0-9]{64}  [A-Za-z0-9_./-]+", row):
            raise ValueError("invalid predecessor manifest entry")
        digest, rel = row.split("  ", 1)
        pure = PurePosixPath(rel)
        if pure.is_absolute() or pure.as_posix() != rel or ".." in pure.parts or rel in seen:
            raise ValueError("unsafe predecessor manifest entry")
        seen.add(rel)
        file = root / rel
        if not file.is_file() or file.is_symlink() or not file.resolve(strict=True).is_relative_to(root):
            raise ValueError("invalid predecessor file")
        if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError("historical fixture predecessor bytes differ: " + rel)
    return root
