import base64
import json
import mimetypes
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from liteparse import LiteParse, models
from parser.legal_id import is_indonesian_legal_doc, reconstruct_indonesian_legal
from parser.paddle_vl import PADDLE_VL_PROMPTS, get_paddle_vl_status, run_paddle_vl_page

STATIC_DIR = Path(__file__).parent / "static"
PARSE_LOCK = threading.Lock()
MAX_UPLOAD_BYTES = 100 * 1024 * 1024


def build_sample_pdf() -> bytes:
    ops = [
        "BT /F1 20 Tf 1 0 0 1 54 726 Tm (Harbour Cargo & Tide Ledger) Tj ET",
        "BT /F2 11 Tf 1 0 0 1 54 700 Tm (Monthly inspection summary for eastern archipelago terminals, November 2026.) Tj ET",
        "0.6 w",
        "54 548 504 130 re S",
        "54 652 m 558 652 l S",
        "54 626 m 558 626 l S",
        "54 600 m 558 600 l S",
        "54 574 m 558 574 l S",
        "210 548 m 210 678 l S",
        "310 548 m 310 678 l S",
        "440 548 m 440 678 l S",
        "BT /F1 10 Tf 1 0 0 1 62 661 Tm (Terminal) Tj 1 0 0 1 220 661 Tm (Vessels) Tj 1 0 0 1 320 661 Tm (Cargo Tonnes) Tj 1 0 0 1 450 661 Tm (Mean Draft) Tj ET",
        "BT /F2 10 Tf 1 0 0 1 62 635 Tm (Tanjung Perak) Tj 1 0 0 1 220 635 Tm (142) Tj 1 0 0 1 320 635 Tm (48,200) Tj 1 0 0 1 450 635 Tm (9.4 m) Tj ET",
        "BT /F2 10 Tf 1 0 0 1 62 609 Tm (Makassar New Port) Tj 1 0 0 1 220 609 Tm (89) Tj 1 0 0 1 320 609 Tm (29,150) Tj 1 0 0 1 450 609 Tm (8.7 m) Tj ET",
        "BT /F2 10 Tf 1 0 0 1 62 583 Tm (Benoa Maritime) Tj 1 0 0 1 220 583 Tm (64) Tj 1 0 0 1 320 583 Tm (14,880) Tj 1 0 0 1 450 583 Tm (7.2 m) Tj ET",
        "BT /F2 10 Tf 1 0 0 1 62 557 Tm (Bitung Container) Tj 1 0 0 1 220 557 Tm (51) Tj 1 0 0 1 320 557 Tm (19,430) Tj 1 0 0 1 450 557 Tm (8.1 m) Tj ET",
        "BT /F1 13 Tf 1 0 0 1 54 514 Tm (Operational Notes) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 54 492 Tm (1. All berth clearances verified against tidal datum prior to pilot boarding.) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 54 474 Tm (2. Refrigerated manifest records archived in terminal customs registry.) Tj ET",
    ]
    stream = "\n".join(ops).encode("ascii")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        f"6 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def build_sample_scan() -> bytes:
    import tempfile

    pdf_bytes = build_sample_pdf()
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = Path(tmp.name)
    try:
        shots = LiteParse(dpi=220, quiet=True).screenshot(tmp_path, page_numbers=[1])
        return shots[0].image_bytes
    finally:
        tmp_path.unlink(missing_ok=True)


