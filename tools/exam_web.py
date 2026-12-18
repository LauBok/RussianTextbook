#!/usr/bin/env python3
"""《第一册期中期末测试》网页版：纯静态、离线可用，托福、GRE 机考式作答，交卷后自动判分。

    python3 tools/exam_web.py            →  单文件版 dist/第一册期中期末测试.html（目录和 20 套在一个文件里，#M01 切换；
                                             字体子集、样式、脚本全部内嵌，0 个外部请求，双击即可离线打开），
                                             调试用的多页版 web/exams/index.html、web/exams/M01.html……（共用 web/shared/）
    python3 tools/exam_web.py M01 F03    →  只生成这几套（单文件版也只含这几套）

页面结构：每套的数据（JSON，题面已由 pandoc 渲染成 HTML 片段）由本脚本生成；交互和样式在 web/exams/exam.js、exam.css（手写）；
俄文输入 web/shared/ru-input.js、判分规范化 web/shared/grade.js、字体和配色 web/shared/base.css（练习册网页共用）。
题干、选项、情境里的题目用语（docs/试卷题目用语.md）和整卷各处 glossary 里的词（各种变化形式，pymorphy3 还原词形）
在页面上加浅灰虚线，点开小浮窗看意思。进度和成绩存在浏览器 localStorage（rexam-<卷号>-state / -result）。
"""
import html
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import book  # noqa: E402
import midfinal as ex  # noqa: E402
from midfinal import CLOZE, ERR, FORM, INSERT, blocks_of, find_highlight, layout, plain, unru  # noqa: E402,F401

ROOT = ex.ROOT
WEB = ROOT / "web" / "exams"
SHARED = ROOT / "web" / "shared"
ONE = ROOT / "dist" / f"{ex.BOOK_TITLE}.html"


class Frags:
    """收集要渲染的 Markdown 片段，一次 pandoc 调用全部渲染（行内片段去掉外层 <p>）。"""

    def __init__(self):
        self.items = []

    def add(self, md, inline=False, pats=None):
        if md is None or str(md).strip() == "":
            return ""
        self.items.append((str(md), inline, pats))
        return {"__frag": len(self.items) - 1}

    def render(self, code):
        if not self.items:
            return []
        src = "\n\nFRAGSEP\n\n".join(m if not inline else m.replace("\n", " ") for m, inline, _ in self.items)
        out = book.pandoc(src, f"{code}w")
        ps = re.split(r"<p>FRAGSEP</p>\s*", out)
        if len(ps) != len(self.items):
            raise SystemExit(f"{code}：片段渲染数目不符（{len(ps)} ≠ {len(self.items)}）")
        res = []
        for (m, inline, pats), p in zip(self.items, ps):
            p = p.strip()
            if inline:
                p = re.sub(r"^<p>(.*)</p>$", r"\1", p, flags=re.S)
            res.append(mark_html(p, pats))
        return res


# ---------- 题目用语、注释词：<span class="gw" data-g="i"> ----------

WORD = re.compile(r"[А-Яа-яЁё\u0301\u0300]+(?:-[А-Яа-яЁё\u0301\u0300]+)*")
_MORPH = None


def morph():
    global _MORPH
    if _MORPH is None:
        try:
            import pymorphy3
            _MORPH = pymorphy3.MorphAnalyzer()
        except Exception:      # noqa: BLE001
            _MORPH = False
    return _MORPH


def nk(w):
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", w).replace("\u0301", "").replace("\u0300", "")).lower().replace("ё", "е")


_keys = {}


def keys(w):
    """词形 → 键的集合：词形本身和各种分析的原形（都去重音、ё→е）。"""
    k = nk(w)
    if k not in _keys:
        s = {k}
        m = morph()
        if m:
            s |= {nk(p.normal_form) for p in m.parse(k)}
        _keys[k] = s
    return _keys[k]


