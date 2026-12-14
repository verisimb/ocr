import base64
import importlib.metadata
import importlib.util
import io
import json
import os
import re
import threading
import urllib.error
import urllib.request
from html.parser import HTMLParser
from typing import Any

PADDLE_VL_MODEL_ID = "PaddlePaddle/PaddleOCR-VL-1.6"

PADDLE_VL_PROMPTS: dict[str, str] = {
    "ocr": "OCR:",
    "table": "Table Recognition:",
    "formula": "Formula Recognition:",
    "chart": "Chart Recognition:",
    "spotting": "Spotting:",
    "seal": "Seal Recognition:",
}

DEFAULT_PROBE_URLS = (
    "http://127.0.0.1:1234/v1",
    "http://127.0.0.1:8080/v1",
    "http://127.0.0.1:11434/v1",
)

_LOCAL_LOCK = threading.Lock()
_LOCAL_CACHE: dict[str, Any] = {}

_LOC_PAIR_RE = re.compile(
    r"<\|LOC_(\d+)\|><\|LOC_(\d+)\|><\|LOC_(\d+)\|><\|LOC_(\d+)\|>"
)
_TABLE_TAG_RE = re.compile(r"<table\b[^>]*>.*?</table>", re.IGNORECASE | re.DOTALL)


def _normalize_base_url(url: str) -> str:
    clean = url.strip().rstrip("/")
    if clean.endswith("/chat/completions"):
        clean = clean[: -len("/chat/completions")]
    if not clean.endswith("/v1") and not re.search(r"/v\d+$", clean):
        clean = f"{clean}/v1"
    return clean


def _probe_openai_server(base_url: str, timeout: float = 0.4) -> list[str] | None:
    norm = _normalize_base_url(base_url)
    req = urllib.request.Request(f"{norm}/models", method="GET")
    api_key = os.environ.get("PADDLEOCR_VL_API_KEY", "").strip()
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        data = payload.get("data", [])
        return [str(m["id"]) for m in data if isinstance(m, dict) and m.get("id")]
    except Exception:
        return None


def _pick_model_id(available: list[str] | None, requested: str | None = None) -> str:
    if requested and requested.strip():
        return requested.strip()
    env_model = os.environ.get("PADDLEOCR_VL_MODEL", "").strip()
    if env_model:
        return env_model
    if available:
        for mid in available:
            if "paddleocr" in mid.lower():
                return mid
        return available[0]
    return PADDLE_VL_MODEL_ID


def _local_transformers_info() -> dict[str, Any]:
    has_torch = importlib.util.find_spec("torch") is not None
    has_transformers = importlib.util.find_spec("transformers") is not None
    has_pil = importlib.util.find_spec("PIL") is not None
    tf_version = None
    tf_ok = False
    if has_transformers:
        try:
            tf_version = importlib.metadata.version("transformers")
            major = int(tf_version.split(".", 1)[0])
            tf_ok = major >= 5
        except Exception:
            tf_ok = False
    return {
        "local_ready": bool(has_torch and tf_ok and has_pil),
        "has_torch": has_torch,
        "has_pil": has_pil,
        "transformers_version": tf_version,
    }


def get_paddle_vl_status(vl_url: str | None = None) -> dict[str, Any]:
    local = _local_transformers_info()
    configured_url = (vl_url or os.environ.get("PADDLEOCR_VL_URL", "")).strip() or None
    detected_servers: list[dict[str, Any]] = []

    candidates: list[str] = []
    if configured_url and configured_url.startswith(("http://", "https://")):
        candidates.append(configured_url)
    for u in DEFAULT_PROBE_URLS:
        if u not in candidates:
            candidates.append(u)

    for url in candidates:
        model_ids = _probe_openai_server(url, timeout=0.35)
        if model_ids is not None:
            has_paddle = any("paddleocr" in m.lower() for m in model_ids)
            detected_servers.append(
                {
                    "url": _normalize_base_url(url),
                    "models": model_ids[:8],
                    "has_paddleocr_vl": has_paddle,
                }
            )

    active_server = None
    if configured_url and configured_url.startswith(("http://", "https://")):
        active_server = _normalize_base_url(configured_url)
    else:
        for srv in detected_servers:
            if srv["has_paddleocr_vl"]:
                active_server = srv["url"]
                break

    return {
        "model_id": PADDLE_VL_MODEL_ID,
        "ready": bool(local["local_ready"] or active_server),
        "mode": "server" if active_server else ("local" if local["local_ready"] else "unconfigured"),
        "active_server": active_server,
        "configured_url": configured_url,
        "detected_servers": detected_servers,
        **local,
    }