def build_sample_peraturan_pdf() -> bytes:
    p1_ops = [
        "BT /F1 12 Tf 1 0 0 1 118 742 Tm (PERATURAN PERPUSTAKAAN NASIONAL REPUBLIK INDONESIA) Tj ET",
        "BT /F1 11 Tf 1 0 0 1 236 724 Tm (NOMOR 7 TAHUN 2026) Tj ET",
        "BT /F1 11 Tf 1 0 0 1 276 706 Tm (TENTANG) Tj ET",
        "BT /F1 11 Tf 1 0 0 1 92 688 Tm (PETUNJUK TEKNIS PELAKSANAAN DANA ALOKASI KHUSUS NONFISIK) Tj ET",
        "BT /F1 11 Tf 1 0 0 1 88 672 Tm (DANA BANTUAN PENGEMBANGAN PROGRAM PERPUSTAKAAN DAERAH) Tj ET",
        "BT /F1 11 Tf 1 0 0 1 230 656 Tm (TAHUN ANGGARAN 2027) Tj ET",
        "BT /F1 11 Tf 1 0 0 1 182 624 Tm (DENGAN RAHMAT TUHAN YANG MAHA ESA) Tj ET",
        "BT /F1 11 Tf 1 0 0 1 132 596 Tm (KEPALA PERPUSTAKAAN NASIONAL REPUBLIK INDONESIA,) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 72 556 Tm (Menimbang) Tj 1 0 0 1 154 556 Tm (:) Tj 1 0 0 1 168 556 Tm (a.) Tj 1 0 0 1 192 556 Tm (bahwa setiap orang berhak mendapat pendidikan serta memperoleh) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 192 540 Tm (manfaat dari ilmu pengetahuan, teknologi, seni, dan budaya;) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 168 520 Tm (b.) Tj 1 0 0 1 192 520 Tm (bahwa untuk memberikan pedoman pelaksanaan dana alokasi khusus) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 192 504 Tm (nonfisik perpustakaan daerah, perlu menetapkan Peraturan;) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 72 472 Tm (Mengingat) Tj 1 0 0 1 154 472 Tm (:) Tj 1 0 0 1 168 472 Tm (1.) Tj 1 0 0 1 192 472 Tm (Undang-Undang Nomor 43 Tahun 2007 tentang Perpustakaan) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 192 456 Tm ((Lembaran Negara Republik Indonesia Tahun 2007 Nomor 129);) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 168 436 Tm (2.) Tj 1 0 0 1 192 436 Tm (Peraturan Pemerintah Nomor 37 Tahun 2023 tentang Pengelolaan) Tj ET",
        r"BT /F2 10.5 Tf 1 0 0 1 192 420 Tm (Transfer ke Daerah \(Lembaran Negara Republik Indonesia) Tj ET",
    ]
    p2_ops = [
        "BT /F2 10 Tf 1 0 0 1 294 756 Tm (- 2 -) Tj ET",
        r"BT /F2 10.5 Tf 1 0 0 1 192 720 Tm (Tahun 2023 Nomor 100, Tambahan Lembaran Negara Nomor 6883\);) Tj ET",
        "BT /F1 11 Tf 1 0 0 1 262 682 Tm (MEMUTUSKAN:) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 72 654 Tm (Menetapkan) Tj 1 0 0 1 154 654 Tm (:) Tj 1 0 0 1 168 654 Tm (PERATURAN PERPUSTAKAAN NASIONAL TENTANG PETUNJUK) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 168 638 Tm (TEKNIS PELAKSANAAN DANA ALOKASI KHUSUS NONFISIK.) Tj ET",
        "BT /F1 11 Tf 1 0 0 1 326 598 Tm (Pasal 1) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 168 576 Tm ((1)) Tj 1 0 0 1 192 576 Tm (DAK Nonfisik Dana Bantuan Pengembangan Program Perpustakaan) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 192 560 Tm (Daerah dilaksanakan sesuai dengan petunjuk teknis.) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 168 540 Tm ((2)) Tj 1 0 0 1 192 540 Tm (Petunjuk teknis sebagaimana dimaksud pada ayat (1) memuat:) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 192 522 Tm (a.) Tj 1 0 0 1 214 522 Tm (kriteria dan alokasi;) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 192 506 Tm (b.) Tj 1 0 0 1 214 506 Tm (perencanaan dan penggunaan; dan) Tj ET",
        "BT /F2 10.5 Tf 1 0 0 1 192 490 Tm (c.) Tj 1 0 0 1 214 490 Tm (pemantauan, evaluasi, dan pelaporan.) Tj ET",
    ]
    s1 = "\n".join(p1_ops).encode("ascii")
    s2 = "\n".join(p2_ops).encode("ascii")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> /Contents 7 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> /Contents 8 0 R >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        b"6 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        f"7 0 obj\n<< /Length {len(s1)} >>\nstream\n".encode("ascii") + s1 + b"\nendstream\nendobj\n",
        f"8 0 obj\n<< /Length {len(s2)} >>\nstream\n".encode("ascii") + s2 + b"\nendstream\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def serialize_bbox(bbox: Any) -> dict[str, float] | None:
    if bbox is None:
        return None
    return {
        "x": round(float(bbox.x), 2),
        "y": round(float(bbox.y), 2),
        "width": round(float(bbox.width), 2),
        "height": round(float(bbox.height), 2),
    }


