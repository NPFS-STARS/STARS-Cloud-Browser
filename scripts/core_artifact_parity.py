# SPDX-License-Identifier: AGPL-3.0-only
"""Offline parity for bounded Cloud Browser image layer fingerprints.

The existing 512 MiB streaming hash remains authoritative for large entries.
This fixture exercises only synthetic archives; no browser, session, secrets,
network, container deployment, or new production dependency.
"""
import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_image_layers as consumer

def layer(data):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as archive:
        for name, raw in data:
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            info.mtime = 0
            archive.addfile(info, io.BytesIO(raw))
    out.seek(0)
    return out

def metadata(member):
    return json.dumps([member.type.hex(), member.mode, member.uid, member.gid,
                       member.uname, member.gname, member.mtime, member.linkname,
                       member.size, member.devmajor, member.devminor,
                       sorted(member.pax_headers.items())],
                      separators=(",", ":")).encode()

class Oracle:
    def sha256(self, data):
        return hashlib.sha256(data).digest()

def verify(core):
    files = [("empty", b""), ("fixture", bytes(range(256)) * 4096),
             ("unicode", "synthetic \u03bb".encode())]
    with tarfile.open(fileobj=layer(files)) as archive:
        legacy = consumer.layer_entries(archive)
    with tarfile.open(fileobj=layer(files)) as archive:
        actual = consumer.layer_entries(archive, metadata_digest=core.sha256)
    with tarfile.open(fileobj=layer(files)) as archive:
        expected = [[m.name, core.sha256(raw).hex(), core.sha256(metadata(m)).hex()]
                    for m, (_, raw) in zip(archive, files)]
    if actual != expected or actual != legacy or len(actual) != len(files):
        raise AssertionError("Consumer archive fingerprint mismatch")
    def broken(_):
        raise RuntimeError("Selected metadata provider failed")
    with tarfile.open(fileobj=layer(files)) as archive:
        try:
            consumer.layer_entries(archive, metadata_digest=broken)
        except RuntimeError as exc:
            if str(exc) != "Selected metadata provider failed":
                raise
        else:
            raise AssertionError("Selected metadata provider silently bypassed")
    return len(files)

class FixtureTests(unittest.TestCase):
    def test_parity_harness(self):
        self.assertEqual(verify(Oracle()), 3)
    def test_changed_content(self):
        with tarfile.open(fileobj=layer([("fixture", b"old")])) as archive:
            left = consumer.layer_entries(archive)
        with tarfile.open(fileobj=layer([("fixture", b"new")])) as archive:
            right = consumer.layer_entries(archive)
        self.assertEqual(consumer.compare([left], [right])[0]["counts"]["content"], 1)
    def test_invalid_metadata_provider_results(self):
        for value in (None, "0" * 64, b"", b"x" * 31, b"x" * 33, bytearray(32)):
            with self.subTest(value_type=type(value).__name__):
                with tarfile.open(fileobj=layer([("fixture", b"data")])) as archive:
                    with self.assertRaisesRegex(RuntimeError, "Invalid selected metadata digest"):
                        consumer.layer_entries(archive, metadata_digest=lambda _: value)

    def test_metadata_only_change(self):
        def rows(mode):
            out = io.BytesIO()
            with tarfile.open(fileobj=out, mode="w") as archive:
                info = tarfile.TarInfo("fixture")
                info.mode = mode
                info.size = 4
                archive.addfile(info, io.BytesIO(b"data"))
            out.seek(0)
            with tarfile.open(fileobj=out) as archive:
                return consumer.layer_entries(archive, metadata_digest=Oracle().sha256)
        before, after = rows(0o600), rows(0o644)
        self.assertEqual(before[0][1], after[0][1])
        self.assertNotEqual(before[0][2], after[0][2])
        counts = consumer.compare([before], [after])[0]["counts"]
        self.assertEqual(counts["metadata"], 1)
        self.assertEqual(counts["content"], 0)

    def test_stream_rejects_extra_bytes(self):
        with self.assertRaises(ValueError):
            consumer.hash_stream(io.BytesIO(b"abcd"), 3)

    def test_truncation(self):
        with self.assertRaises(ValueError):
            consumer.hash_stream(io.BytesIO(b"abc"), 4)
    def test_size_guard(self):
        with self.assertRaises(ValueError):
            consumer.hash_stream(io.BytesIO(), consumer.MAX_FILE + 1)

def checked_file(path, expected):
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise ValueError("Invalid SHA-256 pin")
    if not path.is_absolute() or path.resolve() != path or not path.is_file():
        raise ValueError("Canonical SDK file required")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("SDK digest mismatch")
    return path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binding", type=Path)
    parser.add_argument("--binding-sha256")
    parser.add_argument("--library", type=Path)
    parser.add_argument("--library-sha256")
    args = parser.parse_args()
    values = (args.binding, args.binding_sha256, args.library, args.library_sha256)
    if any(values) and not all(values):
        parser.error("All reviewed SDK pins required")
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(FixtureTests))
    if not result.wasSuccessful():
        return 1
    if all(values):
        # Caller must first verify complete provider closure in a disposable environment.
        binding = checked_file(args.binding, args.binding_sha256)
        lib = checked_file(args.library, args.library_sha256)
        spec = importlib.util.spec_from_file_location("qualified_stars_crypto", binding)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        cases = verify(module.CryptoCore(lib))
        print(json.dumps({"native_sdk_executed": True, "cases": cases}))
    else:
        print(json.dumps({"native_sdk_executed": False, "cases": 0}))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
