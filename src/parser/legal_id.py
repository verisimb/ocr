import re
from dataclasses import dataclass, field
from statistics import median
from typing import Any

LEGAL_DOC_PATTERNS = [
    re.compile(r"\bDENGAN\s+RAHMAT\s+TUHAN\s+YANG\s+MAHA\s+ESA\b", re.IGNORECASE),
    re.compile(r"\bMEMUTUSKAN\s*:", re.IGNORECASE),
    re.compile(r"^\s*(Menimbang|Mengingat|Memperhatikan|Menetapkan)\b"),
    re.compile(r"^\s*Pasal\s+\d+[A-Z]?\s*$"),
    re.compile(
        r"\b(UNDANG-UNDANG|PERATURAN\s+(PEMERINTAH|PRESIDEN|MENTERI|DAERAH|BADAN|LEMBAGA|PERPUSTAKAAN|KEPALA|GUBERNUR|BUPATI|WALI\s*KOTA)|KEPUTUSAN\s+(PRESIDEN|MENTERI|KEPALA))\b",
        re.IGNORECASE,
    ),
]

PAGE_NUM_RE = re.compile(
    r"^(?:-\s*\d+\s*-?|\d+\s*-|-\s*\d+|halaman\s+\d+(?:\s+dari\s+\d+)?|page\s+\d+)$",
    re.IGNORECASE,
)

BSRE_FOOTER_RE = re.compile(
    r"(ditandatangani\s+secara\s+elektronik|balai\s+sertifikasi\s+elektronik|bsre|uu\s+ite)",
    re.IGNORECASE,
)

LEFT_SECTION_RE = re.compile(
    r"^(Menimbang|Mengingat|Memperhatikan|Menetapkan|KESATU|KEDUA|KETIGA|KEEMPAT|KELIMA|KEENAM|KETUJUH|KEDELAPAN|KESEMBILAN|KESEPULUH)\s*:?\s*(.*)$"
)

BAB_RE = re.compile(r"^BAB\s+[IVXLCDM0-9]+\b", re.IGNORECASE)
BAGIAN_RE = re.compile(r"^Bagian\s+[A-Za-z0-9]+\b", re.IGNORECASE)
PARAGRAF_RE = re.compile(r"^Paragraf\s+\d+\b", re.IGNORECASE)
PASAL_RE = re.compile(r"^Pasal\s+\d+[A-Z]?\s*$", re.IGNORECASE)
MEMUTUSKAN_RE = re.compile(r"^MEMUTUSKAN\s*:?\s*$", re.IGNORECASE)
RAHMAT_RE = re.compile(r"^DENGAN\s+RAHMAT\s+TUHAN\s+YANG\s+MAHA\s+ESA\s*$", re.IGNORECASE)
TITLE_START_RE = re.compile(
    r"^(UNDANG-UNDANG|PERATURAN|KEPUTUSAN|INSTRUKSI|SURAT\s+EDARAN)\b",
    re.IGNORECASE,
)

AYAT_TOKEN_RE = re.compile(r"^\((\d+[a-zA-Z]?)\)$")
AYAT_PREFIX_RE = re.compile(r"^\((\d+[a-zA-Z]?)\)\s+(.+)$")

NUM_MARKER_RE = re.compile(r"^(\d{1,3})\.?$")
NUM_PREFIX_RE = re.compile(r"^(\d{1,3})\.\s+(.+)$")

ALPHA_MARKER_RE = re.compile(r"^([a-zA-Z])\.?$")
ALPHA_PREFIX_RE = re.compile(r"^([a-z])([.)])\s+(.+)$")

SUB_PAREN_MARKER_RE = re.compile(r"^([a-z0-9]{1,3})\)$")


@dataclass
class TokenBox:
    text: str
    x: float
    y: float
    width: float
    height: float

    @property
    def x2(self) -> float:
        return self.x + self.width

    @property
    def y2(self) -> float:
        return self.y + self.height

    @property
    def yc(self) -> float:
        return self.y + self.height * 0.5


@dataclass
class VisualLine:
    tokens: list[TokenBox] = field(default_factory=list)

    @property
    def x(self) -> float:
        return min(t.x for t in self.tokens)

    @property
    def y(self) -> float:
        return min(t.y for t in self.tokens)

    @property
    def x2(self) -> float:
        return max(t.x2 for t in self.tokens)

    @property
    def y2(self) -> float:
        return max(t.y2 for t in self.tokens)

    @property
    def width(self) -> float:
        return self.x2 - self.x

    @property
    def height(self) -> float:
        return self.y2 - self.y

    @property
    def yc(self) -> float:
        return (self.y + self.y2) * 0.5

    def text(self) -> str:
        return join_tokens(self.tokens)