def serialize_cell(cell: Any) -> dict[str, Any]:
    return {
        "text": cell.text,
        "bbox": serialize_bbox(cell.bbox),
    }


def serialize_block(block: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "kind": block.kind,
        "bbox": serialize_bbox(block.bbox),
        "text_item_count": len(block.text_item_indices or []),
    }
    if block.text is not None:
        data["text"] = block.text
    if block.level is not None:
        data["level"] = block.level
    if block.marker is not None:
        data["marker"] = block.marker
    if block.ordered is not None:
        data["ordered"] = block.ordered
    if block.lines is not None:
        data["lines"] = list(block.lines)
    if block.header is not None:
        data["header"] = [serialize_cell(c) for c in block.header]
    if block.rows is not None:
        data["rows"] = [[serialize_cell(c) for c in row] for row in block.rows]
    return data


def run_parse(
    file_bytes: bytes,
    filename: str,
    *,
    ocr_mode: str = "ocria-nano",
    layout_mode: str = "auto",
    dpi: int = 250,
    target_pages: str | None = None,
    password: str | None = None,
    vl_task: str = "ocr",
    vl_url: str | None = None,
) -> dict[str, Any]:
    suffix = Path(filename).suffix.lower() or ".pdf"
    use_paddle_vl = ocr_mode == "paddleocr-vl-1.6"
    ocr_enabled = ocr_mode != "off" and not use_paddle_vl
    ocr_backend = None if (ocr_mode == "off" or use_paddle_vl) else ocr_mode

    import tempfile

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(file_bytes)
        tmp_path = Path(tmp.name)

    try:
        with PARSE_LOCK:
            t0 = time.perf_counter()
            parser = LiteParse(
                ocr_enabled=ocr_enabled,
                ocr_backend=ocr_backend,
                output_format="markdown",
                dpi=float(dpi),
                target_pages=target_pages or None,
                password=password or None,
                extract_blocks=not use_paddle_vl,
                extract_screenshots=True,
                include_complexity=not use_paddle_vl,
                extract_document_metadata=True,
                quiet=True,
            )
            result = parser.parse(tmp_path)
            if not use_paddle_vl:
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    finally:
        tmp_path.unlink(missing_ok=True)

    raw_shots_by_page = {s.page_num: s for s in (result.screenshots or [])}
    screenshots_by_page = {
        s.page_num: {
            "width": s.width,
            "height": s.height,
            "data_url": "data:image/png;base64," + base64.b64encode(s.image_bytes).decode("ascii"),
        }
        for s in (result.screenshots or [])
    }

    pages_out = []
    total_blocks = 0
    total_items = 0
    ocr_pages = 0
    vl_runtime: str | None = None

    if use_paddle_vl:
        for page in result.pages:
            shot = raw_shots_by_page.get(page.page_num)
            if shot is None:
                raise RuntimeError(f"Could not render screenshot for page {page.page_num}.")
            vl_res = run_paddle_vl_page(
                shot.image_bytes,
                page_width=float(page.width),
                page_height=float(page.height),
                task=vl_task,
                vl_url=vl_url,
            )
            vl_runtime = vl_res["runtime"]
            blocks = vl_res["blocks"]
            items = vl_res["text_items"]
            total_blocks += len(blocks)
            total_items += len(items)
            ocr_pages += 1
            pages_out.append(
                {
                    "page_num": page.page_num,
                    "width": round(float(page.width), 2),
                    "height": round(float(page.height), 2),
                    "markdown": vl_res["markdown"],
                    "text": vl_res["text"],
                    "needs_ocr": True,
                    "reasons": [f"paddleocr-vl-1.6 ({vl_res['task']})"],
                    "blocks": blocks,
                    "text_items": items,
                    "screenshot": screenshots_by_page.get(page.page_num),
                }
            )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        full_markdown = "\n\n---\n\n".join(p["markdown"] for p in pages_out if p["markdown"]).strip()
        full_plain_text = "\n\n".join(p["text"] for p in pages_out if p["text"]).strip()
        applied_layout = f"paddleocr-vl:{vl_task}"

        if vl_task == "spotting" and total_items > 0:
            use_legal = layout_mode == "legal-id" or (
                layout_mode == "auto" and is_indonesian_legal_doc(pages_out)
            )
            if use_legal:
                reconstructed = reconstruct_indonesian_legal(pages_out)
                pages_out = reconstructed["pages"]
                full_markdown = reconstructed["markdown"]
                full_plain_text = reconstructed["text"]
                total_blocks = reconstructed["total_blocks"]
                applied_layout = "legal-id"
    else:
        for page in result.pages:
            blocks = [serialize_block(b) for b in (page.blocks or [])]
            items = [
                {
                    "text": item.text,
                    "x": round(float(item.x), 2),
                    "y": round(float(item.y), 2),
                    "width": round(float(item.width), 2),
                    "height": round(float(item.height), 2),
                    "confidence": round(float(item.confidence), 3) if item.confidence is not None else None,
                }
                for item in (page.text_items or [])
            ]
            total_blocks += len(blocks)
            total_items += len(items)
            needs_ocr = bool(page.complexity.needs_ocr) if page.complexity else False
            if needs_ocr:
                ocr_pages += 1

            pages_out.append(
                {
                    "page_num": page.page_num,
                    "width": round(float(page.width), 2),
                    "height": round(float(page.height), 2),
                    "markdown": page.markdown,
                    "text": page.text,
                    "needs_ocr": needs_ocr,
                    "reasons": list(page.complexity.reasons) if page.complexity else [],
                    "blocks": blocks,
                    "text_items": items,
                    "screenshot": screenshots_by_page.get(page.page_num),
                }
            )

        full_markdown = result.text
        full_plain_text = "\n\n".join(p["text"] for p in pages_out if p["text"]).strip()
        applied_layout = "standard"

        use_legal = layout_mode == "legal-id" or (
            layout_mode == "auto" and is_indonesian_legal_doc(pages_out)
        )
        if use_legal:
            reconstructed = reconstruct_indonesian_legal(pages_out)
            pages_out = reconstructed["pages"]
            full_markdown = reconstructed["markdown"]
            full_plain_text = reconstructed["text"]
            total_blocks = reconstructed["total_blocks"]
            applied_layout = "legal-id"

    return {
        "filename": filename,
        "file_size_bytes": len(file_bytes),
        "ocr_mode": ocr_mode,
        "layout_mode": layout_mode,
        "applied_layout": applied_layout,
        "vl_task": vl_task if use_paddle_vl else None,
        "vl_runtime": vl_runtime,
        "dpi": dpi,
        "elapsed_ms": elapsed_ms,
        "total_pages": result.total_pages,
        "parsed_pages": len(pages_out),
        "ocr_pages": ocr_pages,
        "total_blocks": total_blocks,
        "total_items": total_items,
        "markdown": full_markdown,
        "text": full_plain_text,
        "pages": pages_out,
    }


class ParserRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _serve_static(self, rel_path: str, *, head_only: bool = False) -> None:
        target = (STATIC_DIR / rel_path).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        content = target.read_bytes()
        mime, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".css":
            mime = "text/css; charset=utf-8"
        elif target.suffix == ".js":
            mime = "application/javascript; charset=utf-8"
        elif target.suffix == ".html":
            mime = "text/html; charset=utf-8"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if not head_only:
            self.wfile.write(content)

    def do_HEAD(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            self._serve_static("index.html", head_only=True)
            return
        self._serve_static(path.lstrip("/"), head_only=True)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        if path == "/api/status":
            installed = [
                {
                    "name": m.name,
                    "version": m.version,
                    "size_mb": round(m.size_bytes / (1024 * 1024), 1),
                    "complete": m.complete,
                }
                for m in models.list()
            ]
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "models": installed,
                    "paddleocr_vl": get_paddle_vl_status(),
                },
            )
            return

        if path in ("/", "/index.html"):
            self._serve_static("index.html")
            return

        clean = path.lstrip("/")
        self._serve_static(clean)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(parsed.query)

        ocr_mode = (query.get("ocr", ["ocria-nano"])[0] or "ocria-nano").strip()
        if ocr_mode not in ("ocria-nano", "paddleocr-vl-1.6", "tesseract", "off"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Unsupported OCR mode: {ocr_mode}."})
            return

        layout_mode = (query.get("layout", ["auto"])[0] or "auto").strip()
        if layout_mode not in ("auto", "legal-id", "standard"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Unsupported layout mode: {layout_mode}."})
            return

        vl_task = (query.get("vl_task", ["ocr"])[0] or "ocr").strip()
        if vl_task not in PADDLE_VL_PROMPTS:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Unsupported PaddleOCR-VL task: {vl_task}."})
            return

        vl_url = (query.get("vl_url", [""])[0] or self.headers.get("X-VL-Url") or "").strip() or None

        try:
            dpi = int(query.get("dpi", ["250"])[0])
            dpi = max(72, min(600, dpi))
        except ValueError:
            dpi = 250

        target_pages = (query.get("pages", [""])[0] or "").strip() or None
        password = self.headers.get("X-Document-Password") or None

        if parsed.path == "/api/sample":
            kind = (query.get("kind", ["scan"])[0] or "scan").strip()
            try:
                if kind == "peraturan":
                    raw = build_sample_peraturan_pdf()
                    fname = "peraturan-perpusnas-sample.pdf"
                elif kind == "pdf":
                    raw = build_sample_pdf()
                    fname = "harbour-ledger-sample.pdf"
                else:
                    raw = build_sample_scan()
                    fname = "harbour-ledger-scan.png"
                payload = run_parse(
                    raw,
                    fname,
                    ocr_mode=ocr_mode,
                    layout_mode=layout_mode,
                    dpi=dpi,
                    target_pages=target_pages,
                    vl_task=vl_task,
                    vl_url=vl_url,
                )
                self._send_json(HTTPStatus.OK, payload)
            except Exception as exc:
                self._send_json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(exc)})
            return

        if parsed.path == "/api/parse":
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "The uploaded file was empty. Choose a non-empty PDF, image, or Office document."},
                )
                return
            if length > MAX_UPLOAD_BYTES:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": "File exceeds the 100 MB local upload limit."},
                )
                return

            raw_filename = self.headers.get("X-Filename", "document.pdf")
            filename = urllib.parse.unquote(raw_filename)
            file_bytes = self.rfile.read(length)

            try:
                payload = run_parse(
                    file_bytes,
                    filename,
                    ocr_mode=ocr_mode,
                    layout_mode=layout_mode,
                    dpi=dpi,
                    target_pages=target_pages,
                    password=password,
                    vl_task=vl_task,
                    vl_url=vl_url,
                )
                self._send_json(HTTPStatus.OK, payload)
            except Exception as exc:
                self._send_json(
                    HTTPStatus.UNPROCESSABLE_ENTITY,
                    {"error": f"Could not parse {filename}: {exc}"},
                )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown API endpoint."})


def serve(host: str = "127.0.0.1", port: int = 8420) -> None:
    server = ThreadingHTTPServer((host, port), ParserRequestHandler)
    print(f"LiteParse Workbench running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down LiteParse Workbench.")
    finally:
        server.server_close()
