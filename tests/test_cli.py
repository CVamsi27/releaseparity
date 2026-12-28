import base64
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import releaseparity as rp

CLI = Path(__file__).resolve().parents[1] / "releaseparity.py"
MANIFEST = ("package/package.json", b'{"name":"example","version":"1.0.0"}')
FILE = ("package/bin.js", b"hello", 0o755)


def tar(entries, mtime=0):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as archive:
        for path, data, *opts in entries:
            info = tarfile.TarInfo(path)
            info.mtime = mtime
            info.mode = opts[0] if opts else 0o644
            if len(opts) > 1:
                info.type, info.linkname = opts[1], "package/package.json"
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def pack(entries=(MANIFEST, FILE), stamp=0, **kwargs):
    return gzip.compress(tar(entries, **kwargs), mtime=stamp)


class TestParity(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.left = Path(folder.name, "a.tgz")
        self.right = Path(folder.name, "b.tgz")
        self.left.write_bytes(pack())

    def run_cli(self, data, code=0, *args):
        self.right.write_bytes(data)
        process = subprocess.run(
            [sys.executable, str(CLI), str(self.left), str(self.right), *args],
            capture_output=True, text=True, timeout=5, cwd=self.left.parent,
        )
        self.assertEqual(process.returncode, code, process.stdout + process.stderr)
        self.assertFalse(process.stderr)
        self.assertEqual(set(self.left.parent.iterdir()), {self.left, self.right})
        return json.loads(process.stdout)

    def test_npm_integrity_pins_compressed_bytes(self):
        pin = "sha512-" + base64.b64encode(hashlib.sha512(pack()).digest()).decode()
        result = self.run_cli(pack(), 0, "--right-integrity", pin)
        self.assertEqual(result["right"]["integrity"], pin)
        changed = self.run_cli(pack(stamp=2), 1, "--right-integrity", pin)
        self.assertEqual(changed["digest_mismatches"], ["right"])
        self.assertEqual(changed["result"], "gzip_only")
        self.run_cli(pack(), 2, "--left-integrity", "sha512-broken")
        self.run_cli(pack(), 2, "--left-integrity", "sha512-" + "!" * 86 + "==")

    def test_identical_and_pinned_archive(self):
        digest = hashlib.sha256(self.left.read_bytes()).hexdigest()
        r = self.run_cli(pack(), 0, "--require", "archive", "--left-sha256", digest)
        self.assertEqual(r["result"], "identical")
        self.assertEqual(r["left"]["sha256"], digest)
        self.assertEqual(r["right"]["files"], 2)
        self.assertEqual(r["right"]["package"], "example@1.0.0")
        self.assertTrue(r["pass"])

    def test_unmatched_digest_fails_even_for_identical_bytes(self):
        r = self.run_cli(pack(), 1, "--right-sha256", "0" * 64)
        self.assertEqual(r["digest_mismatches"], ["right"])
        self.assertFalse(r["pass"])

    def test_gzip_only(self):
        data = pack(stamp=42)
        self.assertEqual(self.run_cli(data, 0, "--require", "tar")["result"], "gzip_only")
        self.assertFalse(self.run_cli(data, 1, "--require", "archive")["pass"])

    def test_archive_metadata_and_order(self):
        data = pack([FILE, MANIFEST], mtime=12)
        self.assertEqual(self.run_cli(data)["result"], "tar_metadata")
        self.assertFalse(self.run_cli(data, 1, "--require", "tar")["pass"])

    def test_reports_content_mode_added_and_removed_separately(self):
        self.left.write_bytes(pack([MANIFEST, FILE, ("package/z", b"old")]))
        data = pack([MANIFEST, ("package/bin.js", b"privateMark", 0o644), ("package/a", b"new")])
        r = self.run_cli(data, 1)
        self.assertEqual(r["result"], "files_differ")
        self.assertEqual(r["added"], ["package/a"])
        self.assertEqual(r["removed"], ["package/z"])
        self.assertEqual(r["content_changed"], ["package/bin.js"])
        self.assertEqual(r["mode_changed"], ["package/bin.js"])
        self.assertNotIn("privateMark", str(r))

    def test_mode_alone_matters(self):
        r = self.run_cli(pack([MANIFEST, ("package/bin.js", b"hello")]), 1)
        self.assertEqual(r["content_changed"], [])
        self.assertEqual(r["mode_changed"], ["package/bin.js"])

    def test_rejects_unsafe_entries_even_for_matching_archives(self):
        for entry in (FILE, ("package", b""), ("package/../secret", b"x"),
                      ("/package/file", b""), ("package//x", b""), ("package/./x", b""),
                      ("package/x\\y", b""), ("package/bin.js/child", b""),
                      ("package/" + "x/" * 130 + "y", b""),
                      ("package/" + "a" * 4096, b""),
                      ("package/hard", b"", 0o644, tarfile.LNKTYPE),
                      ("package/link", b"", 0o644, tarfile.SYMTYPE)):
            with self.subTest(entry=entry):
                data = pack([MANIFEST, FILE, entry])
                self.left.write_bytes(data)
                self.assertIn("error", self.run_cli(data, 2))

    def test_rejects_invalid_manifest_empty_and_corrupt_archives(self):
        for data in (pack([]), pack([FILE]), pack([("package/package.json", b"bad")]),
                     pack([("package/package.json", b"{}")]), b"bad", pack()[:-8],
                     gzip.compress(tar([MANIFEST])[:1024]), pack() + pack()):
            with self.subTest(length=len(data)):
                self.assertIn("error", self.run_cli(data, 2))

    def test_directory_file_collision_in_reverse_order(self):
        self.assertIn("error", self.run_cli(
            pack([MANIFEST, ("package/bin.js/child", b""), FILE]), 2))

    def test_bounded_expansion_and_member_count(self):
        with patch.object(rp, "MAX_BYTES", 1000):
            with self.assertRaisesRegex(ValueError, "limit"):
                rp.inspect(self.left)
        with patch.object(rp, "MAX_FILES", 1):
            with self.assertRaisesRegex(ValueError, "limit"):
                rp.inspect(self.left)

    def test_json_errors_for_bad_options(self):
        self.assertIn("error", self.run_cli(pack(), 2, "--require", "bogus"))
        self.assertIn("error", self.run_cli(pack(), 2, "--left-sha256", "bad"))