@dataclass
class StructuredBlock:
    page_num: int
    kind: str
    text: str
    bbox: dict[str, float]
    level: int | None = None
    marker: str | None = None
    indent_level: int = 0
    raw_table: dict[str, Any] | None = None


def union_bbox(boxes: list[dict[str, float]]) -> dict[str, float]:
    x1 = min(b["x"] for b in boxes)
    y1 = min(b["y"] for b in boxes)
    x2 = max(b["x"] + b["width"] for b in boxes)
    y2 = max(b["y"] + b["height"] for b in boxes)
    return {
        "x": round(x1, 2),
        "y": round(y1, 2),
        "width": round(x2 - x1, 2),
        "height": round(y2 - y1, 2),
    }


def tokens_bbox(tokens: list[TokenBox]) -> dict[str, float]:
    x1 = min(t.x for t in tokens)
    y1 = min(t.y for t in tokens)
    x2 = max(t.x2 for t in tokens)
    y2 = max(t.y2 for t in tokens)
    return {
        "x": round(x1, 2),
        "y": round(y1, 2),
        "width": round(x2 - x1, 2),
        "height": round(y2 - y1, 2),
    }


def join_tokens(tokens: list[TokenBox]) -> str:
    if not tokens:
        return ""
    ordered = sorted(tokens, key=lambda t: t.x)
    parts: list[str] = []
    for tok in ordered:
        t = tok.text.strip()
        if not t:
            continue
        if not parts:
            parts.append(t)
            continue
        if t in (":", ";", ",", ".", ")"):
            parts[-1] = parts[-1] + t
        elif parts[-1].endswith("("):
            parts[-1] = parts[-1] + t
        else:
            parts.append(t)
    return " ".join(parts)


def append_wrapped_line(prev: str, nxt: str) -> str:
    prev = prev.rstrip()
    nxt = nxt.lstrip()
    if not prev:
        return nxt
    if prev.endswith("-") and nxt and nxt[0].islower():
        return prev + nxt
    return f"{prev} {nxt}"


def is_indonesian_legal_doc(pages_data: list[dict[str, Any]]) -> bool:
    sample_texts: list[str] = []
    for p in pages_data[:3]:
        for it in p.get("text_items", []):
            txt = (it.get("text") or "").strip()
            if txt:
                sample_texts.append(txt)
    joined = "\n".join(sample_texts)
    hits = sum(1 for pat in LEGAL_DOC_PATTERNS if pat.search(joined))
    return hits >= 2


def is_genuine_table(block: dict[str, Any]) -> bool:
    if block.get("kind") not in ("table", "merged_table"):
        return False
    rows = block.get("rows") or []
    header = block.get("header") or []
    all_rows = ([header] if header else []) + rows
    if len(all_rows) < 2:
        return False
    col_count = max((len(r) for r in all_rows), default=0)
    if col_count < 2:
        return False
    first_col_texts = [
        (r[0].get("text") or "").strip() for r in all_rows if r and (r[0].get("text") or "").strip()
    ]
    if any(LEFT_SECTION_RE.match(t) for t in first_col_texts):
        return False
    if first_col_texts and all(
        AYAT_TOKEN_RE.match(t) or NUM_MARKER_RE.match(t) or ALPHA_MARKER_RE.match(t)
        for t in first_col_texts
    ):
        return False
    return True


def item_inside_bbox(item: dict[str, Any], bbox: dict[str, float], tol: float = 2.0) -> bool:
    cx = item["x"] + item["width"] * 0.5
    cy = item["y"] + item["height"] * 0.5
    return (
        bbox["x"] - tol <= cx <= bbox["x"] + bbox["width"] + tol
        and bbox["y"] - tol <= cy <= bbox["y"] + bbox["height"] + tol
    )