class _HtmlTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._in_row = False
        self._in_cell = False
        self._cur_row: list[str] = []
        self._cur_cell: list[str] = []
        self._colspan = 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "tr":
            self._in_row = True
            self._cur_row = []
        elif t in ("td", "th") and self._in_row:
            self._in_cell = True
            self._cur_cell = []
            self._colspan = 1
            for k, v in attrs:
                if k.lower() == "colspan" and v and v.isdigit():
                    self._colspan = max(1, min(20, int(v)))
        elif t == "br" and self._in_cell:
            self._cur_cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            text = re.sub(r"\s+", " ", "".join(self._cur_cell)).strip()
            text = text.replace("|", "\\|")
            self._cur_row.append(text)
            for _ in range(self._colspan - 1):
                self._cur_row.append("")
            self._in_cell = False
        elif t == "tr" and self._in_row:
            if any(c for c in self._cur_row):
                self.rows.append(self._cur_row)
            self._in_row = False

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cur_cell.append(data)


def _html_table_to_gfm(html_table: str) -> str:
    parser = _HtmlTableParser()
    parser.feed(html_table)
    if not parser.rows:
        return html_table
    cols = max(len(r) for r in parser.rows)
    padded = [r + [""] * (cols - len(r)) for r in parser.rows]
    header = padded[0]
    sep = ["---"] * cols
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for row in padded[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def html_tables_to_markdown(text: str) -> str:
    if "<table" not in text.lower():
        return text
    return _TABLE_TAG_RE.sub(lambda m: "\n\n" + _html_table_to_gfm(m.group(0)) + "\n\n", text)


def parse_spotting_output(
    raw_text: str,
    page_width: float,
    page_height: float,
) -> tuple[str, list[dict[str, Any]]]:
    matches = list(_LOC_PAIR_RE.finditer(raw_text))
    if not matches:
        return raw_text.strip(), []

    items: list[dict[str, Any]] = []
    lines_out: list[str] = []
    for idx, match in enumerate(matches):
        x1, y1, x2, y2 = (int(match.group(i)) for i in range(1, 5))
        seg_start = match.end()
        seg_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw_text)
        snippet = re.sub(r"<\|[^|]+\|>", "", raw_text[seg_start:seg_end]).strip()
        if not snippet:
            continue
        bx = round((min(x1, x2) / 1000.0) * page_width, 2)
        by = round((min(y1, y2) / 1000.0) * page_height, 2)
        bw = round((abs(x2 - x1) / 1000.0) * page_width, 2)
        bh = round((abs(y2 - y1) / 1000.0) * page_height, 2)
        items.append(
            {
                "text": snippet,
                "x": bx,
                "y": by,
                "width": max(2.0, bw),
                "height": max(2.0, bh),
                "confidence": None,
            }
        )
        lines_out.append(snippet)

    return "\n".join(lines_out), items


