#!/usr/bin/env python3
"""《第一册期中期末测试》：exams/M01–M10.yaml（期中，考第 1–50 课）、F01–F10.yaml（期末，考第 1–100 课），
仿托福、GRE 的客观题，排成一本 PDF，书末附答案与解析、参考译文。

    python3 tools/midfinal.py               →  dist/第一册期中期末测试.pdf（也可用 python3 tools/exam.py --midfinal）
    python3 tools/midfinal.py M03           →  只排一套（样稿，放 build/）；也可给 YAML 路径
    python3 tools/midfinal.py --check       →  查照搬的句子（连续 8 个词与课文、教材练习、练习册、其他各套相同）、
                                               每个部分各题型正确答案的分布，并列出各篇文章的词数
    python3 tools/midfinal.py --balance M03 →  重排选项，使正确答案均匀落在各位置，同步改 answer

tools/exam.py --check、--balance 也会调用这里（M、F 开头的卷号）。格式见 exercises/FORMAT.md“期中期末测试”一节，
设计见 docs/第一册期中期末测试设计.md；网页版由 tools/exam_web.py 生成。本文件也是 exam_web.py、check.py 共用的读取与编号逻辑。
"""
import html
import random
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
import book  # noqa: E402

ROOT = book.ROOT
EXAMS = ROOT / "exams"
BOOK_TITLE = "第一册期中期末测试"

# ---------- 结构与编号 ----------

SEC_ORDER = ["short", "reading", "structure"]
SEC_NO = {"short": "一", "reading": "二", "structure": "三"}
PART_ORDER = {"short": ["forms", "daily"],
              "structure": ["choice", "cloze", "completion", "equivalence", "errors", "build"]}
CHOICE_Q = {"fact", "negative", "inference", "purpose", "vocab", "reference"}
QTYPES = CHOICE_Q | {"insert", "select", "summary", "table"}
QTYPE_ZH = {"fact": "事实细节", "negative": "否定事实", "inference": "推断", "purpose": "作者意图", "vocab": "词义",
            "reference": "指代", "insert": "句子插入", "select": "句子选择", "summary": "内容概要", "table": "归类表", "forms": "词形变化", "daily": "日常材料", "choice": "单项选择",
            "cloze": "完形填空", "completion": "文本填空", "equivalence": "句子等价", "errors": "语法改错", "build": "语序"}
PART_TASK = {
    "forms": "阅读下面的短文，在每个空里写出括号中的词在句中应有的形式。",
    "daily": "阅读下面的材料，选出正确答案。",
    "choice": "选出最合适的一项。",
    "cloze": "阅读下面的短文，为每个空选出最合适的一项。",
    "completion": "为每个空选出最合适的一项，使全句意思通顺、前后连贯。有两个或三个空的题，每空各选一项，全部选对才得分。",
    "equivalence": "选出两项：两项都能填进空里使句子成立，而且填进去后两句意思基本相同。两项都选对才得分。",
    "errors": "每句有四处画线，其中一处有错误，选出这一处。",
    "build": "把词块排成一句正确、通顺的俄语。",
}
READING_TASK = "阅读下面的文章，回答问题。"
INSERT_STEM = "Куда́ лу́чше всего́ поста́вить э́то предложе́ние?"
SUMMARY_TASK = "下面是文章概要的第一句。选出最能概括文章主要内容的三项（2 分）。"
TABLE_TASK = "根据文章，把每一条归入相应的一类；都不属于的，选“都不是”（2 分）。"
NONE_CAT = "都不是"
LETTERS = "ABCDEFGHI"
ROMAN = ["i", "ii", "iii"]
MULTI = ("forms", "cloze")          # 一个题组里每空一个题号


def qpoints(q_or_kind=None):
    """每小题的分值：summary、table 2 分，其余 1 分（词形变化、完形每空 1 分）。"""
    k = q_or_kind if isinstance(q_or_kind, str) or q_or_kind is None else q_or_kind.get("qtype")
    return 2 if k in ("summary", "table") else 1


def is_paper(path):
    return bool(re.fullmatch(r"[MF]\d\d", Path(path).stem))


def paper_code(data, path=None):
    return str(data.get("id") or (Path(path).stem if path else "M00"))


def range_end(data):
    m = re.search(r"L(\d+)\s*$", str(data.get("range", "")))
    return f"L{int(m.group(1)):02d}" if m else None


def lesson_span(data):
    end = range_end(data)
    return f"第 1–{int(end[1:])} 课" if end else ""


def sections(data):
    secs = [s for s in data.get("sections") or [] if isinstance(s, dict)]
    return sorted(secs, key=lambda s: SEC_ORDER.index(s.get("key")) if s.get("key") in SEC_ORDER else 9)


def parts(sec):
    order = PART_ORDER.get(sec.get("key"), [])
    ps = [p for p in sec.get("parts") or [] if isinstance(p, dict)]
    return sorted(ps, key=lambda p: order.index(p.get("type")) if p.get("type") in order else 9)


def n_blanks(t, it):
    return len(form_blanks(it.get("text", ""))) if t == "forms" else len(cloze_slots(it.get("text", "")))


def layout(data):
    """全卷编号。返回各部分：{key, title, minutes, no, blocks}；block 为
    {type: forms|cloze, item, nums}（每空一个题号）、{type: daily|passage, item, qs: [(题号, question)]}、
    {type: choice|completion|equivalence|errors|build, item, n}。"""
    out, n = [], 0
    for sec in sections(data):
        blocks = []
        key = sec.get("key")
        if key == "reading":
            for p in sec.get("passages") or []:
                qs = []
                for q in p.get("questions") or []:
                    n += 1
                    qs.append((n, q))
                blocks.append({"type": "passage", "item": p, "qs": qs})
        else:
            for part in parts(sec):
                t = part.get("type")
                for it in part.get("items") or []:
                    if t in MULTI:
                        k = n_blanks(t, it)
                        blocks.append({"type": t, "item": it, "nums": list(range(n + 1, n + k + 1))})
                        n += k
                    elif t == "daily":
                        qs = []
                        for q in it.get("questions") or []:
                            n += 1
                            qs.append((n, q))
                        blocks.append({"type": t, "item": it, "qs": qs})
                    else:
                        n += 1
                        blocks.append({"type": t, "item": it, "n": n})
        out.append({"key": key, "title": sec.get("title") or "", "minutes": sec.get("minutes") or 0,
                    "no": SEC_NO.get(key, ""), "blocks": blocks})
    return out


def block_points(b):
    if b["type"] in MULTI:
        return len(b["nums"])
    if b["type"] in ("daily", "passage"):
        return sum(qpoints(q) for _, q in b["qs"])
    return 1


