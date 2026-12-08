"""Disposable offline shared-session acceptance. No real website or account."""
import asyncio
import os
from . import service
from .privacy import PrivacyLatch
from .manual_control import ManualControl

async def main():
    if os.environ.get("STARS_BROWSER_OFFLINE_SMOKE") != "1":
        raise RuntimeError("Run only in a disposable offline test container")
    controller = service.controller
    manual = service.manual
    tool = service.mcp._tool_manager.get_tool
    await controller.start()
    try:
        # Fresh durable state must deny AI until an explicit secure handoff.
        assert manual.secure_private() and manual.intervention_active()
        try:
            await tool("browser_snapshot").fn()
        except PermissionError:
            pass
        else:
            raise AssertionError("Fresh store allowed AI access")
        await manual.change("synthetic-owner", "secure_take")
        await manual.change("synthetic-owner", "secure_release", scrub=controller.clear_sensitive_tabs)
        assert not manual.private()
        page = controller._page()
        await page.set_content('<title>Handoff test</title><button id="button" onclick="this.textContent=\'Human clicked\'">Initial</button>')
        assert "Initial" in await tool("browser_snapshot").fn()
        # Real DOM labels, without exposing current or default input contents.
        await page.set_content('<title>Handoff test</title><label>Customer name<input value="SECRET_TEST"></label>'
                               '<span id="desc">Comments</span><textarea aria-labelledby="desc">PRIVATE_TEST</textarea>'
                               '<button id="button" onclick="this.textContent=\'Human clicked\'">Initial</button>')
        elements=await controller.elements()
        assert any(e["label"]=="Customer name" for e in elements)
        assert any(e["label"]=="Comments" for e in elements)
        assert not any("SECRET_TEST" in e["label"] or "PRIVATE_TEST" in e["label"] for e in elements)
        rows = await tool("browser_elements").fn(references=True)
        reference = next(e["reference"] for e in rows if e["label"] == "Initial")
        assert await controller._referenced_element(reference,page,manual.epoch)
        await page.locator("#button").evaluate("node => node.replaceWith(node.cloneNode(true))")
        try:
            await controller.click(selector=reference,epoch=manual.epoch)
        except ValueError:
            pass
        else:
            raise AssertionError("Detached element reference was silently retargeted")
        rows = await tool("browser_elements").fn(references=True)
        live_reference = next(e["reference"] for e in rows if e["label"] == "Initial")
        assert live_reference != reference
        await page.set_content('<title>Research fixture</title><main><h1>Fixture heading</h1><nav>Navigation clutter</nav><p>Visible needle</p></main><input value="SECRET_TEST"><textarea>PRIVATE_TEST</textarea>'
                               '<div hidden>Hidden needle</div><div style="opacity:0">Transparent needle</div>'
                               '<table><tr><th>Name</th><td>Value<table><tr><td>Nested data</td></tr></table></td></tr></table>')
        observed=await tool("browser_status").fn(query="needle",tables=True,detect_change=True,research=True,capabilities=True)
        assert observed["capabilities"]["research"]
        assert observed["capabilities"]["pdf_text_parser"]
        assert (await tool("browser_status").fn(wait_ms=100))["readiness"]["document_state"] in ("interactive","complete")
        inspection=observed["inspection"]
        assert len(inspection["matches"])==1 and "Visible needle" in inspection["matches"][0]
        assert "Hidden needle" not in str(inspection) and "PRIVATE_TEST" not in str(inspection) and "SECRET_TEST" not in str(inspection)
        assert inspection["tables"][0][0][0]["header"] is True
        assert inspection["tables"][0][0][1]["text"]=="Value"
        assert len(inspection["tables"])==1
        assert "Transparent needle" not in str(inspection)
        assert inspection["search_complete"]
        research=inspection["research"]
        assert research["source_url"]==page.url and research["page_title"]=="Research fixture"
        assert research["outline"][0]["text"]=="Fixture heading"
        assert "Visible needle" in research["reader"]["text"]
        assert "Navigation clutter" not in research["reader"]["text"]
        assert research["supporting_excerpts"]==inspection["matches"]
        assert research["content_trust"]=="untrusted_page_data"
        repeat=await tool("browser_status").fn(page_digest=inspection["page_text_digest"])
        assert repeat["inspection"]["text_changed"] is False
        await page.locator("p").evaluate("el => el.textContent='Changed fixture'")
        assert (await tool("browser_status").fn(page_digest=inspection["page_text_digest"]))["inspection"]["text_changed"]
        await page.set_content('<title>Handoff test</title><button id="button" onclick="this.textContent=\'Human clicked\'">Initial</button>')
        initial = await tool("browser_status").fn()
        assert (await controller.tab_rename("Research tab"))["label"]=="Research tab"
        assert (await controller.status())["tabs"][0]["label"]=="Research tab"
        await controller.tab_new()
        assert "label" not in (await controller.status())["tabs"][1]
        await controller.tab_close()
        assert (await controller.status())["tabs"][0]["label"]=="Research tab"
        assert (await tool("browser_request_human").fn())["ai_paused"]
        for name in ("browser_snapshot", "browser_screenshot", "browser_status", "browser_files"):
            try:
                await tool(name).fn()
            except PermissionError:
                pass
            else:
                raise AssertionError(f"AI read escaped: {name}")
        await manual.change("synthetic-owner", "take")
        await controller.click(selector="#button")
        manual.until = 0
        assert manual.private()
        reopened = ManualControl(PrivacyLatch(), PrivacyLatch("intervention_mode"))
        assert reopened.control_state()["ai_paused"]
        await manual.change("synthetic-owner", "take")
        await manual.change("synthetic-owner", "release")
        assert controller._page() is page
        try:
            await controller.click(selector=live_reference,epoch=manual.epoch)
        except ValueError:
            pass
        else:
            raise AssertionError("Reference survived the private handoff epoch")
        assert (await tool("browser_status").fn())["url"] == initial["url"]
        assert "Human clicked" in await tool("browser_snapshot").fn()
        await manual.change("synthetic-owner", "secure_take")
        await manual.change("synthetic-owner", "secure_release", scrub=controller.clear_sensitive_tabs)
        assert len(controller.context.pages) == 1
        assert controller._page().url == "about:blank"
        assert not controller.tab_labels
        assert not manual.private()
        # Deliberate context closure in the disposable test only: resume the
        # profile without automatically releasing AI or replaying an action.
        await controller.context.close()
        assert controller.context_closed and not controller.ready()
        assert await service.recover_closed_browser()
        assert controller.ready() and manual.intervention_active()
        try:
            await tool("browser_snapshot").fn()
        except PermissionError:
            pass
        else:
            raise AssertionError("AI resumed after recovery without owner handoff")
        await manual.change("synthetic-owner", "secure_take")
        await manual.change("synthetic-owner", "secure_release", scrub=controller.clear_sensitive_tabs)
        assert not manual.private()
        print("PASS: real graphical browser, registered MCP pause, owner click, durable latch, same-page release, secure neutral-tab cleanup and owner-gated context recovery")
    finally:
        await controller.stop()

if __name__ == "__main__":
    asyncio.run(main())