def markdown_to_blocks(
    md: str,
    page_width: float,
    page_height: float,
    spotting_items: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if spotting_items:
        return [
            {
                "kind": "text",
                "bbox": {
                    "x": it["x"],
                    "y": it["y"],
                    "width": it["width"],
                    "height": it["height"],
                },
                "text_item_count": 1,
                "text": it["text"],
            }
            for it in spotting_items
        ]

    lines = md.replace("\r\n", "\n").split("\n")
    blocks: list[dict[str, Any]] = []
    i = 0
    while i < len(lines):
        trimmed = lines[i].strip()
        if not trimmed:
            i += 1
            continue

        h_match = re.match(r"^(#{1,4})\s+(.+)$", trimmed)
        if h_match:
            blocks.append(
                {
                    "kind": "heading",
                    "bbox": None,
                    "text_item_count": 1,
                    "level": len(h_match.group(1)),
                    "text": h_match.group(2).strip(),
                }
            )
            i += 1
            continue

        if (
            trimmed.startswith("|")
            and i + 1 < len(lines)
            and re.match(r"^\|\s*[-:]+", lines[i + 1].strip())
        ):
            def _split_row(row_str: str) -> list[dict[str, Any]]:
                parts = row_str.strip().strip("|").split("|")
                return [{"text": p.strip(), "bbox": None} for p in parts]

            header = _split_row(trimmed)
            i += 2
            rows: list[list[dict[str, Any]]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_split_row(lines[i]))
                i += 1
            blocks.append(
                {
                    "kind": "table",
                    "bbox": None,
                    "text_item_count": len(header) + sum(len(r) for r in rows),
                    "header": header,
                    "rows": rows,
                }
            )
            continue

        para_lines: list[str] = []
        while (
            i < len(lines)
            and lines[i].strip()
            and not lines[i].strip().startswith("#")
            and not lines[i].strip().startswith("|")
        ):
            para_lines.append(lines[i].strip())
            i += 1
        blocks.append(
            {
                "kind": "paragraph",
                "bbox": None,
                "text_item_count": len(para_lines),
                "text": " ".join(para_lines),
            }
        )

    if blocks:
        margin_x = round(page_width * 0.04, 2)
        box_w = round(page_width * 0.92, 2)
        slot_h = max(14.0, (page_height * 0.92) / max(1, len(blocks)))
        for idx, blk in enumerate(blocks):
            if blk["bbox"] is None:
                blk["bbox"] = {
                    "x": margin_x,
                    "y": round(page_height * 0.04 + idx * slot_h, 2),
                    "width": box_w,
                    "height": round(max(10.0, slot_h - 4.0), 2),
                }

    return blocks


def _infer_via_openai_server(
    image_bytes: bytes,
    task: str,
    base_url: str,
    *,
    model_name: str | None = None,
    max_tokens: int = 4096,
) -> tuple[str, str]:
    norm_url = _normalize_base_url(base_url)
    available = _probe_openai_server(norm_url, timeout=2.0)
    chosen_model = _pick_model_id(available, requested=model_name)
    prompt = PADDLE_VL_PROMPTS.get(task, PADDLE_VL_PROMPTS["ocr"])
    b64 = base64.b64encode(image_bytes).decode("ascii")

    body = json.dumps(
        {
            "model": chosen_model,
            "temperature": 0.0,
            "max_tokens": max_tokens,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64}"},
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        f"{norm_url}/chat/completions",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    api_key = os.environ.get("PADDLEOCR_VL_API_KEY", "").strip()
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")

    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(
            f"PaddleOCR-VL-1.6 server at {norm_url} returned HTTP {exc.code}: {detail}"
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Could not connect to PaddleOCR-VL-1.6 server at {norm_url}: {exc.reason}"
        ) from exc

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError(f"PaddleOCR-VL-1.6 server at {norm_url} returned no choices.")
    content = choices[0].get("message", {}).get("content", "")
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    return str(content).strip(), f"{chosen_model} @ {norm_url}"


def _infer_via_transformers(
    image_bytes: bytes,
    task: str,
    *,
    model_id: str = PADDLE_VL_MODEL_ID,
    max_new_tokens: int = 2048,
) -> tuple[str, str]:
    import torch
    from PIL import Image
    from transformers import AutoModelForImageTextToText, AutoProcessor

    with _LOCAL_LOCK:
        cached = _LOCAL_CACHE.get(model_id)
        if cached is None:
            if torch.cuda.is_available():
                device = "cuda"
                dtype = torch.bfloat16
            elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
                device = "mps"
                dtype = torch.bfloat16
            else:
                device = "cpu"
                dtype = torch.bfloat16

            model = (
                AutoModelForImageTextToText.from_pretrained(model_id, torch_dtype=dtype)
                .to(device)
                .eval()
            )
            processor = AutoProcessor.from_pretrained(model_id)
            cached = {"model": model, "processor": processor, "device": device}
            _LOCAL_CACHE[model_id] = cached

        model = cached["model"]
        processor = cached["processor"]
        device = cached["device"]

        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        orig_w, orig_h = image.size
        if task == "spotting" and orig_w < 1500 and orig_h < 1500:
            resample = getattr(Image, "Resampling", Image).LANCZOS
            image = image.resize((orig_w * 2, orig_h * 2), resample)

        max_pixels = 2048 * 28 * 28 if task == "spotting" else 1280 * 28 * 28
        prompt = PADDLE_VL_PROMPTS.get(task, PADDLE_VL_PROMPTS["ocr"])

        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": image},
                    {"type": "text", "text": prompt},
                ],
            }
        ]
        inputs = processor.apply_chat_template(
            messages,
            add_generation_prompt=True,
            tokenize=True,
            return_dict=True,
            return_tensors="pt",
            images_kwargs={
                "size": {
                    "shortest_edge": processor.image_processor.min_pixels,
                    "longest_edge": max_pixels,
                }
            },
        ).to(model.device)

        with torch.no_grad():
            outputs = model.generate(**inputs, max_new_tokens=max_new_tokens)

        prompt_len = inputs["input_ids"].shape[-1]
        gen_ids = outputs[0][prompt_len:]
        decoded = processor.decode(gen_ids, skip_special_tokens=(task != "spotting"))
        if task == "spotting":
            decoded = re.sub(r"<\|(?:end_of_sentence|eos|im_end)\|>", "", decoded)
        return decoded.strip(), f"{model_id} (local {device})"