class Gloss:
    """一套试卷的注释表：EXAM.gloss = [[词, 汉语]]；patterns 是 [(键序列, 下标)]，长的在前。"""

    def __init__(self):
        self.rows, self.index = [], {}

    def add(self, word, zh):
        k = (word, zh)
        if k not in self.index:
            self.index[k] = len(self.rows)
            self.rows.append(list(k))
        return self.index[k]

    def patterns(self, entries):
        out = []
        for w, zh in entries:
            toks = WORD.findall(plain(w))
            if not toks:
                continue
            m = morph()
            p = tuple(frozenset({nk(t)} | ({nk(x.normal_form) for x in m.parse(nk(t))[:1]} if m else set())) for t in toks)
            out.append((p, self.add(plain(w), zh)))
        return sorted(out, key=lambda x: -len(x[0]))


def term_entries():
    return [(k, zh) for ks, zh in ex.question_terms() for k in ks]


def glossary_entries(v):
    """整卷各处（题组、小题）的 glossary。"""
    out = []
    if isinstance(v, dict):
        for k, x in v.items():
            if k == "glossary":
                out += [(str(g["ru"]), str(g["zh"])) for g in x or [] if isinstance(g, dict) and g.get("ru") and g.get("zh")]
            else:
                out += glossary_entries(x)
    elif isinstance(v, list):
        for x in v:
            out += glossary_entries(x)
    return out


def mark_text(text, pats):
    """一段纯文字里给词表中的词加 <span class="gw">（返回 HTML）。"""
    text = unicodedata.normalize("NFC", text)
    if not pats or not re.search("[А-Яа-яЁё]", text):
        return html.escape(text, quote=False)
    toks = [(m.start(), m.end(), keys(m.group(0))) for m in WORD.finditer(text)]
    hits, i = [], 0
    while i < len(toks):
        for p, gi in pats:
            n = len(p)
            if i + n <= len(toks) and all(p[j] & toks[i + j][2] for j in range(n)):
                hits.append((toks[i][0], toks[i + n - 1][1], gi))
                i += n
                break
        else:
            i += 1
    out, pos = [], 0
    for s0, e0, gi in hits:
        out += [html.escape(text[pos:s0], quote=False),
                f'<span class="gw" data-g="{gi}">{html.escape(text[s0:e0], quote=False)}</span>']
        pos = e0
    out.append(html.escape(text[pos:], quote=False))
    return "".join(out)


SKIP_CLASSES = ("pno", "sp", "czn", "base", "gw")


def mark_html(h, pats):
    """HTML 片段里只处理文字节点；按钮（插入位置、完形空位）、段号、说话人里不加。"""
    if not pats:
        return h
    parts = re.split(r"(<[^>]+>)", h)
    stack, out = [], []
    for part in parts:
        if part.startswith("<"):
            m = re.match(r"<(/?)([a-zA-Z0-9]+)([^>]*)>", part)
            if m:
                close, tag, attrs = m.group(1), m.group(2).lower(), m.group(3)
                if tag in ("br", "img", "input", "hr", "wbr", "col", "meta") or attrs.rstrip().endswith("/"):
                    pass
                elif close:
                    while stack and stack.pop()[0] != tag:
                        pass
                else:
                    cls = re.search(r'class="([^"]*)"', attrs)
                    cls = cls.group(1).split() if cls else []
                    skip = tag in ("button", "script", "style") or any(c in SKIP_CLASSES for c in cls)
                    stack.append((tag, skip))
            out.append(part)
        elif part and not any(s for _, s in stack):
            out.append(mark_text(html.unescape(part), pats))
        else:
            out.append(part)
    return "".join(out)


def fill(obj, rendered):
    if isinstance(obj, dict):
        if set(obj) == {"__frag"}:
            return rendered[obj["__frag"]]
        return {k: fill(v, rendered) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, rendered) for v in obj]
    return obj


