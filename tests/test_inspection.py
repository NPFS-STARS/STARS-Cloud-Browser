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