def cluster_visual_lines(items: list[dict[str, Any]]) -> tuple[list[VisualLine], float]:
    tokens = [
        TokenBox(
            text=str(it["text"]).strip(),
            x=float(it["x"]),
            y=float(it["y"]),
            width=float(it["width"]),
            height=float(it["height"]),
        )
        for it in items
        if str(it.get("text", "")).strip() and float(it.get("width", 0)) > 0
    ]
    if not tokens:
        return [], 8.0

    heights = [t.height for t in tokens if t.height > 2.0]
    h_med = median(heights) if heights else 8.0
    y_tol = max(2.2, h_med * 0.45)

    tokens.sort(key=lambda t: (t.yc, t.x))
    lines: list[VisualLine] = []

    for tok in tokens:
        placed = False
        for line in reversed(lines[-4:]):
            if abs(tok.yc - line.yc) <= y_tol:
                overlaps_x = any(
                    min(tok.x2, existing.x2) - max(tok.x, existing.x)
                    > 0.4 * min(tok.width, existing.width)
                    for existing in line.tokens
                )
                if not overlaps_x:
                    line.tokens.append(tok)
                    placed = True
                    break
        if not placed:
            lines.append(VisualLine(tokens=[tok]))

    for line in lines:
        line.tokens.sort(key=lambda t: t.x)
    lines.sort(key=lambda l: (l.yc, l.x))
    return lines, h_med


def is_centered_line(
    line: VisualLine, page_width: float, body_left: float, body_right: float
) -> bool:
    if line.width > (body_right - body_left) * 0.88:
        return False
    line_center = (line.x + line.x2) * 0.5
    page_center = page_width * 0.5
    body_center = (body_left + body_right) * 0.5
    tol = page_width * 0.065
    return abs(line_center - page_center) <= tol or abs(line_center - body_center) <= tol


def extract_leading_marker(
    tokens: list[TokenBox], h_med: float
) -> tuple[str | None, str | None, float, list[TokenBox]]:
    if not tokens:
        return None, None, 0.0, []

    first = tokens[0]
    t0 = first.text.strip()
    rest = tokens[1:]

    if len(tokens) >= 2:
        gap = rest[0].x - first.x2
        isolated = gap >= max(2.0, h_med * 0.35)
    else:
        isolated = False

    m_ayat = AYAT_TOKEN_RE.match(t0)
    if m_ayat and rest:
        return "ayat", f"({m_ayat.group(1)})", first.x, rest

    m_ayat_pref = AYAT_PREFIX_RE.match(t0)
    if m_ayat_pref:
        rem_tok = TokenBox(
            text=m_ayat_pref.group(2),
            x=first.x + max(8.0, h_med * 1.4),
            y=first.y,
            width=max(4.0, first.width - max(8.0, h_med * 1.4)),
            height=first.height,
        )
        return "ayat", f"({m_ayat_pref.group(1)})", first.x, [rem_tok] + rest

    if isolated and rest:
        m_num = NUM_MARKER_RE.match(t0)
        if m_num:
            return "num", f"{m_num.group(1)}.", first.x, rest

        m_alpha = ALPHA_MARKER_RE.match(t0)
        if m_alpha and len(t0.rstrip(".")) == 1:
            letter = m_alpha.group(1).lower()
            return "alpha", f"{letter}.", first.x, rest

        m_sub = SUB_PAREN_MARKER_RE.match(t0)
        if m_sub:
            return "paren", f"{m_sub.group(1).lower()})", first.x, rest

    m_num_pref = NUM_PREFIX_RE.match(t0)
    if m_num_pref:
        rem_tok = TokenBox(
            text=m_num_pref.group(2),
            x=first.x + max(8.0, h_med * 1.4),
            y=first.y,
            width=max(4.0, first.width - max(8.0, h_med * 1.4)),
            height=first.height,
        )
        return "num", f"{m_num_pref.group(1)}.", first.x, [rem_tok] + rest

    m_alpha_pref = ALPHA_PREFIX_RE.match(t0)
    if m_alpha_pref:
        sep = m_alpha_pref.group(2)
        kind = "alpha" if sep == "." else "paren"
        rem_tok = TokenBox(
            text=m_alpha_pref.group(3),
            x=first.x + max(8.0, h_med * 1.4),
            y=first.y,
            width=max(4.0, first.width - max(8.0, h_med * 1.4)),
            height=first.height,
        )
        return kind, f"{m_alpha_pref.group(1)}{sep}", first.x, [rem_tok] + rest

    return None, None, first.x, tokens


