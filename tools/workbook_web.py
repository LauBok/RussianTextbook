#!/usr/bin/env python3
"""练习册网页版：在线作答、自动判分，纯静态、离线可用（直接打开本地文件即可）。

    python3 tools/workbook_web.py              →  第一、二、三册全部生成
    python3 tools/workbook_web.py --book 2     →  只生成第二册
    --src DIR --out DIR                         →  换题目目录、输出目录（测试用；不生成单文件版）

每册生成：
  dist/第N册练习册.html          单文件版：目录和各节在一个文件里，#L13 切换；字体（子集）、样式、脚本全部内嵌，0 个外部请求，双击即可离线打开
  web/workbook/index.html、L13.html ……（第二册起 B2-index.html、B2-L13.html）  调试用的多页版，共用 web/shared/ 的
      base.css（字体、配色、深色模式）、grade.js（判分）、ru-input.js（俄文输入：音译、ЙЦУКЕН、屏幕键盘）和 fonts/（字体子集）

节的顺序、编号和标题与印刷版 tools/workbook.py 相同；<课号>-综合.yaml 的页面名是 <课号>-mix。
题型的呈现：矩阵和句中填空直接在格里、空里写；答案是汉语类别或 m / f / n 的矩阵列改成一排按钮；
分类题拖拽到各栏（也可先点词、再点栏），两栏是“正确 / 有错”的判断题每题一对按钮，词条是长句的每题一排按钮。
判分忽略重音、ё/е、大小写和标点（web/shared/grade.js），与 CLAUDE.md 的规则一致。作答记录存在读者浏览器的 localStorage（键 rwb1:<页面名>）。
"""
import base64
import hashlib
import html
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
import book  # noqa: E402
import workbook  # noqa: E402

ROOT = book.ROOT
SHARED = ROOT / "web" / "shared"
FONT_DIR = SHARED / "fonts"
PT = Path("/usr/share/fonts/truetype/paratype")
CJK = Path("/usr/share/fonts/opentype/noto")
FONTS = {   # 文件名 → (源字体, 字体集里的名字, 字符集)
    "PTSerif-Regular": (PT / "PTF55F.ttf", None, "ru"),
    "PTSerif-Bold": (PT / "PTF75F.ttf", None, "ru"),
    "PTSans-Regular": (PT / "PTS55F.ttf", None, "ru"),
    "PTSans-Bold": (PT / "PTS75F.ttf", None, "ru"),
    "NotoSerifSC-Regular": (CJK / "NotoSerifCJK-Regular.ttc", "Noto Serif CJK SC", "zh"),
    "NotoSerifSC-Bold": (CJK / "NotoSerifCJK-Bold.ttc", "Noto Serif CJK SC", "zh"),
    "NotoSansSC-Regular": (CJK / "NotoSansCJK-Regular.ttc", "Noto Sans CJK SC", "zh"),
    "NotoSansSC-Bold": (CJK / "NotoSansCJK-Bold.ttc", "Noto Sans CJK SC", "zh"),
}
RU_RANGES = [(0x20, 0x7E), (0xA0, 0x17F), (0x300, 0x36F), (0x400, 0x45F), (0x2010, 0x2027), (0x2030, 0x203A),
             (0x2116, 0x2116), (0x20BD, 0x20BD), (0x2190, 0x2193), (0x2212, 0x2212), (0x2713, 0x2713), (0x2715, 0x2715),
             (0x2328, 0x2328), (0x232B, 0x232B), (0x21E7, 0x21E7), (0x25A0, 0x25A0), (0x25CF, 0x25CF)]
ZH_BASE = [(0x3000, 0x303F), (0xFF01, 0xFF5E), (0x2014, 0x2014), (0x2018, 0x201F), (0x2026, 0x2026), (0xB7, 0xB7)]


def page_name(stem):
    """L61-综合 → L61-mix（网页文件名只用 ASCII）。"""
    return stem.replace("-综合", "-mix")


def s(x):
    return "" if x is None else str(x)


# ---------- 字体子集 ----------

def ru_chars():
    cps = set()
    for a, b in RU_RANGES:
        cps.update(range(a, b + 1))
    return cps


def zh_chars(text):
    """汉语字体子集的字符：全角标点和 text 里出现的全部汉字。"""
    cps = set()
    for a, b in ZH_BASE:
        cps.update(range(a, b + 1))
    cps.update(ord(c) for c in text if 0x3400 <= ord(c) <= 0x9FFF or 0xF900 <= ord(c) <= 0xFAFF)
    return cps


def subset(name, cps):
    """裁出字体子集，返回 woff2 字节；按（字体、字符集）缓存在 build/fontcache/。"""
    src, fam, _ = FONTS[name]
    key = hashlib.sha1((name + "".join(map(chr, sorted(cps)))).encode()).hexdigest()[:16]
    cache = ROOT / "build" / "fontcache" / f"{name}-{key}.woff2"
    if cache.exists():
        return cache.read_bytes()
    from fontTools import subset as fsub
    from fontTools.ttLib import TTCollection, TTFont
    if fam:
        idx = next(i for i, t in enumerate(TTCollection(src).fonts) if t["name"].getDebugName(1) == fam)
        f = TTFont(src, fontNumber=idx)
    else:
        f = TTFont(src)
    opt = fsub.Options()
    opt.flavor = "woff2"
    opt.layout_features = ["*"]
    opt.name_IDs = ["*"]
    sub = fsub.Subsetter(opt)
    sub.populate(unicodes=cps)
    sub.subset(f)
    f.flavor = "woff2"
    cache.parent.mkdir(parents=True, exist_ok=True)
    f.save(cache)
    return cache.read_bytes()


def font_bytes(text):
    """全部字体子集：俄文字体字符固定，汉语字体按 text 里的汉字裁。"""
    ru, zh = ru_chars(), zh_chars(text)
    return {n: subset(n, ru if FONTS[n][2] == "ru" else zh) for n in FONTS}


def write_shared_fonts(text):
    """多页版的共用字体：web/shared/fonts/（汉字取全部练习册、试卷和网页程序里的）。"""
    FONT_DIR.mkdir(parents=True, exist_ok=True)
    for n, b in font_bytes(text).items():
        p = FONT_DIR / f"{n}.woff2"
        if not p.exists() or p.read_bytes() != b:
            p.write_bytes(b)
    lic = FONT_DIR / "OFL.txt"
    lic.write_text("PT Serif, PT Sans: Copyright (c) 2010 ParaType Inc., SIL Open Font License 1.1.\n"
                   "Noto Serif CJK, Noto Sans CJK: Copyright 2014-2021 Adobe (http://www.adobe.com/), SIL Open Font License 1.1.\n"
                   "Full license: https://openfontlicense.org\n", encoding="utf-8")


def all_text():
    """多页版字体要覆盖的全部文字：练习册、试卷 YAML 和网页程序。"""
    parts = []
    for p in [*ROOT.glob("workbook/*.yaml"), *ROOT.glob("exams/*.yaml"), *ROOT.glob("tools/*web*.py"),
              *SHARED.glob("*.js"), *(ROOT / "web" / "exams").glob("*.js"), ROOT / "docs" / "试卷题目用语.md"]:
        if p.exists():
            parts.append(p.read_text(encoding="utf-8"))
    return "".join(parts)


