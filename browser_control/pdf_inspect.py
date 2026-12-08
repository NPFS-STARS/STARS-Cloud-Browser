"""Bounded, explicit PDF inspection of ready downloads; never accepts host paths."""
import asyncio
import hashlib
import json
import os
import re
import sys
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
MAX_OUTPUT = 160000


async def bounded_output(reader):
    result=bytearray()
    while True:
        chunk=await reader.read(min(16384,MAX_OUTPUT+1-len(result)))
        if not chunk:
            return bytes(result)
        result.extend(chunk)
        if len(result)>MAX_OUTPUT:
            raise ValueError('PDF parser output limit exceeded')


async def inspect_download(store, ident, start=1, count=3, query=None):
    if type(start) is not int or not 1 <= start <= 2000 or type(count) is not int or not 1 <= count <= 3:
        raise ValueError("PDF inspection requires 1–3 pages, starting at page 1–2000")
    if query is not None and (not isinstance(query,str) or not 1 <= len(query.strip()) <= 120):
        raise ValueError("PDF search requires 1–120 characters")
    record = await store.get(ident, direction="download")
    if not 0 < record.size <= MAX_BYTES:
        raise ValueError("PDF inspection supports files up to 8 MiB")
    # Use only the validated staged record, and verify the bytes being parsed.
    with record.path.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    digest = hashlib.sha256(data).hexdigest()
    if len(data) != record.size or digest != record.sha256 or not data.startswith(b"%PDF-"):
        raise ValueError("PDF header, size or download integrity check failed")
    worker = Path(__file__).with_name("pdf_worker.py")
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-B", str(worker), str(start), str(count),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"},
        cwd="/tmp")
    async def send_input():
        try:
            proc.stdin.write(data)
            await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.stdin.close()

    tasks=[asyncio.create_task(send_input()),asyncio.create_task(bounded_output(proc.stdout)),
           asyncio.create_task(proc.wait())]
    try:
        _,out,_=await asyncio.wait_for(asyncio.gather(*tasks),timeout=6)
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        # Drain only after termination; no unbounded accumulation.
        while await proc.stdout.read(16384):
            pass
        await proc.wait()
    if proc.returncode:
        raise ValueError("PDF parsing failed or exceeded resource limits")
    try:
        result = json.loads(out)
    except (UnicodeError, ValueError) as exc:
        raise ValueError("PDF parser returned invalid output") from exc
    if "error" in result:
        raise ValueError(result["error"])
    result.update({"file_id": ident, "file_name": record.name,
                   "file_sha256": digest,
                   "scope": "bounded text from staged PDF; no OCR, rendering, attachments or password handling"})
    if query is not None:
        matches = []
        limited = any(p["limited"] for p in result["pages"])
        for page in result["pages"]:
            for match in re.finditer(re.escape(query.strip()),page["text"],re.IGNORECASE):
                if len(matches) >= 12:
                    limited = True
                    break
                text=page["text"]
                matches.append({"page": page["page"],
                                "excerpt":text[max(0,match.start()-80):match.end()+80]})
        result.update({"matches":matches,"matches_limited":limited,
                       "search_scope":"returned text samples only, not the entire PDF"})
    return result