def sec_points(sec):
    return sum(block_points(b) for b in sec["blocks"])


def block_nums(b):
    return b["nums"] if b["type"] in MULTI else [n for n, _ in b["qs"]] if "qs" in b else [b["n"]]


def n_questions(sec):
    return sum(len(block_nums(b)) for b in sec["blocks"])


# ---------- 标记 ----------

FORM = re.compile(r"\{([^{}|]+)\|([^{}|]+)\}")       # 词形变化的空：{应填的形式|原形}；几种都对时写 {форма / форма2|原形}
CLOZE = re.compile(r"\{\{(\d+)\}\}")                 # 完形的空 {{1}}
INSERT = re.compile(r"\[■([A-D])\]")
ERR = re.compile(r"\[\[([^\[\]]+)\]\](?!\{)")       # [[画线]]
RU_SPAN = re.compile(r"\[([^\[\]]*)\]\{\.ru\}")
BLANK_MARK = re.compile(r"\((i{1,3})\)")
BLANK = re.compile(r"_{3,}")                         # 单选、等价句的空位 ___

TERMS_DOC = ROOT / "docs" / "试卷题目用语.md"


def question_terms():
    """docs/试卷题目用语.md 第二节“用语词表”：[(俄语写法列表, 汉语)]。题干、选项里可以用的未学词。"""
    try:
        text = TERMS_DOC.read_text(encoding="utf-8")
    except OSError:
        return []
    m = re.search(r"^##\s*二、.*?$(.*?)(?=^##\s|\Z)", text, re.M | re.S)
    out = []
    for line in (m.group(1) if m else "").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or not line.lstrip().startswith("|"):
            continue
        rus = RU_SPAN.findall(cells[0])
        if rus:
            out.append((rus, cells[1]))
    return out


def term_words():
    return [k for ks, _ in question_terms() for k in ks]


def terms_html(cls="terms"):
    rows = "".join(f"<li><span class='tk' lang='ru'>{'、'.join(esc(k) for k in ks)}</span>"
                   f"<span class='tz'>{esc(z)}</span></li>" for ks, z in question_terms())
    return f"<div class='{cls}'><p class='terms-h'>题目用语</p><ul>{rows}</ul></div>" if rows else ""


def form_blanks(text):
    """[(应填的形式（可有几种，用 / 分开）, 原形)]"""
    return [(m.group(1).strip(), m.group(2).strip()) for m in FORM.finditer(str(text))]


def form_answers(ans):
    return [a.strip() for a in re.split(r"\s+/\s+|/", ans) if a.strip()]


def cloze_slots(text):
    return [int(x) for x in CLOZE.findall(str(text))]


def form_full(text):
    """词形变化短文的原文（{живёт|жить} → живёт）。"""
    return FORM.sub(lambda m: form_answers(m.group(1))[0], str(text))


def unru(s):
    """整段按俄语排的文字里去掉 [..]{.ru} 包装（外层已设 lang=ru）。[[画线]] 先保护起来。"""
    s = str(s).replace("[[", "⟦").replace("]]", "⟧")
    prev = None
    while prev != s:
        prev, s = s, RU_SPAN.sub(r"\1", s)
    return s.replace("⟦", "[[").replace("⟧", "]]")


def plain(s):
    s = str(s)
    prev = None
    while prev != s:
        prev, s = s, re.sub(r"\[([^\[\]]*)\]\{[^}]*\}", r"\1", s)
    return s.replace("**", "")


def blocks_of(text):
    """文章按空行切成块：普通段落 ("p", 文本)；对话块 ::: {.dialogue} 的开头、结尾行为 ("raw", 行)，
    里面每个话轮算一段 ("p", 文本)；其他 ::: 块整块 ("div", 文本)，不编段号。"""
    out, buf, fence, dlg = [], [], 0, False

    def flush():
        if buf:
            out.append(("p", "\n".join(buf)))
            buf.clear()
    for ln in str(text).strip("\n").split("\n"):
        if ln.startswith(":::"):
            opening = bool(re.match(r"^:::\s*\S", ln))
            if opening and not fence and ".dialogue" in ln:
                flush()
                out.append(("raw", ln))
                dlg = True
                continue
            if not opening and dlg:
                flush()
                out.append(("raw", ln))
                dlg = False
                continue
            if opening:
                if not fence:
                    flush()
                fence += 1
            else:
                fence -= 1
            buf.append(ln)
            if fence <= 0:
                fence = 0
                out.append(("div", "\n".join(buf)))
                buf.clear()
            continue
        if not fence and not ln.strip():
            flush()
            continue
        if dlg and re.match(r"^\[[^\[\]]*\]\{\.sp\}", ln):   # 对话里每个话轮一段
            flush()
        buf.append(ln)
    if buf:
        out.append(("div" if fence else "p", "\n".join(buf)))
    return out


def paragraphs(text):
    return [t for k, t in blocks_of(text) if k == "p"]


SENT_END = re.compile(r"[.?!…]+[»”’\"')\]]*(?=\s|$)")


def split_sentences(par):
    """一段切成片段：[(句子文本 或 None, 原文片段)]，None 表示不是句子（插入标记、说话人、空白）。"""
    s = par.replace("\n", " ")
    pieces, pos = [], 0
    for m in SENT_END.finditer(s):
        pieces.append(s[pos:m.end()])
        pos = m.end()
    if s[pos:].strip():
        pieces.append(s[pos:])
    out = []
    for p in pieces:
        lead = re.match(r"^(\s*(?:\[■[A-D]\]\s*|\[[^\[\]]*\]\{\.sp\}\s*)*)", p).group(1)
        body = p[len(lead):]
        if lead:
            out.append((None, lead))
        if re.search(r"[А-Яа-яЁёA-Za-z0-9]", INSERT.sub("", body)):
            out.append((body.strip(), body))
        elif body:
            out.append((None, body))
    return out


def sentences(par):
    return [t for t, _ in split_sentences(par) if t is not None]


def select_sentences(item, q):
    ps = paragraphs(unru(item.get("text", "")))
    k = int(q.get("paragraph") or 1) - 1
    return [INSERT.sub("", x).strip() for x in sentences(ps[k])] if 0 <= k < len(ps) else []


def find_highlight(par, hl):
    """highlight 在段落里的位置 (start, end)（优先找前后不接字母的整词），找不到为 None。"""
    h = plain(hl).strip()
    if not h:
        return None
    m = re.search(rf"(?<![\w\u0301]){re.escape(h)}(?![\w\u0301])", par) or re.search(re.escape(h), par)
    return (m.start(), m.end()) if m else None


