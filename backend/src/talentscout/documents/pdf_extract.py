"""Resource-bounded PDF extraction worker. No database or provider access."""

import sys
from io import BytesIO


def extract() -> None:
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (192 << 20, 192 << 20))
        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))

    from pypdf import PdfReader

    reader = PdfReader(BytesIO(sys.stdin.buffer.read()))
    if reader.is_encrypted or len(reader.pages) > 20:
        raise ValueError
    text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    if len(text) > 20000:
        raise ValueError
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    extract()