def inline_css(css, text):
    """base.css 里的字体 url("fonts/X.woff2") 换成按 text 裁出的子集的 data URI（单文件版）。"""
    fb = font_bytes(text)

    def rep(m):
        return 'url("data:font/woff2;base64,' + base64.b64encode(fb[m.group(1)]).decode("ascii") + '")'
    return re.sub(r'url\("fonts/([^"]+)\.woff2"\)', rep, css)


# ---------- 题目数据 ----------

JUDGE = ("正确", "有错")
CASE_ORDER = ["第一格", "第二格", "第三格", "第四格", "第五格", "第六格"]


def classify_mode(g):
    """分类题的呈现：两栏是“正确 / 有错”的判断题每题一对按钮 "tf"；词条是长句的每题一排按钮 "seg"；其余拖拽 "drag"。"""
    bins = [workbook.plain(s(b)).strip() for b in g["bins"]]
    if len(bins) == 2 and JUDGE[0] in bins[0] and JUDGE[1] in bins[1]:
        return "tf"
    if max(len(workbook.plain(s(it["text"]))) for it in g["items"]) > 34:
        return "seg"
    return "drag"


def choice_options(g, j):
    """矩阵里答案是汉语类别（格、体）、m / f / n，或表头写“还是”的列：改成一排按钮，返回选项；否则 None。"""
    vals = [workbook.plain(s(r["cells"][j])).strip() for r in g["rows"]]
    head = workbook.plain(s(g["cols"][j]))
    if all(v in ("m", "f", "n") for v in vals):
        return ["m", "f", "n"]
    if any(re.search(r"[\u4e00-\u9fff]", v) for v in vals) or "还是" in head:
        opts = [s(r["cells"][j]) for r in g["rows"]]
        opts = list(dict.fromkeys(opts))
        if all(workbook.plain(o) in CASE_ORDER for o in opts):
            opts = [c for c in CASE_ORDER if c in [workbook.plain(o) for o in opts]]
        if "还是" in head:   # “не́сколько 还是 немно́го”：按表头的顺序
            parts = [p.strip() for p in s(g["cols"][j]).split("还是")]
            want = [re.sub(r"\[([^\[\]]*)\]\{[^}]*\}", r"\1", p) for p in parts]
            if all(any(workbook.plain(o) == workbook.plain(w) for w in want) for o in opts):
                opts = [o for w in want for o in opts if workbook.plain(o) == workbook.plain(w)] or opts
        return opts
    return None


def clean_group(g):
    """YAML → 页面数据：标量统一成字符串；矩阵算出哪些列是按钮列、一列题的前置词。"""
    t = g.get("type")
    out = {"id": s(g.get("id")), "type": t, "task": s(g.get("task")), "why": s(g.get("why"))}
    if t == "matrix":
        cols = [s(c) for c in g["cols"]]
        given = sorted({int(x) for x in (g.get("given") or [0])})
        todo = [j for j in range(len(cols)) if j not in given]
        out["cols"], out["given"] = cols, given
        out["choice"] = {str(j): o for j in todo if (o := choice_options(g, j))}
        rows = []
        # 一列题：“前置词 ＿＿”与印刷版一样把前置词印在题面（原形本身带前置词的改错、改写题除外）
        one = len(todo) == 1 and str(todo[0]) not in out["choice"]
        split = one and not any(workbook.PREP.match(workbook.plain_ru(r["cells"][given[0]])) for r in g["rows"])
        for r in g["rows"]:
            cells = [s(c) for c in r["cells"]]
            prep = ""
            if split:
                prep, _ = workbook.split_prep(cells[todo[0]])
            rows.append({"cells": cells, "prep": prep, "hint": s(r.get("hint")), "gloss": s(r.get("gloss")) if r.get("new") or r.get("gloss") else ""})
        out["rows"] = rows
        hs = {s(r.get("hint")) for r in g["rows"]}
        out["shared_hint"] = hs.pop() if len(hs) == 1 and "" not in hs else ""
    elif t == "classify":
        out["bins"] = [s(b) for b in g["bins"]]
        out["mode"] = classify_mode(g)
        out["items"] = [{"text": s(it["text"]), "answer": s(it["answer"]), "hint": s(it.get("hint")),
                         "gloss": s(it.get("gloss"))} for it in g["items"]]
    elif t == "fill":
        out["items"] = [{"stem": s(it["stem"]), "accept": [s(a) for a in it.get("accept") or []],
                         "hint": s(it.get("hint")), "gloss": s(it.get("gloss")) if it.get("new") else ""}
                        for it in g["items"]]
    return out


def units(g):
    """一组里判分的单位数（与页面脚本一致：矩阵按格，其余按小题）。"""
    if g["type"] == "matrix":
        return len(g["rows"]) * (len(g["cols"]) - len(g["given"]))
    return len(g.get("items") or [])


