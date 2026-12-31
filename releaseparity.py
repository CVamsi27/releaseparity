#!/usr/bin/env python3
"""Compare two local npm .tgz files without writing or executing archive members."""
import argparse
import base64
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tarfile
import zlib

VERSION = "0.1.0-alpha.1"
MAX_BYTES = 32 * 1024 * 1024
MAX_FILES = 5000
MANIFEST = "package/package.json"
POLICIES = {
    "files": {"identical", "gzip_only", "tar_metadata"},
    "tar": {"identical", "gzip_only"},
    "archive": {"identical"},
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def bounded(stream):
    data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Compressed or expanded archive exceeds size limit")
    return data


def identity(data):
    try:
        manifest = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid package.json") from exc
    if not isinstance(manifest, dict) or not all(
        isinstance(manifest.get(key), str) and manifest[key].strip()
        for key in ("name", "version")
    ):
        raise ValueError("Expected name and version in package.json")
    return manifest["name"] + "@" + manifest["version"]


def inspect(filename):
    path = Path(filename)
    if not path.is_file():
        raise ValueError("Expected a local archive file")
    with path.open("rb") as raw:
        compressed = bounded(raw)
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as gz:
        stream = bounded(gz)

    files = {}
    package = None
    with tarfile.open(fileobj=io.BytesIO(stream), mode="r:") as archive:
        for entry in archive:
            if len(files) >= MAX_FILES:
                raise ValueError("Archive exceeds file count limit")
            name = entry.name
            if len(name) > 4096 or name.count("/") > 128:
                raise ValueError("Archive path exceeds length or depth limit")
            parts = name.split("/")
            if (not name.startswith("package/") or "\\" in name or
                    any(p in ("", ".", "..") for p in parts) or
                    name in files or
                    entry.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or
                    entry.issparse() or not 0 <= entry.size <= MAX_BYTES or
                    entry.offset_data + entry.size > len(stream)):
                raise ValueError("Unsupported, unsafe or duplicate archive member")
            # Regular members only. Read the bytes directly from the validated tar stream.
            data = stream[entry.offset_data:entry.offset_data + entry.size]
            files[name] = (sha(data), entry.mode & 0o7777)
            if name == MANIFEST:
                package = identity(data)

        # tarfile can stop at one zero block or silently ignore a malformed tail.
        tail = memoryview(stream)[archive.offset:]
        if len(tail) < 1024 or len(stream) % 512 or any(tail):
            raise ValueError("Missing tar terminator or unexpected trailing data")
    for name in files:
        parent = name.rpartition("/")[0]
        while parent:
            if parent in files:
                raise ValueError("Archive member conflicts with a directory")
            parent = parent.rpartition("/")[0]
    if not package:
        raise ValueError("Missing package/package.json")
    summary = {
        "name": path.name, "package": package, "files": len(files),
        "integrity": "sha512-" + base64.b64encode(hashlib.sha512(compressed).digest()).decode("ascii"),
        "sha256": sha(compressed), "tar_sha256": sha(stream),
    }
    return summary, files


def compare(left, right, require="files", left_sha256=None, right_sha256=None,
            left_integrity=None, right_integrity=None):
    a, before = inspect(left)
    b, after = inspect(right)
    if a["sha256"] == b["sha256"]:
        result = "identical"
    elif a["tar_sha256"] == b["tar_sha256"]:
        result = "gzip_only"
    elif before == after:
        result = "tar_metadata"
    else:
        result = "files_differ"

    pins = [("left", left_sha256, left_integrity, a), ("right", right_sha256, right_integrity, b)]
    mismatches = [
        side for side, expected, integrity, actual in pins
        if (expected and expected.lower() != actual["sha256"])
        or (integrity is not None and integrity != actual["integrity"])
    ]
    common = before.keys() & after.keys()
    return {
        "result": result, "require": require,
        "pass": result in POLICIES[require] and not mismatches,
        "digest_mismatches": mismatches, "left": a, "right": b,
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "content_changed": sorted(k for k in common if before[k][0] != after[k][0]),
        "mode_changed": sorted(k for k in common if before[k][1] != after[k][1]),
    }


def npm_integrity(value):
    # One canonical base64 encoding of 64 bytes, with two padding characters.
    if not re.fullmatch(r"sha512-[A-Za-z0-9+/]{85}[AQgw]==", value):
        raise argparse.ArgumentTypeError("expected one sha512- npm integrity value")
    return value


def digest(value):
    if not re.fullmatch("[0-9a-fA-F]{64}", value):
        raise argparse.ArgumentTypeError("expected a 64-character SHA-256 hex digest")
    return value


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("left", help="reference npm .tgz")
    parser.add_argument("right", help="candidate npm .tgz")
    parser.add_argument("--require", choices=POLICIES, default="files",
                        help="compare files and permissions (default), tar bytes or entire gzip files")
    parser.add_argument("--left-sha256", type=digest, help="pin the left compressed archive")
    parser.add_argument("--right-sha256", type=digest, help="pin the right compressed archive")
    for side in ("left", "right"):
        parser.add_argument(f"--{side}-integrity", type=npm_integrity,
                            help=f"check the {side} archive against one npm sha512- integrity string")
    parser.add_argument("--version", action="version", version="ReleaseParity " + VERSION)
    try:
        report = compare(**vars(parser.parse_args()))
    except (ValueError, OSError, tarfile.TarError, EOFError, zlib.error, OverflowError, RecursionError) as exc:
        print(json.dumps({"error": str(exc) or "Invalid archive"}))
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