def passage_markup(item, qs):
    """文章 → Markdown（含原始 HTML）：段号、插入位置 <button class="ins">■</button>、加阴影的词 <span class="hl" data-q>。"""
    hls = [(q.get("paragraph"), q["highlight"], n) for n, q in qs if q.get("highlight")]
    done = set()
    out, k = [], 0
    if item.get("title"):
        out.append(f'<p class="ptitle">{html.escape(plain(item["title"]))}</p>')
    for kind, t in blocks_of(unru(item.get("text", ""))):
        if kind != "p":
            out.append(t)
            continue
        k += 1
        pieces, si = [], 0
        for sent, raw in ex.split_sentences(t.replace("\n", " ")):
            if sent is None:
                pieces.append(raw)
                continue
            b = raw
            for p, h, n in hls:
                if n in done or p not in (None, k):
                    continue
                pos = find_highlight(b, h)
                if pos:
                    b = b[:pos[0]] + f'<span class="hl" data-q="{n}">' + b[pos[0]:pos[1]] + "</span>" + b[pos[1]:]
                    done.add(n)
            lead = re.match(r"^\s*", b).group(0)
            pieces.append(f'{lead}<span class="sent" data-p="{k}" data-s="{si}">{b.strip()}</span> ')
            si += 1
        body = "".join(pieces).strip()
        body = INSERT.sub(lambda m: f'<button type="button" class="ins" data-k="{m.group(1)}" aria-label="■{m.group(1)}">■</button>', body)
        sp = re.match(r"^(\[[^\[\]]*\]\{\.sp\})\s*", body)
        if sp:   # 对话：段号、说话人、话语三栏
            out.append(f'<span class="pno">{k}</span>' + sp.group(1) + " " + body[sp.end():])
        else:
            out.append(f'<span class="pno">{k}</span>{body}')
    return '::: {.passage-text lang="ru"}\n' + "\n\n".join(out) + "\n:::\n"


def why_md(w):
    """解析：每个“第 N 空 / 第 N 题”另起一段。"""
    if not w:
        return w
    w = re.sub(r"\s*\n\s*", "\n\n", str(w).strip())
    return re.sub(r"(?<=[。；）])\s*(?=第\s*\d+\s*[空题段])", "\n\n", w)