def ru(s):
    s = str(s)
    return s if "{.ru}" in s or not re.search(r"[А-Яа-яЁё]", s) or re.search(r"[一-鿿]", s) else f"[{s}]{{.ru}}"


def esc(s):
    return html.escape(str(s))


def lesson_titles():
    """课号 → “第 N 课 课名”（网页“建议回看的课”用）。"""
    out = {}
    for p in sorted((ROOT / "lessons").glob("L*.md")):
        fm = book.front_matter(p.read_text(encoding="utf-8"))
        lab = fm.get("label") or f"第 {int(p.stem[1:])} 课"
        out[p.stem] = f"{lab}　{plain(fm.get('subtitle') or '')}".strip()
    return out


# ---------- 印刷版 ----------

CSS = """
@page { size: letter; }
section.exam { break-before: page; }
section.exam > .running, section.answers > .running, section.howto > .running { font-size: 0; line-height: 0; height: 0; margin: 0; overflow: hidden; }
h1.exam-title { margin-bottom: 2pt; }
.exam-meta { font: 10pt "PT Sans", "CJK Sans"; color: var(--muted); margin: 0 0 8pt; }
.exam-name { font: 10pt "PT Sans", "CJK Sans"; margin: 6pt 0 4pt; }
.exam-name span { display: inline-block; border-bottom: .6pt solid var(--ink); width: 38mm; margin: 0 14pt 0 4pt; }
table.score { border-collapse: collapse; width: 100%; margin: 4pt 0 12pt; font: 9.5pt "PT Sans", "CJK Sans"; table-layout: fixed; }
table.score th, table.score td { border: .6pt solid var(--rule); text-align: center; padding: 3pt 2pt; }
table.score th { background: #f6f1ea; font-weight: 700; }
table.score td { height: 9mm; }
table.score .sub { display: block; font-weight: 400; color: var(--muted); font-size: 8pt; }
.terms { border: .6pt solid var(--rule); border-radius: 2pt; padding: 4pt 8pt 5pt; margin: 0 0 12pt; break-inside: avoid; }
.terms .terms-h { font: 700 9.5pt "PT Sans", "CJK Sans"; margin: 0 0 3pt; }
.terms ul { list-style: none; margin: 0; padding: 0; columns: 3; column-gap: 10pt; font-size: 9pt; line-height: 1.5; }
.terms li { break-inside: avoid; }
.terms .tk { font-family: "PT Serif", serif; margin-right: .6em; }
.terms .tz { color: var(--muted); font-family: "CJK Sans", sans-serif; font-size: 8.5pt; }
h2.part { font: 700 13pt "PT Sans", "CJK Sans"; color: var(--ink); border: none; border-bottom: .8pt solid var(--accent); margin: 14pt 0 6pt; padding: 0 0 2pt; break-after: avoid; }
h2.part .min { font-weight: 400; font-size: 10pt; color: var(--muted); margin-left: 8pt; }
.ptask { font: 700 10pt "PT Sans", "CJK Sans"; margin: 9pt 0 4pt; break-after: avoid; }
.qrange { font-weight: 400; color: var(--muted); }
.ex-passage { border-left: 2pt solid var(--rule); padding-left: 8pt; margin: 4pt 0 6pt; }
.ex-passage p { font: 11pt/1.75 "PT Serif", "CJK Serif", serif; margin: 0 0 4pt; text-align: left; }
.ex-passage .ptitle { font-weight: 700; text-align: center; margin-bottom: 4pt; }
.pno { font: 700 8.5pt "PT Sans", sans-serif; color: var(--accent); margin-right: 4pt; }
.ex-passage .sp { font-weight: 700; margin-right: .4em; }
.hl { background: #e2dbcf; padding: 0 1pt; }
.ins { font: 10pt "PT Sans", sans-serif; color: var(--ink); white-space: nowrap; }
.ins sub { font-size: 6.5pt; }
.fw { white-space: nowrap; }
.fw .gap { display: inline-block; border-bottom: .7pt solid var(--ink); height: 1em; }
.fw .base { color: var(--muted); }
.gn { font: 6.5pt "PT Sans", sans-serif; color: var(--muted); vertical-align: super; margin-right: 1pt; }
.glossary { font-size: 9pt; color: var(--muted); margin: -2pt 0 6pt 8pt; }
.glossary p { margin: 0; }
.q { margin: 5pt 0 4pt; break-inside: avoid; }
.q > p { margin: 0 0 1pt; }
.qn { font-weight: 700; margin-right: 3pt; }
.opts { display: grid; column-gap: 6pt; row-gap: 1pt; margin: 1pt 0 0 1.4em; }
.opts.c4 { grid-template-columns: repeat(4, 1fr); }
.opts.c2 { grid-template-columns: repeat(2, 1fr); }
.opts.c1 { grid-template-columns: 1fr; }
.quote { border: .6pt solid var(--rule); padding: 3pt 8pt; margin: 3pt 0 3pt 1.4em; font-family: "PT Serif", serif; }
table.cls { border-collapse: collapse; margin: 3pt 0 3pt 1.4em; font-size: 10pt; }
table.cls th, table.cls td { border: .6pt solid var(--rule); padding: 2pt 6pt; }
table.cls td.box { text-align: center; width: 14mm; }
.cb { display: inline-block; min-width: 18mm; border-bottom: .7pt solid var(--ink); text-align: center; font: 8pt "PT Sans", sans-serif; color: var(--muted); line-height: 1.1; }
.gre { display: flex; gap: 8pt; margin: 3pt 0 3pt 1.4em; }
.gre .col { border: .6pt solid var(--rule); min-width: 34mm; }
.gre .col .h { font: 8.5pt "CJK Sans", sans-serif; color: var(--muted); text-align: center; border-bottom: .6pt solid var(--rule); padding: 1pt 4pt; }
.gre .col div { padding: 1.5pt 6pt; }
.eul { display: inline-block; text-align: center; line-height: 1.2; vertical-align: top; }
.eul .eu { display: block; border-bottom: .8pt solid var(--ink); }
.eul .el { display: block; font: 7.5pt/1.2 "PT Sans", sans-serif; color: var(--muted); }
.esent { font: 11.5pt/1.6 "PT Serif", serif; margin: 0 0 0 1.4em; }
.tiles { margin: 3pt 0 2pt 1.4em; }
.tile { display: inline-block; border: .7pt solid var(--ink); border-radius: 3pt; padding: 0 5pt; margin: 0 4pt 3pt 0; font-family: "PT Serif", serif; }
.bline { margin-left: 1.4em; color: var(--muted); letter-spacing: .1em; }
.copts { display: grid; grid-template-columns: 1fr 1fr; column-gap: 10pt; margin: 2pt 0 4pt; }
.copts > div { break-inside: avoid; display: flex; align-items: baseline; }
.copts .opts { margin-left: .3em; flex: 1; }
div.realia { border: .7pt solid var(--ink); border-radius: 3pt; padding: 5pt 9pt; margin: 4pt 0 6pt; font: 10.5pt/1.5 "PT Sans", "CJK Sans", sans-serif; break-inside: avoid; }
div.realia p { margin: 0 0 3pt; text-align: left; }
div.realia h3, div.realia h4 { font: 700 11pt "PT Sans", sans-serif; text-align: center; margin: 0 0 4pt; }
div.realia table { border-collapse: collapse; margin: 3pt 0; font-size: 10pt; }
div.realia th, div.realia td { border-bottom: .5pt solid var(--rule); padding: 1pt 6pt; text-align: left; }
section.answers h2.key-paper { font: 700 14pt "PT Sans", "CJK Sans"; color: var(--ink); margin: 18pt 0 4pt; border: none; border-bottom: .8pt solid var(--accent); padding: 0 0 2pt; break-after: avoid; }
section.answers h3 { font-size: 11pt; margin: 8pt 0 3pt; }
.key p { margin: 0 0 2pt; }
.key .why { color: var(--muted); font-size: 9.5pt; }
section.howto { break-before: page; }
"""


