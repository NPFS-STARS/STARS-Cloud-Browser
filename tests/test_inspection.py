import pytest
from browser_control.inspection import summarize

def fixture(text):
    return {"text":text,"limited":False,"tables":[],"tables_limited":False}

def test_search_change_and_bounds():
    row=summarize(fixture("Test "+("needle "*30)),query="NEEDLE",tables=True)
    assert len(row["matches"])==12 and row["matches_limited"]
    assert not summarize(fixture("Test "+("needle "*30)),previous_digest=row["page_text_digest"])["text_changed"]
    assert summarize(fixture("different"),previous_digest=row["page_text_digest"])["text_changed"]
    for query in ("","x"*121):
        with pytest.raises(ValueError):summarize(fixture(""),query=query)
    with pytest.raises(ValueError):summarize(fixture(""),previous_digest="bad")


def test_partial_sample_is_not_reported_as_complete_search():
    raw=fixture("visible excerpt without requested text")
    raw["limited"]=True
    row=summarize(raw,query="needle")
    assert row["matches"]==[] and not row["search_complete"]
    assert summarize(fixture("needle"),query="needle")["search_complete"]


@pytest.mark.asyncio
async def test_research_metadata_and_untrusted_excerpt():
    from browser_control.inspection import inspect
    class Page:
        url="https://example.org/article"
        async def title(self):return "Fixture"
        async def evaluate(self,script,args):
            assert args["research"] is True
            return {**fixture("needle"),"outline":[{"level":1,"text":"Heading"}],"outline_limited":False,"reader":{"text":"needle","limited":False,"region":"article"}}
    result=await inspect(Page(),query="needle",research=True)
    assert result["research"]["source_url"]=="https://example.org/article"
    assert result["research"]["supporting_excerpts"]==["needle"]
    assert result["research"]["content_trust"]=="untrusted_page_data"


@pytest.mark.asyncio
async def test_reader_limit_and_result_digest_dedup():
    from browser_control.inspection import inspect
    class Page:
        url="https://example.org/"
        async def title(self):return "Fixture"
        async def evaluate(self,script,args):
            assert args["readerLimit"] in (256,512)
            return {**fixture("needle"),"outline":[],"outline_limited":False,
                    "reader":{"text":"needle","limited":False,"region":"article"}}
    page=Page()
    result=await inspect(page,research=True,reader_limit=256)
    digest=result["result_digest"]
    repeat=await inspect(page,research=True,reader_limit=256,previous_result_digest=digest)
    assert repeat["result_unchanged"] and "research" not in repeat
    different=await inspect(page,research=True,reader_limit=512,previous_result_digest=digest)
    assert not different["result_unchanged"] and "research" in different
    for bad in (0,12001,True):
        with pytest.raises(ValueError):await inspect(page,research=True,reader_limit=bad)