CSS = r"""
:root { --acc-t: color-mix(in srgb, var(--ink) 7%, transparent); --good-t: color-mix(in srgb, var(--good) 9%, transparent); --bad-t: color-mix(in srgb, var(--bad) 9%, transparent); }
html { overflow-x: hidden; }
.page { max-width: 1120px; margin: 0 auto; padding: 0 16px 96px; overflow-wrap: break-word; }
.running { font: 13px var(--sans); color: var(--muted); padding-top: 22px; }
.running a { text-decoration: none; }
.wb-no { margin-top: 12px; font: 700 15px var(--sans); color: var(--accent); }
h1 { font-size: 30px; line-height: 1.25; margin: 2px 0; font-weight: 700; text-wrap: balance; }
.lessons { font: 14px var(--sans); color: var(--muted); }
.bar { position: sticky; top: 0; z-index: 6; background: var(--paper); border-bottom: 2px solid var(--accent);
  display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; padding: 8px 0; margin-top: 12px; font: 14px var(--sans); color: var(--muted); }
.bar b { color: var(--ink); font-variant-numeric: tabular-nums; }
.bar .sp { flex: 1; }
.task { font-weight: 700; margin: 26px 0 8px; }
.task .tn { color: var(--accent); }
.item { padding: 9px 0 4px; border-bottom: 1px solid var(--rule); }
.num { font: 15px var(--serif); color: var(--muted); font-variant-numeric: tabular-nums; margin-right: 8px; }
.item.ok .num, tr.ok td.n { color: var(--good); font-weight: 700; }
.item.no .num, tr.no td.n { color: var(--bad); font-weight: 700; }
.note { font: 13px var(--sans); color: var(--muted); margin-left: 6px; }
.stem { font-size: 18px; line-height: 1.9; }
.stem input.ans { width: var(--w, 6em); max-width: 100%; margin: 0 3px; }
.pre { margin-right: 4px; flex: none; white-space: nowrap; }
/* 一排按钮：题干和按钮同一基线，判分只改颜色、不改行高 */
.item.tf, .item.seg { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 16px; padding: 10px 0; }
.item.tf .q { flex: 1 1 18em; min-width: 0; }
.item.seg .q { flex: 1 1 100%; }
.seg { display: flex; flex-wrap: wrap; gap: 6px; align-items: baseline; }
.seg button { font: 14px/20px var(--sans); padding: 3px 12px; border: 1px solid var(--rule); background: var(--paper); color: var(--ink); border-radius: 999px; cursor: pointer; }
.seg button .ru { font-family: var(--ru-sans); }
.item.tf .seg { gap: 0; margin-left: auto; flex: 0 0 auto; }
.item.tf .seg button { border-radius: 0; min-width: 4.2em; }
.item.tf .seg button:first-child { border-radius: 999px 0 0 999px; }
.item.tf .seg button:last-child { border-radius: 0 999px 999px 0; margin-left: -1px; }
.seg button[aria-pressed="true"] { border-color: var(--ink); background: var(--acc-t); position: relative; }
.seg button.right { border-color: var(--good); color: var(--good); position: relative; }
.seg button.right[aria-pressed="true"] { background: var(--good-t); }
.seg button.wrong { border-color: var(--bad); color: var(--bad); background: var(--bad-t); position: relative; }
td .seg button { font-size: 13.5px; padding: 2px 10px; }
/* 拖拽分类 */
.pool { display: flex; flex-wrap: wrap; align-content: flex-start; gap: 8px; min-height: 54px; padding: 10px; margin: 6px 0 12px; border: 1px dashed var(--rule); border-radius: 10px; background: var(--tint); }
.bins { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }
.bin { display: flex; flex-direction: column; border: 1px solid var(--rule); border-radius: 10px; overflow: hidden; min-width: 0; }
.bh { font: 700 13.5px/1.4 var(--sans); text-align: center; padding: 7px 10px; background: var(--tint); border-bottom: 1px solid var(--rule); }
.bh .ru { font-family: var(--ru-sans); }
.bin .bz { flex: 1; display: flex; flex-wrap: wrap; align-content: flex-start; gap: 8px; min-height: 66px; padding: 10px; }
.bz { transition: background .12s; outline: none; }
.bz:focus-visible { box-shadow: inset 0 0 0 2px var(--ink); }
.picking .bz { cursor: pointer; background: var(--acc-t); }
.bz.over { background: var(--acc-t); box-shadow: inset 0 0 0 2px var(--ink); }
.dchip { font: 16px/1.5 var(--ru-serif); text-align: left; padding: 4px 12px; border: 1px solid var(--rule); border-radius: 8px; background: var(--paper); color: var(--ink); cursor: grab; touch-action: none; user-select: none; -webkit-user-select: none; max-width: 100%; box-shadow: 0 1px 2px rgba(0,0,0,.06); }
.dchip .note { font-size: 12px; margin-left: 6px; }
.dchip .to { font: 12.5px var(--sans); color: var(--bad); margin-left: 6px; white-space: nowrap; }
.dchip .to:empty { display: none; }
.dchip[aria-pressed="true"] { border-color: var(--ink); box-shadow: 0 0 0 2px var(--acc-t), 0 1px 2px rgba(0,0,0,.06); }
.dchip.right { border-color: var(--good); background: var(--good-t); }
.dchip.wrong { border-color: var(--bad); background: var(--bad-t); }
.dragging { opacity: .3; }
.drag-ghost { position: fixed !important; left: 0; top: 0; z-index: 20; margin: 0 !important; pointer-events: none; box-shadow: 0 8px 22px rgba(0,0,0,.2) !important; }
.gact.end { margin-top: 28px; }
.gact { display: flex; align-items: center; gap: 12px; margin: 10px 0 0; font: 14px var(--sans); color: var(--muted); }
details.why { font-size: 14.5px; margin: 10px 0 4px; background: var(--tint); border-radius: 4px; padding: 6px 12px; }
details.why summary { font: 700 13px var(--sans); color: var(--accent); cursor: pointer; }
details.why div { white-space: pre-line; margin-top: 4px; }
.tr { color: var(--muted); }
.fb { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; height: 22px; line-height: 22px; }
.fb * { line-height: 22px; vertical-align: top; }
.fb .st { color: var(--muted); margin-left: 8px; }
table.mx { border-collapse: collapse; width: 100%; margin: 4px 0; font-size: 16px; table-layout: auto; }
table.mx th { font: 700 13px var(--sans); text-align: left; color: var(--muted); border-bottom: 1.5px solid var(--ink); padding: 5px 6px; }
table.mx th .ru { font-family: var(--ru-sans); }
table.mx td { border-bottom: 1px solid var(--rule); padding: 6px 6px 0; vertical-align: baseline; }   /* 题干与答案文字同一基线 */
table.mx td.n { width: 2.2em; color: var(--muted); font: 14px var(--serif); }
table.mx td.g { font-size: 17px; }
table.mx td.g > span:first-child { white-space: nowrap; }
table.mx td.g .note { min-width: 5em; }
table.mx td.g .note { display: block; margin: 0; }
table.mx td.a .cell { display: flex; align-items: baseline; }
table.mx td.a input.ans { flex: 1 1 auto; width: 100%; }
table.mx td.a .fb { font-size: 13px; }
@media (max-width: 600px) {
  table.mx, table.mx tbody, table.mx tr, table.mx td { display: block; width: 100%; }
  table.mx thead { display: none; }
  table.mx tr { position: relative; padding: 8px 0 4px 2em; border-bottom: 1px solid var(--rule); }
  table.mx td { border: 0; padding: 2px 0; }
  table.mx td.n { position: absolute; left: 0; top: 10px; width: auto; padding: 0; }
  table.mx td.a::before { content: attr(data-label); display: block; font: 12px var(--sans); color: var(--muted); }
  table.mx.one tr { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 12px; padding-left: 0; }
  table.mx.one td.g { flex: 0 1 auto; width: auto; max-width: 48%; }
  table.mx.one td.a { flex: 1 1 8em; width: auto; }
  table.mx.one td.a::before { display: none; }
  table.mx.one td.n { position: static; flex: 0 0 1.4em; }
  .bins { grid-template-columns: 1fr; }
  h1 { font-size: 25px; }
  .bar { gap: 6px; }
  .bar .kbd-btn { padding: 4px 8px; }
}
nav.pn { display: flex; justify-content: space-between; gap: 12px; margin-top: 32px; font: 14px var(--sans); }
nav.pn a { text-decoration: none; }
.lead { color: var(--muted); margin: 4px 0 0; font: 14px var(--sans); }
.toc h2 { font: 700 15px var(--sans); color: var(--accent); margin: 28px 0 6px; }
.toc ul { list-style: none; margin: 0; padding: 0; }
.toc li a { display: flex; align-items: baseline; gap: 10px; padding: 8px 0; border-bottom: 1px solid var(--rule); color: inherit; text-decoration: none; }
.toc li a:hover .t { color: var(--accent); }
.toc .no { flex: 0 0 4.6em; color: var(--accent); font: 700 14px var(--sans); }
.toc .t { flex: 1; min-width: 0; }
.toc .ls { display: block; font: 13px var(--sans); color: var(--muted); }
.toc .pg { flex: 0 0 auto; font: 13px var(--sans); color: var(--muted); text-align: right; font-variant-numeric: tabular-nums; }
.toc .pg .bar2 { display: block; width: 64px; height: 4px; background: var(--rule); border-radius: 2px; margin: 3px 0 0 auto; overflow: hidden; }
.toc .pg .bar2 i { display: block; height: 100%; background: var(--good); }
.toc .pg.full { color: var(--good); }
.sum { font: 14px var(--sans); color: var(--muted); margin-top: 14px; }
.wlink { display: inline-block; margin-top: 12px; font: 700 14px var(--sans); color: var(--accent); text-decoration: none; border: 1px solid var(--accent); border-radius: 3px; padding: 4px 12px; }
.wlink[hidden] { display: none; }
.task .from { font: 400 13px var(--sans); color: var(--muted); }
.wtabs { display: flex; gap: 8px; flex-wrap: wrap; margin: 10px 0 4px; font: 14px var(--sans); }
.wtabs a { text-decoration: none; color: var(--muted); border: 1px solid var(--rule); border-radius: 3px; padding: 3px 12px; }
.wtabs a.on { color: var(--paper); background: var(--ink); border-color: var(--ink); }
.wlv { font: 13px var(--sans); color: var(--muted); }
"""


