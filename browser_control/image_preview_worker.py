"""Offline bounded preview decoder. Receives bytes on stdin, never file paths."""
import io
import resource
import sys

MAX_INPUT = 8 * 1024 * 1024
MAX_OUTPUT = 256 * 1024
MAX_PIXELS = 8_000_000

def main():
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    raw = sys.stdin.buffer.read(MAX_INPUT + 1)
    if not 0 < len(raw) <= MAX_INPUT:
        raise ValueError("Invalid image size")
    with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG")) as im:
        if not 0 < im.width <= 4096 or not 0 < im.height <= 4096 or im.width * im.height > MAX_PIXELS:
            raise ValueError("Image dimensions exceed limit")
        if getattr(im, "n_frames", 1) != 1:
            raise ValueError("Animated images are unsupported")
        im.verify()
    with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG")) as im:
        im.load()
        im.thumbnail((1024, 1024))
        # Fresh RGB canvas strips source metadata, profiles and ancillary chunks.
        rgba = im.convert("RGBA")
        clean = Image.new("RGB", rgba.size, "white")
        clean.paste(rgba, mask=rgba.getchannel("A"))
        for quality in (80, 65, 45):
            out = io.BytesIO()
            clean.save(out, format="JPEG", quality=quality)
            if out.tell() <= MAX_OUTPUT:
                sys.stdout.buffer.write(out.getvalue())
                return
        raise ValueError("Preview exceeds output limit")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        # No document-controlled exception text on the wire.
        sys.exit(1)
