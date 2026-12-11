"""Offline bounded preview decoder. Receives bytes on stdin, never file paths."""
import io
import resource
import sys

MAX_INPUT = 64 * 1024 * 1024
MAX_OUTPUT = 768 * 1024
MAX_PIXELS = 64_000_000

def reduce_image(im, factor):
    from PIL import Image
    # Alpha-aware Pillow reduction otherwise allocates a second full-size
    # premultiplied image. Work in factor-aligned strips instead.
    if im.mode not in ("RGBA", "LA"):
        return im.reduce(factor)
    width, height = im.size
    result = Image.new(im.mode, ((width + factor - 1) // factor,
                                 (height + factor - 1) // factor))
    step = factor * 32
    for y in range(0, height, step):
        with im.crop((0, y, width, min(height, y + step))) as tile:
            with tile.reduce(factor) as reduced:
                result.paste(reduced, (0, y // factor))
    return result


def main():
    resource.setrlimit(resource.RLIMIT_AS, (896 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    raw = sys.stdin.buffer.read(MAX_INPUT + 1)
    if not 0 < len(raw) <= MAX_INPUT:
        raise ValueError("Invalid image size")
    with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG")) as im:
        if not 0 < im.width <= 16384 or not 0 < im.height <= 16384 or im.width * im.height > MAX_PIXELS:
            raise ValueError("Image dimensions exceed limit")
        if getattr(im, "n_frames", 1) != 1:
            raise ValueError("Animated images are unsupported")
        im.verify()
    with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG")) as im:
        if im.format == 'JPEG':
            im.draft('RGB', (2048, 2048))
        # Reduce large decoded PNGs by an integer factor before the final
        # resampling pass; release the full-resolution buffer promptly.
        factor = max(im.width, im.height) // 2048
        if factor > 1:
            reduced = reduce_image(im, factor)
            im.close()
        else:
            reduced = im
        reduced.thumbnail((2048, 2048))
        # Fresh RGB canvas strips source metadata, profiles and ancillary chunks.
        rgba = reduced.convert("RGBA")
        reduced.close()
        clean = Image.new("RGB", rgba.size, "white")
        clean.paste(rgba, mask=rgba.getchannel("A"))
        for quality in (85, 70, 50, 35):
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