def opt_cols(opts):
    longest = max((len(plain(o)) for o in opts), default=0)
    return 4 if longest <= 9 else 2 if longest <= 24 else 1


def opts_html(opts, start=0, box=False):
    cells = "".join(f'<div>{"☐ " if box else ""}{LETTERS[start + k]}. {inline_md(ru(o))}</div>' for k, o in enumerate(opts))
    return f'<div class="opts c{opt_cols(opts)}" lang="ru">{cells}</div>'


_frag_cache = {}


def inline_md(s):
    s = str(s)
    if s not in _frag_cache:
        h = book.pandoc(s, "f").strip()
        _frag_cache[s] = re.sub(r"^<p>(.*)</p>$", r"\1", h, flags=re.S)
    return _frag_cache[s]


def batch_inline(strings):
    todo = [s for s in dict.fromkeys(str(x) for x in strings) if s not in _frag_cache and s.strip() and "\n" not in s.strip()]
    if not todo:
        return
    h = book.pandoc("\n\nFRAGSEP\n\n".join(todo), "f")
    ps = re.split(r"<p>FRAGSEP</p>\s*", h)
    if len(ps) != len(todo):
        return
    for t, p in zip(todo, ps):
        _frag_cache[t] = re.sub(r"^<p>(.*)</p>$", r"\1", p.strip(), flags=re.S)


def passage_md(item, qs):
    hls = [(q.get("paragraph"), q["highlight"]) for _, q in qs if q.get("highlight")]
    out, k = [], 0
    if item.get("title"):
        out.append(f'<p class="ptitle">{inline_md(unru(item["title"]))}</p>')
    for kind, t in blocks_of(unru(item.get("text", ""))):
        if kind != "p":
            out.append(t)
            continue
        k += 1
        t = t.replace("\n", " ")
        for p, h in hls:
            if p in (None, k):
                pos = find_highlight(t, h)
                if pos:
                    t = t[:pos[0]] + '<span class="hl">' + t[pos[0]:pos[1]] + "</span>" + t[pos[1]:]
        t = INSERT.sub(lambda m: f'<span class="ins">■<sub>{m.group(1)}</sub></span>', t)
        out.append(f'[{k}]{{.pno}} {t}')
    return '::: {.ex-passage lang="ru"}\n' + "\n\n".join(out) + "\n:::\n"


def glossary_md(item):
    g = item.get("glossary") or []
    if not g:
        return ""
    return "::: glossary\n注：" + "；".join(
        ru(x["ru"]) + (f" {x['pos']}" if x.get("pos") else "") + f" {x['zh']}" for x in g if isinstance(x, dict)) + "\n:::\n"


def q_md(n, q, item=None):
    qt = q.get("qtype", "fact")
    head = f'<span class="qn">{n}.</span>'
    if qt == "select":
        return f'<div class="q"><p>{head}<span lang="ru">{inline_md(ru(q["stem"]))}</span></p>{opts_html(select_sentences(item, q))}</div>'
    if qt == "summary":
        return (f'<div class="q"><p>{head}{SUMMARY_TASK}</p><div class="quote" lang="ru">{inline_md(ru(unru(q["intro"])))}</div>'
                f'{opts_html(q["options"], box=True)}</div>')
    if qt == "table":
        cats = [ru(c) for c in q["categories"]] + [NONE_CAT]
        rows = "".join(f"<tr><td lang='ru'>{LETTERS[i]}. {inline_md(ru(x))}</td>" + '<td class="box">☐</td>' * len(cats) + "</tr>"
                       for i, x in enumerate(q["statements"]))
        th = "".join(f"<th>{inline_md(c)}</th>" for c in cats)
        return f'<div class="q"><p>{head}{TABLE_TASK}</p><table class="cls"><tr><th></th>{th}</tr>{rows}</table></div>'
    if qt == "insert":
        return (f'<div class="q"><p>{head}<span lang="ru">{inline_md(INSERT_STEM)}</span></p>'
                f'<div class="quote" lang="ru">{inline_md(unru(q["sentence"]))}</div>{opts_html(["■A", "■B", "■C", "■D"])}</div>')
    stem = BLANK.sub('<span class="cb"></span>', inline_md(ru(q["stem"])))
    return f'<div class="q"><p>{head}<span lang="ru">{stem}</span></p>{opts_html(q["options"])}</div>'


def forms_md(b):
    nums = iter(b["nums"])

    def gap(m):
        ans, base = form_answers(m.group(1)), m.group(2).strip()
        w = max(2.2, 0.62 * max(len(plain(a).replace("\u0301", "")) for a in ans) + 0.8)
        return (f'<span class="fw"><span class="gn">{next(nums)}</span><span class="gap" style="width:{w:.1f}em"></span>'
                f' <span class="base">({base})</span></span>')
    it = b["item"]
    title = f'<p class="ptitle">{inline_md(unru(it["title"]))}</p>\n\n' if it.get("title") else ""
    t = FORM.sub(gap, unru(it.get("text", "")).strip())
    return '::: {.ex-passage lang="ru"}\n' + title + t + "\n:::\n"


