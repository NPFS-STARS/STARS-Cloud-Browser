"""Fail closed if the minimal wheel enables or links an unexpected codec."""
from pathlib import Path
import subprocess
import sys

import PIL
from PIL import features


def main():
    if PIL.__version__ != "13.0.0" or sys.version_info[:2] != (3, 12):
        raise SystemExit("Unexpected Pillow or Python version")
    for name in ("jpg", "zlib"):
        if not features.check(name):
            raise SystemExit("Required Pillow codec missing: " + name)
    for name in ("libtiff", "jpg_2000", "webp", "avif", "freetype2", "littlecms2", "raqm", "xcb"):
        if features.check(name):
            raise SystemExit("Unexpected Pillow feature: " + name)
    folder = Path(PIL.__file__).parent
    if (folder.parent / "pillow.libs").exists():
        raise SystemExit("Unexpected bundled Pillow native library directory")
    allowed = {"linux-vdso.so.1", "libjpeg.so.62", "libz.so.1", "libc.so.6",
               "libm.so.6", "/lib64/ld-linux-x86-64.so.2"}
    extensions = sorted(folder.glob("*.so"))
    if not extensions or not any(p.name.startswith("_imaging.") for p in extensions):
        raise SystemExit("Pillow native extension missing")
    for extension in extensions:
        output = subprocess.check_output(["ldd", str(extension)], text=True)
        if "not found" in output:
            raise SystemExit("Unresolved Pillow native dependency")
        for line in output.splitlines():
            name = line.strip().split()[0]
            if name not in allowed:
                raise SystemExit("Unexpected Pillow native dependency: " + name)
    print("PASS: minimal Pillow JPEG/PNG and native dependency allowlist")


if __name__ == "__main__":
    main()
