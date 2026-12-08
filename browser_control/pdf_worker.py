"""Internal subprocess entry point; accepts bounded PDF bytes on stdin, not paths."""
import io
import json
import resource
import sys

MAX_BYTES = 8 * 1024 * 1024
MAX_TEXT = 12000
MAX_PAGES = 3


def main():
    # Limits apply before importing or processing the parser. The container's
    # existing nonroot, read-only and seccomp boundaries still apply.
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    try:
        from pypdf import PdfReader
        start = int(sys.argv[1])
        count = int(sys.argv[2])
        if not 1 <= start <= 2000 or not 1 <= count <= MAX_PAGES:
            raise ValueError("Invalid page range")
        data = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES or not data.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF")
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted:
            print(json.dumps({"error": "Encrypted PDFs are unsupported"}))
            return
        total = len(reader.pages)
        if total > 2000 or start > total:
            raise ValueError("Page range unavailable")
        remaining = MAX_TEXT
        rows = []
        for index in range(start - 1, min(total, start - 1 + count)):
            if remaining == 0:
                break
            text = reader.pages[index].extract_text() or ""
            sample = text[:remaining]
            rows.append({"page": index + 1, "text": sample,
                         "limited": len(text) > len(sample),
                         "text_found": bool(text.strip())})
            remaining -= len(sample)
        result = {"page_count": total, "pages": rows,
                  "next_page": start + len(rows) if start - 1 + len(rows) < total else None,
                  "content_trust": "untrusted_document_data"}
        print(json.dumps(result, ensure_ascii=True))
    except Exception:
        # Do not include document-controlled exception text in tool errors.
        print(json.dumps({"error": "PDF parsing failed or exceeded resource limits"}))


if __name__ == "__main__":
    main()