def cloze_md(b):
    it = b["item"]
    nums = dict(zip(cloze_slots(it.get("text", "")), b["nums"]))
    t = CLOZE.sub(lambda m: f'<span class="cb">{nums.get(int(m.group(1)), "?")}</span>', unru(it.get("text", "")).strip())
    title = f'<p class="ptitle">{inline_md(unru(it["title"]))}</p>\n\n' if it.get("title") else ""
    opts = "".join(f'<div><span class="qn">{n}.</span>{opts_html(bl)}</div>' for n, bl in zip(b["nums"], it.get("blanks") or []))
    return '::: {.ex-passage lang="ru"}\n' + title + t + f'\n:::\n\n<div class="copts">{opts}</div>\n'


def completion_md(b):
    it, n = b["item"], b["n"]
    t = BLANK_MARK.sub(lambda m: f'<span class="cb">({m.group(1)})</span>', inline_md(ru(it["text"])))
    blanks = it.get("blanks") or []
    if len(blanks) == 1:
        body = opts_html(blanks[0])
    else:
        cols, k = [], 0
        for i, bl in enumerate(blanks):
            cells = "".join(f"<div>{LETTERS[k + j]}. {inline_md(ru(o))}</div>" for j, o in enumerate(bl))
            k += len(bl)
            cols.append(f'<div class="col"><div class="h">空 ({ROMAN[i]})</div><div lang="ru">{cells}</div></div>')
        body = f'<div class="gre">{"".join(cols)}</div>'
    return f'<div class="q"><p><span class="qn">{n}.</span><span lang="ru">{t}</span></p>{body}</div>'


def equivalence_md(b):
    it = b["item"]
    t = BLANK.sub('<span class="cb"></span>', inline_md(ru(it["text"])))
    return f'<div class="q"><p><span class="qn">{b["n"]}.</span><span lang="ru">{t}</span></p>{opts_html(it["options"], box=True)}</div>'


def errors_html(text_html):
    k = iter(range(4))
    return ERR.sub(lambda m: f'<span class="eul"><span class="eu">{m.group(1)}</span><span class="el">{LETTERS[next(k, 3)]}</span></span>',
                   text_html)


def errors_md(b):
    t = errors_html(inline_md(unru(b["item"]["text"])))
    return f'<div class="q"><p class="esent" lang="ru"><span class="qn">{b["n"]}.</span>{t}</p></div>'


def build_md(b):
    it = b["item"]
    tiles = "".join(f'<span class="tile">{inline_md(unru(x))}</span>' for x in it["tiles"])
    line = "　".join(["＿＿＿"] * len(it["tiles"]))
    return (f'<div class="q"><p><span class="qn">{b["n"]}.</span><span lang="ru">{inline_md(ru(it.get("context", "")))}</span></p>'
            f'<div class="tiles" lang="ru">{tiles}</div><p class="bline">{line}</p></div>')


def daily_md(b):
    return "\n\n".join([b["item"].get("realia", "").strip(), *[q_md(n, q) for n, q in b["qs"]]]) + "\n"


def range_text(nums):
    return f"{nums[0]}–{nums[-1]}" if len(nums) > 1 else str(nums[0])


RENDER = {"forms": forms_md, "daily": daily_md, "choice": lambda b: q_md(b["n"], b["item"]), "cloze": cloze_md,
          "completion": completion_md, "equivalence": equivalence_md, "errors": errors_md, "build": build_md}


def paper_md(lay):
    out = []
    for sec in lay:
        out.append(f'<h2 class="part">第{sec["no"]}部分　{esc(sec["title"])}<span class="min">{sec["minutes"]} 分钟　'
                   f'{sec_points(sec)} 分</span></h2>\n')
        prev = None
        for b in sec["blocks"]:
            t = b["type"]
            nums = block_nums(b)
            if t == "passage":
                it = b["item"]
                out.append(f'<p class="ptask">{READING_TASK}<span class="qrange">（第 {range_text(nums)} 题）</span></p>\n')
                out += [passage_md(it, b["qs"]), glossary_md(it)]
                out += [q_md(n, q, it) + "\n" for n, q in b["qs"]]
                continue
            if t in ("forms", "daily", "cloze"):
                out.append(f'<p class="ptask">{PART_TASK[t]}<span class="qrange">（第 {range_text(nums)} 题）</span></p>\n')
            elif t != prev:
                same = [x["n"] for x in sec["blocks"] if x["type"] == t]
                out.append(f'<p class="ptask">{PART_TASK[t]}<span class="qrange">（第 {range_text(same)} 题）</span></p>\n')
            prev = t
            out.append(RENDER.get(t, lambda b: "")(b))
            if t in ("forms", "daily", "cloze"):
                out.append(glossary_md(b["item"]))
    return "\n".join(out)


def paper_html(code, data):
    lay = layout(data)
    collect_inline(data)
    total = sum(sec_points(s) for s in lay)
    minutes = sum(s["minutes"] for s in lay)
    heads = "".join(f"<th>第{s['no']}部分<span class='sub'>{esc(s['title'])}</span></th>" for s in lay)
    full = "".join(f"<td style='height:auto;color:var(--muted)'>{sec_points(s)}</td>" for s in lay)
    title = data.get("title") or code
    meta = f"考试范围：{lesson_span(data)}　　满分：{total} 分　　时间：{minutes} 分钟"
    head = (f"<div class='running'>{esc(title)}</div>"
            f"<h1 class='part-title exam-title'>{esc(title)}</h1>"
            f"<p class='exam-meta'>{meta}</p>"
            f"<p class='exam-name'>姓名<span></span>日期<span></span>用时<span style='width:24mm'></span></p>"
            f"<table class='score'><tr><th>部分</th>{heads}<th>总分</th></tr>"
            f"<tr><th>满分</th>{full}<td style='height:auto'>{total}</td></tr>"
            f"<tr><th>得分</th>{'<td></td>' * len(lay)}<td></td></tr></table>"
            f"{terms_html()}")
    return f"<section class='exam'>{head}{book.pandoc(paper_md(lay), code)}</section>"