def exam_data(code, data):
    F = Frags()
    G = Gloss()
    GL = G.patterns(glossary_entries(data))
    T = G.patterns(term_entries() + glossary_entries(data))
    lay = layout(data)
    secs, screens, units, ctx = [], [], [], {}

    def unit(uid, n, lessons, sec, pts=1):
        units.append({"id": uid, "n": n, "pts": pts, "lessons": [str(x) for x in lessons or []], "sec": sec, "scr": len(screens)})

    for si, sec in enumerate(lay):
        secs.append({"key": sec["key"], "no": sec["no"], "title": sec["title"], "minutes": sec["minutes"],
                     "points": ex.sec_points(sec), "count": ex.n_questions(sec)})
        prev = None
        for b in sec["blocks"]:
            t, it = b["type"], b["item"]
            task = F.add(ex.PART_TASK.get(t, ex.READING_TASK), True) if t != prev or t in ("forms", "daily", "cloze", "passage") else None
            if t == "passage":
                task = F.add(ex.READING_TASK, True)
            prev = t
            if t == "forms":
                nums = iter(b["nums"])
                blanks = []

                def inp(m):
                    ans, base = ex.form_answers(m.group(1)), m.group(2).strip()
                    n = next(nums)
                    blanks.append({"n": n, "acc": ans})
                    w = max(3.2, 0.62 * max(len(plain(a).replace("\u0301", "")) for a in ans) + 1.4)
                    return (f'<span class="fwrap"><input type="text" class="fw ans" data-n="{n}" '
                            f'aria-label="第 {n} 题" style="width:{w:.1f}em"><span class="base">({html.escape(base)})</span></span>')
                title = f'<p class="ptitle">{html.escape(plain(it["title"]))}</p>\n\n' if it.get("title") else ""
                body = FORM.sub(inp, unru(it.get("text", "")).strip())
                for bl in blanks:
                    unit(f"q{bl['n']}", bl["n"], it.get("lessons"), si)
                screens.append({"k": "forms", "sec": si, "nums": b["nums"], "task": task,
                                "html": F.add('::: {.passage-text lang="ru"}\n' + title + body + "\n:::\n", pats=GL),
                                "blanks": blanks, "zh": F.add(it.get("passage_zh")), "why": F.add(why_md(it.get("why")))})
            elif t == "cloze":
                nums = dict(zip(ex.cloze_slots(it.get("text", "")), b["nums"]))
                body = CLOZE.sub(lambda m: (f'<button type="button" class="cz" data-n="{nums.get(int(m.group(1)))}">'
                                            f'<span class="czn">{nums.get(int(m.group(1)))}</span><span class="czv"></span></button>'),
                                 unru(it.get("text", "")).strip())
                title = f'<p class="ptitle">{html.escape(plain(it["title"]))}</p>\n\n' if it.get("title") else ""
                blanks = []
                for n, bl, a in zip(b["nums"], it.get("blanks") or [], it.get("answer") or []):
                    blanks.append({"n": n, "opts": [F.add(ex.ru(o), True, GL) for o in bl], "answer": a})
                    unit(f"q{n}", n, it.get("lessons"), si)
                screens.append({"k": "cloze", "sec": si, "nums": b["nums"], "task": task,
                                "html": F.add('::: {.passage-text lang="ru"}\n' + title + body + "\n:::\n", pats=GL),
                                "blanks": blanks, "zh": F.add(it.get("passage_zh")), "why": F.add(why_md(it.get("why")))})
            elif t in ("passage", "daily"):
                cid = f"c{len(ctx)}"
                if t == "passage":
                    ctx[cid] = {"kind": "passage", "html": F.add(passage_markup(it, b["qs"]), pats=GL), "zh": F.add(it.get("passage_zh"))}
                else:
                    ctx[cid] = {"kind": "daily", "html": F.add(it.get("realia", ""), pats=GL), "zh": F.add(it.get("realia_zh"))}
                for n, q in b["qs"]:
                    qt = q.get("qtype", "fact") if t == "passage" else "daily"
                    s = {"k": "q", "sec": si, "n": n, "qt": qt, "ctx": cid, "why": F.add(why_md(q.get("why"))), "task": task}
                    if qt == "insert":
                        s.update(stem=F.add(ex.ru(ex.INSERT_STEM), True, T), sentence=F.add(ex.ru(unru(q.get("sentence", ""))), True, GL),
                                 answer=q.get("answer"))
                    elif qt == "select":
                        s.update(stem=F.add(ex.ru(q.get("stem", "")), True, T), paragraph=int(q.get("paragraph") or 1),
                                 answer=q.get("answer"), opts=[F.add(ex.ru(x), True) for x in ex.select_sentences(it, q)])
                    elif qt == "summary":
                        s.update(stem=F.add(ex.SUMMARY_TASK, True), intro=F.add(ex.ru(unru(q.get("intro", ""))), True, T),
                                 opts=[F.add(ex.ru(o), True, T) for o in q.get("options") or []], answer=q.get("answer"))
                    elif qt == "table":
                        s.update(stem=F.add(ex.TABLE_TASK, True),
                                 cats=[F.add(ex.ru(c), True, T) for c in q.get("categories") or []] + [ex.NONE_CAT],
                                 rows=[F.add(ex.ru(x), True, T) for x in q.get("statements") or []], answer=q.get("answer"))
                    else:
                        s.update(stem=F.add(ex.ru(q.get("stem", "")), True, T), opts=[F.add(ex.ru(o), True, T) for o in q.get("options") or []],
                                 answer=q.get("answer"), hl=n if q.get("highlight") else None)
                    unit(f"q{n}", n, q.get("lessons") or it.get("lessons"), si, ex.qpoints(q if t == "passage" else None))
                    screens.append(s)
            else:
                n = b["n"]
                s = {"k": t, "sec": si, "n": n, "task": task, "why": F.add(why_md(it.get("why"))), "answer": it.get("answer")}
                if t == "choice":
                    s.update(stem=F.add(ex.BLANK.sub('<span class="cb"></span>', ex.ru(it.get("stem", ""))), True, T),
                             opts=[F.add(ex.ru(o), True, T) for o in it.get("options") or []])
                elif t == "completion":
                    txt = ex.BLANK_MARK.sub(lambda m: f'<span class="cb" data-b="{ex.ROMAN.index(m.group(1))}">({m.group(1)})</span>',
                                            ex.ru(it.get("text", "")))
                    s.update(html=F.add(txt, True, GL), blanks=[[F.add(ex.ru(o), True, GL) for o in bl] for bl in it.get("blanks") or []])
                elif t == "equivalence":
                    s.update(html=F.add(ex.BLANK.sub('<span class="cb"></span>', ex.ru(it.get("text", ""))), True, GL),
                             opts=[F.add(ex.ru(o), True, T) for o in it.get("options") or []])
                elif t == "errors":
                    k = iter(range(4))
                    raw = unru(it.get("text", ""))
                    # 句首第一个画线词和后面的词连在一起，不单独成行
                    txt = ERR.sub(lambda m: f'<span class="eseg" role="button" tabindex="0" data-k="{next(k, 3)}">{m.group(1)}</span>', raw)
                    s.update(html=F.add(f'<span class="esent">{txt}</span>', True, GL), fix=F.add(ex.ru(it.get("fix", "")), True),
                             segs=[F.add(ex.ru(x), True) for x in ERR.findall(raw)])
                elif t == "build":
                    s.update(context=F.add(ex.ru(it.get("context", "")), True, T), tiles=[F.add(ex.ru(unru(x)), True) for x in it.get("tiles") or []],
                             accept=it.get("accept") or [], zh=F.add(it.get("zh"), True))
                unit(f"q{n}", n, it.get("lessons"), si)
                screens.append(s)
    rendered = F.render(code)
    titles = ex.lesson_titles()
    used = sorted({l for u in units for l in u["lessons"]})
    return {"id": code, "title": str(data.get("title") or code), "span": ex.lesson_span(data),
            "sections": secs, "screens": fill(screens, rendered), "ctx": fill(ctx, rendered), "units": units,
            "lessonTitles": {l: titles.get(l, l) for l in used}, "gloss": G.rows, "kind": "期中" if code.startswith("M") else "期末"}


