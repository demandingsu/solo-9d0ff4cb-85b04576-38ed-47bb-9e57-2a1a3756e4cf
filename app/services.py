"""数据装载与分析编排：把 SQLite 行组装成引擎需要的结构。"""

from __future__ import annotations

import json
from typing import Any

from .engine import (
    PAGE_SIZE_DEFAULT,
    analyze,
    build_tokens,
    han_units,
    paginate_tokens,
)


def load_lesson(db, text_id: int) -> dict[str, Any] | None:
    text_row = db.execute("SELECT * FROM texts WHERE id = ?", (text_id,)).fetchone()
    if text_row is None:
        return None

    word_rows = db.execute(
        "SELECT * FROM words WHERE text_id = ? ORDER BY id", (text_id,)
    ).fetchall()

    words: list[dict[str, Any]] = []
    for w in word_rows:
        reading_rows = db.execute(
            "SELECT * FROM readings WHERE word_id = ? ORDER BY id", (w["id"],)
        ).fetchall()
        readings = [
            {"id": r["id"], "pinyin": json.loads(r["pinyin_json"])} for r in reading_rows
        ]
        words.append({"id": w["id"], "text": w["word"], "readings": readings})

    sel_rows = db.execute(
        "SELECT * FROM manual_selections WHERE text_id = ? ORDER BY han_start, id",
        (text_id,),
    ).fetchall()

    selections: list[dict[str, Any]] = []
    for s in sel_rows:
        word = next((w for w in words if w["id"] == s["word_id"]), None)
        reading = None
        if s["reading_id"] is not None and word is not None:
            reading = next((r for r in word["readings"] if r["id"] == s["reading_id"]), None)
        selection = dict(s)
        selection["reading_snapshot"] = (
            json.loads(s["reading_snapshot"]) if s["reading_snapshot"] else None
        )
        selection["word"] = word
        selection["reading"] = reading
        selections.append(selection)

    return {"text": dict(text_row), "words": words, "selections": selections}


def analyze_lesson(lesson: dict[str, Any]) -> dict[str, Any]:
    return analyze(lesson["text"]["content"], lesson["words"], lesson["selections"])


def lesson_tokens(lesson: dict[str, Any], analysis: dict[str, Any]) -> list[dict[str, Any]]:
    return build_tokens(lesson["text"]["content"], analysis)