COMMON_JS = r"""
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const ruEl = (tag, cls, text) => { const e = el(tag, (cls ? cls + " " : "") + "ru", text); e.lang = "ru"; return e; };
const lsGet = (k, d) => { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} };
const lsDel = (k) => { try { localStorage.removeItem(k); } catch (e) {} };
/* [俄语]{.ru}、[[што]]{.tr}、[x]{.ru .syl} → span；没有标记也没有汉字的整段按俄语排 */
const MARK = /\[\[([^\[\]]*)\]\]\{\.tr\}|\[([^\[\]]*)\]\{\.([\w-]+)((?:\s+\.[\w-]+)*)\}/g;
const HAN = /[\u3400-\u9fff\uff01-\uff5e\u3000-\u303f]/;
function rich(tag, cls, text) {
  text = String(text == null ? "" : text);
  const e = el(tag, cls);
  if (!/\]\{\./.test(text) && !HAN.test(text)) { e.lang = "ru"; e.classList.add("ru"); e.textContent = text; return e; }
  let last = 0;
  for (const m of text.matchAll(MARK)) {
    e.append(text.slice(last, m.index));
    if (m[1] != null) e.append(el("span", "tr ru", "[" + m[1] + "]"));
    else {
      const extra = (m[4] || "").replace(/\./g, " ").trim();
      const sp = el("span", m[3] + (extra ? " " + extra : ""), m[2]);
      if (m[3] === "ru" || /\bru\b/.test(extra)) { sp.lang = "ru"; sp.classList.add("ru"); }
      e.append(sp);
    }
    last = m.index + m[0].length;
  }
  e.append(text.slice(last));
  return e;
}
/* 汉语为主的文字：没有标记时，夹在汉字里的俄文词单独标成俄语 */
function zhRich(tag, cls, text) {
  text = String(text == null ? "" : text);
  if (/\]\{\./.test(text) || !HAN.test(text)) return rich(tag, cls, text);
  const e = el(tag, cls); let last = 0;
  for (const m of text.matchAll(/[А-Яа-яЁё\u0301][А-Яа-яЁё\u0301 ,.\/-]*[А-Яа-яЁё\u0301]|[А-Яа-яЁё]/g)) {
    e.append(text.slice(last, m.index), ruEl("span", null, m[0])); last = m.index + m[0].length;
  }
  e.append(text.slice(last));
  return e;
}
const plain = RuGrade.plain;
/* 把题干里的空位 ___（可能在 [..]{.ru} 标记里面）换成 make(k) 给的元素，返回空位数 */
function withGaps(node, make) {
  const tw = document.createTreeWalker(node, NodeFilter.SHOW_TEXT), hits = [];
  while (tw.nextNode()) if (tw.currentNode.data.includes("___")) hits.push(tw.currentNode);
  let k = 0;
  hits.forEach((t) => {
    const f = document.createDocumentFragment();
    t.data.split(/_{3,}/).forEach((p, i, a) => { if (p) f.append(p); if (i < a.length - 1) f.append(make(k++)); });
    t.replaceWith(f);
  });
  return k;
}
/* 指针拖拽（鼠标、触屏通用）：拖动超过 6px 才算拖，松手时 target(x, y) 给出落点，drop(落点)；拖过之后的 click 不算点选 */
function dragify(node, target, drop) {
  let d = null;
  const end = (e, ok) => {
    if (!d) return;
    if (d.on) {
      clearInterval(d.timer); d.ghost.remove(); node.classList.remove("dragging");
      if (d.over) d.over.classList.remove("over");
      const t = ok ? target(e.clientX, e.clientY) : null;
      node.dataset.dragged = "1"; setTimeout(() => { delete node.dataset.dragged; }, 0);
      if (t) drop(t);
    }
    d = null;
  };
  node.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    d = { x: e.clientX, y: e.clientY, on: false };
    try { node.setPointerCapture(e.pointerId); } catch (_) {}
  });
  node.addEventListener("pointermove", (e) => {
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (!d.on) {
      if (dx * dx + dy * dy < 36) return;
      const r = node.getBoundingClientRect();
      d.on = true; d.ox = d.x - r.left; d.oy = d.y - r.top;
      d.ghost = node.cloneNode(true); d.ghost.classList.add("drag-ghost"); d.ghost.removeAttribute("id");
      d.ghost.style.width = r.width + "px"; document.body.append(d.ghost);
      node.classList.add("dragging");
      d.timer = setInterval(() => {   /* 指针停在窗口上下边缘时持续滚动 */
        if (!d) return;
        const v = d.ly < 56 ? -10 : d.ly > innerHeight - 56 ? 10 : 0;
        if (v) { window.scrollBy(0, v); hover(d.lx, d.ly); }
      }, 16);
    }
    d.lx = e.clientX; d.ly = e.clientY;
    d.ghost.style.transform = "translate(" + (e.clientX - d.ox) + "px," + (e.clientY - d.oy) + "px)";
    hover(e.clientX, e.clientY);
  });
  function hover(x, y) {
    const t = target(x, y);
    if (t !== d.over) { if (d.over) d.over.classList.remove("over"); if (t) t.classList.add("over"); d.over = t; }
  }
  node.addEventListener("pointerup", (e) => end(e, true));
  node.addEventListener("pointercancel", (e) => end(e, false));
}
"""


