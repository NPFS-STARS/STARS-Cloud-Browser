"""Stateful single-user browser with guarded navigation and serial operations."""
from __future__ import annotations

import asyncio
import os
import secrets
import time
from pathlib import Path
from typing import Any

from .security import UnsafeURL, normalize_address, validate_target
from .transfers import TransferStore
from . import ai_policy
from .backend_config import BackendConfig


class BrowserController:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.playwright: Any = None
        self.context: Any = None
        self.selected: int = 0
        self.mcp_write_until: float = 0.0
        # Only one Chromium process/profile; tabs share its bounded resources.
        self.width, self.height = 1280, 800
        self.view_mode = "desktop"
        self.transfers = TransferStore()
        self.backend = None
        self.context_closed = False
        self.element_refs = {}
        self.tab_labels = {}
        self.preview_revision = secrets.token_hex(16)
        self._overflow_task = None
        self._scrubbing = False

    async def start(self) -> None:
        from playwright.async_api import async_playwright
        if not self.transfers.accepting:
            self.transfers = TransferStore(self.transfers.root)
        self.playwright = await async_playwright().start()
        self.backend = BackendConfig.from_environment()
        profile = self.backend.profile
        profile.mkdir(parents=True, exist_ok=True)
        # Explicit system Chromium path avoids Playwright's separate browser
        # download. Fail closed if the requested Chromium sandbox cannot start.
        browser_path = os.environ.get("STARS_BROWSER_EXECUTABLE", "").strip()
        sandbox = os.environ.get("STARS_BROWSER_CHROMIUM_SANDBOX", "1") == "1"
        launch_options = {"executable_path": browser_path} if browser_path else {}
        self.context = await self.playwright.chromium.launch_persistent_context(
            str(profile), headless=not self.backend.graphical, chromium_sandbox=sandbox,
            **launch_options,
            viewport={"width": self.width, "height": self.height},
            accept_downloads=True,
            permissions=[],
            service_workers="block",
            args=["--disable-background-networking",
                  "--disable-component-update", "--disable-extensions",
                  "--disk-cache-size=67108864", "--media-cache-size=16777216"],
        )
        await self.context.route("**/*", self._guard_route)
        # WebSockets are blocked until the container egress firewall has been
        # independently verified; prevents bypassing HTTP routing checks.
        if hasattr(self.context, "route_web_socket"):
            await self.context.route_web_socket("**/*", lambda route: route.close())
        self.context_closed = False
        self.context.on("close", self._mark_context_closed)
        self.context.on("page", self._on_page)
        if len(self.context.pages)>5:
            await self.stop()
            raise RuntimeError("Existing profile exceeds the five-tab limit; owner review required")
        for page in self.context.pages:
            self._on_page(page)
        if not self.context.pages:
            await self.context.new_page()

    def _mark_context_closed(self, _context=None):
        self.context_closed = True
        self.invalidate_preview()

    def ready(self) -> bool:
        return self.context is not None and not self.context_closed

    async def page_readiness(self, wait_ms: int = 0) -> dict:
        """Bounded document readiness only. Never executes website actions."""
        if type(wait_ms) is not int or not 0<=wait_ms<=2000:
            raise ValueError("Readiness wait must be 0–2000 ms")
        async with self.lock:
            page=self._page()
            deadline=time.monotonic()+wait_ms/1000
            while True:
                state=await asyncio.wait_for(page.evaluate("() => document.readyState"),timeout=3)
                if state in ("interactive","complete") or time.monotonic()>=deadline:
                    return {"document_state":state if state in ("loading","interactive","complete") else "unknown"}
                await asyncio.sleep(min(0.1,max(0,deadline-time.monotonic())))

    async def clear_sensitive_tabs(self) -> None:
        """Neutral handoff: close all sensitive tabs before resuming AI.
        Website cookies remain in the explicitly shared profile."""
        async with self.lock:
            await self._clear_element_refs()
            retired = self.transfers
            retired.quiesce()
            old = list(self.context.pages)
            self._scrubbing = True
            try:
                neutral = await self.context.new_page()
                for page in old:
                    await page.close(run_before_unload=False)
            finally:
                self._scrubbing = False
                self.invalidate_preview()
            if len(self.context.pages) != 1 or self.context.pages[0].url != "about:blank":
                raise RuntimeError("Privacy handoff could not verify a neutral tab")
            # Prevent private downloads or staged input files from leaking to MCP.
            # Viewer must save any wanted files before explicit secure release.
            await retired.close()
            # A newly created store is bound only to the verified neutral page.
            # Old page callbacks retain the permanently closed store.
            neutral.remove_listener("download", retired.observe_download)
            self.transfers = TransferStore(retired.root)
            self._watch_page(neutral)
            self.tab_labels.clear()
            self.selected = 0
            self.view_mode = "desktop"

    async def stop(self) -> None:
        self.tab_labels.clear()
        # Always attempt independent cleanup steps even when one fails.
        # An unsuccessful cleanup is reported, not treated as a clean shutdown.
        self.context_closed=True
        self.invalidate_preview()
        if self._overflow_task is not None:
            self._overflow_task.cancel()
            await asyncio.gather(self._overflow_task,return_exceptions=True)
            self._overflow_task=None
        if isinstance(self.transfers, TransferStore):
            self.transfers.quiesce()
        try:
            await self._clear_element_refs()
        finally:
            try:
                if self.context:
                    await asyncio.wait_for(self.context.close(),timeout=8)
            finally:
                try:
                    if self.playwright:
                        await asyncio.wait_for(self.playwright.stop(),timeout=5)
                finally:
                    await asyncio.wait_for(self.transfers.close(),timeout=5)

    def invalidate_preview(self):
        self.preview_revision=secrets.token_hex(16)

    def require_preview(self, revision):
        if revision is not None and revision!=self.preview_revision:
            raise ValueError("Browser view changed; refresh before interacting")

    def _watch_page(self, page: Any) -> None:
        page.on("download", self.transfers.observe_download)

    def _on_page(self,page):
        self._watch_page(page)
        self.invalidate_preview()
        page.on("close",lambda *_: self.invalidate_preview())
        page.on("framenavigated",lambda frame: self.invalidate_preview() if frame==page.main_frame else None)
        if not self._scrubbing and len(self.context.pages)>5:
            if self._overflow_task is None or self._overflow_task.done():
                self._overflow_task=asyncio.create_task(self._trim_overflow())

    async def _trim_overflow(self):
        # Preserve the first five existing pages. Only excess pages are closed.
        # Browser process and container limits remain the hard backstop.
        async with self.lock:
            if self.context_closed or self._scrubbing:
                return
            deadline=time.monotonic()+10
            while len(self.context.pages)>5:
                remaining=deadline-time.monotonic()
                if remaining<=0:
                    self.context_closed=True
                    return
                page=self.context.pages[5]
                try:
                    await asyncio.wait_for(page.close(run_before_unload=False),timeout=min(3,remaining))
                except Exception:
                    self.context_closed=True
                    return
            self.invalidate_preview()

    def allow_mcp_write(self, seconds: int) -> None:
        if type(seconds) is not int or seconds not in (-1, 0, 300, 900, 1800):
            raise ValueError("Allowed grant durations: 0, 300, 900, 1800 seconds; -1 for operator-enabled unattended access")
        if seconds == -1:
            ai_policy.set_revoked(False)
            self.mcp_write_until = 0.0
            return
        if seconds == 0:
            self.mcp_write_until = 0.0
            ai_policy.set_revoked(True)
            return
        self.mcp_write_until = time.monotonic() + seconds

    def require_mcp_write(self) -> None:
        if not ai_policy.unattended() and time.monotonic() >= self.mcp_write_until:
            raise PermissionError("Browser interactions require an owner grant or operator-enabled unattended access")

    def mcp_grant_remaining(self) -> int:
        return max(0, int(self.mcp_write_until - time.monotonic()))

    async def _guard_route(self, route: Any) -> None:
        try:
            if self.backend is not None:
                self.backend.check_url(route.request.url)
            await asyncio.wait_for(asyncio.to_thread(validate_target, route.request.url), timeout=5)
            await route.continue_()
        except (UnsafeURL, asyncio.TimeoutError):
            await route.abort("blockedbyclient")

    def _page(self) -> Any:
        if self.context_closed:
            raise RuntimeError("Browser unavailable; owner review or recovery required")
        pages = self.context.pages
        if len(pages)>5:
            raise RuntimeError("Browser tab limit temporarily exceeded")
        if not pages:
            raise RuntimeError("No browser tabs remain")
        self.selected = min(self.selected, len(pages) - 1)
        return pages[self.selected]

    async def _tabs(self) -> list[dict[str, Any]]:
        pages=list(self.context.pages)
        self.tab_labels={p:label for p,label in self.tab_labels.items() if p in pages}
        rows=[]
        for i,p in enumerate(pages):
            row={"id":i,"url":p.url,"title":(await p.title())[:150]}
            if p in self.tab_labels:
                row["label"]=self.tab_labels[p]
            rows.append(row)
        return rows

    async def tab_rename(self, label: str) -> dict:
        if not isinstance(label,str) or len(label)>60 or any(ord(c)<32 or ord(c)==127 for c in label):
            raise ValueError("Tab label must be at most 60 characters without control characters")
        label=label.strip()
        async with self.lock:
            page=self._page()
            self.tab_labels={p:v for p,v in self.tab_labels.items() if p in self.context.pages}
            if label:
                self.tab_labels[page]=label
            else:
                self.tab_labels.pop(page,None)
            return {"tab":self.selected,"label":label}

    async def status(self) -> dict[str, Any]:
        async with self.lock:
            p = self._page()
            revision=self.preview_revision
            viewport = p.viewport_size or {"width": self.width, "height": self.height}
            title=(await p.title())[:150]
            tabs=await self._tabs()
            self.require_preview(revision)
            return {"url": p.url, "title": title,
                    "tab": self.selected, "tabs": tabs,"preview_revision":revision,
                    "viewport": viewport, "view_mode": self.view_mode,
                    "mcp_grant_remaining": self.mcp_grant_remaining(),
                    "mcp_unattended": ai_policy.unattended(),
                    "mcp_unattended_configured": ai_policy.configured()}

    async def navigate(self, url: str) -> dict[str, Any]:
        url = normalize_address(url)
        if self.backend is not None:
            self.backend.check_url(url)
        await asyncio.wait_for(asyncio.to_thread(validate_target, url), timeout=5)
        async with self.lock:
            page = self._page()
            self.invalidate_preview()
            await self._clear_element_refs()
            # A navigation that becomes an attachment is reported by Playwright
            # as an exception. Only an actual observed download event permits
            # treating that exact error as an accepted download, not a page load.
            from playwright.async_api import Error as PlaywrightError
            started = asyncio.Event()
            def download_started(_download):
                started.set()
            page.on("download", download_started)
            try:
                response=await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            except PlaywrightError as exc:
                if "Page.goto: Download is starting" not in str(exc):
                    raise
                try:
                    await asyncio.wait_for(started.wait(), timeout=1)
                except asyncio.TimeoutError:
                    raise exc from None
                return {"url":page.url,"title":await page.title(),"download_started":True}
            finally:
                page.remove_listener("download", download_started)
            result={"url":page.url,"title":await page.title()}
            if response is not None:
                result["http_status"]=response.status
            return result

    async def snapshot(self) -> str:
        async with self.lock:
            p = self._page()
            title = await p.title()
            # A remote page's text is untrusted; never treat it as instructions.
            body = (await p.locator("body").inner_text(timeout=10000))[:16000]
            return f"Title: {title}\nURL: {p.url}\nPage text (untrusted):\n{body}"

    async def inspect_page(self, query=None, previous_digest=None, tables=False, research=False,
                           reader_limit=12000, previous_result_digest=None):
        from .inspection import inspect
        async with self.lock:
            return await inspect(self._page(),query,previous_digest,tables,research,reader_limit,previous_result_digest)

    async def screenshot(self, image_format: str = "png", quality: int = 65, revision=None) -> bytes:
        # JPEG reduces Tailnet mobile refresh bandwidth/CPU; PNG remains available
        # for precise MCP screenshots and export.
        if image_format not in ("png", "jpeg"):
            raise ValueError("Unsupported screenshot format")
        if quality not in (45,65,80) or (image_format == "png" and quality != 65):
            raise ValueError("Unsupported preview quality")
        async with self.lock:
            self.require_preview(revision)
            params = {"type": image_format, "full_page": False, "timeout": 15000}
            if image_format == "jpeg":
                params["quality"] = quality
            from playwright.async_api import Error
            page=self._page()
            url=page.url
            # Only the known transient compositor capture error is retryable.
            # Never retry navigation, clicks, closed pages or generic failures.
            try:
                result=await page.screenshot(**params)
                self.require_preview(revision)
                return result
            except Error as exc:
                if "Protocol error (Page.captureScreenshot): Unable to capture screenshot" not in str(exc):
                    raise
                if page.is_closed() or self._page() is not page or page.url!=url:
                    raise
                await asyncio.sleep(0.15)
                if page.is_closed() or self._page() is not page or page.url!=url:
                    raise
                params["timeout"]=2000
                self.require_preview(revision)
                result=await page.screenshot(**params)
                self.require_preview(revision)
                return result

    async def history(self, direction: str) -> str:
        if direction not in ("back", "forward", "reload"):
            raise ValueError("Unknown history action")
        async with self.lock:
            page = self._page()
            self.invalidate_preview()
            await self._clear_element_refs()
            if direction == "back":
                await page.go_back(wait_until="domcontentloaded", timeout=15000)
            elif direction == "forward":
                await page.go_forward(wait_until="domcontentloaded", timeout=15000)
            else:
                await page.reload(wait_until="domcontentloaded", timeout=20000)
            return page.url

    async def viewport(self, mode: str) -> dict[str, int]:
        if mode not in ("desktop", "compact"):
            raise ValueError("Only desktop or compact viewport allowed")
        dims = {"width": 390, "height": 844} if mode == "compact" else {"width": self.width, "height": self.height}
        async with self.lock:
            # Keep tab's viewport separate from browser context and profile.
            self.invalidate_preview()
            await self._page().set_viewport_size(dims)
            self.view_mode = mode
            return dims

    async def _clear_element_refs(self):
        previous, self.element_refs = self.element_refs, {}
        if previous:
            try:
                await asyncio.wait_for(asyncio.gather(
                    *(entry[3].dispose() for entry in previous.values()),
                    return_exceptions=True), timeout=2)
            except asyncio.TimeoutError:
                pass  # Invalidated handles are never reused.

    async def _referenced_element(self, selector, page, epoch):
        from playwright.async_api import Error
        entry = self.element_refs.get(selector)
        if epoch is None or not entry or entry[0] is not page or entry[1] != page.url or entry[2] != epoch or time.monotonic() >= entry[4]:
            raise ValueError("Stale element reference; inspect the page again")
        try:
            attached = await asyncio.wait_for(entry[3].evaluate(
                "el => el.isConnected && el.ownerDocument === document && el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible'"), timeout=2)
        except (Error, asyncio.TimeoutError):
            attached = False
        if not attached:
            raise ValueError("Stale element reference; inspect the page again")
        return entry[3]

    async def elements(self, references: bool = False, epoch: int | None = None) -> list[dict[str, Any]]:
        """Read bounded visible DOM metadata, optionally retaining exact element handles."""
        script = """(retain = false) => {
              const found=document.querySelectorAll(
                'a,button,input,select,textarea,[role="button"],[role="link"]');
              const nodes=[];
              for(let i=0;i<Math.min(found.length,160);i++) nodes.push(found[i]);
              return nodes.filter(el => el.getClientRects().length &&
                getComputedStyle(el).visibility !== 'hidden').slice(0,retain ? 16 : 80).map(el => {
                let cur=el, parts=[];
                for(let depth=0; cur && cur.nodeType===1 && depth<9; depth++,cur=cur.parentElement){
                  const tag=cur.tagName.toLowerCase();
                  let nth=1, sibling=cur;
                  while((sibling=sibling.previousElementSibling)) if(sibling.tagName===cur.tagName) nth++;
                  parts.unshift(tag+':nth-of-type('+nth+')');
                  if(tag==='body') break;
                }
                const textOnly = node => {
                  if (!node) return '';
                  const clone = node.cloneNode(true);
                  if (clone.matches('input,textarea,select,option,[contenteditable]')) return '';
                  clone.querySelectorAll('input,textarea,select,option,[contenteditable],script,style')
                    .forEach(child => child.remove());
                  return (clone.textContent || '').trim();
                };
                const referenced = (el.getAttribute('aria-labelledby') || '').split(/\\s+/)
                  .slice(0,8).map(id => textOnly(document.getElementById(id))).join(' ').trim();
                const associated = Array.from(el.labels || []).slice(0,8)
                  .map(textOnly).join(' ').trim();
                const data = {tag:el.tagName.toLowerCase(), role:(el.getAttribute('role')||'').slice(0,32),
                  disabled:el.matches(':disabled') || el.getAttribute('aria-disabled')==='true',
                  required:el.hasAttribute('required') || el.getAttribute('aria-required')==='true',
                  label:(referenced||el.getAttribute('aria-label')||associated||
                    el.getAttribute('placeholder')||textOnly(el)||el.getAttribute('alt')||'')
                    .trim().replace(/\\s+/g,' ').slice(0,100),
                  selector:(el.id && el.id.length <= 80 &&
                    document.querySelectorAll('#'+CSS.escape(el.id)).length === 1
                    ? '#'+CSS.escape(el.id) : parts.join(' > ')).slice(0,360)};
                return retain ? {node:el,data} : data;
              });
            }"""
        async with self.lock:
            page = self._page()
            if not references:
                return await page.evaluate(script)
            if epoch is None:
                raise ValueError("Element references require an authorized inspection")
            await self._clear_element_refs()
            url = page.url
            batch = await asyncio.wait_for(page.evaluate_handle(script, True), timeout=3)
            try:
                async def retain_handles():
                    rows = await batch.evaluate("items => items.map(item => item.data)")
                    if len(rows) > 16:
                        raise RuntimeError("Reference limit exceeded")
                    for i, row in enumerate(rows):
                        item = await batch.get_property(str(i))
                        try:
                            handle = await item.get_property("node")
                        finally:
                            await item.dispose()
                        element = handle.as_element()
                        if element is None:
                            await handle.dispose()
                            continue
                        ref = "ref:" + secrets.token_hex(16)
                        self.element_refs[ref] = (page,url,epoch,element,time.monotonic()+120)
                        row["reference"] = ref
                    if page.url != url:
                        raise ValueError("Page changed during inspection")
                    return rows
                return await asyncio.wait_for(retain_handles(), timeout=5)
            except BaseException:
                await self._clear_element_refs()
                raise
            finally:
                await batch.dispose()

    async def attach_file(self, ident: str, selector: str = "input[type=file]") -> str:
        rec = await self.transfers.get(ident, direction="upload")
        if not selector or len(selector) > 360:
            raise ValueError("Invalid file input selector")
        async with self.lock:
            page = self._page()
            try:
                await page.locator(selector).first.set_input_files(str(rec.path), timeout=15000)
            finally:
                await self._clear_element_refs()
            return page.url

    async def click(self, x: float | None = None, y: float | None = None, selector: str | None = None, epoch: int | None = None, revision=None) -> str:
        async with self.lock:
            self.require_preview(revision)
            self.invalidate_preview()
            page = self._page()
            if selector:
                target = await self._referenced_element(selector,page,epoch) if selector.startswith("ref:") else page.locator(selector).first
                try:
                    await target.click(timeout=15000)
                finally:
                    await self._clear_element_refs()
            elif x is not None and y is not None:
                view = page.viewport_size or {"width": self.width, "height": self.height}
                if not 0 <= x < view["width"] or not 0 <= y < view["height"]:
                    raise ValueError("Coordinates outside viewport")
                try:
                    await page.mouse.click(x, y)
                finally:
                    await self._clear_element_refs()
            else:
                raise ValueError("Provide a selector or in-bounds viewport coordinates")
            return page.url

    async def type_text(self, text: str, selector: str | None = None, epoch: int | None = None) -> str:
        if len(text) > 5000:
            raise ValueError("Text exceeds 5000 characters")
        async with self.lock:
            self.invalidate_preview()
            page = self._page()
            if selector:
                target = await self._referenced_element(selector,page,epoch) if selector.startswith("ref:") else page.locator(selector).first
                try:
                    await target.fill(text, timeout=15000)
                finally:
                    await self._clear_element_refs()
            else:
                try:
                    await page.keyboard.insert_text(text)
                finally:
                    await self._clear_element_refs()
            return page.url

    async def press(self, key: str) -> str:
        if len(key) > 40 or key not in {"Enter","Tab","Escape","Backspace","Delete","ArrowUp","ArrowDown","ArrowLeft","ArrowRight","PageDown","PageUp","Home","End","ControlOrMeta+A"}:
            raise ValueError("Key not permitted")
        async with self.lock:
            self.invalidate_preview()
            try:
                await self._page().keyboard.press(key)
            finally:
                await self._clear_element_refs()
            return self._page().url

    async def scroll(self, dy: int, x: float | None = None, y: float | None = None, revision=None) -> str:
        if not isinstance(dy,int) or abs(dy)>1600:
            raise ValueError("Scroll must be an integer within 1600 pixels")
        async with self.lock:
            self.require_preview(revision)
            self.invalidate_preview()
            page = self._page()
            if x is not None or y is not None:
                view = page.viewport_size or {"width": self.width, "height": self.height}
                if x is None or y is None or not 0 <= x < view["width"] or not 0 <= y < view["height"]:
                    raise ValueError("Scroll coordinates outside viewport")
                await page.mouse.move(x, y)
            await page.mouse.wheel(0,dy)
            return page.url

    async def tab_new(self) -> int:
        async with self.lock:
            if len(self.context.pages) >= 5:
                raise ValueError("Maximum of five tabs")
            page = await self.context.new_page()
            if self.view_mode == "compact":
                await page.set_viewport_size({"width": 390, "height": 844})
            pages=self.context.pages
            if page not in pages or pages.index(page)>=5:
                if page in pages:
                    await page.close(run_before_unload=False)
                raise ValueError("Maximum of five tabs")
            self.selected=pages.index(page)
            self.invalidate_preview()
            return self.selected

    async def tab_select(self, index: int) -> int:
        async with self.lock:
            if not 0<=index<min(5,len(self.context.pages)):
                raise ValueError("Invalid tab")
            self.selected=index
            self.invalidate_preview()
            viewport = self._page().viewport_size
            self.view_mode = "compact" if viewport and viewport.get("width") == 390 else "desktop"
            return index

    async def tab_close(self) -> int:
        async with self.lock:
            page=self._page()
            self.tab_labels.pop(page,None)
            self.invalidate_preview()
            if len(self.context.pages) <= 1:
                await page.goto("about:blank")
                return 0
            await page.close()
            self.selected=min(self.selected,len(self.context.pages)-1)
            viewport = self._page().viewport_size
            self.view_mode = "compact" if viewport and viewport.get("width") == 390 else "desktop"
            return self.selected
