#!/usr/bin/env python3
"""Read a trusted CI Docker archive without extracting files; compare layer entries."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import tarfile

MAX_ENTRIES = 250_000
MAX_FILE = 512 * 1024 * 1024
MAX_MANIFEST = 1024 * 1024

def hash_stream(f, size):
    if size > MAX_FILE:
        raise ValueError("Layer entry exceeds inspection bound")
    h = hashlib.sha256()
    total = 0
    while block := f.read(1024 * 1024):
        total += len(block)
        if total > size:
            raise ValueError("Unexpected entry length")
        h.update(block)
    if total != size:
        raise ValueError("Truncated entry")
    return h.hexdigest()

def layer_entries(layer, *, metadata_digest=None):
    rows = []
    for m in layer:
        if len(rows) >= MAX_ENTRIES:
            raise ValueError("Layer entry limit exceeded")
        p = PurePosixPath(m.name)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError("Unexpected archive path")
        data = hash_stream(layer.extractfile(m), m.size) if m.isfile() else None
        metadata = [m.type.hex(), m.mode, m.uid, m.gid, m.uname, m.gname,
                    m.mtime, m.linkname, m.size, m.devmajor, m.devminor,
                    sorted(m.pax_headers.items())]
        wire = json.dumps(metadata, separators=(",", ":")).encode()
        if metadata_digest is None:
            meta = hashlib.sha256(wire).hexdigest()
        else:
            # Trusted caller only. Large file entries retain the existing streaming path.
            digest = metadata_digest(wire)
            if type(digest) is not bytes or len(digest) != 32:
                raise RuntimeError("Invalid selected metadata digest")
            meta = digest.hex()
        rows.append([str(p), data, meta])
    return rows

def inspect(path, *, metadata_digest=None):
    with tarfile.open(path, "r:*") as outer:
        member = outer.getmember("manifest.json")
        if not member.isfile() or member.size > MAX_MANIFEST:
            raise ValueError("Invalid image manifest")
        manifests = json.load(outer.extractfile(member))
        if len(manifests) != 1:
            raise ValueError("Expected exactly one image")
        layers = []
        for name in manifests[0]["Layers"]:
            member = outer.getmember(name)
            if not member.isfile():
                raise ValueError("Invalid layer")
            with tarfile.open(fileobj=outer.extractfile(member), mode="r|*") as layer:
                layers.append(layer_entries(layer, metadata_digest=metadata_digest))
        return layers

def compare(a, b):
    result = []
    for i in range(max(len(a), len(b))):
        left = a[i] if i < len(a) else []
        right = b[i] if i < len(b) else []
        if left == right:
            continue
        # Preserve duplicate entries and ordering for the strict comparison.
        def grouped(rows):
            out = {}
            for name, content, meta in rows:
                out.setdefault(name, []).append([content, meta])
            return out
        x, y = grouped(left), grouped(right)
        counts = {"only_a": 0, "only_b": 0, "content": 0, "metadata": 0}
        samples = []
        for name in sorted(x.keys() | y.keys()):
            if x.get(name) == y.get(name):
                continue
            if name not in y:
                kind = "only_a"
            elif name not in x:
                kind = "only_b"
            elif [v[0] for v in x[name]] != [v[0] for v in y[name]]:
                kind = "content"
            else:
                kind = "metadata"
            counts[kind] += 1
            if len(samples) < 40:
                samples.append([kind, name])
        result.append({"layer": i + 1, "counts": counts,
                       "entry_order_changed": [v[0] for v in left] != [v[0] for v in right],
                       "samples": samples})
    return result

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("inspect")
    s.add_argument("archive", type=Path)
    s.add_argument("output", type=Path)
    s = sub.add_parser("compare")
    s.add_argument("a", type=Path)
    s.add_argument("b", type=Path)
    s.add_argument("output", type=Path)
    args = p.parse_args()
    if args.mode == "inspect":
        report = inspect(args.archive)
    else:
        report = compare(json.loads(args.a.read_text()), json.loads(args.b.read_text()))
        print(json.dumps(report, indent=2))
    args.output.write_text(json.dumps(report, separators=(",", ":")) + "\n")

if __name__ == "__main__":
    main()