PAGE_JS = r"""
/* ---------- 作答记录：localStorage，键 rwb1:<页面名>，{ v: 作答, ok: 判分结果, total, done, right } ---------- */
const KEY = "rwb1:" + D.file;
const WKEY = "rwb1:__wrong";
const S = lsGet(KEY, null) || {};
S.v = S.v || {}; S.ok = S.ok || {};
const save = () => { S.total = D.total; S.done = Object.keys(S.ok).length; S.right = Object.values(S.ok).filter(Boolean).length; lsSet(KEY, S); };
function updateScore() {
  const done = Object.keys(S.ok).length, right = Object.values(S.ok).filter(Boolean).length;
  const s = $("score"); s.textContent = "";
  s.append("已做 ", el("b", null, done + " / " + D.total), "　答对 ", el("b", null, String(right)));
}
const NUM = "一二三四五六七八九";
const zhNum = (n) => n < 10 ? NUM[n - 1] : (n < 20 ? "" : NUM[Math.floor(n / 10) - 1]) + "十" + (n % 10 ? NUM[n % 10 - 1] : "");

function kin(id, label) {
  const i = RuInput.attach(el("input", "ans"));
  i.value = S.v[id] || "";
  if (label) i.setAttribute("aria-label", label);
  i.addEventListener("input", () => {
    S.v[id] = i.value;
    if (id in S.ok) { delete S.ok[id]; updateScore(); }
    i.classList.remove("ok", "no");
    save();
  });
  return i;
}
/* 文字答案：对或错；输入有问题（拉丁字母、汉字）时只提示，不判分 */
function judgeText(inp, fb, list, show) {
  RuInput.flush(inp);
  const v = inp.value;
  if (!v.trim()) { fb.textContent = ""; fb.className = "fb"; inp.classList.remove("ok", "no"); return null; }
  const r = RuGrade.check(v, list);
  fb.textContent = "";
  if (r.warn) { fb.className = "fb no"; fb.textContent = r.warn; inp.classList.remove("ok", "no"); return null; }
  inp.classList.toggle("ok", r.ok); inp.classList.toggle("no", !r.ok);
  fb.className = "fb " + (r.ok ? "ok" : "no");
  if (r.ok) { fb.append("✓"); if (r.stress) fb.append(el("span", "st", "重音："), ruEl("span", null, plain(r.stress))); }
  else fb.append("正确答案：", ruEl("span", null, (show || list).map(plain).join(" / ")));
  return r.ok;
}
/* 一排按钮（选择）：返回 { node, get, judge(answer) } */
function segPick(id, opts, onPick) {
  const seg = el("div", "seg"); seg.setAttribute("role", "group");
  let pick = opts.includes(S.v[id]) ? S.v[id] : null;
  const btns = opts.map((o) => {
    const c = el("button"); c.type = "button"; c.append(zhRich("span", null, o)); c.dataset.o = o;
    c.setAttribute("aria-pressed", String(pick === o));
    c.onclick = () => {
      pick = o; S.v[id] = o;
      if (id in S.ok) { delete S.ok[id]; updateScore(); }
      save();
      btns.forEach((x) => { x.setAttribute("aria-pressed", String(x === c)); x.classList.remove("right", "wrong"); });
      if (onPick) onPick();
    };
    seg.append(c); return c;
  });
  return {
    node: seg, get: () => pick,
    judge: (ans) => {
      if (!pick) return null;
      const ok = pick === ans;
      btns.forEach((x) => { x.classList.toggle("right", x.dataset.o === ans); x.classList.toggle("wrong", !ok && x.dataset.o === pick); });
      return ok;
    },
  };
}

const root = $("groups");
D.groups.forEach((g, gi) => {
  const sec = el("section", "grp " + g.type);
  sec.id = g.id;
  let task = g.task;
  if (g.type === "matrix" && g.shared_hint && g.cols.length - g.given.length > 1) task = task.replace(/。$/, "") + "（" + g.shared_hint + "）。";
  const tp = el("p", "task"); tp.append(el("span", "tn", zhNum(gi + 1) + "、"), zhRich("span", null, task));
  sec.append(tp);
  const units = [];   /* { id, key, check() → true / false / null（未作答） }；key 是错题本里的题（矩阵按行，其余按小题） */
  const keyOf = (it, i) => it && it.src ? it.src.f + "|" + it.src.g + "|" + it.src.i : D.file + "|" + g.id + "|" + i;
  if (g.from) { const fr = el("span", "from", g.from); tp.prepend(fr); }
  const body = el("div"); sec.append(body);

  if (g.type === "matrix") {
    const todo = g.cols.map((_, j) => j).filter((j) => !g.given.includes(j));
    const t = el("table", "mx" + (todo.length === 1 ? " one" : "")); const th = el("thead"); const hr = el("tr");
    hr.append(el("th"));
    g.given.concat(todo).forEach((j) => hr.append(zhRich("th", null, g.cols[j])));
    th.append(hr); t.append(th);
    const tb = el("tbody");
    g.rows.forEach((r, i) => {
      const tr = el("tr");
      tr.append(el("td", "n", String(i + 1)));
      g.given.forEach((j, gk) => {
        const td = el("td", "g"); td.append(rich("span", null, r.cells[j]));
        const bits = [];
        if (gk === 0 && r.hint && !(g.shared_hint && todo.length > 1)) bits.push(r.hint);
        if (gk === 0 && r.gloss) bits.push(r.gloss);
        if (bits.length) td.append(zhRich("span", "note", bits.join("；")));
        tr.append(td);
      });
      const cellsOk = {};
      const mark = () => {
        const vals = Object.values(cellsOk);
        tr.classList.toggle("ok", vals.length === todo.length && vals.every(Boolean));
        tr.classList.toggle("no", vals.some((x) => !x));
      };
      todo.forEach((j) => {
        const id = g.id + "-" + i + "-" + j;
        const td = el("td", "a"); td.dataset.label = plain(g.cols[j]);
        const opts = g.choice[String(j)];
        if (opts) {
          const sp = segPick(id, opts, () => { delete cellsOk[j]; tr.classList.remove("ok", "no"); });
          td.append(sp.node); tr.append(td);
          units.push({ id, key: keyOf(r, i), check: () => { const ok = sp.judge(r.cells[j]); if (ok === null) delete cellsOk[j]; else cellsOk[j] = ok; mark(); return ok; } });
          return;
        }
        const cell = el("div", "cell");
        if (r.prep) cell.append(ruEl("span", "pre", r.prep));
        const inp = kin(id, (i + 1) + "．" + plain(g.cols[j]));
        const fb = el("div", "fb");
        cell.append(inp); td.append(cell, fb); tr.append(td);
        /* 题面印了前置词：只写名词也对，连前置词写也对 */
        const full = r.cells[j], list = [full];
        if (r.prep) list.push(plain(full).replace(/^\S+\s+/, ""));
        units.push({ id, key: keyOf(r, i), check: () => {
          const ok = judgeText(inp, fb, list, [r.prep ? plain(full).replace(/^\S+\s+/, "") : full]);
          if (ok === null) delete cellsOk[j]; else cellsOk[j] = ok;
          mark();
          return ok;
        } });
      });
      tb.append(tr);
    });
    t.append(tb); body.append(t);
  }

  if (g.type === "classify" && g.mode === "drag") {
    /* 拖拽分类：词条先在上方的池里，拖进（或先点词条、再点栏）各栏；可以拖回池里或换栏 */
    const pool = el("div", "pool bz"); pool.dataset.bin = ""; pool.setAttribute("aria-label", "未归类");
    const bins = el("div", "bins"); const zones = { "": pool };
    g.bins.forEach((b) => {
      const col = el("div", "bin"); const z = el("div", "bz"); z.dataset.bin = b;
      z.setAttribute("aria-label", plain(b));
      col.append(zhRich("div", "bh", b), z); bins.append(col); zones[b] = z;
    });
    Object.values(zones).forEach((z) => { z.tabIndex = 0; z.setAttribute("role", "button"); });
    body.append(pool, bins);
    let sel = null;
    const where = {};
    const chips = g.items.map((it, i) => {
      const c = el("button", "dchip"); c.type = "button"; c.dataset.i = i;
      c.append(rich("span", "tx", it.text));
      const nb = [it.hint, it.gloss].filter(Boolean);
      if (nb.length) c.append(zhRich("span", "note", nb.join("；")));
      const to = el("span", "to"); c.append(to);
      c.onclick = (e) => {
        if (c.dataset.dragged) { delete c.dataset.dragged; return; }
        e.stopPropagation();
        if (sel && sel !== c && c.parentNode !== sel.parentNode) { place(Number(sel.dataset.i), c.parentNode.dataset.bin, true); select(null); return; }
        if (sel === c) select(null); else select(c);
      };
      dragify(c, (x, y) => { const t = document.elementFromPoint(x, y); const z = t && t.closest(".bz"); return z && sec.contains(z) ? z : null; },
        (z) => { place(i, z.dataset.bin, true); select(null); });
      return c;
    });
    function select(c) { sel = c; chips.forEach((x) => x.setAttribute("aria-pressed", String(x === c))); sec.classList.toggle("picking", !!c); }
    function place(i, bin, user) {
      const c = chips[i], z = zones[bin] || pool, id = g.id + "-" + i;
      let next = null; for (const x of z.children) if (Number(x.dataset.i) > i) { next = x; break; }
      z.insertBefore(c, next); where[i] = bin;
      if (user) {
        if (bin) S.v[id] = bin; else delete S.v[id];
        if (id in S.ok) { delete S.ok[id]; updateScore(); }
        c.classList.remove("right", "wrong"); c.lastChild.textContent = ""; save();
      }
    }
    Object.values(zones).forEach((z) => {
      const go = () => { if (sel) { place(Number(sel.dataset.i), z.dataset.bin, true); select(null); } };
      z.addEventListener("click", go);
      z.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === z) { e.preventDefault(); go(); } });
    });
    g.items.forEach((it, i) => place(i, g.bins.includes(S.v[g.id + "-" + i]) ? S.v[g.id + "-" + i] : ""));
    g.items.forEach((it, i) => units.push({ id: g.id + "-" + i, key: keyOf(it, i), check: () => {
      const c = chips[i], b = where[i];
      if (!b) { c.classList.remove("right", "wrong"); c.lastChild.textContent = ""; return null; }
      const ok = b === it.answer;
      c.classList.toggle("right", ok); c.classList.toggle("wrong", !ok);
      c.lastChild.textContent = "";
      if (!ok) c.lastChild.append("→ ", zhRich("span", null, it.answer));
      return ok;
    } }));
  }

  if (g.type === "classify" && g.mode !== "drag") {
    /* 判断题（正确 / 有错）和长句分类：每题一排按钮，点选 */
    g.items.forEach((it, i) => {
      const id = g.id + "-" + i;
      const card = el("div", "item " + g.mode);
      const line = el("div", "q"); line.append(el("span", "num", String(i + 1)), rich("span", "stem", it.text));
      const nb = [it.hint, it.gloss].filter(Boolean);
      if (nb.length) line.append(zhRich("span", "note", nb.join("；")));
      const sp = segPick(id, g.bins, () => card.classList.remove("ok", "no"));
      sp.node.setAttribute("aria-label", "第 " + (i + 1) + " 题");
      card.append(line, sp.node); body.append(card);
      units.push({ id, key: keyOf(it, i), check: () => {
        const ok = sp.judge(it.answer);
        if (ok !== null) { card.classList.toggle("ok", ok); card.classList.toggle("no", !ok); }
        return ok;
      } });
    });
  }

  if (g.type === "fill") {
    g.items.forEach((it, i) => {
      const id = g.id + "-" + i;
      const card = el("div", "item"); const stem = el("div", "stem");
      stem.append(el("span", "num", String(i + 1)));
      const longest = Math.max(4, ...it.accept.map((a) => plain(a).length));
      let inp = null;
      const st = rich("span", null, it.stem);
      const n = withGaps(st, () => {
        inp = kin(id, "第 " + (i + 1) + " 题填空");
        inp.style.setProperty("--w", (Math.min(longest, 22) * 0.62 + 1.6) + "em");
        return inp;
      });
      stem.append(st);
      if (!n) { inp = kin(id, "第 " + (i + 1) + " 题"); inp.style.setProperty("--w", "10em"); stem.append(" ", inp); }
      const bits = [it.hint, it.gloss].filter(Boolean);
      if (bits.length) stem.append(zhRich("span", "note", "（" + bits.join("，") + "）"));
      const fb = el("div", "fb");
      card.append(stem, fb); body.append(card);
      units.push({ id, key: keyOf(it, i), check: () => {
        const ok = judgeText(inp, fb, it.accept, it.accept.slice(0, 1));
        if (ok !== null) { card.classList.toggle("ok", ok); card.classList.toggle("no", !ok); }
        return ok;
      } });
    });
  }

  /* 本组：检查按钮；解析检查后出现，默认折叠 */
  const why = el("details", "why"); why.hidden = true;
  why.append(el("summary", null, "解析"),
    zhRich("div", null, (g.why || "").replace(/第\s*(\d+(?:[–、,，]\d+)*)\s*行/g, "第 $1 题")
      .replace(/([。；）\]\}])\s*(?=第\s*\d+(?:[–、,，]\d+)*\s*题)/g, "$1\n")));
  const showWhy = () => { if (g.why) why.hidden = false; };
  if (units.length) {
    const act = el("div", "gact");
    const go = el("button", "btn", "检查本组"); go.type = "button"; const res = el("span");
    go.onclick = () => {
      let n = 0, r = 0, empty = 0;
      units.forEach((u) => {
        const ok = u.check();
        if (ok === null) { empty++; delete S.ok[u.id]; return; }
        S.ok[u.id] = ok; n++; if (ok) r++;
      });
      res.textContent = "本组答对 " + r + " / " + units.length + (empty ? "（" + empty + " 题未答）" : "");
      /* 错题本（分级复习）：答错的题记进去，回到第 0 级、马上要复习；
         在错题本里答对升一级，下次复习隔 1、3、7、14 天；到第 4 级算“已掌握”，不自动移出 */
      const W = lsGet(WKEY, {}), per = {}, now = Date.now(), DAY = 864e5, GAP = [1, 3, 7, 14];
      units.forEach((u) => { (per[u.key] = per[u.key] || []).push(u.id in S.ok ? S.ok[u.id] : null); });
      for (const [k, vs] of Object.entries(per)) {
        const w = W[k];
        if (vs.some((x) => x === false)) W[k] = { lv: 0, due: now, n: ((w && w.n) || 0) + 1 };
        else if (D.review && w && vs.every((x) => x === true)) { const lv = Math.min((w.lv || 0) + 1, 4); W[k] = Object.assign(w, { lv, due: now + GAP[Math.min(lv, 4) - 1] * DAY }); }
      }
      lsSet(WKEY, W);
      if (n) showWhy();
      save(); updateScore();
    };
    act.append(go, res); sec.append(act);
  }
  sec.append(why);
  root.append(sec);
  if (units.some((u) => u.id in S.ok)) { units.forEach((u) => { if (u.id in S.ok) u.check(); }); showWhy(); }   /* 恢复上次的判分 */
});
updateScore();
RuInput.mountControls($("im-slot"));
$("reset").onclick = () => { if (!confirm("清空本节全部作答？")) return; lsDel(KEY); if (typeof APP !== "undefined") route(); else location.reload(); };
"""


