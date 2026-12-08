"""Bounded offline endurance probe, using only synthetic pages and disposable profile."""
import asyncio
import json
import os
import time
from pathlib import Path
from .browser import BrowserController


def limits():
    root = Path("/sys/fs/cgroup")
    result={}
    for name in ("memory.events","pids.events"):
        result[name]=dict((k,int(v)) for k,v in (line.split() for line in (root/name).read_text().splitlines()))
    return result


def memory_breakdown():
    root=Path("/sys/fs/cgroup")
    stats=dict((k,int(v)) for k,v in (line.split() for line in (root/"memory.stat").read_text().splitlines()))
    # shmem is a subset of file, not additional memory.
    return {"current":int((root/"memory.current").read_text()),
            "peak":int((root/"memory.peak").read_text()),
            "anon":stats.get("anon"),"file":stats.get("file"),
            "shmem_in_file":stats.get("shmem"),"kernel":stats.get("kernel")}


async def main():
    if os.environ.get("STARS_BROWSER_OFFLINE_SMOKE") != "1":
        raise RuntimeError("Run only in a disposable offline container")
    cycles=int(os.getenv("STARS_BROWSER_ENDURANCE_CYCLES","60"))
    if not 1 <= cycles <= 600:
        raise ValueError("Endurance cycle count outside bounds")
    b=BrowserController()
    await b.start()
    try:
        before=limits()
        t=time.monotonic()
        initial=memory_breakdown()
        print("ENDURANCE_MEMORY_START",json.dumps(initial,sort_keys=True),flush=True)
        for i in range(cycles):
            await b.tab_new()
            await b._page().set_content("<title>Endurance fixture</title><p>Offline test</p>")
            try:
                assert (await b.screenshot("jpeg")).startswith(b"\xff\xd8")
            except Exception:
                print("ENDURANCE_CAPTURE_FAILURE",i+1,json.dumps(memory_breakdown(),sort_keys=True),
                      json.dumps(limits(),sort_keys=True),flush=True)
                raise
            await b.tab_close()
            assert len(b.context.pages)==1
            if (i+1)%20==0:
                print("ENDURANCE",i+1,"cycles",json.dumps(memory_breakdown(),sort_keys=True),flush=True)
        after=limits()
        for filename, keys in (("memory.events",("max","oom","oom_kill")),("pids.events",("max",))):
            assert all(after[filename][key]==before[filename][key] for key in keys), filename
        final=memory_breakdown()
        print("ENDURANCE_MEMORY_DELTA",json.dumps({"current_delta":final["current"]-initial["current"],
            "anon_delta":final["anon"]-initial["anon"] if final["anon"] is not None and initial["anon"] is not None else None,
            "peak":final["peak"]},sort_keys=True),flush=True)
        print("STARS_ENDURANCE_OK",cycles,round(time.monotonic()-t,2),"seconds")
    finally:
        await b.stop()


if __name__=="__main__":
    asyncio.run(main())
