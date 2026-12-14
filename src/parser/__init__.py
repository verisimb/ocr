import json
import sys
from pathlib import Path


def parse_document(
    path: str,
    output_format: str = "markdown",
    *,
    layout_mode: str = "auto",
    ocr_mode: str = "ocria-nano",
    vl_task: str = "ocr",
    vl_url: str | None = None,
) -> str:
    from parser.server import run_parse

    p = Path(path)
    data = run_parse(
        p.read_bytes(),
        p.name,
        ocr_mode=ocr_mode,
        layout_mode=layout_mode,
        vl_task=vl_task,
        vl_url=vl_url,
    )
    if output_format == "json":
        for page in data["pages"]:
            page.pop("screenshot", None)
        return json.dumps(data, ensure_ascii=False, indent=2)
    if output_format == "text":
        return data["text"]
    return data["markdown"]


def serve_ui() -> None:
    from parser.server import serve

    port = 8420
    if len(sys.argv) >= 2 and sys.argv[-1].isdigit():
        port = int(sys.argv[-1])
    serve(port=port)


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("ui", "serve", "--ui"):
        port = int(sys.argv[2]) if len(sys.argv) >= 3 and sys.argv[2].isdigit() else 8420
        from parser.server import serve

        serve(port=port)
        return

    if sys.argv[1] in ("-h", "--help"):
        print("Usage:")
        print("  uv run parser                                                Start web UI on http://127.0.0.1:8420")
        print("  uv run parser ui [port]                                      Start web UI on custom port")
        print("  uv run parser <file> [markdown|text|json] [layout] [engine]  Parse file")
        print("    layout: auto | legal-id | standard")
        print("    engine: ocria-nano | paddleocr-vl-1.6 | tesseract | off")
        print("    env:    PADDLEOCR_VL_URL=http://127.0.0.1:1234/v1  PADDLEOCR_VL_TASK=ocr")
        return

    import os

    fmt = sys.argv[2] if len(sys.argv) > 2 else "markdown"
    layout = sys.argv[3] if len(sys.argv) > 3 else "auto"
    engine = sys.argv[4] if len(sys.argv) > 4 else "ocria-nano"
    vl_task = os.environ.get("PADDLEOCR_VL_TASK", "ocr")
    vl_url = os.environ.get("PADDLEOCR_VL_URL") or None
    print(
        parse_document(
            sys.argv[1],
            fmt,
            layout_mode=layout,
            ocr_mode=engine,
            vl_task=vl_task,
            vl_url=vl_url,
        )
    )