def answer_of(kind, q, item=None):
    a = q.get("answer")
    if kind == "select":
        ss = select_sentences(item, q) if item else []
        return f"{LETTERS[a]}. {ru(ss[a])}" if isinstance(a, int) and 0 <= a < len(ss) else str(a)
    if kind == "summary":
        return "、".join(f"{LETTERS[x]}" for x in sorted(a or []))
    if kind == "table":
        cats = list(q.get("categories") or [])
        return "；".join(f"{LETTERS[i]} {plain(cats[c]) if isinstance(c, int) and 0 <= c < len(cats) else NONE_CAT}" for i, c in enumerate(a or []))
    if kind in CHOICE_Q or kind in ("daily", "choice"):
        return f"{LETTERS[a]}. {ru(q['options'][a])}" if isinstance(a, int) and 0 <= a < len(q.get("options") or []) else str(a)
    if kind == "insert":
        return f"■{a}"
    if kind == "completion":
        bl, k, out = q.get("blanks") or [], 0, []
        for i, x in enumerate(a or []):
            out.append(f"{LETTERS[k + x]}. {ru(bl[i][x])}" if i < len(bl) and x < len(bl[i]) else str(x))
            k += len(bl[i]) if i < len(bl) else 0
        return "；".join(out)
    if kind == "equivalence":
        return "、".join(f"{LETTERS[x]}. {ru(q['options'][x])}" for x in sorted(a or []))
    if kind == "errors":
        segs = ERR.findall(unru(q.get("text", "")))
        seg = segs[a] if isinstance(a, int) and 0 <= a < len(segs) else "?"
        return f"{LETTERS[a] if isinstance(a, int) else a}. {ru(seg)} → {ru(q.get('fix', ''))}"
    if kind == "build":
        return ru(" ".join(unru(q["tiles"][i]) for i in a or [] if 0 <= i < len(q["tiles"])))
    return str(a)


def key_md(code, data):
    out = [f'<h2 class="key-paper">{esc(data.get("title") or code)}</h2>', ""]
    for sec in layout(data):
        out += [f"### 第{sec['no']}部分　{sec['title']}", ""]
        for b in sec["blocks"]:
            it, t = b["item"], b["type"]
            why = f"[{str(it.get('why', '')).strip()}]{{.why}}" if it.get("why") else ""
            if t == "forms":
                ans = "　".join(f"**{n}.** {ru(a)}" for n, (a, _) in zip(b["nums"], form_blanks(it.get("text", ""))))
                out += [ans, ""]
                if it.get("passage_zh"):
                    out += [f"参考译文：{it['passage_zh'].strip()}", ""]
                out += [why, ""]
            elif t == "cloze":
                bl, ans = it.get("blanks") or [], it.get("answer") or []
                cells = []
                for n, i, a in zip(b["nums"], range(len(bl)), ans):
                    cells.append(f"**{n}.** {LETTERS[a]}. {ru(bl[i][a])}" if isinstance(a, int) and 0 <= a < len(bl[i]) else f"**{n}.** ?")
                out += ["　".join(cells), ""]
                if it.get("passage_zh"):
                    out += ["文章参考译文：", "", it["passage_zh"].strip(), ""]
                out += [why, ""]
            elif t in ("passage", "daily"):
                for n, q in b["qs"]:
                    kind = q.get("qtype", "fact") if t == "passage" else "daily"
                    out += [f"**{n}.** {answer_of(kind, q, it)}　[{str(q.get('why', '')).strip()}]{{.why}}", ""]
                if it.get("passage_zh"):
                    out += ["文章参考译文：", "", it["passage_zh"].strip(), ""]
                if it.get("realia_zh"):
                    out += ["材料参考译文：", "", it["realia_zh"].strip(), ""]
            else:
                line = f"**{b['n']}.** {answer_of(t, it)}"
                if t == "build" and it.get("accept"):
                    line += "　也可：" + "；".join(ru(" ".join(unru(it["tiles"][i]) for i in acc)) for acc in it["accept"])
                if t == "build" and it.get("zh"):
                    line += f"（{it['zh']}）"
                out += [f"{line}　{why}", ""]
    return "::: key\n" + "\n".join(out) + "\n:::\n"


HOWTO = """
## 得分怎么看

每小题 1 分（词形变化、完形填空每空 1 分），内容概要和归类表 2 分（内容概要选对 2 项得 1 分；归类表错 1 条得 1 分）；文本填空有几个空的，全部选对才得分；句子等价两项都选对才得分。做完用书末答案对分，分别算出三个部分的得分和总分，再用总分除以满分得出正确率。

| 正确率 | 说明 | 下一步 |
|---|---|---|
| 80% 以上 | 学过的内容掌握得好 | 继续学下去 |
| 60%–79% | 基本掌握，有薄弱处 | 解析里每道题都注明了课号，回到错题对应的课复习，过几天重做错题 |
| 60% 以下 | 有较多内容没有掌握 | 复习错题较集中的各课，再做下一套 |

期中测试考第 1–50 课，期末测试考第 1–100 课，后半册约占六成。前面各课的题错得多，说明这些内容学过后忘了，比新学的内容更需要回头复习。网页版交卷后自动判分，并按错题列出建议回看的课。
"""


def inline_strings(data):
    xs = []
    for sec in layout(data):
        for b in sec["blocks"]:
            it = b["item"]
            qs = [q for _, q in b.get("qs", [])] + ([it] if b["type"] == "choice" else [])
            for q in qs:
                xs += [ru(q.get("stem", "")), *[ru(o) for o in q.get("options") or []], unru(q.get("sentence", "")),
                       ru(unru(q.get("intro", ""))), *[ru(x) for x in q.get("statements") or []], *[ru(c) for c in q.get("categories") or []]]
            xs += [ru(it.get("text", "")), ru(it.get("context", "")), *[ru(o) for o in it.get("options") or []],
                   *[ru(o) for bl in it.get("blanks") or [] for o in bl], *[unru(x) for x in it.get("tiles") or []]]
            if b["type"] == "errors":
                xs.append(unru(it.get("text", "")))
    return [str(x) for x in xs if x]


def collect_inline(data):
    batch_inline(inline_strings(data))


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def paper_key(p):
    return (0 if p.stem[0] == "M" else 1, int(re.sub(r"\D", "", p.stem) or 0))


def papers(only=None):
    """[(卷号, data, 路径)]；only 里可以是卷号（M03）或 YAML 路径。"""
    paths = sorted([p for p in EXAMS.glob("*.yaml") if is_paper(p)], key=paper_key)
    if only:
        sel = []
        for o in only:
            p = Path(o)
            if o.endswith(".yaml") and p.exists():
                sel.append(p.resolve())
            else:
                sel += [x for x in paths if x.stem == o]
        paths = sel
    out = []
    for p in paths:
        try:
            d = load(p)
        except yaml.YAMLError as e:
            print(f"{p.name}：YAML 解析失败，跳过（{str(e).splitlines()[0]}）", file=sys.stderr)
            continue
        out.append((paper_code(d, p), d, p))
    return out