INDEX_JS = r"""
let DD = 0, RR = 0, TT = 0;
document.querySelectorAll(".pg").forEach((p) => {
  const s = lsGet("rwb1:" + p.dataset.file, null) || {};
  const t = Number(p.dataset.total), ok = s.ok || {};
  const done = Object.keys(ok).length, right = Object.values(ok).filter(Boolean).length;
  DD += done; RR += right; TT += t;
  if (!done) { p.textContent = t + " 题"; return; }
  p.textContent = "答对 " + right + " / " + t;
  const b = el("span", "bar2"); const i = el("i"); i.style.width = Math.round(100 * done / t) + "%"; b.append(i); p.append(b);
  if (done === t) p.classList.add("full");
});
if (DD) $("sum").textContent = "已做 " + DD + " / " + TT + " 题，答对 " + RR + " 题。";
const WW = Object.values(lsGet("rwb1:__wrong", {})), wl = $("wlink");
if (wl && WW.length) {
  const due = WW.filter((w) => (w.lv || 0) < 4 && (w.due || 0) <= Date.now()).length;
  wl.hidden = false; wl.querySelector("b").textContent = WW.length + " 题" + (due ? "，今天要复习 " + due + " 题" : "");
}
"""


ROUTER_JS = r"""
/* 单文件版的页内导航：#<页面名> 是某一节，空 hash 是目录；浏览器的后退键可用 */
const appEl = document.getElementById("app");
/* 错题本（#wrong）：从各节数据里挑出记在错题本里的题，组成一节来练；矩阵整行练，其余按小题 */
const LEVEL = ["第 0 级", "第 1 级", "第 2 级", "第 3 级", "已掌握"];
function wrongData(mode) {
  const W = lsGet("rwb1:__wrong", {}), by = {}, now = Date.now();
  const want = (w) => mode === "all" ? true : mode === "done" ? (w.lv || 0) >= 4 : (w.lv || 0) < 4 && (w.due || 0) <= now;
  for (const k of Object.keys(W)) {
    if (!want(W[k])) continue;
    const [f, gid, i] = k.split("|");
    if (!APP.secs[f]) continue;
    (by[f + "|" + gid] = by[f + "|" + gid] || { f, gid, idx: [] }).idx.push(Number(i));
  }
  const groups = [];
  let total = 0;
  for (const sec of APP.order) for (const g of APP.secs[sec].data.groups) {
    const e = by[sec + "|" + g.id];
    if (!e) continue;
    const idx = e.idx.sort((a, b) => a - b), c = JSON.parse(JSON.stringify(g));
    c.id = g.id + "~w"; c.from = APP.secs[sec].title.split("　")[0] + "　";
    const lv = [...new Set(idx.map((i) => (W[sec + "|" + g.id + "|" + i] || {}).lv || 0))].sort();
    c.from += lv.map((x) => LEVEL[x]).join("、") + "　";
    const pick = (xs) => idx.filter((i) => xs[i]).map((i) => Object.assign(xs[i], { src: { f: sec, g: g.id, i } }));
    if (g.type === "matrix") { c.rows = pick(c.rows); total += c.rows.length * (c.cols.length - c.given.length); }
    else { c.items = pick(c.items); total += c.items.length; }
    groups.push(c);
  }
  return { file: "__wrong", total, groups, review: true };
}
function route() {
  const h = decodeURIComponent(location.hash.replace(/^#/, ""));
  const sec = APP.secs[h];
  if (window.RuInput) RuInput.keyboard(false);
  if (/^wrong(-all|-done)?$/.test(h)) {
    const mode = h === "wrong-all" ? "all" : h === "wrong-done" ? "done" : "due";
    const D = wrongData(mode);
    lsDel("rwb1:__wrong-page");
    appEl.innerHTML = APP.wrong;
    document.title = "错题本 · " + APP.title;
    /* 分级统计和切换：今天要复习 / 全部 / 已掌握 */
    const W = Object.values(lsGet("rwb1:__wrong", {})), now = Date.now();
    const cnt = { due: W.filter((w) => (w.lv || 0) < 4 && (w.due || 0) <= now).length, all: W.length, done: W.filter((w) => (w.lv || 0) >= 4).length };
    const tabs = el("div", "wtabs");
    [["due", "#wrong", "今天要复习"], ["all", "#wrong-all", "全部"], ["done", "#wrong-done", "已掌握"]].forEach(([k, href, t]) => {
      const a = el("a", k === mode ? "on" : "", t + " " + cnt[k]); a.href = href; tabs.append(a);
    });
    const lv = el("div", "wlv"); lv.textContent = LEVEL.map((x, i) => x + " " + W.filter((w) => Math.min(w.lv || 0, 4) === i).length).join("　");
    document.querySelector("h1").after(tabs, lv);
    if (D.groups.length) { renderSection(Object.assign(D, { file: "__wrong-page" })); }
    else { document.getElementById("groups").append(el("p", "lead", mode === "due" && cnt.all ? "今天没有要复习的题。" : "这里还没有题。")); document.querySelector(".bar").hidden = true; }
    const r = document.getElementById("reset");
    if (r) { r.textContent = "清空错题本"; r.onclick = () => { if (!confirm("清空错题本？")) return; lsDel("rwb1:__wrong"); route(); }; }
    window.scrollTo(0, 0);
    return;
  }
  appEl.innerHTML = sec ? sec.body : APP.index;
  document.title = sec ? sec.title : APP.title;
  if (sec) renderSection(sec.data); else renderIndex();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
route();
"""