def realia_css():
    return ""


PAGE = """<!DOCTYPE html>
<html lang="zh-Hans">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="../shared/base.css">
<link rel="stylesheet" href="exam.css">
</head>
<body>
<div id="app" class="exam-app"></div>
<noscript>这个页面需要启用 JavaScript。</noscript>
<script>window.EXAM = {data};</script>
<script src="../shared/grade.js"></script>
<script src="../shared/ru-input.js"></script>
<script src="exam.js"></script>
</body>
</html>
"""


def page_html(d):
    js = json.dumps(d, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.format(title=html.escape(f"{d['title']} · {ex.BOOK_TITLE}"), data=js)


def index_html(entries):
    js = json.dumps(entries, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.format(title=html.escape(ex.BOOK_TITLE), data="null;window.EXAM_INDEX = " + js)


ROUTER = """
/* 单文件版：#M01 是某一套，空 hash 是目录。exam.js 每次只渲染一套（计时器、全局事件都按一套写），
   所以换 hash 时重新载入页面；离开前 exam.js 自己会保存进度 */
(function () {
  const id = decodeURIComponent(location.hash.replace(/^#/, ""));
  window.EXAM = EXAMS[id] || null;
  /* #M01~wrong：只做这一套错题本里的题（不计时限），交卷后答对的移出错题本 */
  const m = /^(.+)~wrong(all)?$/.exec(id);
  if (m && EXAMS[m[1]]) {
    const E = EXAMS[m[1]];
    let W = {}; try { W = JSON.parse(localStorage.getItem("rexam-wrong") || "{}"); } catch (e) {}
    const M = W[m[1]] && !Array.isArray(W[m[1]]) ? W[m[1]] : {}, now = Date.now();
    const ids = new Set(Object.keys(M).filter((k) => m[2] || ((M[k].lv || 0) < 4 && (M[k].due || 0) <= now)));
    const keep = E.screens.map((_, i) => i).filter((i) => E.units.some((u) => u.scr === i && ids.has(u.id)));
    const map = {}; keep.forEach((i, k) => { map[i] = k; });
    window.EXAM = Object.assign({}, E, {
      id: id, base: m[1], title: E.title + (m[2] ? " · 错题本" : " · 今天复习"),
      screens: keep.map((i) => E.screens[i]),
      units: E.units.filter((u) => u.scr in map).map((u) => Object.assign({}, u, { scr: map[u.scr] })),
    });
    if (!keep.length) window.EXAM = null;
  }
  if (!window.EXAM) window.EXAM_INDEX = EXAM_LIST;
  else document.title = window.EXAM.title + " · " + document.title;
  window.EXAM_LINK = (x) => "#" + x;
  window.addEventListener("hashchange", () => location.reload());
})();
"""


def single_html(exams, entries):
    """单文件版：base.css（字体按全部文字裁子集后内嵌）、exam.css、全部各套数据和脚本写进一个文件。"""
    import workbook_web
    js = lambda f: f.read_text(encoding="utf-8").replace("</script", "<\\/script")
    dump = lambda x: json.dumps(x, ensure_ascii=False).replace("</", "<\\/")
    data = f"const EXAMS = {dump(exams)};\nconst EXAM_LIST = {dump(entries)};\n{ROUTER}"
    scripts = js(SHARED / "grade.js") + js(SHARED / "ru-input.js") + js(WEB / "exam.js")
    text = html.unescape(re.sub(r"<[^>]+>", " ", data)) + data + scripts + (WEB / "exam.css").read_text(encoding="utf-8")
    css = workbook_web.inline_css((SHARED / "base.css").read_text(encoding="utf-8"), text)
    return ('<!DOCTYPE html>\n<html lang="zh-Hans"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{html.escape(ex.BOOK_TITLE)}</title>"
            f"<style>{css}</style><style>{(WEB / 'exam.css').read_text(encoding='utf-8')}</style></head>\n"
            '<body><div id="app" class="exam-app"></div><noscript>这个页面需要启用 JavaScript。</noscript>\n'
            f"<script>{data}</script>\n"
            f"<script>{js(SHARED / 'grade.js')}</script><script>{js(SHARED / 'ru-input.js')}</script>"
            f"<script>{js(WEB / 'exam.js')}</script>\n</body></html>\n")


def main(argv):
    ps = ex.papers(argv or None)
    if not ps:
        sys.exit("没有试卷")
    WEB.mkdir(parents=True, exist_ok=True)
    entries, exams = [], {}
    for code, data, _ in ps:
        d = exam_data(code, data)
        exams[code] = d
        (WEB / f"{code}.html").write_text(page_html(d), encoding="utf-8")
        entries.append({"id": code, "title": d["title"], "span": d["span"], "kind": d["kind"],
                        "minutes": sum(s["minutes"] for s in d["sections"]),
                        "points": sum(s["points"] for s in d["sections"]),
                        "count": sum(s["count"] for s in d["sections"])})
        print(WEB / f"{code}.html")
    (WEB / "index.html").write_text(index_html(entries), encoding="utf-8")
    ONE.parent.mkdir(exist_ok=True)
    ONE.write_text(single_html(exams, entries), encoding="utf-8")
    print(ONE, f"{ONE.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main(sys.argv[1:])
