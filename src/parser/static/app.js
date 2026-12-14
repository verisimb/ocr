(() => {
  const VALID_TABS = ["rendered", "markdown", "blocks", "text", "json"];

  const state = {
    lastSource: null,
    result: null,
    pageIndex: 0,
    activeBlockIndex: null,
    activeTab: "rendered",
    busy: false,
  };

  const els = {
    main: document.getElementById("app-main"),
    modelStatus: document.getElementById("model-status"),
    layoutMode: document.getElementById("layout-mode"),
    ocrMode: document.getElementById("ocr-mode"),
    vlTaskField: document.getElementById("vl-task-field"),
    vlTask: document.getElementById("vl-task"),
    vlUrlField: document.getElementById("vl-url-field"),
    vlUrl: document.getElementById("vl-url"),
    paddleVlSpec: document.getElementById("paddle-vl-spec"),
    dpiSelect: document.getElementById("dpi-select"),
    pagesInput: document.getElementById("pages-input"),
    reparseBtn: document.getElementById("reparse-btn"),
    fileInput: document.getElementById("file-input"),
    uploadLabel: document.getElementById("upload-label"),
    chooseEmptyBtn: document.getElementById("choose-empty-btn"),
    samplePeraturanBtn: document.getElementById("sample-peraturan-btn"),
    sampleScanBtn: document.getElementById("sample-scan-btn"),
    samplePdfBtn: document.getElementById("sample-pdf-btn"),
    errorState: document.getElementById("error-state"),
    errorMessage: document.getElementById("error-message"),
    passwordBox: document.getElementById("password-box"),
    pdfPassword: document.getElementById("pdf-password"),
    unlockBtn: document.getElementById("unlock-btn"),
    dismissErrorBtn: document.getElementById("dismiss-error-btn"),
    emptyState: document.getElementById("empty-state"),
    loadingState: document.getElementById("loading-state"),
    loadingLabel: document.getElementById("loading-label"),
    fullState: document.getElementById("full-state"),
    docFilename: document.getElementById("doc-filename"),
    docOcrChip: document.getElementById("doc-ocr-chip"),
    docLayoutChip: document.getElementById("doc-layout-chip"),
    statPages: document.getElementById("stat-pages"),
    statOcrPages: document.getElementById("stat-ocr-pages"),
    statBlocks: document.getElementById("stat-blocks"),
    statItems: document.getElementById("stat-items"),
    statTime: document.getElementById("stat-time"),
    prevPageBtn: document.getElementById("prev-page-btn"),
    nextPageBtn: document.getElementById("next-page-btn"),
    pageIndicator: document.getElementById("page-indicator"),
    pageModeChip: document.getElementById("page-mode-chip"),
    overlayToggle: document.getElementById("overlay-toggle"),
    pageImage: document.getElementById("page-image"),
    bboxSvg: document.getElementById("bbox-svg"),
    hoverKind: document.getElementById("hover-kind"),
    hoverCoords: document.getElementById("hover-coords"),
    tabs: Array.from(document.querySelectorAll('[role="tab"]')),
    renderedOutput: document.getElementById("rendered-output"),
    markdownOutput: document.getElementById("markdown-output"),
    blocksOutput: document.getElementById("blocks-output"),
    textOutput: document.getElementById("text-output"),
    jsonOutput: document.getElementById("json-output"),
    copyBtn: document.getElementById("copy-btn"),
    downloadBtn: document.getElementById("download-btn"),
    copyStatus: document.getElementById("copy-status"),
  };

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function isNumericCell(val) {
    const trimmed = String(val).trim();
    return trimmed.length > 0 && /^[-+]?[\d.,]+(\s*[a-zA-Z%]{0,3})?$/.test(trimmed);
  }

  function formatInline(str) {
    let safe = escapeHtml(str);
    safe = safe.replace(/`([^`]+)`/g, "<code>$1</code>");
    safe = safe.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    safe = safe.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return safe;
  }

  function renderMarkdownToHtml(md) {
    if (!md || !md.trim()) {
      return "<p>No extractable text found on this document.</p>";
    }
    const lines = md.replace(/\r\n/g, "\n").split("\n");
    const chunks = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();

      if (!trimmed) {
        i += 1;
        continue;
      }

      if (trimmed.startsWith("```")) {
        const codeLines = [];
        i += 1;
        while (i < lines.length && !lines[i].trim().startsWith("```")) {
          codeLines.push(escapeHtml(lines[i]));
          i += 1;
        }
        i += 1;
        chunks.push(`<pre><code>${codeLines.join("\n")}</code></pre>`);
        continue;
      }

      if (/^---+$/.test(trimmed)) {
        chunks.push("<hr>");
        i += 1;
        continue;
      }

      const hMatch = /^(#{1,4})\s+(.+)$/.exec(trimmed);
      if (hMatch) {
        const level = Math.min(4, hMatch[1].length);
        chunks.push(`<h${level}>${formatInline(hMatch[2])}</h${level}>`);
        i += 1;
        continue;
      }

      if (trimmed.startsWith("|") && i + 1 < lines.length && /^\|\s*[-:]+/.test(lines[i + 1].trim())) {
        const parseRow = (r) =>
          r
            .trim()
            .replace(/^\|/, "")
            .replace(/\|$/, "")
            .split("|")
            .map((c) => c.trim());

        const headers = parseRow(trimmed);
        i += 2;
        const bodyRows = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          bodyRows.push(parseRow(lines[i]));
          i += 1;
        }

        const numericCols = headers.map((_, colIdx) =>
          bodyRows.length > 0 && bodyRows.every((r) => !r[colIdx] || isNumericCell(r[colIdx]))
        );

        const headHtml = headers
          .map((h, idx) => `<th class="${numericCols[idx] ? "num" : ""}">${formatInline(h)}</th>`)
          .join("");
        const rowsHtml = bodyRows
          .map(
            (r) =>
              `<tr>${headers
                .map((_, idx) => {
                  const val = r[idx] ?? "";
                  return `<td class="${numericCols[idx] ? "num" : ""}">${formatInline(val)}</td>`;
                })
                .join("")}</tr>`
          )
          .join("");

        chunks.push(
          `<div class="data-table-wrap"><table class="data-table"><thead><tr>${headHtml}</tr></thead><tbody>${rowsHtml}</tbody></table></div>`
        );
        continue;
      }

      if (/^\d+\.\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
          items.push(`<li>${formatInline(lines[i].trim().replace(/^\d+\.\s+/, ""))}</li>`);
          i += 1;
        }
        chunks.push(`<ol>${items.join("")}</ol>`);
        continue;
      }

      if (/^[-*]\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
          const parentHtml = formatInline(lines[i].trim().replace(/^[-*]\s+/, ""));
          i += 1;
          const subItems = [];
          while (i < lines.length && /^\s{2,}[-*]\s+/.test(lines[i])) {
            subItems.push(`<li>${formatInline(lines[i].trim().replace(/^[-*]\s+/, ""))}</li>`);
            i += 1;
          }
          if (subItems.length > 0) {
            items.push(`<li>${parentHtml}<ul>${subItems.join("")}</ul></li>`);
          } else {
            items.push(`<li>${parentHtml}</li>`);
          }
        }
        chunks.push(`<ul>${items.join("")}</ul>`);
        continue;
      }

      const para = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        !lines[i].trim().startsWith("#") &&
        !lines[i].trim().startsWith("|") &&
        !lines[i].trim().startsWith("```") &&
        !/^---+$/.test(lines[i].trim()) &&
        !/^\d+\.\s+/.test(lines[i].trim()) &&
        !/^[-*]\s+/.test(lines[i].trim())
      ) {
        para.push(formatInline(lines[i].trim()));
        i += 1;
      }
      chunks.push(`<p>${para.join(" ")}</p>`);
    }

    return chunks.join("\n");
  }

  function syncVlControls() {
    const isVl = els.ocrMode.value === "paddleocr-vl-1.6";
    els.vlTaskField.hidden = !isVl;
    els.vlUrlField.hidden = !isVl;
  }

  function setBusy(isBusy, labelText) {
    state.busy = isBusy;
    els.layoutMode.disabled = isBusy;
    els.ocrMode.disabled = isBusy;
    els.vlTask.disabled = isBusy;
    els.vlUrl.disabled = isBusy;
    els.dpiSelect.disabled = isBusy;
    els.pagesInput.disabled = isBusy;
    els.fileInput.disabled = isBusy;
    els.reparseBtn.disabled = isBusy;
    els.chooseEmptyBtn.disabled = isBusy;
    els.samplePeraturanBtn.disabled = isBusy;
    els.sampleScanBtn.disabled = isBusy;
    els.samplePdfBtn.disabled = isBusy;
    els.uploadLabel.setAttribute("aria-disabled", isBusy ? "true" : "false");
    els.uploadLabel.setAttribute("aria-busy", isBusy ? "true" : "false");

    if (isBusy) {
      els.loadingLabel.textContent = labelText || "Running OCRia-nano-1 and LayoutNet on document…";
      els.emptyState.hidden = true;
      els.fullState.hidden = true;
      els.errorState.hidden = true;
      els.loadingState.hidden = false;
    } else {
      els.loadingState.hidden = true;
    }
  }

  function showError(msg) {
    els.errorMessage.textContent = msg;
    const needsPass = /password|encrypt/i.test(msg);
    els.passwordBox.hidden = !needsPass;
    els.errorState.hidden = false;
    if (state.result) {
      els.fullState.hidden = false;
      els.emptyState.hidden = true;
    } else {
      els.emptyState.hidden = false;
      els.fullState.hidden = true;
    }
  }

  function buildQueryParams(extra = {}) {
    const params = new URLSearchParams();
    params.set("layout", els.layoutMode.value);
    params.set("ocr", els.ocrMode.value);
    params.set("dpi", els.dpiSelect.value);
    if (els.ocrMode.value === "paddleocr-vl-1.6") {
      params.set("vl_task", els.vlTask.value);
      const vlUrlVal = els.vlUrl.value.trim();
      if (vlUrlVal) params.set("vl_url", vlUrlVal);
    }
    const pagesVal = els.pagesInput.value.trim();
    if (pagesVal) params.set("pages", pagesVal);
    for (const [k, v] of Object.entries(extra)) {
      params.set(k, v);
    }
    return params.toString();
  }

  async function executeSource(source, password) {
    state.lastSource = source;
    const engineLabel =
      els.ocrMode.value === "ocria-nano"
        ? "OCRia-nano-1"
        : els.ocrMode.value === "paddleocr-vl-1.6"
          ? `PaddleOCR-VL-1.6 (${els.vlTask.value})`
          : els.ocrMode.value === "tesseract"
            ? "Tesseract"
            : "native PDFium";

    setBusy(true, `Parsing ${source.label} with ${engineLabel}…`);

    try {
      let response;
      if (source.type === "sample") {
        const qs = buildQueryParams({ kind: source.kind });
        response = await fetch(`/api/sample?${qs}`, { method: "POST" });
      } else {
        const qs = buildQueryParams();
        const headers = {
          "X-Filename": encodeURIComponent(source.file.name || "document.pdf"),
        };
        if (password) {
          headers["X-Document-Password"] = password;
        }
        response = await fetch(`/api/parse?${qs}`, {
          method: "POST",
          headers,
          body: source.file,
        });
      }

      const data = await response.json();
      if (!response.ok) {
        setBusy(false);
        showError(data.error || "Parser returned an unexpected error.");
        return;
      }

      state.result = data;
      state.pageIndex = 0;
      state.activeBlockIndex = null;
      els.errorState.hidden = true;
      els.passwordBox.hidden = true;
      els.reparseBtn.hidden = false;
      setBusy(false);
      renderResult();
    } catch (err) {
      setBusy(false);
      showError(`Could not reach the local parser server: ${err.message}`);
    }
  }

  function setActiveBlock(index) {
    state.activeBlockIndex = index;
    const rects = els.bboxSvg.querySelectorAll(".bbox-rect");
    rects.forEach((r) => {
      r.classList.toggle("is-active", Number(r.dataset.index) === index);
    });
    const cards = els.blocksOutput.querySelectorAll(".block-item");
    cards.forEach((c) => {
      c.classList.toggle("is-active", Number(c.dataset.index) === index);
    });

    const page = state.result?.pages?.[state.pageIndex];
    const block = index != null ? page?.blocks?.[index] : null;
    if (block && block.bbox) {
      els.hoverKind.textContent = `Block ${index + 1}: ${block.kind.replace(/_/g, " ")}`;
      els.hoverCoords.textContent = `x ${block.bbox.x}  y ${block.bbox.y}  ${block.bbox.width} × ${block.bbox.height} pt`;
    } else {
      els.hoverKind.textContent = "Hover or click a box on the sheet to inspect its coordinates.";
      els.hoverCoords.textContent = "";
    }
  }

  function renderPage() {
    const res = state.result;
    if (!res || !res.pages.length) return;

    const page = res.pages[state.pageIndex];
    els.pageIndicator.textContent = `${page.page_num} / ${res.total_pages}`;
    els.prevPageBtn.disabled = state.pageIndex <= 0;
    els.nextPageBtn.disabled = state.pageIndex >= res.pages.length - 1;

    if (page.needs_ocr) {
      els.pageModeChip.textContent = `OCR (${page.reasons.join(", ") || "raster"})`;
      els.pageModeChip.classList.add("chip--accent");
    } else {
      els.pageModeChip.textContent = "Native text";
      els.pageModeChip.classList.remove("chip--accent");
    }

    if (page.screenshot) {
      els.pageImage.src = page.screenshot.data_url;
      els.pageImage.width = page.screenshot.width;
      els.pageImage.height = page.screenshot.height;
    }

    els.bboxSvg.setAttribute("viewBox", `0 0 ${page.width} ${page.height}`);
    els.bboxSvg.innerHTML = "";

    const blocks = page.blocks || [];
    blocks.forEach((b, idx) => {
      if (!b.bbox) return;
      const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      rect.setAttribute("x", String(b.bbox.x));
      rect.setAttribute("y", String(b.bbox.y));
      rect.setAttribute("width", String(Math.max(2, b.bbox.width)));
      rect.setAttribute("height", String(Math.max(2, b.bbox.height)));
      rect.dataset.index = String(idx);

      let cls = "bbox-rect";
      if (b.kind.includes("table")) cls += " bbox-rect--table";
      else if (b.kind === "heading") cls += " bbox-rect--heading";
      rect.setAttribute("class", cls);

      rect.addEventListener("mouseenter", () => setActiveBlock(idx));
      rect.addEventListener("click", () => {
        setActiveBlock(idx);
        selectTab("blocks", true);
        const target = els.blocksOutput.querySelector(`[data-index="${idx}"]`);
        if (target) target.scrollIntoView({ block: "nearest" });
      });

      els.bboxSvg.appendChild(rect);
    });

    if (blocks.length === 0) {
      els.blocksOutput.innerHTML = "<p>No classified layout blocks on this page.</p>";
    } else {
      els.blocksOutput.innerHTML = blocks
        .map((b, idx) => {
          const coords = b.bbox
            ? `${b.bbox.x}, ${b.bbox.y} (${b.bbox.width} × ${b.bbox.height} pt)`
            : "no bbox";
          let summary = "";
          if (b.rows && b.rows.length) {
            const firstRow = b.rows[0].map((c) => c.text).join(" | ");
            summary = `Table (${b.rows.length} rows): ${escapeHtml(firstRow)}`;
          } else if (b.header && b.header.length) {
            summary = `Table: ${escapeHtml(b.header.map((c) => c.text).join(" | "))}`;
          } else if (b.text) {
            summary = escapeHtml(b.text);
          } else if (b.lines) {
            summary = escapeHtml(b.lines.join(" "));
          }
          return `<div class="block-item" data-index="${idx}" tabindex="0">
            <div class="block-item__meta">
              <span class="block-item__kind">${escapeHtml(b.kind.replace(/_/g, " "))}</span>
              <span class="block-item__coords">${escapeHtml(coords)}</span>
            </div>
            <div class="block-item__text">${summary || " Geometric rule or figure"}</div>
          </div>`;
        })
        .join("");

      els.blocksOutput.querySelectorAll(".block-item").forEach((el) => {
        const idx = Number(el.dataset.index);
        el.addEventListener("mouseenter", () => setActiveBlock(idx));
        el.addEventListener("focus", () => setActiveBlock(idx));
        el.addEventListener("click", () => setActiveBlock(idx));
      });
    }

    setActiveBlock(null);
  }

  function renderResult() {
    const res = state.result;
    if (!res) return;

    els.emptyState.hidden = true;
    els.fullState.hidden = false;

    els.docFilename.textContent = res.filename;
    els.docOcrChip.textContent =
      res.ocr_mode === "ocria-nano"
        ? `OCRia-nano-1 (${res.dpi} DPI)`
        : res.ocr_mode === "paddleocr-vl-1.6"
          ? `PaddleOCR-VL-1.6 (${res.vl_task || "ocr"}, ${res.dpi} DPI)`
          : res.ocr_mode === "tesseract"
            ? `Tesseract (${res.dpi} DPI)`
            : "Native text only";

    if (res.applied_layout === "legal-id") {
      els.docLayoutChip.textContent = "Peraturan RI layout";
      els.docLayoutChip.classList.add("chip--accent");
    } else if (res.applied_layout && res.applied_layout.startsWith("paddleocr-vl:")) {
      els.docLayoutChip.textContent = `VLM ${res.applied_layout.split(":")[1]}`;
      els.docLayoutChip.classList.add("chip--accent");
    } else {
      els.docLayoutChip.textContent = "Standard LayoutNet";
      els.docLayoutChip.classList.remove("chip--accent");
    }

    els.statPages.textContent = `${res.parsed_pages} / ${res.total_pages}`;
    els.statOcrPages.textContent = String(res.ocr_pages);
    els.statBlocks.textContent = String(res.total_blocks);
    els.statItems.textContent = String(res.total_items);
    els.statTime.textContent = `${res.elapsed_ms} ms`;

    els.renderedOutput.innerHTML = renderMarkdownToHtml(res.markdown);
    els.markdownOutput.textContent = res.markdown || "";
    els.textOutput.textContent = res.text || "";

    const jsonForExport = {
      filename: res.filename,
      ocr_mode: res.ocr_mode,
      dpi: res.dpi,
      elapsed_ms: res.elapsed_ms,
      total_pages: res.total_pages,
      markdown: res.markdown,
      pages: res.pages.map((p) => ({
        page_num: p.page_num,
        width: p.width,
        height: p.height,
        needs_ocr: p.needs_ocr,
        reasons: p.reasons,
        blocks: p.blocks,
        text_items: p.text_items,
      })),
    };
    els.jsonOutput.textContent = JSON.stringify(jsonForExport, null, 2);

    renderPage();
  }

  function selectTab(tabName, pushUrl = true) {
    const valid = VALID_TABS.includes(tabName) ? tabName : "rendered";
    state.activeTab = valid;

    els.tabs.forEach((btn) => {
      const active = btn.dataset.tab === valid;
      btn.setAttribute("aria-selected", active ? "true" : "false");
      btn.tabIndex = active ? 0 : -1;
      const panelId = btn.getAttribute("aria-controls");
      const panel = document.getElementById(panelId);
      if (panel) panel.hidden = !active;
    });

    if (pushUrl) {
      const url = new URL(window.location.href);
      url.searchParams.set("tab", valid);
      window.history.replaceState(null, "", url.toString());
    }
  }

  function getActiveExportPayload() {
    if (!state.result) return { content: "", ext: "txt", mime: "text/plain" };
    if (state.activeTab === "json" || state.activeTab === "blocks") {
      return {
        content: els.jsonOutput.textContent,
        ext: "json",
        mime: "application/json",
      };
    }
    if (state.activeTab === "text") {
      return {
        content: state.result.text || "",
        ext: "txt",
        mime: "text/plain",
      };
    }
    return {
      content: state.result.markdown || "",
      ext: "md",
      mime: "text/markdown",
    };
  }

  els.tabs.forEach((btn, idx) => {
    btn.addEventListener("click", () => selectTab(btn.dataset.tab, true));
    btn.addEventListener("keydown", (e) => {
      let nextIdx = null;
      if (e.key === "ArrowRight") nextIdx = (idx + 1) % els.tabs.length;
      else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + els.tabs.length) % els.tabs.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = els.tabs.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        els.tabs[nextIdx].focus();
        selectTab(els.tabs[nextIdx].dataset.tab, true);
      }
    });
  });

  els.fileInput.addEventListener("change", () => {
    const file = els.fileInput.files?.[0];
    if (!file) return;
    executeSource({ type: "file", file, label: file.name });
    els.fileInput.value = "";
  });

  els.chooseEmptyBtn.addEventListener("click", () => {
    els.fileInput.click();
  });

  els.samplePeraturanBtn.addEventListener("click", () => {
    executeSource({ type: "sample", kind: "peraturan", label: "peraturan-perpusnas-sample.pdf" });
  });

  els.sampleScanBtn.addEventListener("click", () => {
    executeSource({ type: "sample", kind: "scan", label: "harbour-ledger-scan.png" });
  });

  els.samplePdfBtn.addEventListener("click", () => {
    executeSource({ type: "sample", kind: "pdf", label: "harbour-ledger-sample.pdf" });
  });

  els.reparseBtn.addEventListener("click", () => {
    if (state.lastSource && !state.busy) {
      executeSource(state.lastSource);
    }
  });

  els.layoutMode.addEventListener("change", () => {
    if (state.lastSource && !state.busy) executeSource(state.lastSource);
  });

  els.ocrMode.addEventListener("change", () => {
    syncVlControls();
    if (els.ocrMode.value === "ocria-nano") els.dpiSelect.value = "250";
    else if (els.ocrMode.value === "paddleocr-vl-1.6") els.dpiSelect.value = "150";
    else if (els.ocrMode.value === "tesseract") els.dpiSelect.value = "150";
    if (state.lastSource && !state.busy) executeSource(state.lastSource);
  });

  els.vlTask.addEventListener("change", () => {
    if (state.lastSource && !state.busy && els.ocrMode.value === "paddleocr-vl-1.6") {
      executeSource(state.lastSource);
    }
  });

  els.vlUrl.addEventListener("change", () => {
    try {
      window.localStorage.setItem("paddleocr_vl_url", els.vlUrl.value.trim());
    } catch {}
    if (state.lastSource && !state.busy && els.ocrMode.value === "paddleocr-vl-1.6") {
      executeSource(state.lastSource);
    }
  });

  els.dpiSelect.addEventListener("change", () => {
    if (state.lastSource && !state.busy) executeSource(state.lastSource);
  });

  els.controlsForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    if (state.lastSource && !state.busy) executeSource(state.lastSource);
  });

  document.getElementById("controls-form").addEventListener("submit", (e) => {
    e.preventDefault();
    if (state.lastSource && !state.busy) executeSource(state.lastSource);
  });

  els.unlockBtn.addEventListener("click", () => {
    const pw = els.pdfPassword.value;
    if (state.lastSource && pw) {
      executeSource(state.lastSource, pw);
    }
  });

  els.dismissErrorBtn.addEventListener("click", () => {
    els.errorState.hidden = true;
  });

  els.prevPageBtn.addEventListener("click", () => {
    if (state.pageIndex > 0) {
      state.pageIndex -= 1;
      renderPage();
    }
  });

  els.nextPageBtn.addEventListener("click", () => {
    if (state.result && state.pageIndex < state.result.pages.length - 1) {
      state.pageIndex += 1;
      renderPage();
    }
  });

  els.overlayToggle.addEventListener("change", () => {
    els.bboxSvg.classList.toggle("is-hidden", !els.overlayToggle.checked);
  });

  els.copyBtn.addEventListener("click", async () => {
    const { content } = getActiveExportPayload();
    try {
      await navigator.clipboard.writeText(content);
      els.copyStatus.textContent = "Copied";
      window.setTimeout(() => {
        els.copyStatus.textContent = "";
      }, 2000);
    } catch {
      els.copyStatus.textContent = "Copy failed";
    }
  });

  els.downloadBtn.addEventListener("click", () => {
    if (!state.result) return;
    const { content, ext, mime } = getActiveExportPayload();
    const stem = state.result.filename.replace(/\.[^.]+$/, "") || "parsed";
    const blob = new Blob([content], { type: `${mime};charset=utf-8` });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${stem}.${ext}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });

  ["dragenter", "dragover"].forEach((evt) => {
    window.addEventListener(evt, (e) => {
      e.preventDefault();
      if (!state.busy) els.main.classList.add("is-dragover");
    });
  });

  ["dragleave", "drop"].forEach((evt) => {
    window.addEventListener(evt, (e) => {
      e.preventDefault();
      if (evt === "drop" || e.relatedTarget === null) {
        els.main.classList.remove("is-dragover");
      }
    });
  });

  window.addEventListener("drop", (e) => {
    const file = e.dataTransfer?.files?.[0];
    if (file && !state.busy) {
      executeSource({ type: "file", file, label: file.name });
    }
  });

  window.addEventListener("paste", (e) => {
    if (
      document.activeElement === els.pagesInput ||
      document.activeElement === els.pdfPassword ||
      document.activeElement === els.vlUrl
    ) {
      return;
    }
    const items = Array.from(e.clipboardData?.items || []);
    const fileItem = items.find((it) => it.kind === "file");
    if (fileItem && !state.busy) {
      const file = fileItem.getAsFile();
      if (file) {
        const ext = file.type.split("/")[1] || "png";
        const named = new File([file], file.name || `clipboard-paste.${ext}`, { type: file.type });
        executeSource({ type: "file", file: named, label: named.name });
      }
    }
  });

  const initialTab = new URLSearchParams(window.location.search).get("tab");
  if (initialTab && VALID_TABS.includes(initialTab)) {
    selectTab(initialTab, false);
  }

  try {
    const savedVlUrl = window.localStorage.getItem("paddleocr_vl_url");
    if (savedVlUrl) els.vlUrl.value = savedVlUrl;
  } catch {}
  syncVlControls();

  fetch("/api/status")
    .then((r) => r.json())
    .then((d) => {
      const ocria = (d.models || []).find((m) => m.name === "ocria-nano");
      const vl = d.paddleocr_vl || {};
      const parts = [];
      if (ocria && ocria.complete) {
        parts.push(`OCRia-nano-1 v${ocria.version}`);
      } else {
        parts.push("Tesseract");
      }
      if (vl.ready) {
        parts.push(
          vl.mode === "server"
            ? `PaddleOCR-VL-1.6 (${vl.active_server})`
            : "PaddleOCR-VL-1.6 (local)"
        );
      }
      els.modelStatus.textContent = `${parts.join(" · ")} ready`;

      if (els.paddleVlSpec) {
        if (vl.mode === "server") {
          els.paddleVlSpec.textContent = `Server ready at ${vl.active_server}`;
          if (!els.vlUrl.value) els.vlUrl.placeholder = vl.active_server;
        } else if (vl.mode === "local") {
          els.paddleVlSpec.textContent = `Local transformers ${vl.transformers_version || ""}`.trim();
        } else {
          els.paddleVlSpec.textContent = "Server URL (LM Studio / vLLM) or uv sync --extra paddleocr-vl";
        }
      }
    })
    .catch(() => {});
})();