def run_paddle_vl_page(
    image_bytes: bytes,
    *,
    page_width: float,
    page_height: float,
    task: str = "ocr",
    vl_url: str | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    clean_task = task if task in PADDLE_VL_PROMPTS else "ocr"
    explicit_url = (vl_url or os.environ.get("PADDLEOCR_VL_URL", "")).strip()

    if explicit_url and explicit_url.lower() not in ("local", "auto"):
        raw_out, runtime_label = _infer_via_openai_server(
            image_bytes,
            clean_task,
            explicit_url,
            model_name=model_name,
        )
    elif explicit_url.lower() == "local":
        local = _local_transformers_info()
        if not local["local_ready"]:
            raise RuntimeError(
                "Local PaddleOCR-VL-1.6 requires PyTorch, Pillow, and transformers>=5.0.0. "
                "Install with: uv sync --extra paddleocr-vl"
            )
        raw_out, runtime_label = _infer_via_transformers(image_bytes, clean_task)
    else:
        status = get_paddle_vl_status()
        if status["active_server"]:
            raw_out, runtime_label = _infer_via_openai_server(
                image_bytes,
                clean_task,
                status["active_server"],
                model_name=model_name,
            )
        elif status["local_ready"]:
            raw_out, runtime_label = _infer_via_transformers(image_bytes, clean_task)
        else:
            raise RuntimeError(
                "PaddleOCR-VL-1.6 is not running yet. Choose one setup:\n"
                "1) OpenAI-compatible server (recommended for 8 GB Mac): load "
                "'PaddlePaddle/PaddleOCR-VL-1.6-GGUF' in LM Studio (http://127.0.0.1:1234/v1) "
                "or start llama-server / vLLM, then enter its URL in the VL endpoint field.\n"
                "2) Local Python (transformers>=5 + PyTorch): run 'uv sync --extra paddleocr-vl' "
                "(requires ~2.4 GB free disk space)."
            )

    spotting_items: list[dict[str, Any]] = []
    if clean_task == "spotting":
        cleaned, spotting_items = parse_spotting_output(raw_out, page_width, page_height)
        markdown = cleaned
    else:
        markdown = html_tables_to_markdown(raw_out).strip()

    plain_text = re.sub(r"[#*_`]+", "", markdown).strip()
    blocks = markdown_to_blocks(
        markdown,
        page_width,
        page_height,
        spotting_items=spotting_items,
    )

    return {
        "markdown": markdown,
        "text": plain_text,
        "blocks": blocks,
        "text_items": spotting_items,
        "runtime": runtime_label,
        "task": clean_task,
    }