def selection_marks(analysis: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    """每个全局汉字序号上的人工指定标记（含失效选择）。"""
    marks: dict[int, list[dict[str, Any]]] = {}
    for s in analysis["selections"]:
        for hi in range(int(s["han_start"]), int(s["han_end"])):
            marks.setdefault(hi, []).append(
                {
                    "id": s["id"],
                    "issue_kind": s.get("issue_kind"),
                    "fragment": s.get("span_text"),
                }
            )
    return marks


def present_lesson_tokens(tokens: list[dict[str, Any]], marks: dict[int, list[dict[str, Any]]]):
    """给工作台 token 补充展示用类名与拼音文本（模板保持极简，避免模板空白进入 pre-wrap 流）。"""
    for t in tokens:
        if t.get("kind") != "han":
            continue
        info = t.get("info") or {}
        mark_list = marks.get(t["hi"], [])
        stale = any(m.get("issue_kind") for m in mark_list)
        classes = ["han-cell"]
        if info.get("disagree"):
            classes.append("is-conflict")
        if info.get("missing"):
            classes.append("is-gap")
        if info.get("pinyin") and not info.get("disagree") and not info.get("missing"):
            classes.append("is-ok")
        if mark_list:
            classes.append("is-anchored")
        if stale:
            classes.append("is-stale")
        t["cell_class"] = " ".join(classes)
        if info.get("pinyin"):
            t["py_text"] = info["pinyin"]
        elif info.get("candidates"):
            t["py_text"] = " / ".join(info["candidates"])
        else:
            t["py_text"] = "？"
        tip_parts = [f"汉字「{t['ch']}」（全局字位 {t['hi'] + 1}）"]
        if info.get("candidates"):
            tip_parts.append("可能读音：" + "、".join(info["candidates"]))
        t["title"] = "；".join(tip_parts)
    return tokens


def lesson_bootstrap_json(lesson: dict[str, Any]) -> dict[str, Any]:
    """给前端模态框/分页用的精简词表/选择数据（另附原文与分页参数）。"""
    return {
        "content": lesson["text"]["content"],
        "page_size": PAGE_SIZE_DEFAULT,
        "words": [
            {
                "id": w["id"],
                "text": w["text"],
                "readings": [{"id": r["id"], "pinyin": r["pinyin"]} for r in w["readings"]],
            }
            for w in lesson["words"]
        ],
        "selections": [
            {
                "id": s["id"],
                "han_start": s["han_start"],
                "han_end": s["han_end"],
                "span_text": s["span_text"],
                "word_id": s["word_id"],
                "reading_id": s["reading_id"],
                "issue_kind": s.get("issue_kind"),
            }
            for s in lesson["selections"]
        ],
    }


def sheet_token_json(token: dict[str, Any]) -> dict[str, Any]:
    """把一个展示 token 序列化成前端可重建 DOM 的精简结构。"""
    if token.get("kind") != "han":
        return {"kind": "text", "ch": token["ch"]}
    info = token.get("info") or {}
    return {
        "kind": "han",
        "ch": token["ch"],
        "hi": token["hi"],
        "run": info.get("run_index", -1),
        "cls": token.get("cell_class", "han-cell"),
        "py": token.get("py_text", ""),
        "title": token.get("title", ""),
    }


def lesson_sheet_pages(
    lesson: dict[str, Any],
    analysis: dict[str, Any],
    page_size: int = PAGE_SIZE_DEFAULT,
) -> list[dict[str, Any]]:
    """工作台注音区分页：每页至多 page_size 个字格，标点/换行随原文保留。"""
    tokens = present_lesson_tokens(
        lesson_tokens(lesson, analysis), selection_marks(analysis)
    )
    pages = paginate_tokens(tokens, page_size)
    for page in pages:
        page["tokens"] = [sheet_token_json(t) for t in page["tokens"]]
    return pages


def clamp_page(page: Any, total_pages: int) -> int:
    """把外部传入的页码收敛到合法区间；非整数按第 1 页处理。"""
    try:
        idx = int(page)
    except (TypeError, ValueError):
        idx = 1
    return max(1, min(idx, total_pages))


EXAMPLE_TITLE = "示例课：明天我们学习汉字"
EXAMPLE_CONTENT = "明天我们学习汉字。"

EXAMPLE_WORDS = [
    ("明天", [["míng", "tiān"]]),
    ("我们", [["wǒ", "men"]]),
    ("学习", [["xué", "xí"]]),
    ("汉字", [["hàn", "zì"]]),
    ("明", [["míng"]]),
    ("天", [["tiān"]]),
    ("我", [["wǒ"]]),
    ("们", [["men"]]),
    ("学", [["xué"]]),
    ("习", [["xí"]]),
    ("汉", [["hàn"]]),
    ("字", [["zì"]]),
]


def seed_example(db) -> int:
    """创建一节内置示例课：同一批字存在多种切词，但逐字拼音完全一致。"""
    cur = db.execute(
        "INSERT INTO texts (title, content) VALUES (?, ?)",
        (EXAMPLE_TITLE, EXAMPLE_CONTENT),
    )
    text_id = cur.lastrowid
    word_ids: dict[str, int] = {}
    for word, groups in EXAMPLE_WORDS:
        wc = db.execute(
            "INSERT INTO words (text_id, word) VALUES (?, ?)", (text_id, word)
        )
        wid = wc.lastrowid
        word_ids[word] = wid
        for py in groups:
            db.execute(
                "INSERT INTO readings (word_id, pinyin_json) VALUES (?, ?)",
                (wid, json.dumps(py, ensure_ascii=False)),
            )
    # 一条示范人工指定：固定「学习」的用词与读音
    units = han_units(EXAMPLE_CONTENT)
    span = "学习"
    hs = next(u["hi"] for u in units if u["ch"] == "学")
    he = hs + len(span)
    xuexi_wid = word_ids["学习"]
    rid = db.execute(
        "SELECT id FROM readings WHERE word_id=? ORDER BY id LIMIT 1", (xuexi_wid,)
    ).fetchone()["id"]
    db.execute(
        """INSERT INTO manual_selections
           (text_id, han_start, han_end, span_text, word_id, reading_id,
            word_snapshot, reading_snapshot)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            text_id,
            hs,
            he,
            span,
            xuexi_wid,
            rid,
            span,
            json.dumps(["xué", "xí"], ensure_ascii=False),
        ),
    )
    db.commit()
    return text_id


# 长课文：第一段 120 个汉字（超过单页 100 格上限，必然跨页），
# 标点+换行后再给一段短句。词表除单字外还含一个跨过第 1/2 页边界的
# 四字词「秋冬春夏」（全局字位 99–102），用于演示翻页后继续点尾字。
LONG_EXAMPLE_TITLE = "长课文示例：四季歌（跨页点选演示）"
LONG_EXAMPLE_CONTENT = ("春夏秋冬" * 30) + "。\n日月山水。"

LONG_EXAMPLE_WORDS = [
    ("春", [["chūn"]]),
    ("夏", [["xià"]]),
    ("秋", [["qiū"]]),
    ("冬", [["dōng"]]),
    ("日", [["rì"]]),
    ("月", [["yuè"]]),
    ("山", [["shān"]]),
    ("水", [["shuǐ"]]),
    ("秋冬春夏", [["qiū", "dōng", "chūn", "xià"]]),
]

# 跨页词在第一段中的起点（0 起全局字位）：落在第 1 页末尾、尾两字在第 2 页
LONG_EXAMPLE_CROSS_SPAN = "秋冬春夏"


def seed_long_example(db) -> int:
    """创建长课文示例：124 个汉字分两页，开箱可打印，专门用于跨页点选演示。"""
    cur = db.execute(
        "INSERT INTO texts (title, content) VALUES (?, ?)",
        (LONG_EXAMPLE_TITLE, LONG_EXAMPLE_CONTENT),
    )
    text_id = cur.lastrowid
    word_ids: dict[str, int] = {}
    for word, groups in LONG_EXAMPLE_WORDS:
        wc = db.execute(
            "INSERT INTO words (text_id, word) VALUES (?, ?)", (text_id, word)
        )
        wid = wc.lastrowid
        word_ids[word] = wid
        for py in groups:
            db.execute(
                "INSERT INTO readings (word_id, pinyin_json) VALUES (?, ?)",
                (wid, json.dumps(py, ensure_ascii=False)),
            )
    db.commit()
    return text_id


def long_example_cross_anchor() -> tuple[int, int]:
    """长课文示例中跨页词的全局字位区间（含起点、不含终点）。

    取跨过单页边界（第 PAGE_SIZE_DEFAULT 格前后）的那次出现，
    保证首字在当前页、尾字必须翻到后页才能点到。
    """
    units = han_units(LONG_EXAMPLE_CONTENT)
    n = len(LONG_EXAMPLE_CROSS_SPAN)
    boundary = PAGE_SIZE_DEFAULT - 1
    for i in range(len(units) - n + 1):
        if "".join(u["ch"] for u in units[i : i + n]) != LONG_EXAMPLE_CROSS_SPAN:
            continue
        if i <= boundary < i + n:
            return i, i + n
    raise RuntimeError("长课文示例中未找到跨页词出现位置")
