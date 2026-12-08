#!/usr/bin/env python3
"""Read-only verification of a downloaded RC1 candidate directory.

Checks consistency and expected identity. Does not extract/import images,
authenticate an artifact source, sign a release or grant deployment approval.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat

ARCHIVE = "0.8.0-rc1-chromium.tar.gz"
PAYLOADS = {ARCHIVE, "debian-packages.txt", "python-packages.txt", "manifest.txt"}
MAX_META = 1024 * 1024
MAX_ARCHIVE = 2 * 1024**3
HEX = r"[0-9a-f]{64}"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def file_size(path, limit):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode), "Not a regular bundle file")
    require(0 < st.st_size <= limit, "Bundle file size outside accepted bounds")
    return st.st_size


def metadata(path):
    file_size(path, MAX_META)
    with path.open("rb") as f:
        raw = f.read(MAX_META + 1)
    require(len(raw) <= MAX_META, "Metadata exceeds limit")
    return raw.decode("utf-8")


def digest(path, limit):
    size = file_size(path, limit)
    h = hashlib.sha256()
    seen = 0
    with path.open("rb") as f:
        while block := f.read(1024 * 1024):
            seen += len(block)
            require(seen <= limit, "Bundle grew beyond limit")
            h.update(block)
    require(seen == size, "Bundle changed during reading")
    return h.hexdigest()


def unique_lines(text, parser):
    result = {}
    for line in text.splitlines():
        key, value = parser(line)
        require(key not in result, "Duplicate metadata entry")
        result[key] = value
    return result


def checksum_line(line):
    m = re.fullmatch(r"(" + HEX + r") [ *]([A-Za-z0-9_.-]+)", line)
    require(m is not None, "Invalid SHA256SUMS line")
    return m[2], m[1]


def manifest_line(line):
    key, sep, value = line.partition("=")
    require(bool(key and sep and value), "Malformed manifest entry")
    return key, value


def python_line(line):
    m = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^\s]+)", line)
    require(m is not None, "Python inventory contains non-exact entry")
    return re.sub(r"[-_.]+", "-", m[1]).lower(), m[2]


def debian_line(line):
    m = re.fullmatch(r"([A-Za-z0-9.+:-]+)\t([^\s]+)", line)
    require(m is not None, "Malformed Debian inventory entry")
    return m[1], m[2]


def verify(root, revision, run, image, version="0.8.0-rc1"):
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-rc[1-9][0-9]*)?",version) is not None, "Invalid expected release version")
    archive = version + "-chromium.tar.gz"
    payloads = {archive, "debian-packages.txt", "python-packages.txt", "manifest.txt"}
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), "Invalid bundle directory")
    require(re.fullmatch(r"[0-9a-f]{40}", revision) is not None, "Invalid expected revision")
    require(re.fullmatch(r"[1-9][0-9]*", str(run)) is not None, "Invalid expected run")
    require(re.fullmatch("sha256:" + HEX, image) is not None, "Invalid expected image ID")
    require({p.name for p in root.iterdir()} == payloads | {"SHA256SUMS"},
            "Unexpected or missing bundle files")
    checks = unique_lines(metadata(root / "SHA256SUMS"), checksum_line)
    require(set(checks) == payloads, "Wrong checksum coverage")
    for name in sorted(payloads):
        require(digest(root / name, MAX_ARCHIVE if name == archive else MAX_META)
                == checks[name], "Payload checksum mismatch: " + name)
    manifest = unique_lines(metadata(root / "manifest.txt"), manifest_line)
    require(manifest == {"revision": revision, "run": str(run), "image_id": image,
                         "tag": "stars-cloud-browser:" + version + "-local",
                         "qualification": "offline-only"}, "Manifest identity mismatch")
    python = unique_lines(metadata(root / "python-packages.txt"), python_line)
    debian = unique_lines(metadata(root / "debian-packages.txt"), debian_line)
    require(bool(debian), "Missing Debian inventory")
    require({"fastapi", "uvicorn", "playwright", "mcp", "python-multipart",
             "webauthn", "httpx"}.issubset(python), "Missing direct Python dependency")
    require(python["playwright"] == "1.64.1" and python["webauthn"] == "2.7.0",
            "Exact direct dependency pin mismatch")
    return {"checksum_entries": len(checks), "python_packages": len(python),
            "debian_packages": len(debian), "revision": revision, "run": str(run),
            "image_id": image, "bundle_consistency": "PASS",
            "artifact_origin": "NOT_VERIFIED_BY_THIS_TOOL",
            "image_contents": "NOT_INSPECTED", "reproducibility": "NOT_TESTED",
            "release_eligible": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--revision", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--image-id", required=True)
    p.add_argument("--version", default="0.8.0-rc1")
    args = p.parse_args()
    try:
        result = verify(args.directory, args.revision, args.run, args.image_id, args.version)
    except (ValueError, OSError, UnicodeError) as exc:
        p.exit(1, "Bundle verification failed: " + type(exc).__name__ + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