def page_html(title, body, script, shared="../shared"):
    return ('<!doctype html>\n<html lang="zh-Hans"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{html.escape(title)}</title>"
            f'<link rel="stylesheet" href="{shared}/base.css"><style>{CSS}</style></head>\n'
            f"<body>{body}\n"
            f'<script src="{shared}/grade.js"></script><script src="{shared}/ru-input.js"></script>\n'
            f"<script>{script}</script></body></html>\n")


def single_html(title, body, css, script, text=None):
    """单文件页面：base.css（字体按本页文字裁子集后内嵌）、页面样式、grade.js、ru-input.js 和页面脚本全部写进一个文件。"""
    js = lambda n: (SHARED / n).read_text(encoding="utf-8").replace("</script", "<\\/script")
    shared_js = js("grade.js") + js("ru-input.js")
    text = (text or "") + title + body + css + script + shared_js
    return ('<!doctype html>\n<html lang="zh-Hans"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{html.escape(title)}</title>"
            f"<style>{inline_css((SHARED / 'base.css').read_text(encoding='utf-8'), text)}</style><style>{css}</style></head>\n"
            f"<body>{body}\n<script>{js('grade.js')}</script><script>{js('ru-input.js')}</script>\n"
            f"<script>{script}</script></body></html>\n")


