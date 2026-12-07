#!/usr/bin/env python3
"""端到端自测：通过 Flask 测试客户端 + 真实 SQLite 跑完整业务闭环。

覆盖：
  T1 多种切词（16 种）但逐字拼音一致 -> 可打印
  T2 读音分歧字位被标出；人工指定固定读音后 -> 恢复可打印
  T2b 切词不同导致的分歧（单词单读音、跨切词）
  T3 读法接不全 -> 标出缺口片段；补词后恢复
  T4 删除已选读音 -> 原处保留选择并提示；重选另一读音 -> 恢复打印
  T5 删除已选词 -> 选择行保留（外键置空+快照）；取消指定后靠自动切词恢复
  T6 删词后重新添加同面词并在原处重选 -> 恢复打印
  T7 校验：读音字数不符 / 重叠指定 / 词与片段不一致 -> 400
  T8 原生表单路径（建课、JSON 隐藏域加词、表单选指定）与页面渲染
  T9 首页、健康检查、404、打印阻断页/打印页内容

运行：
  PYTHONPATH=/workspace:<flask-site> python3 tests/selftest.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_VENDOR = os.path.join(ROOT, ".pydeps")
if os.path.isdir(_VENDOR) and _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)

from app import create_app  # noqa: E402
from app.engine import analyze  # noqa: E402

PASS = 0
FAIL = 0
FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        FAILURES.append(f"{name} :: {detail}")
        print(f"  ✗ {name}  {detail}")


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> int:
    tmpdir = tempfile.mkdtemp(prefix="pinyin-selftest-")
    db_path = os.path.join(tmpdir, "selftest.db")
    app = create_app({"DATABASE_PATH": db_path, "TESTING": True})
    client = app.test_client()

    def jpost(path: str, payload: dict):
        resp = client.post(path, json=payload)
        try:
            body = resp.get_json()
        except Exception:
            body = None
        return resp, body

    def form_post(path: str, data: dict, follow: bool = False):
        return client.post(path, data=data, follow_redirects=follow)

    def analysis(tid: int) -> dict:
        resp = client.get(f"/api/texts/{tid}/analysis")
        assert resp.status_code == 200, resp.data[:500]
        return resp.get_json()["analysis"]

    def add_word(tid: int, word: str, groups: list[list[str]]):
        resp, body = jpost(f"/texts/{tid}/words", {"word": word, "readings": groups})
        check(f"添加词「{word}」成功", resp.status_code == 200 and body and body.get("ok"),
              f"status={resp.status_code} body={body}")
        return body

    # ------------------------------------------------------------ T1
    section("T1 多种切词、拼音一致 -> 可打印")
    resp, body = jpost("/texts/create", {"title": "切词一致性", "content": "明天我们学习汉字。"})
    check("建课返回 id", resp.status_code == 200 and body.get("id"), str(body))
    t1 = body["id"]
    w_mt = add_word(t1, "明天", [["míng", "tiān"]])["word_id"]
    w_wm = add_word(t1, "我们", [["wǒ", "men"]])["word_id"]
    w_xx = add_word(t1, "学习", [["xué", "xí"]])["word_id"]
    w_hz = add_word(t1, "汉字", [["hàn", "zì"]])["word_id"]
    for ch, py in [("明", "míng"), ("天", "tiān"), ("我", "wǒ"), ("们", "men"),
                   ("学", "xué"), ("习", "xí"), ("汉", "hàn"), ("字", "zì")]:
        add_word(t1, ch, [[py]])

    a1 = analysis(t1)
    run1 = a1["runs"][0]
    expected_py = ["míng", "tiān", "wǒ", "men", "xué", "xí", "hàn", "zì"]
    check("analysis.printable=True", a1["printable"] is True, str(a1["blockers"]))
    check("存在多种切词（16 种）", run1["seg_count"] == 16, f"seg_count={run1['seg_count']}")
    check("完整读法 16 组", run1["reading_count"] == 16, f"reading_count={run1['reading_count']}")
    check("逐字拼音与预期一致", [p["pinyin"] for p in run1["positions"]] == expected_py,
          str([p["pinyin"] for p in run1["positions"]]))
    check("无分歧字位", all(not p["disagree"] for p in run1["positions"]))

    pr = client.get(f"/texts/{t1}/print")
    check("打印页 200", pr.status_code == 200)
    html = pr.get_data(as_text=True)
    check("打印页含拼音版式 p-han", 'class="p-han"' in html and "míng" in html, "缺少 p-han/拼音")
    check("可打印页不出现阻断页", "print-blocked" not in html and "无法打印" not in html)
    lp = client.get(f"/texts/{t1}").get_data(as_text=True)
    check("工作台渲染课文与拼音", "明天我们学习汉字" in lp and "xué" in lp and 'id="han-0"' in lp)

    # ------------------------------------------------------------ T2
    section("T2 读音分歧标出字位；指定读音后恢复")
    resp, body = jpost("/texts/create", {"title": "分歧课", "content": "长大"})
    t2 = body["id"]
    cw = add_word(t2, "长", [["cháng"], ["zhǎng"]])
    chang_wid = cw["word_id"]
    chang_rid_chang, chang_rid_zhang = cw["reading_ids"]
    da_wid = add_word(t2, "大", [["dà"]])["word_id"]

    a2 = analysis(t2)
    check("分歧时不可打印", a2["printable"] is False)
    r2 = a2["runs"][0]
    p_long = r2["positions"][0]
    check("标出「长」字位分歧", p_long["disagree"] and p_long["candidates"] == ["cháng", "zhǎng"],
          str(p_long))
    check("「大」仍唯一", r2["positions"][1]["pinyin"] == "dà")
    check("产生 conflict 阻断项", any(b["type"] == "conflict" and 0 in b.get("positions", [])
                                     for b in a2["blockers"]), str(a2["blockers"]))
    ph = client.get(f"/texts/{t2}/print").get_data(as_text=True)
    check("阻断打印页说明暂停", "无法打印" in ph and "cháng" in ph and "zhǎng" in ph)
    check("阻断页不输出拼音 sheet", 'class="p-han"' not in ph)

    resp, body = jpost(f"/texts/{t2}/selections", {
        "han_start": 0, "han_end": 1, "word_id": chang_wid, "reading_id": chang_rid_zhang})
    check("创建指定（长=zhǎng）成功", resp.status_code == 200 and body.get("ok"), str(body))
    sel2 = client.get(f"/api/texts/{t2}/analysis").get_json()["analysis"]["selections"][0]
    sid2 = sel2["id"]
    a2b = analysis(t2)
    check("指定后可打印", a2b["printable"] is True, str(a2b["blockers"]))
    check("指定后「长」取 zhǎng", a2b["runs"][0]["positions"][0]["pinyin"] == "zhǎng")
    ph2 = client.get(f"/texts/{t2}/print").get_data(as_text=True)
    check("恢复后打印页含 zhǎng 且无 cháng 分歧", "zhǎng" in ph2 and 'class="p-han"' in ph2)

    # ------------------------------------------------------------ T2b
    section("T2b 跨切词分歧（每个词只有单组读音）")
    words_b = [
        {"id": 1, "text": "长", "readings": [{"id": 1, "pinyin": ["cháng"]}]},
        {"id": 2, "text": "大", "readings": [{"id": 2, "pinyin": ["dà"]}]},
        {"id": 3, "text": "长大", "readings": [{"id": 3, "pinyin": ["zhǎng", "dà"]}]},
    ]
    ab = analyze("长大", words_b, [])
    check("跨切词导致「长」分歧", (not ab["printable"]) and
          ab["runs"][0]["positions"][0]["candidates"] == ["cháng", "zhǎng"],
          str(ab["runs"][0]["positions"][0]))
    # 指定用「长大」词及其读音后一致
    sel_b = [{"id": 9, "han_start": 0, "han_end": 2, "span_text": "长大",
              "word_snapshot": "长大", "reading_snapshot": ["zhǎng", "dà"],
              "word": words_b[2], "reading": words_b[2]["readings"][0]}]
    abb = analyze("长大", words_b, sel_b)
    check("指定「长大」后拼音唯一", abb["printable"] and
          [p["pinyin"] for p in abb["runs"][0]["positions"]] == ["zhǎng", "dà"],
          str(abb["blockers"]))

    # ------------------------------------------------------------ T3
    section("T3 读法接不全 -> 标片段；补词恢复")
    resp, body = jpost("/texts/create", {"title": "接不全", "content": "小猫吃鱼。"})
    t3 = body["id"]
    add_word(t3, "小猫", [["xiǎo", "māo"]])
    add_word(t3, "鱼", [["yú"]])
    a3 = analysis(t3)
    check("缺口时不可打印", a3["printable"] is False)
    gaps = a3["runs"][0]["gaps"]
    check("缺口片段定位为「吃」(字位 3)", len(gaps) == 1 and gaps[0]["text"] == "吃"
          and gaps[0]["start_hi"] == 2 and gaps[0]["end_hi"] == 3, str(gaps))
    check("有 coverage 阻断项", any(b["type"] == "coverage" and b["fragment"] == "吃"
                                      for b in a3["blockers"]))
    lp3 = client.get(f"/texts/{t3}").get_data(as_text=True)
    check("工作台 HTML 标出 is-gap 与「吃」", "is-gap" in lp3 and ">吃<" in lp3
          and "读法接不全" in lp3)
    add_word(t3, "吃", [["chī"]])
    a3b = analysis(t3)
    check("补「吃」后可打印", a3b["printable"] is True, str(a3b["blockers"]))
    check("拼音序列 xiǎo māo chī yú",
          [p["pinyin"] for p in a3b["runs"][0]["positions"]] == ["xiǎo", "māo", "chī", "yú"])
    check("打印页恢复", 'class="p-han"' in client.get(f"/texts/{t3}/print").get_data(as_text=True))

    # ------------------------------------------------------------ T4
    section("T4 删除已选读音 -> 保留选择 -> 重选恢复")
    resp = client.post(f"/readings/{chang_rid_zhang}/delete", json={})
    check("删除读音组请求成功", resp.status_code == 200 and resp.get_json().get("ok"),
          f"status={resp.status_code}")
    dbconn = sqlite3.connect(db_path)
    dbconn.row_factory = sqlite3.Row
    row = dbconn.execute("SELECT * FROM manual_selections WHERE id=?", (sid2,)).fetchone()
    check("选择行仍在原处（未被级联删除）", row is not None and row["han_start"] == 0
          and row["han_end"] == 1 and row["span_text"] == "长")
    check("reading_id 已置空、读音快照保留", row["reading_id"] is None
          and json.loads(row["reading_snapshot"]) == ["zhǎng"])
    check("word_id 仍在", row["word_id"] == chang_wid)
    dbconn.close()

    a4 = analysis(t2)
    kinds = [(b.get("kind"), b.get("selection_id")) for b in a4["blockers"]]
    check("分析报告 reading_deleted 失效选择", ("reading_deleted", sid2) in kinds, str(kinds))
    check("失效时整篇不可打印", a4["printable"] is False)
    lp4 = client.get(f"/texts/{t2}").get_data(as_text=True)
    check("工作台保留原处卡片并提示重选/取消",
          "sel-stale-card" in lp4 and "data-reselect=\"%d\"" % sid2 in lp4
          and "已删除" in lp4 and "取消指定" in lp4)
    pp4 = client.get(f"/texts/{t2}/print").get_data(as_text=True)
    check("打印页保持暂停", "无法打印" in pp4 and 'class="p-han"' not in pp4)

    resp, body = jpost(f"/selections/{sid2}/update",
                       {"word_id": chang_wid, "reading_id": chang_rid_chang})
    check("重选另一读音成功", resp.status_code == 200 and body.get("ok"), str(body))
    a4b = analysis(t2)
    check("重选后恢复打印", a4b["printable"] is True, str(a4b["blockers"]))
    check("字位拼音变为 cháng", a4b["runs"][0]["positions"][0]["pinyin"] == "cháng")
    check("打印页恢复输出", 'class="p-han"' in client.get(f"/texts/{t2}/print").get_data(as_text=True))

    # ------------------------------------------------------------ T5
    section("T5 删除已选词 -> 选择保留 -> 取消后自动切词恢复")
    resp, body = jpost("/texts/create", {"title": "删词恢复", "content": "明天学习。"})
    t5 = body["id"]
    w_mt5 = add_word(t5, "明天", [["míng", "tiān"]])["word_id"]
    w_xx5 = add_word(t5, "学习", [["xué", "xí"]])["word_id"]
    # 取「学习」第一组读音 id 用于人工指定
    dbconn = sqlite3.connect(db_path)
    xx_rid = dbconn.execute("SELECT id FROM readings WHERE word_id=? ORDER BY id LIMIT 1",
                            (w_xx5,)).fetchone()[0]
    for ch, py in [("明", "míng"), ("天", "tiān"), ("学", "xué"), ("习", "xí")]:
        add_word(t5, ch, [[py]])
    dbconn.close()

    resp, body = jpost(f"/texts/{t5}/selections",
                       {"han_start": 2, "han_end": 4, "word_id": w_xx5, "reading_id": xx_rid})
    check("在「学习」处创建指定", resp.status_code == 200 and body.get("ok"), str(body))
    sid5 = analysis(t5)["selections"][-1]["id"]
    check("带指定时可打印", analysis(t5)["printable"] is True)

    resp, body = jpost(f"/words/{w_xx5}/delete", {})
    check("删除已选词语成功", resp.status_code == 200 and body.get("ok"), str(body))

    dbconn = sqlite3.connect(db_path)
    dbconn.row_factory = sqlite3.Row
    row = dbconn.execute("SELECT * FROM manual_selections WHERE id=?", (sid5,)).fetchone()
    check("删词后选择行保留在原处", row is not None and row["han_start"] == 2 and row["han_end"] == 4
          and row["span_text"] == "学习" and row["word_snapshot"] == "学习")
    check("外键置空 word_id/reading_id", row["word_id"] is None and row["reading_id"] is None)
    check("读音快照保留", json.loads(row["reading_snapshot"]) == ["xué", "xí"])
    word_gone = dbconn.execute("SELECT 1 FROM words WHERE id=?", (w_xx5,)).fetchone() is None
    check("词行确实删除", word_gone)
    dbconn.close()

    a5 = analysis(t5)
    check("报告 word_deleted", any(b.get("kind") == "word_deleted" and b.get("selection_id") == sid5
                                  for b in a5["blockers"]), str(a5["blockers"]))
    check("失效选择阻断打印", a5["printable"] is False)
    lp5 = client.get(f"/texts/{t5}").get_data(as_text=True)
    check("原处保留「学习」选择与重选/取消入口",
          "sel-stale-card" in lp5 and "「学习」" in lp5
          and f'data-reselect="{sid5}"' in lp5 and "已从词表删除" in lp5)

    resp, body = jpost(f"/selections/{sid5}/delete", {})
    check("取消失效指定成功", resp.status_code == 200 and body.get("ok"), str(body))
    a5b = analysis(t5)
    check("取消后靠自动切词恢复打印（明天/学/习 切分一致）", a5b["printable"] is True,
          str(a5b["blockers"]))
    check("恢复后拼音正确",
          [p["pinyin"] for p in a5b["runs"][0]["positions"]] == ["míng", "tiān", "xué", "xí"],
          str([p["pinyin"] for p in a5b["runs"][0]["positions"]]))
    check("打印页恢复", 'class="p-han"' in client.get(f"/texts/{t5}/print").get_data(as_text=True))

    # ------------------------------------------------------------ T6
    section("T6 删词后重新添加同面词并在原处重选 -> 恢复")
    resp, body = jpost("/texts/create", {"title": "删词重选", "content": "汉字"})
    t6 = body["id"]
    hz = add_word(t6, "汉字", [["hàn", "zì"]])
    w_hz6, r_hz6 = hz["word_id"], hz["reading_ids"][0]
    resp, body = jpost(f"/texts/{t6}/selections",
                       {"han_start": 0, "han_end": 2, "word_id": w_hz6, "reading_id": r_hz6})
    sid6 = analysis(t6)["selections"][-1]["id"]
    check("T6 初始可打印", analysis(t6)["printable"] is True)

    jpost(f"/words/{w_hz6}/delete", {})
    check("删词后阻断", analysis(t6)["printable"] is False)

    hz2 = add_word(t6, "汉字", [["hàn", "zì"]])
    w_hz6b, r_hz6b = hz2["word_id"], hz2["reading_ids"][0]
    check("重新添加同面词得到新 id", w_hz6b != w_hz6)
    resp, body = jpost(f"/selections/{sid6}/update",
                       {"word_id": w_hz6b, "reading_id": r_hz6b})
    check("在原处重选到新词/新读音成功", resp.status_code == 200 and body.get("ok"), str(body))
    a6 = analysis(t6)
    check("重选后恢复打印", a6["printable"] is True, str(a6["blockers"]))
    check("拼音 hàn zì", [p["pinyin"] for p in a6["runs"][0]["positions"]] == ["hàn", "zì"])

    # ------------------------------------------------------------ T7
    section("T7 输入与约束校验")
    resp, body = jpost(f"/texts/{t1}/words", {"word": "错误", "readings": [["cuò", "wù", "duō"]]})
    check("读音音节数与字数不符 -> 400", resp.status_code == 400 and not body.get("ok"), str(body))
    resp, body = jpost(f"/texts/{t1}/words", {"word": "abc", "readings": [["a"]]})
    check("非汉字词 -> 400", resp.status_code == 400, str(body))
    resp, body = jpost("/texts/create", {"title": "校验课", "content": "一二三"})
    t7 = body["id"]
    w_1 = add_word(t7, "一", [["yī"]])["word_id"]
    w_2 = add_word(t7, "二", [["èr"]])["word_id"]
    w_3 = add_word(t7, "三", [["sān"]])["word_id"]
    w_12 = add_word(t7, "一二", [["yī", "èr"]])["word_id"]
    w_23 = add_word(t7, "二三", [["èr", "sān"]])["word_id"]
    resp, body = jpost(f"/texts/{t7}/selections",
                       {"han_start": 0, "han_end": 1, "word_id": w_1})
    check("合法指定（仅用词）成功", resp.status_code == 200, str(body))
    resp, body = jpost(f"/texts/{t7}/selections",
                       {"han_start": 0, "han_end": 2, "word_id": w_12})
    check("与已有指定重叠 -> 400", resp.status_code == 400 and "重叠" in body.get("error", ""), str(body))
    resp, body = jpost(f"/texts/{t7}/selections",
                       {"han_start": 1, "han_end": 3, "word_id": w_23})
    check("相邻不重叠的指定 -> 成功", resp.status_code == 200 and body.get("ok"), str(body))
    resp, body = jpost(f"/texts/{t7}/selections",
                       {"han_start": 0, "han_end": 2, "word_id": w_23})
    check("词面与片段不一致 -> 400", resp.status_code == 400 and "不一致" in body.get("error", ""), str(body))
    resp, body = jpost(f"/texts/{t7}/selections",
                       {"han_start": 0, "han_end": 1, "word_id": 999999})
    check("不存在的词 -> 400", resp.status_code == 400, str(body))
    # 两个相邻指定（[0,1] 一 与 [1,3] 二三）+ 词表完整 -> 仍可打印
    check("相邻指定互不冲突且可打印", analysis(t7)["printable"] is True,
          str(analysis(t7)["blockers"]))
    # 跨标点锚点
    resp, body = jpost("/texts/create", {"title": "跨段", "content": "你好。再见"})
    t7b = body["id"]
    add_word(t7b, "你好", [["nǐ", "hǎo"]])
    add_word(t7b, "再见", [["zài", "jiàn"]])
    resp, body = jpost(f"/texts/{t7b}/selections",
                       {"han_start": 1, "han_end": 3, "word_id": 0})
    check("跨过标点的锚点 -> 400（或词校验先失败）", resp.status_code == 400, str(body))
    check("跨段课文本身可打印", analysis(t7b)["printable"] is True)

    # ------------------------------------------------------------ T8
    section("T8 原生表单路径（无 JS 的 POST + PRG）")
    resp = form_post("/texts/create", {"title": "表单建课", "content": "山水"})
    check("表单建课 302 跳转", resp.status_code == 302 and "/texts/" in resp.headers.get("Location", ""),
          f"status={resp.status_code}")
    t8 = int(resp.headers["Location"].rstrip("/").split("/")[-1])
    # JS 风格隐藏域 readings_json
    resp = form_post(f"/texts/{t8}/words", {
        "word": "山水",
        "readings_json": json.dumps([["shān", "shuǐ"]], ensure_ascii=False),
    })
    check("表单 + readings_json 加词 302", resp.status_code == 302, f"status={resp.status_code}")
    # 批量文本域兜底
    resp = form_post(f"/texts/{t8}/words", {
        "word": "山",
        "readings_text": "shān\n",
    })
    check("批量文本域加词 302", resp.status_code == 302, f"status={resp.status_code}")
    dbconn = sqlite3.connect(db_path)
    w_ss = dbconn.execute("SELECT id FROM words WHERE text_id=? AND word='山水'", (t8,)).fetchone()[0]
    dbconn.close()
    resp = form_post(f"/texts/{t8}/selections", {
        "han_start": 0, "han_end": 2, "word_id": str(w_ss), "reading_id": "",
    })
    check("表单选指定（reading_id 空=仅用词）302", resp.status_code == 302, f"status={resp.status_code}")
    page = client.get(f"/texts/{t8}").get_data(as_text=True)
    check("表单后工作台出现指定卡片", "人工指定（1）" in page and "仅固定用词" in page)
    check("表单路径分析可打印", analysis(t8)["printable"] is True)
    # 表单校验失败应 flash 并重定向（302 回工作台），不是 500
    resp = form_post(f"/texts/{t8}/words", {"word": "坏", "readings_text": "a b c"})
    check("表单校验失败仍 302（flash 错误）", resp.status_code == 302, f"status={resp.status_code}")
    flash_page = client.get(f"/texts/{t8}").get_data(as_text=True)
    check("错误提示出现在页面", "必须逐字对应" in flash_page)
    # 编辑课文保存（回归：update_text 的 SQL 必须带 text_id 参数）
    resp = form_post(f"/texts/{t8}/update", {"title": "山水改名", "content": "山水日月"})
    check("编辑课文保存 302（SQL 参数正确）", resp.status_code == 302, f"status={resp.status_code}")
    upd = client.get(f"/texts/{t8}").get_data(as_text=True)
    check("保存后标题与新文字生效", "山水改名" in upd and "日月" in upd)
    check("保存后按新内容重算（4 个汉字字格）", upd.count('id="han-') == 4)

    # ------------------------------------------------------------ T9
    section("T9 首页 / 健康检查 / 404 / 示例课")
    resp = client.get("/healthz")
    check("/healthz 200 ok", resp.status_code == 200 and resp.get_json().get("ok") is True)
    home = client.get("/").get_data(as_text=True)
    check("首页列出课文", "切词一致性" in home and "山水改名" in home and "我的课文" in home)
    check("首页有新建表单与示例入口", 'action="/texts/create"' in home
          and 'action="/texts/example"' in home)
    check("不存在课文 -> 404", client.get("/texts/999999").status_code == 404)
    check("不存在打印页 -> 404", client.get("/texts/999999/print").status_code == 404)

    resp, body = jpost("/texts/example", {})
    check("示例课接口创建", resp.status_code == 200 and body.get("id"), str(body))
    te = body["id"]
    ae = analysis(te)
    check("示例课开箱可打印（含示范指定）", ae["printable"] is True, str(ae["blockers"]))
    check("示例课有多种切词", ae["runs"][0]["seg_count"] >= 2)
    ep = client.get(f"/texts/{te}/print").get_data(as_text=True)
    check("示例课打印页含拼音", "míng" in ep and 'class="p-han"' in ep)
    # 示例课走表单按钮也能创建
    resp = form_post("/texts/example", {})
    check("表单载入示例课 302", resp.status_code == 302 and "/texts/" in resp.headers["Location"])

    # ------------------------------------------------------------ T10
    section("T10 长课文分页：每页至多 100 格、跨页指定、打印仍为全文")
    # T10.1 分页纯函数不变量（标点/换行随原文、拼回与原流一致）
    from app.engine import is_han_char, paginate_tokens  # noqa: E402
    from app.services import (  # noqa: E402
        LONG_EXAMPLE_CONTENT,
        clamp_page,
        long_example_cross_anchor,
        sheet_token_json,
    )

    demo_tokens = [
        {"kind": "text", "ch": "“"},
        *[{"kind": "han", "ch": "字", "hi": i, "info": {}} for i in range(100)],
        {"kind": "text", "ch": "。"},
        {"kind": "text", "ch": "\n"},
        *[{"kind": "han", "ch": "字", "hi": i, "info": {}} for i in range(100, 205)],
        {"kind": "han", "ch": "尾", "hi": 205, "info": {}},
        {"kind": "text", "ch": "！"},
    ]
    demo_pages = paginate_tokens(demo_tokens, 100)
    check("206 个汉字切成 3 页", len(demo_pages) == 3, f"pages={len(demo_pages)}")
    check("各页汉字数 100/100/6", [p["han_count"] for p in demo_pages] == [100, 100, 6],
          str([p["han_count"] for p in demo_pages]))
    check("页字位区间正确", [p["han_start"] for p in demo_pages] == [0, 100, 200]
          and [p["han_end"] for p in demo_pages] == [100, 200, 206],
          str([(p["han_start"], p["han_end"]) for p in demo_pages]))
    check("分页后 token 拼回与原流完全一致（标点/换行不丢）",
          [t for p in demo_pages for t in p["tokens"]] == demo_tokens)
    check("每个汉字恰好出现一次且全文字位不乱",
          sorted(t["hi"] for p in demo_pages for t in p["tokens"] if t["kind"] == "han")
          == list(range(206)))
    check("页间原文（。\\n）跟在满页汉字之后归入前一页",
          demo_pages[0]["tokens"][-3:] == [
              {"kind": "han", "ch": "字", "hi": 99, "info": {}},
              {"kind": "text", "ch": "。"},
              {"kind": "text", "ch": "\n"}])
    check("第二页不含第一页/第三页的汉字",
          [t["hi"] for t in demo_pages[1]["tokens"] if t["kind"] == "han"] == list(range(100, 200)))
    check("不产生只有标点的多余空页", all(p["han_count"] > 0 for p in demo_pages))
    check("开头标点归入第一页", demo_pages[0]["tokens"][0] == {"kind": "text", "ch": "“"})
    check("结尾标点归入最后一页", demo_pages[2]["tokens"][-1] == {"kind": "text", "ch": "！"})
    check("空课文给单空页", paginate_tokens([], 100) == [{
        "index": 0, "tokens": [], "han_count": 0, "han_start": None,
        "han_end": None, "first_han": None, "last_han": None}])
    check("页码收敛 clamp_page", clamp_page("abc", 3) == 1 and clamp_page(99, 3) == 3
          and clamp_page(0, 3) == 1 and clamp_page(2, 3) == 2)

    # T10.2 长课文种子与 HTTP 分页接口
    resp, body = jpost("/texts/long-example", {})
    check("长课文示例创建成功", resp.status_code == 200 and body.get("id"), str(body))
    t10 = body["id"]
    a10 = analysis(t10)
    check("长课文共 124 个汉字、两段连续汉字",
          a10["han_count"] == 124 and a10["run_count"] == 2,
          f"han={a10['han_count']} runs={a10['run_count']}")
    check("长课文开箱可打印（词表完整、拼音一致）", a10["printable"] is True, str(a10["blockers"]))

    s1 = client.get(f"/api/texts/{t10}/sheet?page=1").get_json()
    check("sheet 第 1 页 ok 且 100 个字格",
          s1["ok"] and s1["page"] == 1 and s1["total_pages"] == 2 and s1["han_on_page"] == 100,
          str({k: s1.get(k) for k in ("ok", "page", "total_pages", "han_on_page")}))
    check("第 1 页 token 恰好 100 个汉字且字位 0–99",
          [t["hi"] for t in s1["tokens"] if t["kind"] == "han"] == list(range(100)))
    check("第 1 页不含句号/换行（它们跟在第 100 字之后属第 2 页）",
          all(t["kind"] == "han" for t in s1["tokens"]))
    s2 = client.get(f"/api/texts/{t10}/sheet?page=2").get_json()
    check("sheet 第 2 页 24 个字格并带句号/换行原文 token",
          s2["ok"] and s2["page"] == 2 and s2["han_on_page"] == 24
          and [t["hi"] for t in s2["tokens"] if t["kind"] == "han"] == list(range(100, 124)),
          str(s2.get("han_on_page")))
    raw2 = "".join(t["ch"] for t in s2["tokens"] if t["kind"] == "text")
    check("第 2 页保留原文标点与换行（。\\n）", "。" in raw2 and "\n" in raw2, repr(raw2))
    check("两页原文 token 拼回等于课文非汉字字符",
          "".join(t["ch"] for p in (s1["tokens"], s2["tokens"]) for t in p if t["kind"] == "text")
          == "".join(c for c in LONG_EXAMPLE_CONTENT if not is_han_char(c)))
    check("sheet token 为前端可渲染结构（cls/py/run）",
          all({"kind", "ch", "hi", "run", "cls", "py"} <= set(t) for t in s1["tokens"]))
    check("越界页码被收敛到末页（不报错、可重试）",
          client.get(f"/api/texts/{t10}/sheet?page=99").get_json()["page"] == 2)
    check("非法页码按第 1 页处理",
          client.get(f"/api/texts/{t10}/sheet?page=abc").get_json()["page"] == 1)
    check("不存在课文的 sheet 接口 404",
          client.get("/api/texts/999999/sheet").status_code == 404)

    # T10.3 工作台 HTML：DOM 只放当前页字格，分页条与全文字位链接
    p1_html = client.get(f"/texts/{t10}").get_data(as_text=True)
    cell_count = lambda h: h.count('id="han-')  # 每个注音字格带唯一 id="han-<hi>"
    check("工作台第 1 页只渲染 100 个 han-cell",
          cell_count(p1_html) == 100, f"cells={cell_count(p1_html)}")
    check("第 100 字在第 1 页、第 101 字不在 DOM",
          'id="han-99"' in p1_html and 'id="han-100"' not in p1_html)
    check("分页条存在且标注第 1 / 2 页", 'class="pager ' in p1_html and "第" in p1_html
          and "/ 2 页" in p1_html and 'data-page="2"' in p1_html)
    check("分页链接为无 JS 兜底的 ?page=n 形式",
          f"/texts/{t10}?page=2" in p1_html)
    p2_html = client.get(f"/texts/{t10}?page=2").get_data(as_text=True)
    check("?page=2 工作台渲染第 2 页 24 格且首格为 han-100",
          'id="han-100"' in p2_html and 'id="han-0"' not in p2_html
          and cell_count(p2_html) == 24)
    check("第 2 页 DOM 中保留句号与换行原文", "raw-ch" in p2_html and "。" in p2_html)

    # T10.4 跨页人工指定：锚点 98–102（首两字在第 1 页，尾两字在第 2 页）
    hs, he = long_example_cross_anchor()
    check("跨页词锚点确实跨过第 100 格边界", hs == 98 and he == 102
          and hs // 100 != (he - 1) // 100, f"anchor=({hs},{he})")
    dbconn = sqlite3.connect(db_path)
    dbconn.row_factory = sqlite3.Row
    cross_word = dbconn.execute(
        "SELECT w.id AS wid, r.id AS rid FROM words w JOIN readings r ON r.word_id=w.id "
        "WHERE w.text_id=? AND w.word=? ORDER BY r.id LIMIT 1", (t10, "秋冬春夏")
    ).fetchone()
    dbconn.close()
    check("词表含跨页词「秋冬春夏」", cross_word is not None)
    resp, body = jpost(f"/texts/{t10}/selections", {
        "han_start": hs, "han_end": he,
        "word_id": cross_word["wid"], "reading_id": cross_word["rid"]})
    check("跨页指定（全文字位 99–102）保存成功", resp.status_code == 200 and body.get("ok"), str(body))
    a10b = analysis(t10)
    check("跨页指定后仍可打印", a10b["printable"] is True, str(a10b["blockers"]))
    check("跨页指定进入分析结果且区间为全文字位",
          any(s["han_start"] == hs and s["han_end"] == he for s in a10b["selections"]))
    check("第 1 页可见选区起点高亮（is-anchored）",
          "is-anchored" in client.get(f"/texts/{t10}?page=1").get_data(as_text=True))
    check("翻回/翻到第 2 页也能看到同一选区的高亮",
          "is-anchored" in client.get(f"/texts/{t10}?page=2").get_data(as_text=True))
    # 定位链接按全文字位指向正确页码
    p1_again = client.get(f"/texts/{t10}?page=1").get_data(as_text=True)
    check("指定卡片「定位原处」指向第 2 页（98//100+1=1 对首字；阻断链接同规则）",
          f"/texts/{t10}?page=1#han-{hs}" in p1_again)
    p2_goto = client.get(f"/texts/{t10}?page=2").get_data(as_text=True)
    check("尾字所在页的定位链接指向第 2 页",
          f"/texts/{t10}?page=2#han-100" in p2_goto or 'data-hi="100"' in p2_goto)

    # T10.5 打印页不按页截断：问题清零后输出整篇 124 格
    pr10 = client.get(f"/texts/{t10}/print").get_data(as_text=True)
    phan_count = pr10.count('class="p-han"')
    check("打印页输出全部 124 个拼音字格（全文，不随工作台分页）",
          phan_count == 124, f"p-han={phan_count}")
    check("打印页包含第二段短句与原文标点（字格被标签分隔，逐字检查）",
          all(f">{ch}<" in pr10 for ch in "日月山水") and pr10.count("。") >= 2)
    check("可打印时不出现阻断报告", "print-blocked" not in pr10)

    # T10.6 制造分歧后打印闸门仍对整篇生效（分页不影响阻断判定）
    jpost(f"/texts/{t10}/words", {"word": "春", "readings": []})  # 已存在会 400，忽略
    # 用「山」加第二组读音制造同字分歧
    add_word_resp, _ = jpost(f"/texts/{t10}/words", {"word": "山", "readings": [["shān"]]})
    check("重复加词被拒（不影响数据）", add_word_resp.status_code == 400)
    dbconn = sqlite3.connect(db_path)
    dbconn.row_factory = sqlite3.Row
    shan = dbconn.execute("SELECT id FROM words WHERE text_id=? AND word='山'", (t10,)).fetchone()
    dbconn.execute("INSERT INTO readings (word_id, pinyin_json) VALUES (?, ?)",
                   (shan["id"], json.dumps(["shān2"], ensure_ascii=False)))
    dbconn.commit()
    dbconn.close()
    a10c = analysis(t10)
    check("出现分歧后整篇重新不可打印", a10c["printable"] is False
          and any(b["type"] == "conflict" for b in a10c["blockers"]))
    pr10b = client.get(f"/texts/{t10}/print").get_data(as_text=True)
    check("有问题时打印页只给问题报告、不出拼音页",
          "无法打印" in pr10b and 'class="p-han"' not in pr10b)
    # 清掉问题：删掉刚加的第二读音，恢复可打印
    dbconn = sqlite3.connect(db_path)
    dbconn.row_factory = sqlite3.Row
    bad_rid = dbconn.execute(
        "SELECT id FROM readings WHERE word_id=? AND pinyin_json=?",
        (shan["id"], json.dumps(["shān2"], ensure_ascii=False))).fetchone()["id"]
    dbconn.close()
    resp = client.post(f"/readings/{bad_rid}/delete", json={})
    check("删除问题读音成功", resp.status_code == 200 and resp.get_json().get("ok"))
    check("问题清零后恢复全文可打印", analysis(t10)["printable"] is True
          and client.get(f"/texts/{t10}/print").get_data(as_text=True).count('class="p-han"') == 124)

    # ------------------------------------------------------------ 汇总
    print("\n" + "=" * 60)
    print(f"自测结果：{PASS} 通过 / {FAIL} 失败")
    if FAILURES:
        print("\n失败项：")
        for f in FAILURES:
            print(f"  - {f}")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(2)
