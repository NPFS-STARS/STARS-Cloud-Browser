import hashlib
import io
import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject
)
from browser_control.transfers import TransferStore
from browser_control.pdf_inspect import inspect_download


def fixture_pdf(encrypted=False):
    writer=PdfWriter()
    for word in ("Research needle","Second page","Third page","Fourth page"):
        page=writer.add_blank_page(width=300,height=200)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),
            NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({
            NameObject("/Font"):DictionaryObject({NameObject("/F1"):writer._add_object(font)})})
        stream=DecodedStreamObject()
        stream.set_data(("BT /F1 12 Tf 20 100 Td ("+word+") Tj ET").encode())
        page[NameObject("/Contents")]=writer._add_object(stream)
    if encrypted:
        writer.encrypt("synthetic")
    out=io.BytesIO()
    writer.write(out)
    return out.getvalue()


async def stage(store,data):
    class Download:
        suggested_filename="fixture.pdf"
        async def save_as(self,path):
            from pathlib import Path
            Path(path).write_bytes(data)
    await store.add_download(Download())
    return (await store.list())[0]["id"]


@pytest.mark.asyncio
async def test_pdf_search_pages_and_integrity(tmp_path):
    store=TransferStore(tmp_path)
    data=fixture_pdf()
    ident=await stage(store,data)
    result=await inspect_download(store,ident,1,2,"needle")
    assert result["page_count"]==4 and result["next_page"]==3
    assert result["file_sha256"]==hashlib.sha256(data).hexdigest()
    assert result["matches"][0]["page"]==1
    assert "Research needle" in result["matches"][0]["excerpt"]
    assert result["content_trust"]=="untrusted_document_data"
    assert len((await inspect_download(store,ident,3,3))["pages"])==2
    with pytest.raises(ValueError):
        await inspect_download(store,ident,1,4)
    rec=await store.get(ident)
    rec.path.write_bytes(b"x"*len(data))
    with pytest.raises(ValueError,match="integrity"):
        await inspect_download(store,ident)
    await store.close()


@pytest.mark.asyncio
async def test_encrypted_invalid_and_nonpdf_rejected(tmp_path):
    store=TransferStore(tmp_path)
    for data in (fixture_pdf(True),b"%PDF-1.7\ninvalid",b"plain text"):
        ident=await stage(store,data)
        with pytest.raises(ValueError):
            await inspect_download(store,ident)
    await store.close()