def collect(src):
    workbook.WB = src
    secs, n = [], 0
    for p in workbook.files():
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        groups = d.get("groups") or []
        if not groups:
            continue
        n += 1
        combined = p.stem.endswith("-综合")
        code = re.match(re.escape(workbook.PREFIX) + r"L\d+", p.stem).group(0)
        lessons = d.get("lessons") or [code]
        topic = re.sub(r"^(第\s*\d+\s*课|综合练习)\s*", "", str(d.get("heading", ""))).strip()
        if combined:
            topic = "综合：" + topic
        gs = [clean_group(g) for g in groups]
        lmd = ROOT / "lessons" / f"{code}.md"
        unit = book.front_matter(lmd.read_text(encoding="utf-8")).get("unit", "") if lmd.exists() else ""
        secs.append({"no": n, "file": page_name(p.stem), "topic": topic, "span": workbook.span(lessons),
                     "unit": str(unit), "groups": gs, "total": sum(units(g) for g in gs)})
    return secs


def build(bk, src, out, custom):
    workbook.PREFIX = "" if bk == 1 else f"B{bk}-"
    book_title = book.BOOK_NAME[bk] + "练习册"
    index_file = "index.html" if bk == 1 else f"B{bk}-index.html"
    secs = collect(src)
    if not secs:
        sys.exit(f"{src} 下没有 {workbook.PREFIX}L*.yaml")
    out.mkdir(parents=True, exist_ok=True)
    shared = SHARED.as_uri() if custom else "../shared"
    pat = re.compile(re.escape(workbook.PREFIX) + r"L\d+(-mix)?\.html")
    for old in out.glob("*.html"):   # 删掉已不存在的节
        if pat.fullmatch(old.name):
            old.unlink()
    md_inline = workbook.md_inline

    def sec_body(k, link):
        sec = secs[k]
        prev = f'<a href="{link(secs[k - 1]["file"])}">← 练习 {secs[k - 1]["no"]}</a>' if k > 0 else "<span></span>"
        nxt = f'<a href="{link(secs[k + 1]["file"])}">练习 {secs[k + 1]["no"]} →</a>' if k + 1 < len(secs) else "<span></span>"
        home = link(None)
        return (f'<div class="page"><div class="running"><a href="{home}">俄语教程 {book_title}</a>'
                + (f' · {html.escape(sec["unit"])}' if sec["unit"] else "") + "</div>"
                f'<div class="wb-no">练习 {sec["no"]}</div><h1>{md_inline(sec["topic"])}</h1>'
                f'<div class="lessons">{sec["span"]}</div>'
                '<div class="bar"><span id="score"></span><span class="sp"></span><span id="im-slot" style="display:contents"></span></div>'
                '<main id="groups"></main>'
                '<div class="gact end"><button class="btn ghost" id="reset" type="button">重做本节</button></div>'
                f'<nav class="pn">{prev}<a href="{home}">目录</a>{nxt}</nav></div>')

    wrong_link = ""

    def wrong_body(home):
        return (f'<div class="page"><div class="running"><a href="{home}">俄语教程 {book_title}</a></div>'
                '<h1>错题本</h1>'
                '<div class="bar"><span id="score"></span><span class="sp"></span><span id="im-slot" style="display:contents"></span></div>'
                '<main id="groups"></main>'
                '<div class="gact end"><button class="btn ghost" id="reset" type="button">清空错题本</button></div>'
                f'<nav class="pn"><span></span><a href="{home}">目录</a><span></span></nav></div>')

    def index_body(link):
        items, unit = [], None
        for sec in secs:
            if sec["unit"] != unit:
                if unit is not None:
                    items.append("</ul>")
                unit = sec["unit"]
                items.append(f"<h2>{html.escape(unit or '其他')}</h2><ul>")
            items.append(f'<li><a href="{link(sec["file"])}"><span class="no">练习 {sec["no"]}</span>'
                         f'<span class="t">{md_inline(sec["topic"])}<span class="ls">{sec["span"]}</span></span>'
                         f'<span class="pg" data-file="{sec["file"]}" data-total="{sec["total"]}"></span></a></li>')
        items.append("</ul>")
        return (f'<div class="page"><div class="running">俄语教程</div><h1>{book_title}</h1>'
                f'<p class="lead">{len(secs)} 节 · {total} 题</p>'
                f'<div class="sum" id="sum"></div>{wrong_link}<nav class="toc">{"".join(items)}</nav></div>')

    total = sum(sec["total"] for sec in secs)
    page_link = lambda f: f"{f}.html" if f else index_file
    for k, sec in enumerate(secs):
        data = {"file": sec["file"], "total": sec["total"], "groups": sec["groups"]}
        script = ("const D = " + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + ";\n" + COMMON_JS + PAGE_JS)
        title = f"练习 {sec['no']}　{workbook.plain(sec['topic'])}"
        (out / f"{sec['file']}.html").write_text(page_html(title, sec_body(k, page_link), script, shared), encoding="utf-8")
    (out / index_file).write_text(page_html(book_title, index_body(page_link), COMMON_JS + INDEX_JS, shared), encoding="utf-8")
    print(out / index_file, f"{len(secs)} 节，{total} 题")
    if custom:
        return
    hash_link = lambda f: f"#{f}" if f else "#"
    wrong_link = '<a class="wlink" id="wlink" href="#wrong" hidden>错题本 · <b></b></a>'
    app = {"title": book_title, "index": index_body(hash_link), "wrong": wrong_body("#"), "order": [sec["file"] for sec in secs],
           "secs": {sec["file"]: {"title": f"练习 {sec['no']}　{workbook.plain(sec['topic'])}", "body": sec_body(k, hash_link),
                                  "data": {"file": sec["file"], "total": sec["total"], "groups": sec["groups"]}}
                    for k, sec in enumerate(secs)}}
    script = ("const APP = " + json.dumps(app, ensure_ascii=False).replace("</", "<\\/") + ";\n" + COMMON_JS
              + "function renderSection(D) {\n" + PAGE_JS + "\n}\nfunction renderIndex() {\n" + INDEX_JS + "\n}\n" + ROUTER_JS)
    f = ROOT / "dist" / f"{book_title}.html"
    f.parent.mkdir(exist_ok=True)
    f.write_text(single_html(book_title, '<div id="app"></div>', CSS, script), encoding="utf-8")
    print(f, f"{f.stat().st_size / 1e6:.1f} MB")


def main(argv):
    books, src, out, custom = [1, 2, 3], ROOT / "workbook", ROOT / "web" / "workbook", False
    while argv:
        a = argv.pop(0)
        if a == "--book":
            books = [int(argv.pop(0))]
        elif a == "--src":
            src, custom = Path(argv.pop(0)).resolve(), True
        elif a == "--out":
            out, custom = Path(argv.pop(0)).resolve(), True
    write_shared_fonts(all_text())
    for bk in books:
        build(bk, src, out, custom)


if __name__ == "__main__":
    main(sys.argv[1:])