def build(only=None):
    import subprocess
    ps = papers(only)
    if not ps:
        sys.exit("exams/ 下没有期中、期末测试")
    title = BOOK_TITLE + (f"（{'、'.join(c for c, *_ in ps)} 样稿）" if only else "")
    body = "".join(paper_html(c, d) for c, d, _ in ps)
    keys = "".join(book.pandoc(key_md(c, d), c + "k") for c, d, _ in ps)
    out = ROOT / "build" / f"{title}.html"
    out.parent.mkdir(exist_ok=True)
    pdf = ROOT / ("build" if only else "dist") / f"{title}.pdf"
    pdf.parent.mkdir(exist_ok=True)
    out.write_text(f'<!DOCTYPE html><html lang="zh-Hans"><head><meta charset="utf-8"><title>{title}</title>'
                   f'<link rel="stylesheet" href="../style.css"><style>{CSS}</style></head><body class="book">{body}'
                   f'<section class="answers"><div class="running">答案与解析</div><h1 class="part-title">答案与解析</h1>{keys}</section>'
                   f'<section class="howto"><div class="running">得分怎么看</div>{book.pandoc(HOWTO, "howto")}</section>'
                   f'</body></html>', encoding="utf-8")
    subprocess.run([sys.executable, "-m", "weasyprint", str(out), str(pdf)], check=True, cwd=ROOT)
    print(pdf, len(ps), "套")


# ---------- 查重和选项分布 ----------

N_GRAM = 8   # 连续 8 个词相同即视为照搬


def words(s):
    """按词切分：空格和标点断开；空位、插入标记处断开，前后不算连续。"""
    s = re.sub(r"\[\]\{[^}]*\}|_{3,}|\((?:i{1,3})\)|\{\{\d+\}\}|\(\d+\)", " | ", str(s))
    s = FORM.sub(lambda m: " " + form_answers(m.group(1))[0] + " ", s)
    s = s.replace("[[", " ").replace("]]", " ")
    s = INSERT.sub(" | ", s)
    s = re.sub(r"\{[^}]*\}|<[^>]+>|^:::.*$", " ", s, flags=re.M)
    s = unicodedata.normalize("NFD", s).replace("\u0301", "").replace("\u0300", "")
    s = unicodedata.normalize("NFC", s).lower().replace("ё", "е")
    return re.findall(r"[a-zа-я0-9-]+|\|", s)


def grams(s):
    ws = words(s)
    for i in range(len(ws) - N_GRAM + 1):
        g = ws[i:i + N_GRAM]
        if "|" not in g and sum(1 for w in g if re.search(r"[а-я]", w)) == N_GRAM:
            yield " ".join(g)


SKIP_KEYS = {"why", "zh", "passage_zh", "realia_zh", "lessons", "genre", "id", "title", "qtype", "type",
             "key", "minutes", "answer", "accept", "paragraph", "names", "range", "glossary", "fix",
             "task", "rubric", "notes", "gloss", "tags", "grammar", "heading", "intro", "model", "hint"}


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)
    elif isinstance(v, dict):
        for k, x in v.items():
            if k not in SKIP_KEYS:
                yield from strings(x)


def answer_groups(data):
    res = {}
    for sec in layout(data):
        for b in sec["blocks"]:
            it, t = b["item"], b["type"]
            for n, q in b.get("qs", []):
                if (t == "daily" or q.get("qtype", "fact") in CHOICE_Q) and isinstance(q.get("answer"), int):
                    res.setdefault((sec["no"], "reading" if t == "passage" else t, len(q.get("options") or [])), []).append((n, q["answer"]))
                if t == "passage" and q.get("qtype") == "insert" and q.get("answer") in list("ABCD"):
                    res.setdefault((sec["no"], "insert", 4), []).append((n, "ABCD".index(q["answer"])))
            if t == "choice" and isinstance(it.get("answer"), int):
                res.setdefault((sec["no"], t, len(it.get("options") or [])), []).append((b["n"], it["answer"]))
            if t == "cloze":
                for n, bl, a in zip(b["nums"], it.get("blanks") or [], it.get("answer") or []):
                    if isinstance(a, int):
                        res.setdefault((sec["no"], t, len(bl)), []).append((n, a))
            if t == "completion" and len(it.get("blanks") or []) == 1 and isinstance(it.get("answer"), list) and it["answer"]:
                res.setdefault((sec["no"], t, len(it["blanks"][0])), []).append((b["n"], it["answer"][0]))
            if t == "errors" and isinstance(it.get("answer"), int):
                res.setdefault((sec["no"], t, 4), []).append((b["n"], it["answer"]))
    return res


def dist_problems(xs, k):
    c = Counter(xs)
    msg = []
    if len(xs) >= k and max(c[i] for i in range(k)) - min(c[i] for i in range(k)) > 1:
        msg.append("各位置次数相差超过 1")
    elif len(xs) < k and len(set(xs)) < len(xs):
        msg.append("题数少于选项数，答案位置有重复")
    runs = re.findall(r"((\d)\2\2+)", "".join(str(x) for x in xs if isinstance(x, int) and 0 <= x < 10))
    if runs:
        msg.append("连续三题同一位置 " + "、".join(LETTERS[int(r[1])] * len(r[0]) for r in runs))
    return msg


def group_name(no, t, k):
    return f"第{no}部分 {QTYPE_ZH.get(t, '阅读') if t != 'reading' else '阅读'}（{k} 选 1）"


def corpus():
    """课文、教材练习（含第一册期中 T1、期末 T2、第二册入册测试 B2-T0）、练习册、K 卷的全部 8 词片段 → 出处。"""
    out = {}
    for p in sorted((ROOT / "lessons").glob("*.md")):
        for g in grams(p.read_text(encoding="utf-8")):
            out.setdefault(g, p.relative_to(ROOT).as_posix())
    for p in sorted((ROOT / "exercises").glob("*.yaml")) + sorted((ROOT / "workbook").glob("*.yaml")) + sorted(EXAMS.glob("K*.yaml")):
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            continue
        for s in strings(d):
            for g in grams(s):
                out.setdefault(g, p.relative_to(ROOT).as_posix())
    return out


def first_half(data):
    """期末卷里第 1–50 课所占的分值比例：每题的分值按它 lessons 里各课平均分摊。"""
    tot = fh = 0.0
    for sec in layout(data):
        for b in sec["blocks"]:
            it = b["item"]
            if b["type"] in MULTI:
                units = [(it.get("lessons") or [], len(b["nums"]))]
            elif "qs" in b:
                units = [(q.get("lessons") or it.get("lessons") or [], qpoints(q)) for _, q in b["qs"]]
            else:
                units = [(it.get("lessons") or [], 1)]
            for ls, w in units:
                ns = [int(m.group(1)) for x in ls if (m := re.fullmatch(r"L(\d+)", str(x)))]
                if ns:
                    tot += w
                    fh += w * sum(x <= 50 for x in ns) / len(ns)
    return fh / tot if tot else 0.0


