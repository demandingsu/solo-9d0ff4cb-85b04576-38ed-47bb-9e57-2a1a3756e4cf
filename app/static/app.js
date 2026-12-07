/* 识字拼音课文工作台前端增强：
 * - 词表录入：按字数动态生成逐字读音框，多组读音
 * - 注音区分页：每页至多 PAGE_SIZE 个注音字格，DOM 中只留当前页；
 *   标点/换行随原文 token 原样渲染；取页失败时留在原页、保留已点字位并可重试
 * - 课文点选：指定模式下选择同一段内的字位区间，支持先点首字再翻页点尾字
 * - 模态框：为片段选择词/读音，支持新建与对失效选择的重选
 * - 删除确认、首页示例填充
 * 所有写操作仍是原生表单 POST（PRG），JS 只负责采集与交互。
 */
(function () {
  "use strict";

  const HAN_RANGE = /[㐀-䶿一-鿿豈-﫿]/;
  const hanCount = (s) => Array.from(s || "").filter((c) => HAN_RANGE.test(c)).length;

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      Object.entries(attrs).forEach(([k, v]) => {
        if (k === "class") node.className = v;
        else if (k === "text") node.textContent = v;
        else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
        else node.setAttribute(k, v);
      });
    }
    (children || []).forEach((c) => node.appendChild(c));
    return node;
  }

  // 部分旧环境/测试 DOM 无 scrollIntoView，做防御性封装
  function scrollTo(node, block) {
    if (node && typeof node.scrollIntoView === "function") {
      node.scrollIntoView({ behavior: "smooth", block: block || "center" });
    }
  }

  function showInlineError(form, message) {
    let box = form.querySelector(".js-form-error");
    if (!box) {
      box = el("div", { class: "flash flash-error js-form-error", role: "alert" });
      form.prepend(box);
    }
    box.textContent = message;
    box.hidden = false;
    scrollTo(box, "center");
  }

  /* ---------------- 删除确认（所有 data-confirm 表单） ---------------- */
  document.addEventListener("submit", (event) => {
    const form = event.target.closest("form[data-confirm]");
    if (form && !window.confirm(form.dataset.confirm || "确定执行该操作吗？")) {
      event.preventDefault();
    }
  });

  /* ---------------- 首页：填入示例内容 ---------------- */
  document.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-fill-example]");
    if (!btn) return;
    const card = btn.closest(".card") || document;
    const title = card.querySelector('input[name="title"]');
    const content = card.querySelector('textarea[name="content"]');
    if (title && !title.value.trim()) title.value = "示例课：明天我们学习汉字";
    if (content) {
      content.value = "明天我们学习汉字。";
      content.focus();
    }
  });

  /* ---------------- 词表：动态逐字读音组 ---------------- */
  const wordForm = document.getElementById("word-form");
  if (wordForm) {
    const wordInput = document.getElementById("word-input");
    const groupsBox = document.getElementById("reading-groups");
    const addGroupBtn = document.getElementById("add-group-btn");
    const jsonHidden = document.getElementById("readings-json");

    function buildGroup(groupEl, n, values) {
      const charsBox = groupEl.querySelector(".group-chars");
      charsBox.innerHTML = "";
      for (let i = 0; i < n; i += 1) {
        const input = el("input", {
          type: "text",
          class: "group-reading-input",
          maxlength: "24",
          autocomplete: "off",
          placeholder: `第${i + 1}字读音`,
          "aria-label": `第 ${i + 1} 个字的读音`,
        });
        if (values && values[i] != null) input.value = values[i];
        const charLabel = el("span", { class: "group-char-hz", text: "" });
        const wrap = el("label", { class: "group-char" }, [charLabel, input]);
        // 字标签由词面按位置给出
        charLabel.textContent = Array.from(wordInput.value.trim())[i] || "";
        charsBox.appendChild(wrap);
      }
    }

    function refreshGroups() {
      const n = hanCount(wordInput.value);
      const groups = Array.from(groupsBox.querySelectorAll(".reading-group"));
      if (groups.length === 0) {
        groupsBox.appendChild(createGroup(n, []));
        return;
      }
      groups.forEach((g) => {
        const oldValues = Array.from(g.querySelectorAll(".group-reading-input")).map((i) => i.value);
        buildGroup(g, n, oldValues);
        g.querySelector(".group-index").textContent = `读音组 ${groups.indexOf(g) + 1}`;
      });
      addGroupBtn.disabled = n === 0;
      addGroupBtn.textContent = n === 0 ? "先输入词语，再填写逐字读音" : "＋ 添加一组读音";
    }

    function createGroup(n, values) {
      const group = el("div", { class: "reading-group" });
      const head = el("div", { class: "reading-group-head" });
      const idx = el("span", { class: "group-index", text: "读音组 1" });
      const del = el("button", {
        type: "button",
        class: "btn btn-tiny btn-danger js-remove-group",
        text: "删除该组",
      });
      del.addEventListener("click", () => {
        group.remove();
        renumberGroups();
      });
      head.appendChild(idx);
      head.appendChild(del);
      const charsBox = el("div", { class: "group-chars" });
      group.appendChild(head);
      group.appendChild(charsBox);
      buildGroup(group, n, values);
      return group;
    }

    function renumberGroups() {
      const groups = Array.from(groupsBox.querySelectorAll(".reading-group"));
      groups.forEach((g, i) => {
        g.querySelector(".group-index").textContent = `读音组 ${i + 1}`;
        g.querySelector(".js-remove-group").style.visibility = groups.length > 1 ? "visible" : "hidden";
      });
    }

    wordInput.addEventListener("input", refreshGroups);
    addGroupBtn.addEventListener("click", () => {
      const n = hanCount(wordInput.value);
      if (n === 0) {
        showInlineError(wordForm, "请先输入由汉字组成的词语。");
        wordInput.focus();
        return;
      }
      groupsBox.appendChild(createGroup(n, []));
      renumberGroups();
      const lastInputs = groupsBox.querySelectorAll(".reading-group:last-child .group-reading-input");
      if (lastInputs.length) lastInputs[0].focus();
    });

    wordForm.addEventListener("submit", (event) => {
      const word = wordInput.value.trim();
      const n = hanCount(word);
      const groupEls = Array.from(groupsBox.querySelectorAll(".reading-group"));
      const collected = [];
      for (const g of groupEls) {
        const inputs = Array.from(g.querySelectorAll(".group-reading-input"));
        const vals = inputs.map((i) => i.value.trim());
        if (vals.length !== n) {
          showInlineError(wordForm, `词语「${word}」有 ${n} 个汉字，但有一组读音的输入框数量不对。`);
          event.preventDefault();
          return;
        }
        if (vals.some((v) => !v)) {
          showInlineError(wordForm, `请把「${word}」每个字的读音都填完整（每组 ${n} 个音节）。`);
          event.preventDefault();
          return;
        }
        collected.push(vals);
      }
      if (collected.length === 0) {
        const bulk = wordForm.querySelector('textarea[name="readings_text"]');
        if (!bulk || !bulk.value.trim()) {
          showInlineError(wordForm, "请至少填写一组逐字读音。");
          event.preventDefault();
          return;
        }
        return; // 交给原生批量文本域提交
      }
      jsonHidden.value = JSON.stringify(collected);
    });

    refreshGroups();
    renumberGroups();
  }

  /* ---------------- 已有词：追加读音组的逐字表单 ---------------- */
  document.querySelectorAll("form.per-char-form").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const inputs = Array.from(form.querySelectorAll(".per-char-input"));
      const join = form.querySelector(".per-char-join");
      const values = inputs.map((i) => i.value.trim());
      if (values.some((v) => !v)) {
        showInlineError(form, "请为每个字填写读音。");
        event.preventDefault();
        return;
      }
      join.value = values.join(" ");
    });
  });

  /* ---------------- 注音区分页 + 指定模式 + 模态框 ---------------- */
  const sheet = document.getElementById("text-sheet");
  const modal = document.getElementById("pick-modal");
  if (sheet && modal) {
    const workbench = document.querySelector(".workbench");
    const textId = workbench?.dataset.textId || "";
    const bootstrapNode = document.getElementById("lesson-bootstrap");
    const boot = bootstrapNode ? JSON.parse(bootstrapNode.textContent) : { words: [], selections: [] };
    const PAGE_SIZE = Number(boot.page_size || sheet.dataset.pageSize || 100);

    const sheetUrl = (page) => `/api/texts/${textId}/sheet?page=${page}`;
    const storageKey = `pinyin-sheet-page:${textId}`;
    // 全文汉字数组（按全文字位），翻页后 DOM 里没有的字也能拼出选区文字
    const allHan = Array.from(boot.content || "").filter((c) => HAN_RANGE.test(c));

    const pageStatus = document.getElementById("page-status");
    const pickCrossNote = document.getElementById("pick-cross-note");

    /* ---------- DOM 构建：把服务端 token 重建为字格/原文节点 ---------- */
    function buildHanCell(t) {
      const cell = el("button", {
        type: "button",
        class: t.cls || "han-cell",
        id: `han-${t.hi}`,
        "data-hi": String(t.hi),
        "data-run": String(t.run == null ? -1 : t.run),
        "data-ch": t.ch,
        title: t.title || "",
      }, [
        el("span", { class: "py", text: t.py || "" }),
        el("span", { class: "hz", text: t.ch }),
      ]);
      return cell;
    }

    function renderTokens(tokens) {
      sheet.innerHTML = "";
      tokens.forEach((t) => {
        if (t.kind === "han") {
          sheet.appendChild(buildHanCell(t));
        } else {
          // textContent 赋值可原样保留标点、空格与换行（配合 white-space: pre-wrap）
          sheet.appendChild(el("span", { class: "raw-ch", text: t.ch }));
        }
      });
    }

    function setStatus(message, isError) {
      if (!message) {
        pageStatus.hidden = true;
        pageStatus.textContent = "";
        pageStatus.classList.remove("is-error");
        return;
      }
      pageStatus.hidden = false;
      pageStatus.textContent = message;
      pageStatus.classList.toggle("is-error", !!isError);
    }

    /* ---------- 分页状态 ---------- */
    let currentPage = Number((document.querySelector(".pager-current") || {}).textContent || 1);
    let totalPages = Number(sheet.dataset.totalPages || 1);
    let requestSeq = 0;

    function updatePagers(payload) {
      currentPage = payload.page;
      totalPages = payload.total_pages;
      document.querySelectorAll(".pager").forEach((pager) => {
        pager.querySelectorAll(".pager-current").forEach((n) => { n.textContent = String(currentPage); });
        pager.querySelectorAll(".pager-link").forEach((link) => {
          // 用链接文本语义决定目标页，避免上一轮 data-page 被改写后失真
          const label = link.textContent;
          let target;
          if (label.includes("首页")) target = 1;
          else if (label.includes("末页")) target = totalPages;
          else if (label.includes("上一页")) target = Math.max(1, currentPage - 1);
          else if (label.includes("下一页")) target = Math.min(totalPages, currentPage + 1);
          else target = Number(link.dataset.page) || currentPage;
          const disabled = target === currentPage;
          link.classList.toggle("is-disabled", disabled);
          if (disabled) {
            link.setAttribute("aria-disabled", "true");
            link.tabIndex = -1;
          } else {
            link.removeAttribute("aria-disabled");
            link.tabIndex = 0;
          }
          link.dataset.page = String(target);
          link.href = `/texts/${textId}?page=${target}`;
        });
        const rangeNode = pager.querySelector(".pager-range");
        if (rangeNode) {
          rangeNode.textContent = payload.han_on_page
            ? `本页字位 ${payload.han_start + 1}–${payload.han_end}（共 ${payload.han_count} 个汉字，每页至多 ${payload.page_size} 格）`
            : `本页无字格（共 ${payload.han_count} 个汉字，每页至多 ${payload.page_size} 格）`;
        }
      });
    }

    /* ---------- 取页：失败留在原页、已点字位照留、可重试 ---------- */
    function loadPage(page, afterLoad) {
      const wanted = Math.max(1, Math.min(Number(page) || 1, totalPages || 1));
      const seq = ++requestSeq;
      return fetch(sheetUrl(wanted), { headers: { Accept: "application/json" } })
        .then((resp) => {
          if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
          return resp.json();
        })
        .then((data) => {
          if (!data || data.ok !== true) throw new Error("bad payload");
          if (seq !== requestSeq) return; // 已有更新的翻页请求，丢弃过期响应
          renderTokens(data.tokens);
          updatePagers(data);
          // 重建 DOM 后按全文字位重新应用选区高亮，往回翻也能看到原处选区
          paintRange();
          try { sessionStorage.setItem(storageKey, String(data.page)); } catch (_e) { /* 隐私模式等忽略 */ }
          setStatus("");
          if (typeof afterLoad === "function") afterLoad(data);
        })
        .catch((err) => {
          if (seq !== requestSeq) return;
          // 目标页没加载出来：DOM、当前页与已点字位全部保持不动
          setStatus(`第 ${wanted} 页没有加载出来（${err && err.message ? err.message : "网络错误"}），仍停在第 ${currentPage} 页，已点的字位保留，可再试一次。`, true);
        });
    }

    /* ---------- 分页条点击（无 JS 时退化为普通链接整页刷新） ---------- */
    document.querySelectorAll(".pager-link").forEach((link) => {
      link.addEventListener("click", (event) => {
        event.preventDefault();
        const target = Number(link.dataset.page);
        if (!Number.isFinite(target) || target === currentPage
            || link.getAttribute("aria-disabled") === "true") return;
        setStatus(`正在加载第 ${target} 页…`);
        loadPage(target, () => {
          scrollTo(sheet, "start");
        });
      });
    });

    /* ---------- 按全文字位跳到所在页（阻断项/指定卡片定位） ---------- */
    function gotoHi(hi, then) {
      const targetPage = Math.floor(Number(hi) / PAGE_SIZE) + 1;
      if (targetPage === currentPage) {
        const node = document.getElementById(`han-${hi}`);
        if (node) scrollTo(node, "center");
        if (typeof then === "function") then();
        return;
      }
      setStatus(`正在加载第 ${targetPage} 页…`);
      loadPage(targetPage, () => {
        const node = document.getElementById(`han-${hi}`);
        if (node) {
          scrollTo(node, "center");
          node.classList.add("flash-anchor");
          window.setTimeout(() => node.classList.remove("flash-anchor"), 1600);
        }
        if (typeof then === "function") then();
      });
    }

    document.addEventListener("click", (event) => {
      const gotoLink = event.target.closest(".js-goto-hi");
      if (!gotoLink || !document.body.contains(sheet)) return;
      event.preventDefault();
      gotoHi(Number(gotoLink.dataset.hi));
    });

    /* ---------- 指定模式 + 模态框 ---------- */
    const toggleBtn = document.getElementById("pick-toggle");
    const pickHint = document.getElementById("pick-hint");
    const pickBar = document.getElementById("pick-bar");
    const rangeText = document.getElementById("pick-range-text");
    const openBtn = document.getElementById("pick-open");
    const resetBtn = document.getElementById("pick-reset");
    const exitBtn = document.getElementById("pick-exit");

    const form = document.getElementById("pick-form");
    const startInput = document.getElementById("pick-start");
    const endInput = document.getElementById("pick-end");
    const spanTextNode = document.getElementById("pick-span-text");
    const wordSelect = document.getElementById("pick-word");
    const readingSelect = document.getElementById("pick-reading");
    const warningBox = document.getElementById("pick-warning");
    const cancelModalBtn = document.getElementById("pick-cancel-modal");

    let picking = false;
    let firstHi = null;
    let lastHi = null;
    let firstRun = null;
    let modalContext = null; // {mode:'create'|'edit', sid?:number}

    const cellByHi = (hi) => document.getElementById(`han-${hi}`);

    function currentRange() {
      if (firstHi === null || lastHi === null) return null;
      const lo = Math.min(firstHi, lastHi);
      const hi = Math.max(firstHi, lastHi) + 1;
      return { start: lo, end: hi };
    }

    // 选区文字按全文字位取（跨页时部分字格不在 DOM 里也能正确显示）
    function rangeLabel(start, end) {
      return allHan.slice(start, end).join("") || "?";
    }

    function updateCrossNote() {
      if (!pickCrossNote) return;
      if (!picking || firstHi === null) {
        pickCrossNote.hidden = true;
        return;
      }
      // 提示翻页继续点尾字：已离开首字所在页、选区已跨页，或首字恰为本页末格
      const firstPage = Math.floor(firstHi / PAGE_SIZE);
      const curPageIdx = currentPage - 1;
      const range = currentRange();
      const lastHiNow = range ? range.end - 1 : firstHi;
      const atPageEnd = firstHi % PAGE_SIZE === PAGE_SIZE - 1;
      const cross = firstPage !== curPageIdx
        || Math.floor(lastHiNow / PAGE_SIZE) !== firstPage
        || (curPageIdx === firstPage && atPageEnd);
      pickCrossNote.hidden = !cross;
    }

    function paintRange() {
      sheet.querySelectorAll(".han-cell.pick-range").forEach((c) => c.classList.remove("pick-range"));
      const range = currentRange();
      if (!range) {
        rangeText.textContent = "";
        openBtn.disabled = true;
        updateCrossNote();
        return;
      }
      for (let hi = range.start; hi < range.end; hi += 1) {
        cellByHi(hi)?.classList.add("pick-range");
      }
      rangeText.textContent = `「${rangeLabel(range.start, range.end)}」（全文字位 ${range.start + 1}–${range.end}）`;
      openBtn.disabled = false;
      updateCrossNote();
    }

    function setPicking(on) {
      picking = on;
      sheet.classList.toggle("picking", on);
      toggleBtn.setAttribute("aria-pressed", String(on));
      toggleBtn.textContent = on ? "✓ 退出指定模式" : "✎ 指定某处用词/读音";
      pickHint.hidden = on ? true : false;
      pickBar.hidden = !on;
      if (!on) {
        firstHi = lastHi = firstRun = null;
        if (pickCrossNote) pickCrossNote.hidden = true;
        paintRange();
      }
    }

    toggleBtn.addEventListener("click", () => setPicking(!picking));
    resetBtn.addEventListener("click", () => {
      firstHi = lastHi = firstRun = null;
      paintRange();
    });
    exitBtn.addEventListener("click", () => setPicking(false));

    sheet.addEventListener("click", (event) => {
      if (!picking) return;
      const cell = event.target.closest(".han-cell");
      if (!cell || !sheet.contains(cell)) return;
      const hi = Number(cell.dataset.hi);
      const run = Number(cell.dataset.run);
      if (firstHi === null || run !== firstRun) {
        // 翻页后若落在另一段连续汉字上，按新首字重新开始；同一段则视为尾字
        if (firstHi !== null && run !== firstRun) {
          setStatus("该字与首字不在同一段连续汉字内（中间有标点或换行），已把它作为新的首字。", false);
        }
        firstHi = hi;
        lastHi = hi;
        firstRun = run;
      } else {
        lastHi = hi;
      }
      paintRange();
    });

    function setWarning(msg) {
      if (msg) {
        warningBox.textContent = msg;
        warningBox.hidden = false;
      } else {
        warningBox.hidden = true;
        warningBox.textContent = "";
      }
    }

    function fillReadingOptions(wordId, preferredReadingId, hadSnapshot) {
      readingSelect.innerHTML = "";
      const word = boot.words.find((w) => w.id === Number(wordId));
      if (!word) {
        readingSelect.appendChild(el("option", { value: "", text: "（请先选择用词）" }));
        return;
      }
      word.readings.forEach((r, idx) => {
        const opt = el("option", {
          value: String(r.id),
          text: `第${idx + 1}组：${r.pinyin.join(" ")}`,
        });
        readingSelect.appendChild(opt);
      });
      const wordOnly = el("option", { value: "", text: "仅指定用词（不固定读音）" });
      readingSelect.appendChild(wordOnly);

      if (preferredReadingId != null && word.readings.some((r) => r.id === Number(preferredReadingId))) {
        readingSelect.value = String(preferredReadingId);
      } else if (hadSnapshot) {
        // 原读音已删除：提示并默认第一组（没有则落到仅用词）
        setWarning("原来选择的读音组已不在词表中，请重新选择一组读音，或选择「仅指定用词」。");
        readingSelect.value = word.readings.length ? String(word.readings[0].id) : "";
      } else {
        readingSelect.value = word.readings.length ? String(word.readings[0].id) : "";
      }
    }

    function openModal(ctx) {
      modalContext = ctx;
      form.action = ctx.mode === "create"
        ? `/texts/${textId}/selections`
        : `/selections/${ctx.sid}/update`;
      startInput.value = String(ctx.start);
      endInput.value = String(ctx.end);
      const slice = rangeLabel(ctx.start, ctx.end);
      spanTextNode.textContent = `「${slice}」`;
      setWarning("");

      wordSelect.innerHTML = "";
      const candidates = boot.words.filter((w) => w.text === slice);
      if (candidates.length === 0) {
        const opt = el("option", { value: "", text: `词表中没有与「${slice}」同字的词` });
        wordSelect.appendChild(opt);
        wordSelect.disabled = true;
        readingSelect.innerHTML = "";
        readingSelect.appendChild(el("option", { value: "", text: "—" }));
        setWarning(`请先在左侧词表添加词「${slice}」并填写至少一组逐字读音，然后再指定；也可以关闭本框后取消已有指定。`);
      } else {
        wordSelect.disabled = false;
        candidates.forEach((w) => {
          wordSelect.appendChild(el("option", {
            value: String(w.id),
            text: `${w.text}（${w.readings.length} 组读音）`,
          }));
        });
        let preWord = ctx.wordId != null ? Number(ctx.wordId) : candidates[0].id;
        if (!candidates.some((w) => w.id === preWord)) preWord = candidates[0].id;
        wordSelect.value = String(preWord);
        fillReadingOptions(wordSelect.value, ctx.readingId, ctx.hadReadingSnapshot);
        if (ctx.wordMissing) {
          setWarning(`原选用词已从词表删除；若你已重新添加「${slice}」，请在上面选择新词，否则请取消该指定。`);
        }
      }
      modal.hidden = false;
      wordSelect.focus();
    }

    function closeModal() {
      modal.hidden = true;
      modalContext = null;
    }

    openBtn.addEventListener("click", () => {
      const range = currentRange();
      if (!range) return;
      openModal({ mode: "create", start: range.start, end: range.end });
    });

    function openReselect(sid) {
      const sel = boot.selections.find((s) => s.id === sid);
      if (!sel) return;
      openModal({
        mode: "edit",
        sid,
        start: sel.han_start,
        end: sel.han_end,
        wordId: sel.word_id,
        readingId: sel.reading_id,
        hadReadingSnapshot: sel.issue_kind === "reading_deleted",
        wordMissing: sel.issue_kind === "word_deleted" || sel.word_id == null,
      });
    }

    // 重选：若锚点不在当前页，先翻页（全文字位不变）再弹模态框
    document.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-reselect]");
      if (!btn) return;
      const sid = Number(btn.dataset.reselect);
      const sel = boot.selections.find((s) => s.id === sid);
      if (!sel) return;
      gotoHi(sel.han_start, () => openReselect(sid));
    });

    wordSelect.addEventListener("change", () => {
      setWarning("");
      fillReadingOptions(wordSelect.value, null, false);
    });

    cancelModalBtn.addEventListener("click", closeModal);
    modal.addEventListener("click", (event) => {
      if (event.target === modal) closeModal();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !modal.hidden) closeModal();
    });

    form.addEventListener("submit", (event) => {
      if (wordSelect.disabled || !wordSelect.value) {
        event.preventDefault();
        setWarning("请先选择一个与片段同字的词；若词表中没有，请先添加词表。");
      }
    });

    /* ---------- 初始进入：恢复上次页码 / 定位锚点 / 重选回弹 ---------- */
    function initialNavigation() {
      const params = new URLSearchParams(window.location.search);
      const hashHi = window.location.hash.startsWith("#han-")
        ? Number(window.location.hash.slice(5))
        : null;
      const reselectId = params.get("reselect") ? Number(params.get("reselect")) : null;

      let targetHi = null;
      if (Number.isFinite(hashHi)) targetHi = hashHi;
      else if (Number.isFinite(reselectId)) {
        const sel = boot.selections.find((s) => s.id === reselectId);
        if (sel) targetHi = sel.han_start;
      }

      if (targetHi !== null) {
        gotoHi(targetHi, () => {
          if (Number.isFinite(reselectId)) openReselect(reselectId);
        });
        return;
      }
      let saved = null;
      try { saved = Number(sessionStorage.getItem(storageKey)); } catch (_e) { /* 忽略 */ }
      if (Number.isFinite(saved) && saved >= 1 && saved <= totalPages && saved !== currentPage) {
        loadPage(saved);
      }
    }

    initialNavigation();
  }
})();
