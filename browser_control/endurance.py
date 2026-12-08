"""Bounded offline endurance probe, using only synthetic pages and disposable profile."""
import asyncio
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


async def main():
    if os.environ.get("STARS_BROWSER_OFFLINE_SMOKE") != "1":
        raise RuntimeError("Run only in a disposable offline container")
    cycles=int(os.getenv("STARS_BROWSER_ENDURANCE_CYCLES","60"))
    if not 1 <= cycles <= 120:
        raise ValueError("Endurance cycle count outside bounds")
    b=BrowserController()
    await b.start()
    try:
        before=limits()
        t=time.monotonic()
        for i in range(cycles):
            await b.tab_new()
            await b._page().set_content("<title>Endurance fixture</title><p>Offline test</p>")
            assert (await b.screenshot("jpeg")).startswith(b"\xff\xd8")
            await b.tab_close()
            assert len(b.context.pages)==1
            if (i+1)%20==0:
                print("ENDURANCE",i+1,"cycles",flush=True)
        after=limits()
        for filename, keys in (("memory.events",("max","oom","oom_kill")),("pids.events",("max",))):
            assert all(after[filename][key]==before[filename][key] for key in keys), filename
        print("STARS_ENDURANCE_OK",cycles,round(time.monotonic()-t,2),"seconds")
    finally:
        await b.stop()


if __name__=="__main__":
    asyncio.run(main())