def check(only=None):
    base = corpus()
    n = 0
    for code, d, path in papers(only):
        src = f"exams/{path.name}"
        mine = {}
        for sec in layout(d):
            for b in sec["blocks"]:
                it = b["item"]
                hit = False
                for s in strings(it):
                    for g in grams(s):
                        if g in base and base[g] != src and not hit:
                            print(f"{code} {it.get('id')}：与 {base[g]} 连续 {N_GRAM} 个词相同：{g}")
                            n += 1
                            hit = True
                        mine.setdefault(g, src)
                if b["type"] in ("passage", "forms", "cloze"):
                    k = len([w for w in words(it.get("text", "")) if w != "|" and re.search(r"[а-я]", w)])
                    print(f"{code} {it.get('id')}：文章 {k} 词")
        for g, s in mine.items():
            base.setdefault(g, s)
        if code.startswith("F"):
            fh = first_half(d)
            msg = f"{code}：以第 1–50 课为主要考点的分值约占 {fh:.0%}（按每题 lessons 平均分摊）"
            if not 0.33 <= fh <= 0.5:
                msg += "　应约占四成（33%–50%），调整题目或如实改 lessons"
                n += 1
            print(msg)
        for (no, t, k), xs in answer_groups(d).items():
            pos = [a for _, a in xs]
            c = Counter(pos)
            line = f"{code} {group_name(no, t, k)}：" + " ".join(f"{LETTERS[i]}{c[i]}" for i in range(k))
            msg = dist_problems(pos, k)
            if msg:
                print(line + "　" + "；".join(msg) + ("（改错、插入题要手工调整）" if t in ("errors", "insert") else f"（运行 --balance {code}）"))
                n += 1
            else:
                print(line)
    print(f"期中期末测试：问题 {n} 处（照搬句子、答案分布）")
    return n


def _get(node, key):
    if isinstance(node, yaml.MappingNode):
        for k, v in node.value:
            if k.value == key:
                return v
    return None


def _seq(node):
    return node.value if isinstance(node, yaml.SequenceNode) else []


def _int(node):
    return int(node.value) if isinstance(node, yaml.ScalarNode) and re.fullmatch(r"\d+", node.value) else None


def X_num(s):
    ns = re.findall(r"\d+(?:[,.:]\d+)*", plain(s))
    return tuple(float(re.sub(r"[,:]", "", n) if ":" not in n else n.replace(":", ".")) for n in ns) if ns else None


def balance(code):
    """每个部分的每种题型内，正确位置按每 k 题一组打乱的 0…k-1 循环分配（各位置次数相差不超过 1），
    其余选项保持原来的相对顺序；同步改 answer。全是数字且已按大小排列的选项不动。按源文本位置替换，不动其他写法。"""
    ps = papers([code])
    if not ps:
        sys.exit(f"没有 {code}")
    _, _, path = ps[0]
    text = path.read_text(encoding="utf-8")
    root = yaml.compose(text)
    edits, slots = [], {}
    for attempt in range(200):
        rnd = random.Random(f"{code}-{attempt}")
        edits, slots, plan = [], {}, []

        def place(group, opt_nodes, ans_node):
            k, cur = len(opt_nodes), _int(ans_node)
            if k < 2 or cur is None or cur >= k or any(not isinstance(o, yaml.ScalarNode) for o in opt_nodes):
                return
            pool = slots.setdefault(group + (k,), [])
            if not pool:
                pool.extend(range(k))
                rnd.shuffle(pool)
            vals = [X_num(o.value) for o in opt_nodes]
            if all(v is not None for v in vals) and vals == sorted(vals):
                if cur in pool:
                    pool.remove(cur)
                plan.append((group + (k,), cur))
                return
            new = pool.pop()
            plan.append((group + (k,), new))
            srcs = [text[o.start_mark.index:o.end_mark.index] for o in opt_nodes]
            rest = srcs[:cur] + srcs[cur + 1:]
            order = rest[:new] + [srcs[cur]] + rest[new:]
            for o, s in zip(opt_nodes, order):
                edits.append((o.start_mark.index, o.end_mark.index, s))
            edits.append((ans_node.start_mark.index, ans_node.end_mark.index, str(new)))

        secs = {_get(s, "key").value: s for s in _seq(_get(root, "sections")) if _get(s, "key") is not None}
        for key in SEC_ORDER:
            s = secs.get(key)
            if s is None:
                continue
            if key == "reading":
                for p in _seq(_get(s, "passages")):
                    for q in _seq(_get(p, "questions")):
                        qt = _get(q, "qtype")
                        if (qt is None or qt.value in CHOICE_Q) and _get(q, "answer") is not None:
                            place((key, "reading"), _seq(_get(q, "options")), _get(q, "answer"))
                continue
            for part in _seq(_get(s, "parts")):
                t = _get(part, "type").value if _get(part, "type") is not None else ""
                for it in sorted(_seq(_get(part, "items")), key=lambda x: x.start_mark.index):
                    if t == "daily":
                        for q in _seq(_get(it, "questions")):
                            if _get(q, "answer") is not None:
                                place((key, t), _seq(_get(q, "options")), _get(q, "answer"))
                    elif t == "choice" and _get(it, "answer") is not None:
                        place((key, t), _seq(_get(it, "options")), _get(it, "answer"))
                    elif t == "cloze":
                        for bl, a in zip(_seq(_get(it, "blanks")), _seq(_get(it, "answer"))):
                            place((key, t), _seq(bl), a)
                    elif t == "completion":
                        bl, a = _seq(_get(it, "blanks")), _seq(_get(it, "answer"))
                        if len(bl) == 1 and len(a) == 1:
                            place((key, t), _seq(bl[0]), a[0])
        by = {}
        for g, pos in plan:
            by.setdefault(g, []).append(pos)
        if not any(dist_problems(v, g[-1]) for g, v in by.items()):
            break
    for st, en, s in sorted(edits, reverse=True):
        text = text[:st] + s + text[en:]
    path.write_text(text, encoding="utf-8")
    d = load(path)
    for (no, t, k), xs in answer_groups(d).items():
        pos = [a for _, a in xs]
        msg = dist_problems(pos, k)
        print(code, group_name(no, t, k), "".join(LETTERS[a] if 0 <= a < 9 else "?" for a in pos),
              ("　" + "；".join(msg)) if msg else "")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--balance"]:
        for c in args[1:]:
            balance(c)
        sys.exit(0)
    if args[:1] == ["--check"]:
        sys.exit(1 if check(args[1:] or None) else 0)
    build(args or None)
