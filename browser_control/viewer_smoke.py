"""Offline real-browser viewer acceptance. All URLs and data are synthetic."""
import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright


async def main():
    if os.environ.get("STARS_BROWSER_OFFLINE_SMOKE") != "1":
        raise RuntimeError("Run only in a disposable offline test container")
    static = Path(__file__).parent / "static"
    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            "/data/profile", executable_path=os.getenv("STARS_BROWSER_EXECUTABLE", "/usr/bin/chromium"),
            headless=True, chromium_sandbox=True, viewport={"width":390,"height":844})
        try:
            page = context.pages[0]
            page.set_default_timeout(5000)
            await page.set_content("<h1>Offline viewer fixture</h1>")
            jpeg = await page.screenshot(type="jpeg")
            await page.set_viewport_size({"width":320,"height":720})
            wrong = await page.screenshot(type="jpeg")
            await page.set_viewport_size({"width":390,"height":844})
            state = {"privacy_active":False,"manual_owned":False,"secure_active":False,
                     "url":"https://example.org/","title":"Fixture","tabs":[{"title":"Fixture","url":"https://example.org/?secret=fixture#anchor"}],
                     "tab":0,"preview_revision":"fixture-revision","view_mode":"compact","viewport":{"width":390,"height":844},
                     "mcp_grant_remaining":0}
            mode = {"preview":"wrong","status":200,"health":200}
            transfers=[{"id":"a"*32,"name":"fixture.bin","direction":"download","state":"pending","size":0}]
            qualities=[]
            calls, bookmarks, errors, unexpected = [], [], [], []
            checkpoints=[]
            csp = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"

            async def route(request):
                url = request.request.url
                if not url.startswith("https://viewer.invalid/"):
                    unexpected.append(url)
                    await request.abort()
                    return
                path = url.split("viewer.invalid",1)[1].split("?")[0]
                if path == "/":
                    await request.fulfill(status=200,content_type="text/html",
                        body=(static/"index.html").read_text(),headers={"Content-Security-Policy":csp})
                elif path in ("/ui.js","/ui.css"):
                    await request.fulfill(content_type="application/javascript" if path.endswith(".js") else "text/css",
                        body=(static/path[1:]).read_text())
                elif path == "/api/status":
                    await request.fulfill(status=mode["status"],json=state if mode["status"]==200 else {"detail":"Synthetic unavailable"})
                elif path == "/api/files":
                    await request.fulfill(json=transfers)
                elif path == "/healthz":
                    await request.fulfill(status=mode["health"],json={"ready":mode["health"]==200})
                elif path == "/api/screenshot":
                    from urllib.parse import parse_qs,urlsplit
                    qualities.append(parse_qs(urlsplit(url).query).get("quality",["65"])[0])
                    await request.fulfill(content_type="image/jpeg",body=jpeg if mode["preview"]=="correct" else wrong)
                elif path == "/api/live":
                    await request.fulfill(status=503,body="Synthetic unavailable")
                elif path == "/api/checkpoints":
                    if request.request.method=="POST":
                        data=request.request.post_data_json
                        if data["action"]=="save":checkpoints.append({"id":"a"*32,"name":data["name"],"urls":data["urls"]})
                        elif data["action"]=="remove":checkpoints.clear()
                    await request.fulfill(json=checkpoints)
                elif path == "/api/bookmarks":
                    if request.request.method=="POST":
                        data=request.request.post_data_json
                        if data["action"]=="save":
                            bookmarks.append({"url":data["url"],"title":data["title"]})
                        elif data["action"]=="remove":
                            bookmarks[:]=[x for x in bookmarks if x["url"]!=data["url"]]
                    await request.fulfill(json=bookmarks)
                elif path == "/api/diagnostics":
                    await request.fulfill(json={"version":"0.9.0-rc1","browser_ready":True,"render_mode":"headless",
                        "memory_current":100000000,"memory_max":1610612736,"pids_current":150,"pids_max":256,
                        "last_authenticated_mcp_seconds":3})
                elif path == "/api/command":
                    data=request.request.post_data_json
                    calls.append(data)
                    if data["op"]=="navigate":
                        state["url"]=data["url"]
                    await request.fulfill(json={"url":state["url"]})
                else:
                    unexpected.append(path)
                    await request.fulfill(status=404)

            await page.route("**/*",route)
            page.on("pageerror",lambda error:errors.append(str(error)))
            page.on("dialog",lambda dialog:dialog.accept("Fixture checkpoint") if dialog.type=="prompt" else dialog.accept())
            await page.goto("https://viewer.invalid/")

            async def wait(expr):
                # wait_for_function internally evaluates a string and conflicts
                # with this strict CSP. Direct fixed test expressions are enough.
                for _ in range(100):
                    if await page.evaluate(expr):
                        return
                    await asyncio.sleep(0.1)
                raise AssertionError("Viewer condition not reached: " + expr)

            await wait("document.querySelector('#screen').naturalWidth===320")
            await page.locator("#screen").click()
            assert not calls
            mode["preview"]="correct"
            await page.locator("#snapshot").click()
            await wait("document.querySelector('#screen').naturalWidth===390")
            await page.locator("#screen").click()
            await wait("document.querySelector('#status').textContent.includes('Fixture')")
            assert len(calls)==1 and calls[0]["op"]=="click"
            await page.locator("#previewQuality").select_option("45")
            await wait("(document.querySelector('#screen').getAttribute('src') || '').includes('quality=45') && document.querySelector('#screen').naturalWidth===390")
            assert qualities[-1]=="45"
            await page.locator("#previewQuality").select_option("80")
            await wait("(document.querySelector('#screen').getAttribute('src') || '').includes('quality=80') && document.querySelector('#screen').naturalWidth===390")
            assert qualities[-1]=="80"
            await page.locator("#previewQuality").select_option("auto")
            await page.locator("#jumpFiles").click()
            await wait("document.querySelector('#files progress') !== null")
            assert await page.locator("#files progress").get_attribute("value") is None
            assert "unknown" in await page.locator("#transferCapacity").inner_text()
            # Failed MJPEG must recover to the same-origin JPEG preview.
            await page.locator("#liveSwitch").click()
            await wait("document.querySelector('#liveSwitch').textContent==='Start live' && document.querySelector('#screen').naturalWidth===390 && (document.querySelector('#screen').getAttribute('src') || '').startsWith('/api/screenshot')")
            for width in (320,390,540,997):
                await page.set_viewport_size({"width":width,"height":844})
                assert await page.evaluate("document.querySelector('#searchWeb').getBoundingClientRect().right<=window.innerWidth"),width
                assert await page.evaluate("document.querySelector('#url').getBoundingClientRect().width>70"),width
            await page.set_viewport_size({"width":390,"height":844})
            await page.locator("#bookmarksPanel summary").click()
            await page.locator("#saveBookmark").click()
            await wait("document.querySelector('#bookmarksList').textContent.includes('Fixture')")
            assert bookmarks==[{"url":"https://example.org/","title":"Fixture"}]
            await page.locator("#bookmarksList button").filter(has_text="Remove").click()
            await wait("document.querySelector('#bookmarksList').children.length===0")
            await page.locator("#checkpointsPanel summary").click()
            await page.locator("#saveCheckpoint").click()
            await wait("document.querySelector('#checkpointsList').textContent.includes('Fixture checkpoint')")
            assert checkpoints[0]["urls"]==["https://example.org/"]
            await page.locator("#checkpointsList button").filter(has_text="Remove").click()
            await wait("document.querySelector('#checkpointsList').children.length===0")
            await page.locator("#diagnosticsPanel summary").click()
            await wait("document.querySelector('#diagnosticsText').textContent.includes('150/256')")
            await page.locator("#url").fill("offline search fixture")
            await page.locator("#searchWeb").click()
            await wait("document.querySelector('#url').value.includes('duckduckgo.com')")
            assert calls[-1]["url"]=="https://duckduckgo.com/?q=offline%20search%20fixture"
            state.update(privacy_active=True,secure_active=True)
            await page.locator("#snapshot").click()
            await wait("!document.querySelector('#screen').hasAttribute('src')")
            assert await page.locator("#url").input_value()==""
            assert await page.locator("#filesCount").inner_text()=="0"
            state.update(privacy_active=False,secure_active=False)
            await page.locator("#snapshot").click()
            await wait("document.querySelector('#screen').naturalWidth===390")
            mode["status"]=503
            mode["health"]=503
            await page.locator("#snapshot").click()
            await wait("!document.querySelector('#screen').hasAttribute('src')")
            assert await page.locator("#url").input_value()==""
            await wait("document.querySelector('#connectionBadge').textContent==='Browser unavailable'")
            count=len(calls)
            mode["status"]=200
            mode["health"]=200
            await page.locator("#snapshot").click()
            await wait("document.querySelector('#connectionBadge').textContent==='Connected' && document.querySelector('#screen').naturalWidth===390")
            assert len(calls)==count  # reconnect is status-only, never an action replay
            assert not errors,errors
            assert not unexpected,unexpected
            print("STARS_VIEWER_SMOKE_OK: fresh frame, MJPEG fallback, mobile layout, bookmarks, diagnostics, search, privacy and disconnect")
        finally:
            await context.close()


if __name__=="__main__":
    asyncio.run(main())