def table_block_to_markdown(table: dict[str, Any]) -> str:
    header = [c.get("text", "") for c in (table.get("header") or [])]
    rows = [[c.get("text", "") for c in r] for r in (table.get("rows") or [])]
    if not header and rows:
        header = rows[0]
        rows = rows[1:]
    if not header:
        return ""
    cols = len(header)
    sep = ["---"] * cols
    out = [
        "| " + " | ".join(h.replace("|", "\\|") for h in header) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for r in rows:
        padded = (r + [""] * cols)[:cols]
        out.append("| " + " | ".join(c.replace("|", "\\|") for c in padded) + " |")
    return "\n".join(out)


def reconstruct_indonesian_legal(pages_data: list[dict[str, Any]]) -> dict[str, Any]:
    all_blocks: list[StructuredBlock] = []
    in_opening = True
    current_section: str | None = None
    last_alpha_by_indent: dict[int, str] = {}
    last_ayat_num: int = 0

    for page_idx, page in enumerate(pages_data):
        pnum = page["page_num"]
        pw = float(page["width"]) or 595.0
        ph = float(page["height"]) or 842.0

        protected_tables = [b for b in (page.get("blocks") or []) if is_genuine_table(b) and b.get("bbox")]
        raw_items = [
            it
            for it in (page.get("text_items") or [])
            if not any(item_inside_bbox(it, tb["bbox"]) for tb in protected_tables)
        ]

        lines, h_med = cluster_visual_lines(raw_items)

        filtered_lines: list[VisualLine] = []
        for ln in lines:
            txt = ln.text().strip()
            if not txt:
                continue
            if (ln.y < ph * 0.16 or ln.y2 > ph * 0.85) and PAGE_NUM_RE.match(txt):
                continue
            if ln.y2 > ph * 0.88 and BSRE_FOOTER_RE.search(txt):
                continue
            filtered_lines.append(ln)

        if not filtered_lines and not protected_tables:
            continue

        x_starts = [ln.x for ln in filtered_lines]
        x_ends = [ln.x2 for ln in filtered_lines]
        far_left = min(x_starts) if x_starts else pw * 0.12
        body_right = max(x_ends) if x_ends else pw * 0.88

        rahmat_y = next(
            (ln.yc for ln in filtered_lines if RAHMAT_RE.match(ln.text().strip())),
            0.0,
        )
        non_label_xs = [
            ln.x
            for ln in filtered_lines
            if ln.yc > rahmat_y
            and not RAHMAT_RE.match(ln.text().strip())
            and not (page_idx == 0 and ln.text().strip().isupper() and ln.text().strip().endswith(","))
            and not LEFT_SECTION_RE.match(ln.tokens[0].text.strip())
            and not is_centered_line(ln, pw, far_left, body_right)
        ]
        body_left = min(non_label_xs) if non_label_xs else pw * 0.27
        indent_step = max(8.0, pw * 0.038)

        def quantize_indent(x_val: float) -> int:
            delta = max(0.0, x_val - body_left)
            return min(3, int(round(delta / indent_step)))

        events: list[tuple[float, str, Any]] = []
        for ln in filtered_lines:
            events.append((ln.yc, "line", ln))
        for tb in protected_tables:
            b = tb["bbox"]
            events.append((b["y"] + b["height"] * 0.5, "table", tb))
        events.sort(key=lambda e: e[0])

        idx = 0
        while idx < len(events):
            _, etype, payload = events[idx]

            if etype == "table":
                md_tbl = table_block_to_markdown(payload)
                all_blocks.append(
                    StructuredBlock(
                        page_num=pnum,
                        kind="table",
                        text=md_tbl,
                        bbox=payload["bbox"],
                        raw_table=payload,
                    )
                )
                idx += 1
                continue

            ln: VisualLine = payload
            full_txt = ln.text().strip()

            if page_idx == 0 and in_opening and TITLE_START_RE.match(full_txt):
                title_lines = [full_txt]
                title_boxes = [tokens_bbox(ln.tokens)]
                idx += 1
                while idx < len(events) and events[idx][1] == "line":
                    nxt_ln: VisualLine = events[idx][2]
                    nxt_txt = nxt_ln.text().strip()
                    if (
                        RAHMAT_RE.match(nxt_txt)
                        or LEFT_SECTION_RE.match(nxt_ln.tokens[0].text.strip())
                        or MEMUTUSKAN_RE.match(nxt_txt)
                        or PASAL_RE.match(nxt_txt)
                    ):
                        break
                    if is_centered_line(nxt_ln, pw, body_left, body_right) or nxt_txt.isupper():
                        title_lines.append(nxt_txt)
                        title_boxes.append(tokens_bbox(nxt_ln.tokens))
                        idx += 1
                    else:
                        break
                all_blocks.append(
                    StructuredBlock(
                        page_num=pnum,
                        kind="heading",
                        level=1,
                        text=" ".join(title_lines),
                        bbox=union_bbox(title_boxes),
                    )
                )
                continue

            if RAHMAT_RE.match(full_txt):
                all_blocks.append(
                    StructuredBlock(
                        page_num=pnum,
                        kind="heading",
                        level=3,
                        text=full_txt,
                        bbox=tokens_bbox(ln.tokens),
                    )
                )
                idx += 1
                continue

            if in_opening and full_txt.isupper() and full_txt.endswith(","):
                all_blocks.append(
                    StructuredBlock(
                        page_num=pnum,
                        kind="heading",
                        level=3,
                        text=full_txt,
                        bbox=tokens_bbox(ln.tokens),
                    )
                )
                in_opening = False
                idx += 1
                continue

            if MEMUTUSKAN_RE.match(full_txt):
                in_opening = False
                current_section = "MEMUTUSKAN"
                all_blocks.append(
                    StructuredBlock(
                        page_num=pnum,
                        kind="heading",
                        level=2,
                        text="MEMUTUSKAN:",
                        bbox=tokens_bbox(ln.tokens),
                    )
                )
                idx += 1
                continue

            if PASAL_RE.match(full_txt):
                in_opening = False
                current_section = "PASAL"
                last_alpha_by_indent.clear()
                last_ayat_num = 0
                all_blocks.append(
                    StructuredBlock(
                        page_num=pnum,
                        kind="heading",
                        level=3,
                        text=full_txt,
                        bbox=tokens_bbox(ln.tokens),
                    )
                )
                idx += 1
                continue

            if (
                BAB_RE.match(full_txt) or BAGIAN_RE.match(full_txt) or PARAGRAF_RE.match(full_txt)
            ) and is_centered_line(ln, pw, body_left, body_right):
                in_opening = False
                lvl = 2 if BAB_RE.match(full_txt) else (3 if BAGIAN_RE.match(full_txt) else 4)
                head_parts = [full_txt]
                head_boxes = [tokens_bbox(ln.tokens)]
                idx += 1
                while idx < len(events) and events[idx][1] == "line":
                    nxt_ln = events[idx][2]
                    nxt_txt = nxt_ln.text().strip()
                    if (
                        PASAL_RE.match(nxt_txt)
                        or BAB_RE.match(nxt_txt)
                        or BAGIAN_RE.match(nxt_txt)
                        or PARAGRAF_RE.match(nxt_txt)
                        or not is_centered_line(nxt_ln, pw, body_left, body_right)
                    ):
                        break
                    head_parts.append(nxt_txt)
                    head_boxes.append(tokens_bbox(nxt_ln.tokens))
                    idx += 1
                all_blocks.append(
                    StructuredBlock(
                        page_num=pnum,
                        kind="heading",
                        level=lvl,
                        text=" — ".join([head_parts[0], " ".join(head_parts[1:])])
                        if len(head_parts) > 1
                        else head_parts[0],
                        bbox=union_bbox(head_boxes),
                    )
                )
                continue

            work_tokens = list(ln.tokens)
            m_left = LEFT_SECTION_RE.match(work_tokens[0].text.strip())
            if m_left and work_tokens[0].x < body_left - h_med * 0.5:
                in_opening = False
                sec_name = m_left.group(1)
                trailing_in_tok = (m_left.group(2) or "").strip()
                current_section = sec_name
                last_alpha_by_indent.clear()
                first_tok = work_tokens[0]
                label_w = min(first_tok.width, max(28.0, len(sec_name) * h_med * 0.55))
                label_box = {
                    "x": round(first_tok.x, 2),
                    "y": round(first_tok.y, 2),
                    "width": round(label_w, 2),
                    "height": round(first_tok.height, 2),
                }
                rem = work_tokens[1:]
                if trailing_in_tok:
                    rem = [
                        TokenBox(
                            text=trailing_in_tok,
                            x=body_left,
                            y=first_tok.y,
                            width=max(8.0, first_tok.width - label_w),
                            height=first_tok.height,
                        )
                    ] + rem
                if rem and rem[0].text.strip() == ":":
                    rem = rem[1:]
                all_blocks.append(
                    StructuredBlock(
                        page_num=pnum,
                        kind="heading",
                        level=4,
                        text=f"{sec_name}:",
                        bbox=label_box,
                    )
                )
                if not rem:
                    idx += 1
                    continue
                work_tokens = rem

            mk_kind, mk_str, mk_x, content_toks = extract_leading_marker(work_tokens, h_med)
            content_text = join_tokens(content_toks).strip()

            if mk_kind is not None and content_text:
                indent_lvl = quantize_indent(mk_x)
                if mk_kind == "ayat":
                    m_num = re.search(r"\d+", mk_str or "")
                    if m_num:
                        last_ayat_num = int(m_num.group(0))
                    last_alpha_by_indent.clear()
                elif mk_kind == "alpha" and mk_str:
                    last_alpha_by_indent[indent_lvl] = mk_str[0]

                all_blocks.append(
                    StructuredBlock(
                        page_num=pnum,
                        kind="list_item",
                        text=content_text,
                        marker=mk_str,
                        indent_level=indent_lvl,
                        bbox=tokens_bbox(work_tokens),
                    )
                )
                idx += 1
                continue

            prev = all_blocks[-1] if all_blocks else None
            line_box = tokens_bbox(work_tokens)

            if prev is not None and prev.kind == "list_item":
                prev_ended_semi = bool(
                    re.search(r";(?:\s+(?:dan|atau|dan/atau))?\s*$", prev.text)
                )
                prev_ended_period = prev.text.rstrip().endswith(".")

                if (
                    prev_ended_semi
                    and current_section == "Menimbang"
                    and content_text.lower().startswith("bahwa ")
                    and prev.marker
                    and prev.marker[0].isalpha()
                ):
                    nxt_char = chr(ord(prev.marker[0]) + 1)
                    last_alpha_by_indent[prev.indent_level] = nxt_char
                    all_blocks.append(
                        StructuredBlock(
                            page_num=pnum,
                            kind="list_item",
                            text=content_text,
                            marker=f"{nxt_char}.",
                            indent_level=prev.indent_level,
                            bbox=line_box,
                        )
                    )
                    idx += 1
                    continue

                if (
                    prev_ended_semi
                    and prev.marker
                    and prev.marker.endswith(".")
                    and prev.marker[0].isalpha()
                    and prev.indent_level >= 1
                    and quantize_indent(work_tokens[0].x) >= prev.indent_level + 1
                ):
                    nxt_char = chr(ord(prev.marker[0]) + 1)
                    last_alpha_by_indent[prev.indent_level] = nxt_char
                    all_blocks.append(
                        StructuredBlock(
                            page_num=pnum,
                            kind="list_item",
                            text=content_text,
                            marker=f"{nxt_char}.",
                            indent_level=prev.indent_level,
                            bbox=line_box,
                        )
                    )
                    idx += 1
                    continue

                if (
                    prev_ended_period
                    and current_section == "PASAL"
                    and last_ayat_num >= 1
                    and quantize_indent(work_tokens[0].x) >= 1
                ):
                    last_ayat_num += 1
                    last_alpha_by_indent.clear()
                    all_blocks.append(
                        StructuredBlock(
                            page_num=pnum,
                            kind="list_item",
                            text=content_text,
                            marker=f"({last_ayat_num})",
                            indent_level=0,
                            bbox=line_box,
                        )
                    )
                    idx += 1
                    continue

                if not prev_ended_period and not (
                    prev.text.rstrip().endswith(":") and quantize_indent(work_tokens[0].x) < prev.indent_level
                ):
                    if prev.page_num == pnum:
                        prev.text = append_wrapped_line(prev.text, content_text)
                        prev.bbox = union_bbox([prev.bbox, line_box])
                    else:
                        all_blocks.append(
                            StructuredBlock(
                                page_num=pnum,
                                kind="continuation",
                                text=content_text,
                                indent_level=prev.indent_level,
                                bbox=line_box,
                            )
                        )
                    idx += 1
                    continue

            if (
                prev is not None
                and prev.kind in ("paragraph", "continuation")
                and not prev.text.rstrip().endswith((".", ":", ";"))
                and prev.page_num == pnum
            ):
                prev.text = append_wrapped_line(prev.text, content_text)
                prev.bbox = union_bbox([prev.bbox, line_box])
                idx += 1
                continue

            if (
                prev is not None
                and prev.kind == "heading"
                and prev.level == 4
                and prev.text == "Menetapkan:"
            ):
                all_blocks.append(
                    StructuredBlock(
                        page_num=pnum,
                        kind="paragraph",
                        text=content_text,
                        indent_level=0,
                        bbox=line_box,
                    )
                )
                idx += 1
                continue

            all_blocks.append(
                StructuredBlock(
                    page_num=pnum,
                    kind="paragraph",
                    text=content_text,
                    indent_level=quantize_indent(work_tokens[0].x),
                    bbox=line_box,
                )
            )
            idx += 1

    stitched_blocks: list[StructuredBlock] = []
    for blk in all_blocks:
        if blk.kind == "continuation" and stitched_blocks and stitched_blocks[-1].kind == "list_item":
            stitched_blocks[-1].text = append_wrapped_line(stitched_blocks[-1].text, blk.text)
        else:
            stitched_blocks.append(
                StructuredBlock(
                    page_num=blk.page_num,
                    kind=blk.kind,
                    text=blk.text,
                    bbox=blk.bbox,
                    level=blk.level,
                    marker=blk.marker,
                    indent_level=blk.indent_level,
                    raw_table=blk.raw_table,
                )
            )

    def render_blocks_md(blocks: list[StructuredBlock]) -> str:
        out_lines: list[str] = []
        for b in blocks:
            if b.kind == "table":
                out_lines.append("")
                out_lines.append(b.text)
                out_lines.append("")
            elif b.kind == "heading":
                hashes = "#" * (b.level or 2)
                out_lines.append("")
                out_lines.append(f"{hashes} {b.text}")
                out_lines.append("")
            elif b.kind == "list_item":
                pad = "  " * max(0, b.indent_level)
                mk = b.marker or "-"
                if b.indent_level >= 1 or mk.startswith("(") or (len(mk) >= 2 and mk[0].isalpha()):
                    out_lines.append(f"{pad}- **{mk}** {b.text}")
                elif mk[0].isdigit():
                    out_lines.append(f"{mk} {b.text}")
                else:
                    out_lines.append(f"{pad}- {b.text}")
            else:
                out_lines.append("")
                out_lines.append(b.text)
                out_lines.append("")
        md = "\n".join(out_lines)
        md = re.sub(r"\n{3,}", "\n\n", md).strip()
        return md

    def render_blocks_text(blocks: list[StructuredBlock]) -> str:
        out_lines: list[str] = []
        for b in blocks:
            if b.kind == "heading":
                out_lines.append(b.text)
            elif b.kind == "list_item":
                pad = "  " * max(0, b.indent_level)
                out_lines.append(f"{pad}{b.marker or ''} {b.text}".strip() if pad == "" else f"{pad}{b.marker or ''} {b.text}")
            else:
                out_lines.append(b.text)
        return "\n\n".join(out_lines).strip()

    blocks_by_page: dict[int, list[dict[str, Any]]] = {p["page_num"]: [] for p in pages_data}
    md_by_page: dict[int, list[StructuredBlock]] = {p["page_num"]: [] for p in pages_data}

    for b in all_blocks:
        md_by_page.setdefault(b.page_num, []).append(b)
        if b.raw_table is not None:
            blocks_by_page.setdefault(b.page_num, []).append(b.raw_table)
        else:
            display_kind = b.kind
            if b.kind == "list_item" and b.marker and b.marker.startswith("("):
                display_kind = "ayat"
            blocks_by_page.setdefault(b.page_num, []).append(
                {
                    "kind": display_kind,
                    "bbox": b.bbox,
                    "level": b.level,
                    "marker": b.marker,
                    "text": f"{b.marker} {b.text}".strip() if b.marker else b.text,
                    "text_item_count": 1,
                }
            )

    new_pages = []
    total_blocks_count = 0
    for p in pages_data:
        pn = p["page_num"]
        p_blocks = blocks_by_page.get(pn, [])
        p_struct = md_by_page.get(pn, [])
        total_blocks_count += len(p_blocks)
        new_p = dict(p)
        new_p["blocks"] = p_blocks
        new_p["markdown"] = render_blocks_md(p_struct)
        new_p["text"] = render_blocks_text(p_struct)
        new_pages.append(new_p)

    return {
        "markdown": render_blocks_md(stitched_blocks),
        "text": render_blocks_text(stitched_blocks),
        "pages": new_pages,
        "total_blocks": total_blocks_count,
    }
