"""Shared staged-image preview; uses a bounded subprocess and no caller paths."""
import asyncio
import sys
from pathlib import Path

MAX_INPUT = 64 * 1024 * 1024
MAX_OUTPUT = 768 * 1024

async def _bounded_read(reader):
    result = bytearray()
    while True:
        chunk = await reader.read(min(16384, MAX_OUTPUT + 1 - len(result)))
        if not chunk:
            return bytes(result)
        result.extend(chunk)
        if len(result) > MAX_OUTPUT:
            raise ValueError("Image preview output exceeds limit")

async def preview_image(data):
    if not 0 < len(data) <= MAX_INPUT:
        raise ValueError("Image inspection supports at most 64 MiB")
    if not (data.startswith(b"\xff\xd8") or data.startswith(b"\x89PNG\r\n\x1a\n")):
        raise ValueError("Only JPEG and PNG uploads are supported")
    worker = Path(__file__).with_name("image_preview_worker.py")
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-B", str(worker),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}, cwd="/tmp")
    async def send():
        try:
            for offset in range(0, len(data), 256 * 1024):
                proc.stdin.write(data[offset:offset + 256 * 1024])
                await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.stdin.close()
    tasks = [asyncio.create_task(send()), asyncio.create_task(_bounded_read(proc.stdout)),
             asyncio.create_task(proc.wait())]
    try:
        _, result, _ = await asyncio.wait_for(asyncio.gather(*tasks), timeout=15)
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        while await proc.stdout.read(16384):
            pass
        await proc.wait()
    if proc.returncode or not result.startswith(b"\xff\xd8") or not result.endswith(b"\xff\xd9"):
        raise ValueError("Image decoding failed or exceeded resource limits")
    return result
