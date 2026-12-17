#!/usr/bin/env python3
"""编写规范检查。

    python3 tools/check.py            # 检查 lessons/ 下全部课
    python3 tools/check.py L01 L02    # 只报告这几课（词表仍按课号顺序从头累积）
    python3 tools/check.py lessons/B2-L28.md exercises/B2-L28.yaml   # 也可以给文件路径，按文件名取课号

按课号顺序（P1–P8、L01–L100，然后第二、三、四册）读取每课生词表和专有名词，累积成已学词集合。
每课检查：

  词汇　课文、课前问题、语法例句、语音例句、练习里的俄语词是否在本课或此前各课的词表里：
        漏列　　　用了，但哪一课的词表都没有
        提前使用　用了，但要到后面某课才列为新词
        重复　　　本课列为新词的词，此前已有一课列过
  词表　本课新词数量（第三册每课不超过 60 个，“新义”行不计）；本课新词是否在课文、例句、练习中用到
  重音　多音节词是否标了重音，单音节词是否误标，重音符是否放在元音上
        （第一、二册全文标重音；第三册起课文、例句、练习不要求标，只查生词表）
        第四册诗歌（::: {.poem lang="ru"} 块）全文标重音，其余选文不要求
  插图　第一、二册每课要有 img/<课>/scene.svg；第三册起不要求
  原著　front matter 写 source: original 的第四册原著选文：未学词只要在本课生词表或“课文注释”里
        出现过就算已解释，注释里的词不计入新词数
  ё　　 应写 ё 的地方是否写成了 е
  标记　俄语是否都放在 [...]{.ru} 或 lang="ru" 的块里
  练习　exercises/<课>.yaml 是否符合 exercises/FORMAT.md

词形还原用 pymorphy3（pip install pymorphy3）。有问题时退出码为 1。
"""
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

import yaml

YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)   # C 版解析器快得多


def load_yaml(text):
    return yaml.load(text, Loader=YAML_LOADER)

try:
    import pymorphy3
    MORPH = pymorphy3.MorphAnalyzer()
except ImportError:  # 没装 pymorphy3 时只认词表里出现过的词形
    MORPH = None

ROOT = Path(__file__).resolve().parent.parent
ACUTE = "́"
VOWELS = set("аеёиоуыэюяАЕЁИОУЫЭЮЯ")
CYR = re.compile(r"[А-Яа-яЁё]")
WORD = re.compile(r"-?[А-Яа-яЁё́]+(?:-[А-Яа-яЁё́]+)*-?")
HOMOGLYPH = re.compile(r"[А-Яа-яЁё][́]?[aeopcxyAEOPCXYKMTBH]|[aeopcxyAEOPCXYKMTBH][А-Яа-яЁё]")
# 单音节前置词、语气词在 не́ был、на́ пол、за́ город 一类组合里可以带重音
# 不带重音的多音节虚词：обо мне́、изо всех сил 这类前置词变体
UNSTRESSED_POLY = {"обо", "изо", "подо", "ото", "передо", "нибудь"}
STRESSABLE_MONO = {"не", "ни", "на", "за", "по", "под", "из", "от", "без", "до", "про", "над", "об", "со", "во", "ко"}
BOOK_SIZE = {1: 108, 2: 72, 3: 60, 4: 40}
# 每课新词上限（不计“新义：……”行）；没写的册不查
MAX_NEW = {3: 60}
# 检查词汇的节（测试页的文章放在“阅读材料”下）；其余各节（生词表、注释、俄罗斯知识、作者简介、译文）只查书写
VOCAB_SECTIONS = ("课前问题", "课文", "选文", "语法", "语音", "练习", "阅读材料")


def is_vocab_section(sec):
    """课文、例句、练习所在的节；“课文注释”“生词”等不算。"""
    return any(sec.startswith(s) for s in VOCAB_SECTIONS) and "注释" not in sec
EX_TYPES = {
    "picture_qa": {"req": ["image", "qword", "answer"], "ru": ["qword", "answer"]},
    "choice": {"req": ["stem", "options", "answer"], "ru": ["stem", "options", "answer"]},
    "fill": {"req": ["stem", "accept"], "opt": ["hint"], "ru": ["stem", "hint", "accept"]},
    "rewrite": {"req": ["cue", "accept"], "ru": ["cue", "accept"]},
    "translate": {"req": ["zh", "accept", "rubric"], "opt": ["lines"], "ru": ["accept"]},
    "open": {"req": ["prompt", "length", "model", "rubric", "notes"], "opt": ["lines"], "ru": ["model"]},
}
EX_ZH = {"task", "why", "zh", "rubric", "notes", "prompt"}
WHY_REQUIRED = {"picture_qa", "choice", "fill", "rewrite"}


# ---------- 课号 ----------

def book1_ids():
    return [f"P{i}" for i in range(1, 9)] + [f"L{i}" for i in range(1, 101)]


def all_ids():
    ids = [(1, x) for x in book1_ids()]
    for b in (2, 3, 4):
        ids += [(b, f"B{b}-L{i:02d}") for i in range(1, BOOK_SIZE[b] + 1)]
    return ids


# 测试页：T0 入册复习测试（第二册起，放在第 1 课前）、T1 期中测试（放在 MIDTERM_AFTER 那课之后）、T2 期末测试（放在全册最后）
MIDTERM_AFTER = {1: 50, 2: 36, 3: 30, 4: 24}


def canon(name):
    """命令行和文件名 → 规划课号：L01 → L1，P01 → P1，B2-L1 → B2-L01；测试页 T1、B2-T0。"""
    m = re.fullmatch(r"(?:B([234])-)?T([012])", name)
    if m:
        return int(m.group(1) or 1), name
    m = re.fullmatch(r"B([234])-L(\d+)", name)
    if m:
        return int(m.group(1)), f"B{m.group(1)}-L{int(m.group(2)):02d}"
    m = re.fullmatch(r"([PL])(\d+)", name)
    if m:
        return 1, f"{m.group(1)}{int(m.group(2))}"
    return None


# ---------- 文本工具 ----------

def nfc(s):
    return unicodedata.normalize("NFC", s)


def norm(w):
    """查词用：去重音、小写、ё → е。"""
    return nfc(w).replace(ACUTE, "").lower().replace("ё", "е")


def plain(w):
    return nfc(w).replace(ACUTE, "").lower()


def spans(text):
    """找出 [...]{...} 形式的行内元素，支持嵌套，返回 (起, 止, 内容起, 内容止, 属性)。"""
    out, stack, i, n = [], [], 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "[":
            stack.append(i)
        elif c == "]" and stack:
            start = stack.pop()
            if i + 1 < n and text[i + 1] == "{":
                j = text.find("}", i + 1)
                if j > 0:
                    out.append((start, j + 1, start + 1, i, text[i + 2:j]))
                    i = j
        i += 1
    return out


def strip_markup(s):
    """去掉嵌套的 [..]{..} 外壳，只留文字。"""
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"\[([^\[\]]*)\]\{[^}]*\}", r"\1", s)
    return s


def _titles():
    """各课专有名词表里登记过的作品名（«…»），课文、练习里出现时不当生词查。"""
    out = set()
    for p in (ROOT / "lessons").glob("*.md"):
        for ln in p.read_text(encoding="utf-8").splitlines():
            if ln.startswith("专有名词"):
                for t in re.findall(r"[«„]([^»“]+)[»“]", strip_markup(ln)):
                    out.add(_title_key(t))
    return out


def _title_key(t):
    """作品名按词的原形比较，变格后（«Капита́нскую до́чку»）也认得出。"""
    words = [norm(w) for w, _ in tokens(t)]
    if MORPH is not None:
        words = [analyses(w)[0][0] if analyses(w) else w for w in words]
    return tuple(words)


TITLES = None


def drop_titles(s):
    global TITLES
    if TITLES is None:
        TITLES = _titles()
    return re.sub(r"[«„]([^»“]+)[»“]", lambda m: " " if _title_key(m.group(1)) in TITLES else m.group(0), s)


def title_words(s):
    """登记过的作品名里的词：算作用到，但不报漏列。"""
    drop_titles("")
    out = []
    for m in re.finditer(r"[«„]([^»“]+)[»“]", s):
        if _title_key(m.group(1)) in TITLES:
            out += [w for w, mor in tokens(m.group(1)) if not mor]
    return out


def ru_segments(text):
    """返回 [.ru] 元素里的俄语（最外层），以及去掉 .ru/.tr/.sp 元素后的剩余文本。"""
    segs, cut = [], []
    for s, e, cs, ce, attrs in spans(text):
        cls = re.findall(r"\.([\w-]+)", attrs)
        if "syl" in cls or "hand" in cls or "name" in cls:
            cut.append((s, e))          # 语音课的音节练习、手写体字样、作品名和外语音译（.name），不查
        elif "ru" in cls or 'lang="ru"' in attrs:
            if not any(a <= s and e <= b for a, b in cut):
                segs.append(strip_markup(text[cs:ce]))
                cut.append((s, e))
        elif "tr" in cls:
            cut.append((s, e))
    rest = list(text)
    for a, b in cut:
        for k in range(a, b):
            rest[k] = " "
    return segs, "".join(rest)


def tokens(s):
    """俄语词。以连字符开头或结尾的是词素（-ович、за-），返回时标出。"""
    prev = ""
    for m in WORD.finditer(nfc(s)):
        w = m.group(0)
        morpheme = w.startswith("-") or w.endswith("-")
        bare = w.strip("-")
        # не́ было、не́ были：重音移到 не 上，后面的词不再标重音
        if prev == "не" + ACUTE and norm(bare) in ("было", "были") and ACUTE not in bare:
            bare = bare[:2] + ACUTE + bare[2:]
        prev = bare.lower()
        yield bare, morpheme


# ---------- 读课文 ----------

def vocab_key_pos(cell):
    """重复判定用的词性标记：词性首标记，动词再加变位类型（I / II）。
    释义以“新义”开头的行返回 None，表示旧词的新义项。"""
    if len(cell) > 2 and strip_markup(cell[2]).strip().startswith("新义"):
        return None
    if len(cell) < 2:
        return ""
    # 只取大类，词性栏里的写法差异（标点、括号、补充说明）不影响判断
    text = strip_markup(cell[1])
    if re.search(r"\b(?:impf|pf)\.", text):
        conj = re.search(r"\b(II|I)(?![\w.])", text)      # 只用 I / II 区分同形动词（боле́ть I / II）
        return "verb " + (conj.group(1) if conj else "")
    return ""      # 非动词：只看词形和重音（同形异义词靠重音区分；同重音不同词类的少见情况用“新义”）


class Lesson:
    def __init__(self, book, lid, path):
        self.book, self.id, self.path = book, lid, path
        raw = nfc(path.read_text(encoding="utf-8"))
        self.front, self.body, self.body_line = {}, raw, 1
        if raw.startswith("---\n"):
            end = raw.index("\n---\n", 4)
            self.front = load_yaml(raw[4:end]) or {}
            self.body = raw[end + 5:]
            self.body_line = raw[:end + 5].count("\n") + 1
        self.lines = self.body.split("\n")
        self.vocab = []      # (词, 该行全部俄语, 行下标, 词性)
        self.names = []
        self._parse_blocks()

    def _parse_blocks(self):
        """逐行标出所在的节和是否处在 lang="ru" 的块里。"""
        self.meta = []
        section, fence = "", []
        for ln in self.lines:
            h = re.match(r"^##\s+(.+)", ln)
            if h:
                section = h.group(1).strip()
            f = re.match(r"^:::+\s*(.*)$", ln)
            if f:
                if f.group(1).strip():
                    fence.append(f.group(1).strip())
                    self.meta.append((section, list(fence), True))
                    continue
                if fence:
                    fence.pop()
                self.meta.append((section, list(fence), True))
                continue
            self.meta.append((section, list(fence), False))
        for i, ln in enumerate(self.lines):
            sec, fence, is_fence = self.meta[i]
            if is_fence:
                continue
            if fence and fence[-1].startswith("vocab") and ln.startswith("| ["):
                cell = ln.strip().strip("|").split("|")
                m = re.match(r"\s*\[(.+?)\]\{\.ru\}", cell[0])
                if m:
                    segs, _ = ru_segments(ln)
                    pos = vocab_key_pos(cell)
                    self.vocab.append((m.group(1).strip(), " ".join(segs), i, pos))
            if fence and fence[-1].startswith("names"):
                segs, _ = ru_segments(ln)
                self.names += segs

    def lineno(self, i):
        return self.body_line + i

    def ru_lines(self):
        """逐行给出 (行号, 节, 俄语片段列表, 非俄语剩余文本)。"""
        for i, ln in enumerate(self.lines):
            sec, fence, is_fence = self.meta[i]
            if is_fence or ln.lstrip().startswith("<!--"):
                continue
            in_ru = any('lang="ru"' in f for f in fence)
            if in_ru:
                # 对话块里说话人用 .sp 标，其余整行都是俄语；.name/.syl/.hand 片段和登记过的作品名不查
                bare = re.sub(r"\[[^\[\]]*\]\{[^}]*\.(?:name|syl|hand)\b[^}]*\}", " ", ln)
                segs = [strip_markup(bare)]
                rest = ""
            else:
                segs, rest = ru_segments(ln)
            yield i, sec, segs, rest


# ---------- 词表 ----------

class Lexicon:
    """一组词表的全部词形（norm → 带 ё、不带重音的拼写）。"""

    def __init__(self):
        self.forms = {}
        self.proper = {}      # 专有名词表（names 块）的词：只用来认首字母大写的词
        self.proper_lower = set()   # 专有名词里本来就小写的词（фон Мекк 的 фон），小写出现也认

    def add(self, text, proper=False):
        target = self.proper if proper else self.forms
        for w, morpheme in tokens(text):
            if not morpheme:
                target.setdefault(norm(w), set()).add(plain(w))
                if proper and w[:1].islower():
                    self.proper_lower.add(norm(w))

    def update(self, other):
        for mine, theirs in ((self.forms, other.forms), (self.proper, other.proper)):
            for k, v in theirs.items():
                mine.setdefault(k, set()).update(v)
        self.proper_lower |= other.proper_lower

    @staticmethod
    def _hit(table, k):
        if k in table:
            return True
        if MORPH is None:
            return False
        return any(nf in table or any(f in table for f in lex) for nf, lex in analyses(k))

    def knows(self, w):
        k = norm(w)
        if self._hit(self.forms, k):
            return True
        # 专有名词表里的词（如 Пеки́нский университе́т 里的 пеки́нский）不算学过的普通词
        if not (w[:1].isupper() or k in self.proper_lower):
            return False
        if self._hit(self.proper, k):
            return True
        # 人名、地名的变格形式（Каза́ни、Яросла́вля、Ро́мы）：去掉词尾元音或 ь 后的词干相同即可（不依赖 pymorphy3）
        return any(len(p) >= 3 and k != p and k.startswith(p.rstrip("аяоеьйиы")) and len(k) - len(p.rstrip("аяоеьйиы")) <= 3
                   for p in self.proper)


STRICT = False      # 试卷检查时设为 True（见 need_morph）


@lru_cache(maxsize=None)
def analyses(k):
    """(原形, 词形集合) 列表，都已 norm。"""
    out = []
    ps = MORPH.parse(k)
    if STRICT:   # 试卷检查：极不可能的分析（дело 作 деть 的过去时）不算，免得借同形词把生词放过
        ps = [x for x in ps if x.score >= 0.02] or ps[:1]
    for p in ps:
        try:
            lex = frozenset(norm(f.word) for f in p.lexeme)
        except Exception:
            lex = frozenset()
        out.append((norm(p.normal_form), lex))
    return out


@lru_cache(maxsize=None)
def yo_spellings(k):
    """词典里与 k 同形（ё 当 е）的已知写法。"""
    if MORPH is None:
        return frozenset()
    return frozenset(p.word for p in MORPH.parse(k) if p.is_known)


def yo_problem(w, lex):
    """w 写了 е 而应写 ё 时返回正确写法。"""
    p = plain(w)
    if "е" not in p:
        return None
    # 重音位置：去掉组合符后第几个字母带重音
    stressed, idx = set(), 0
    for ch in nfc(w).lower():
        if ch == ACUTE:
            stressed.add(idx - 1)
        else:
            idx += 1
    cands = set(yo_spellings(p.replace("ё", "е")))
    cands |= lex.forms.get(norm(w), set())
    ok = []
    for c in cands:
        if len(c) != len(p):
            continue
        yo = [i for i, ch in enumerate(c) if ch == "ё"]
        if any(p[i] != "е" for i in yo):
            continue
        if stressed and yo and not all(i in stressed for i in yo):
            continue
        ok.append(c)
    if ok and all("ё" in c and c != p for c in ok):
        return sorted(ok)[0]
    return None


# ---------- 单词书写检查 ----------

HYPHEN_PARTICLES = {"то", "либо", "нибудь", "ка", "таки", "де", "кое", "с"}


def check_word(w, morpheme, need_stress):
    """返回这个词的书写问题。"""
    probs = []
    low = nfc(w)
    if HOMOGLYPH.search(low):
        probs.append(("书写", f"{w}：混入了拉丁字母"))
    if morpheme:
        return probs
    vowels = sum(1 for ch in low if ch in VOWELS)
    acutes = low.count(ACUTE)
    for i, ch in enumerate(low):
        if ch == ACUTE and (i == 0 or low[i - 1] not in VOWELS):
            probs.append(("重音", f"{w}：重音符没有放在元音上"))
        if ch == ACUTE and i > 0 and low[i - 1] in "ёЁ":
            probs.append(("重音", f"{w}：ё 本身表示重音，不再加重音符"))
    if not need_stress:
        return probs
    has_yo = any(ch in "ёЁ" for ch in low)
    parts = low.split("-")
    if len(parts) > 1 and all(sum(ch in VOWELS for ch in x) <= 1 for x in parts) \
            and not set(norm(x) for x in parts) & HYPHEN_PARTICLES:
        # 两个单音节词连写（два-три、пять-шесть）可以不标重音；词素切分（стол-а́）、чуть-чу́ть 照样可标
        return probs
    if vowels >= 2 and acutes == 0 and not has_yo and norm(w) not in UNSTRESSED_POLY:
        probs.append(("重音", f"{w}：多音节词没有标重音"))
    if vowels == 1 and acutes and norm(w) not in STRESSABLE_MONO:
        probs.append(("重音", f"{w}：单音节词不标重音"))
    if acutes > 1 and "-" not in w:
        probs.append(("重音", f"{w}：标了 {acutes} 个重音"))
    return probs


# ---------- 练习 YAML ----------

def ru_strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, list):
        for x in v:
            yield from ru_strings(x)
    elif isinstance(v, dict):
        for x in v.values():
            yield from ru_strings(x)


EXAM_KEYS = {"range", "total", "minutes", "names"}   # names：卷中新人名、地名，不算生词   # 试卷册 exams/K*.yaml 的卷级字段


def check_exercise_yaml(stem, path):
    """返回 (问题列表, [(位置, 俄语字符串)], [(位置, 中文字符串)])。"""
    probs, ru, zh = [], [], []
    try:
        data = load_yaml(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        return [("练习", f"YAML 解析失败：{e}")], ru, zh
    if not isinstance(data, dict):
        return [("练习", "顶层应为映射")], ru, zh
    if data.get("lesson") != stem:
        probs.append(("练习", f"lesson 应为 {stem}，实为 {data.get('lesson')!r}"))
    exs = data.get("exercises")
    if not isinstance(exs, list) or not exs:
        return probs + [("练习", "缺少 exercises 列表")], ru, zh
    for k in set(data) - {"lesson", "exercises", "grammar", "heading", "intro"} - (EXAM_KEYS if path.parent.name == "exams" else set()):
        probs.append(("练习", f"顶层多出字段 {k}"))
    for k in ("grammar", "heading", "intro"):
        if isinstance(data.get(k), str):
            zh.append((k, data[k]))
    seen = set()
    img_dir = ROOT / "img" / stem
    for n, ex in enumerate(exs, 1):
        where = f"第 {n} 题"
        if not isinstance(ex, dict):
            probs.append(("练习", f"{where}：应为映射"))
            continue
        eid = ex.get("id")
        where = f"{eid or f'第 {n} 题'}"
        if not eid:
            probs.append(("练习", f"{where}：缺少 id"))
        elif eid in seen:
            probs.append(("练习", f"{where}：id 重复"))
        seen.add(eid)
        t = ex.get("type")
        if t not in EX_TYPES:
            probs.append(("练习", f"{where}：未知题型 {t!r}"))
            continue
        spec = EX_TYPES[t]
        if not isinstance(ex.get("task"), str) or not ex.get("task"):
            probs.append(("练习", f"{where}：缺少 task"))
        if t in WHY_REQUIRED and not ex.get("why"):
            probs.append(("练习", f"{where}：封闭题缺少解析 why"))
        allowed = {"id", "type", "task", "why", "items", "example", "placeholder", "points", "passage", "passage_zh", "glossary", "known"}
        if "points" in ex and not (isinstance(ex["points"], (int, float)) and ex["points"] > 0):
            probs.append(("练习", f"{where}：points 应为正数（每小题分值）"))
        for k in set(ex) - allowed:
            probs.append(("练习", f"{where}：多出字段 {k}"))
        for k in ("task", "why"):
            if isinstance(ex.get(k), str):
                zh.append((f"{where}.{k}", ex[k]))
        for g in ex.get("glossary") or []:          # 文中注出的生词：[{ru, zh, pos?}]
            if not (isinstance(g, dict) and g.get("ru") and g.get("zh")):
                probs.append(("练习", f"{where}：glossary 每项要有 ru 和 zh"))
            else:
                ru.append((f"{where}.glossary", g["ru"]))
        if isinstance(ex.get("passage"), str):     # 文章里的俄语按课文查生词和书写
            ru.append((f"{where}.passage", strip_markup(ex["passage"])))
        items = ex.get("items")
        if not isinstance(items, list) or not items:
            probs.append(("练习", f"{where}：缺少 items"))
            continue
        exm = ex.get("example")
        if t == "picture_qa":
            if exm is not None and not (isinstance(exm, int) and 1 <= exm <= len(items)):
                probs.append(("练习", f"{where}：example 应为 1–{len(items)} 的小题序号"))
        elif t == "rewrite":
            if exm is not None:
                if not (isinstance(exm, dict) and exm.get("cue") and exm.get("answer")):
                    probs.append(("练习", f"{where}：example 应有 cue 和 answer"))
                else:
                    ru += [(f"{where}.example", exm["cue"]), (f"{where}.example", exm["answer"])]
        elif exm is not None:
            probs.append(("练习", f"{where}：{t} 题型没有 example 字段"))
        for i, it in enumerate(items, 1):
            iw = f"{where}.{i}"
            if not isinstance(it, dict):
                probs.append(("练习", f"{iw}：小题应为映射"))
                continue
            for k in spec["req"]:
                if t in ("choice", "fill") and k == "stem" and ex.get("passage"):
                    continue            # 完形填空、语法填空：空在文章里，小题只有选项或答案
                if it.get(k) in (None, "", []):
                    probs.append(("练习", f"{iw}：缺少 {k}"))
            for k in set(it) - set(spec["req"]) - set(spec.get("opt", [])):
                probs.append(("练习", f"{iw}：多出字段 {k}"))
            for k in ("answer", "accept", "rubric", "options"):
                if k in it and k in spec["req"] and not (t == "choice" and k == "answer"):
                    if not isinstance(it[k], list):
                        probs.append(("练习", f"{iw}：{k} 应为列表"))
            if t in ("choice", "fill") and "___" not in str(it.get("stem", "")) and not ex.get("passage"):
                probs.append(("练习", f"{iw}：stem 里没有空位 ___"))
            if t == "choice" and isinstance(it.get("options"), list) and it.get("answer") not in it["options"]:
                probs.append(("练习", f"{iw}：answer 不在 options 里"))
            if t == "picture_qa":
                if it.get("qword") not in ("Кто", "Что"):
                    probs.append(("练习", f"{iw}：qword 应为 Кто 或 Что"))
                if it.get("image") and not (img_dir / it["image"]).exists():
                    probs.append(("练习", f"{iw}：图片 img/{stem}/{it['image']} 不存在"))
            if t == "open" and not re.fullmatch(r"\d+\s*[–-]\s*\d+", str(it.get("length", ""))):
                probs.append(("练习", f"{iw}：length 应写成字数范围，如 80–120"))
            for k in spec["ru"]:
                for s in ru_strings(it.get(k)):
                    ru.append((iw, s))
            # 不加引号的流式列表会在逗号处把一句话拆开：整句答案都应以标点结尾
            if t in ("translate", "rewrite", "picture_qa"):
                for k in ("accept", "answer"):
                    for x in it.get(k) or []:
                        if isinstance(x, str) and re.match(r"[а-яё]", x.strip()):
                            probs.append(("练习", f"{iw}：{k} 里的 {x!r} 以小写字母开头，可能是 YAML 没加引号被逗号拆开了"))
            for k in EX_ZH & set(it):
                for s in ru_strings(it[k]):
                    zh.append((f"{iw}.{k}", s))
    return probs, ru, zh


# ---------- 读音例外 ----------

# 拼写与读音不一致、学生照拼读规则会读错的字母组合（按词形匹配，忽略重音）
IRREGULAR = [
    (r"вств", "вств（第一个 в 不发音）"), (r"(?<![а-яё])что", "что（读 што）"),
    (r"стн|стл", "стн / стл（т 不发音）"), (r"здн", "здн（д 不发音）"), (r"лнц", "лнц（л 不发音）"),
    (r"рдц", "рдц（д 不发音）"), (r"ндск|нтск", "ндск（д 不发音）"),
    (r"сч|зч|жч", "сч / жч（读 щ）"), (r"гк|гч", "гк（г 读 х）"), (r"хг", "хг（读 г）"),
    (r"^(его|сегодня|ничего|чего|кого|никого|того|всего)$", "г 读 в"),
    (r"^(конечно|скучно|скучный|нарочно|яичница|пожалуйста|здравствуй|здравствуйте|солнце|сердце|чтобы)$", "习惯读法"),
]


def irregular_reading(w):
    k = norm(w)
    for pat, desc in IRREGULAR:
        if re.search(pat, k):
            return desc
    return None


# ---------- 课文缩略图 ----------

def check_scene(stem):
    """img/<课>/scene.svg：240×160 横幅、线条风格（#2b2b2b，线宽 3），图里不放文字。"""
    path = ROOT / "img" / stem / "scene.svg"
    if not path.exists():
        return []
    svg = path.read_text(encoding="utf-8")
    probs = []
    if 'viewBox="0 0 240 160"' not in svg:
        probs.append("scene.svg 的 viewBox 应为 0 0 240 160")
    if re.search(r"<text\b", svg):
        probs.append("scene.svg 里不放文字")
    if 'stroke="#2b2b2b"' not in svg or 'stroke-width="3"' not in svg:
        probs.append("scene.svg 应与其他插图同一线条风格：stroke=\"#2b2b2b\"、stroke-width=\"3\"")
    if re.search(r'(fill|stroke)="(?!none|#2b2b2b)[^"]*"', svg):
        probs.append("scene.svg 只用 #2b2b2b 一种颜色")
    lib_path = ROOT / "img" / "characters.svg"
    lib = set(re.findall(r'<symbol\b[^>]*\bid="([^"]+)"', lib_path.read_text(encoding="utf-8"))) if lib_path.exists() else set()
    for ref in re.findall(r'<use\b[^>]*\bhref="#([^"]+)"', svg):
        if ref not in lib:
            probs.append(f"scene.svg 引用的人物 #{ref} 不在 img/characters.svg 里")
    return probs


# ---------- 主流程 ----------

def order_key(book, lid):
    """册内顺序：P 课、L 课按号；T0 在最前，T1 紧跟期中那课，T2 在最后。"""
    m = re.search(r"T([012])$", lid)
    if m:
        t = int(m.group(1))
        return {0: (book, -1, 0, 0), 1: (book, 1, MIDTERM_AFTER[book], 1), 2: (book, 1, 10 ** 6, 0)}[t]
    m = re.search(r"([PL])(\d+)$", lid)
    return book, int(m.group(1) == "L"), int(m.group(2)), 0


def lesson_files():
    found = []
    for p in sorted((ROOT / "lessons").glob("*.md")):
        if p.stem.endswith("-答案"):
            continue
        c = canon(p.stem)
        if c:
            found.append((c, p))
    found.sort(key=lambda x: order_key(*x[0]))
    return found


def lesson_lexicon(les):
    lex = Lexicon()
    for w, row, _, _ in les.vocab:
        lex.add(w + " " + row)
    for n in les.names:
        lex.add(n, proper=True)
    return lex


class Checker:
    def __init__(self, lessons):
        self.lessons = lessons
        self.own = [lesson_lexicon(l) for l in lessons]
        self.everything = Lexicon()        # 所有课的词，用来查 ё
        for lx in self.own:
            self.everything.update(lx)
        self.first = {}                    # (norm(词条), 词性) → 第一次列入的课
        self.pos_of = {}

    def where_listed(self, w, k):
        """w 不在已学词里时：返回后面第一次列入它的课，没有则 None。"""
        for j in range(k + 1, len(self.lessons)):
            if self.own[j].knows(w):
                return self.lessons[j].path.stem
        return None

    def check_vocab_use(self, w, where, k, known, agg, used):
        """词汇问题按词归并：同一个词在一课里只报一次，列出全部位置。"""
        used.add(norm(w))
        if len(norm(w)) < 2 or known.knows(w):
            return
        key = norm(w)
        if key not in agg:
            later = self.where_listed(w, k)
            agg[key] = [w, later, []]
        if where not in agg[key][2]:
            agg[key][2].append(where)

    def check_lesson(self, k, known, full=True):
        les = self.lessons[k]
        out = []
        stem = les.path.stem
        need_stress_text = les.book <= 2

        # 重复
        for w, _, i, pos in les.vocab:
            if pos is None or les.id.startswith("P"):   # “新义：……”不算重复；语音课的拼读词表不登记
                continue
            key = (nfc(w).lower(), pos)
            if key in self.first and self.first[key] != stem:
                out.append((les.lineno(i), "重复", f"{w}：{self.first[key]} 已列为新词"))
            else:
                self.first.setdefault(key, stem)
        if not full:                 # 只登记词表，供后面的课判断重复
            return out

        new = sum(1 for _, _, _, pos in les.vocab if pos is not None)
        if les.book in MAX_NEW and new > MAX_NEW[les.book]:
            out.append((None, "词表", f"本课新词 {new} 个，超过第{les.book}册上限 {MAX_NEW[les.book]} 个"))

        # 原著选文：课文注释里随文解释过的词也算已解释
        annotated = Lexicon()
        if les.front.get("source") == "original":
            for i, ln in enumerate(les.lines):
                if les.meta[i][0].startswith("课文注释"):
                    for seg in ru_segments(ln)[0]:
                        annotated.add(seg)
        known_here = known
        if annotated.forms:
            known_here = Lexicon()
            known_here.update(known)
            known_here.update(annotated)

        used, agg = set(), {}
        for i, sec, segs, rest in les.ru_lines():
            ln = les.lineno(i)
            if CYR.search(re.sub(r"<!--.*?-->", "", rest)):
                bare = sorted(set(WORD.findall(nfc(rest))))
                out.append((ln, "标记", f"俄语没有放在 {{.ru}} 里：{'、'.join(bare)}"))
            poem = les.book >= 4 and any("poem" in f and 'lang="ru"' in f for f in les.meta[i][1])
            stress = need_stress_text or sec.startswith("生词") or poem
            vocab_sec = is_vocab_section(sec)
            for seg in segs:
                used.update(norm(w) for w in title_words(seg))
                for w, morpheme in tokens(drop_titles(seg)):
                    for cat, msg in check_word(w, morpheme, stress):
                        out.append((ln, cat, msg))
                    if morpheme:
                        continue
                    y = yo_problem(w, self.everything)
                    if y:
                        out.append((ln, "ё", f"{w}：应写作 {y}"))
                    if vocab_sec:
                        self.check_vocab_use(w, ln, k, known_here, agg, used)

        # 练习
        ex_path = ROOT / "exercises" / f"{stem}.yaml"
        has_marker = "<!-- EXERCISES -->" in les.body
        if ex_path.exists():
            if not has_marker:
                out.append((None, "练习", "课文里缺少 <!-- EXERCISES --> 标记"))
            probs, ru, zh = check_exercise_yaml(stem, ex_path)
            out += [(None, c, m) for c, m in probs]
            for where, s in ru:
                used.update(norm(w) for w in title_words(s))
                for w, morpheme in tokens(drop_titles(s)):
                    for cat, msg in check_word(w, morpheme, need_stress_text):
                        out.append((f"练习 {where}", cat, msg))
                    if morpheme:
                        continue
                    y = yo_problem(w, self.everything)
                    if y:
                        out.append((f"练习 {where}", "ё", f"{w}：应写作 {y}"))
                    self.check_vocab_use(w, f"练习 {where}", k, known_here, agg, used)
            for where, s in zh:
                segs, rest = ru_segments(s)
                if CYR.search(rest):
                    bare = sorted(set(WORD.findall(nfc(rest))))
                    out.append((f"练习 {where}", "标记", f"俄语没有放在 {{.ru}} 里：{'、'.join(bare)}"))
                for seg in segs:
                    for w, morpheme in tokens(seg):
                        for cat, msg in check_word(w, morpheme, need_stress_text):
                            out.append((f"练习 {where}", cat, msg))
        else:
            if any(sec.startswith("练习") for sec, _, _ in les.meta):
                out.append((None, "练习", f"练习写在 Markdown 里，应移到 exercises/{stem}.yaml"))
            elif not has_marker:
                out.append((None, "练习", "没有练习：缺少 exercises 数据和 <!-- EXERCISES --> 标记"))
            else:
                out.append((None, "练习", f"缺少 exercises/{stem}.yaml"))
        out += [(None, "插图", m) for m in check_scene(stem)]
        if les.book <= 2 and not les.id.startswith("P") and any(sec == "课文" for sec, _, _ in les.meta) \
                and not (ROOT / "img" / stem / "scene.svg").exists():
            out.append((None, "插图", f"缺少课文插图 img/{stem}/scene.svg"))
        answer_md = les.path.with_name(f"{stem}-答案.md")
        if answer_md.exists():
            out.append((None, "练习", f"{answer_md.name} 应由 exercises/{stem}.yaml 生成，不手写"))

        for w, later, places in agg.values():
            locs = "、".join(f"第 {p} 行" if isinstance(p, int) else p for p in places)
            if later:
                out.append((None, "提前使用", f"{w}：到 {later} 才列为新词（{locs}）"))
            else:
                out.append((None, "漏列", f"{w}：没有列入任何一课的词表（{locs}）"))

        # 不按读音规则读的词：生词表里要有 [[…]]{.tr} 注音
        if les.book <= 2 and not les.id.startswith("P"):      # 语音课用 IPA
            for w, _, i, _ in les.vocab:
                if "{.tr}" in les.lines[i]:
                    continue
                hit = irregular_reading(w)
                if hit:
                    out.append((les.lineno(i), "注音", f"{w}：含 {hit}，读音不合拼读规则，生词表里要加 [[…]]{{.tr}} 注音"))

        # 本课新词是否用到
        for w, _, i, _ in les.vocab:
            parts = [norm(t) for t, m in tokens(w) if not m]
            # 词类栏里写出的形式（如 pl. [та́почки]{.ru}）用到也算
            cells = les.lines[i].split("|")
            for span in re.findall(r"\[([^\]]+)\]\{\.ru\}", cells[2] if len(cells) > 3 else ""):
                parts += [norm(t) for t, m in tokens(span) if not m]
            if parts and not any(word_used(p, used) for p in parts):
                out.append((les.lineno(i), "词表", f"{w}：课文、例句和练习里都没有用到"))
        return out


def word_used(k, used):
    """词条 k 的某个词形是否出现在 used 里。"""
    if k in used:
        return True
    if MORPH is None:
        return False
    return any(nf == k or k in lex for u in used for nf, lex in analyses(u))


# ---------- 语法书 grammar/ ----------

GRAMMAR = ROOT / "grammar"
GRAMMAR_OUTLINE = ROOT / "docs" / "语法书大纲.md"
GRAMMAR_TERMS = ROOT / "docs" / "语法书术语.md"


def grammar_sections():
    """大纲和各章里定义的节号（编.章.节，如 2.2.1）。"""
    secs = set()
    if GRAMMAR_OUTLINE.exists():
        secs |= set(re.findall(r"^(?:#+\s*|\|\s*|[-*]\s*)§(\d+\.\d+\.\d+)", GRAMMAR_OUTLINE.read_text(encoding="utf-8"), re.M))
    for f in GRAMMAR.glob("*.md"):
        secs |= set(re.findall(r"^## §(\d+\.\d+\.\d+)", f.read_text(encoding="utf-8"), re.M))
    return secs


def grammar_terms():
    """术语表第一栏（中文术语）。"""
    if not GRAMMAR_TERMS.exists():
        return set()
    out = set()
    for ln in GRAMMAR_TERMS.read_text(encoding="utf-8").splitlines():
        if ln.startswith("|") and not re.match(r"^\|[\s:|-]*$|^\|\s*中文术语", ln):
            out.add(strip_markup(ln.strip("|").split("|")[0]).strip())
    return out


PREP_STRESSED = {nfc(p) for p in ("на́", "за́", "по́", "по́д", "из", "бе́з", "до́", "о́т", "о́б", "и́з", "со́", "во́", "ко́", "по́д")}


def check_grammar(paths):
    """语法书：重音（多音节词一律标）、ё、{.ru} 标记、§ 引用、术语；不查生词累积。"""
    secs, terms = grammar_sections(), grammar_terms()
    lessons = [Lesson(b, lid, p) for (b, lid), p in lesson_files()]
    lex = Checker(lessons).everything
    total = 0
    for path in paths:
        g = Lesson(5, path.stem, path)
        probs = []
        for i, sec, segs, rest in g.ru_lines():
            ln = g.lineno(i)
            if CYR.search(re.sub(r"<!--.*?-->", "", rest)):
                probs.append((ln, "标记", f"俄语没有放在 {{.ru}} 里：{'、'.join(sorted(set(WORD.findall(nfc(rest)))))}"))
            for seg in segs:
                # 不重读的前置词变体 надо、безо（надо мной、безо всего́）不要求重音
                seg = re.sub(r"(?<![А-Яа-яЁё])(над|без)о(?=\s+(?:мн|вс)|$)", r"\1", seg.strip(), flags=re.I)
                prev = prev2 = ""
                for w, morpheme in tokens(drop_titles(seg)):
                    # 重音移到前置词上（на́ гору）或 не́ 上（не́ у кого），后面的词不再标重音；（на́ гору、за́ город、по́ полю），后面的词不再标重音
                    after_prep = prev in PREP_STRESSED or prev2 == nfc("не́")
                    prev2, prev = prev, nfc(w).lower()
                    for cat, msg in check_word(w, morpheme, not after_prep):
                        probs.append((ln, cat, msg))
                    if morpheme:
                        continue
                    y = yo_problem(w, lex)
                    # -е́дший、-е́тший（приве́дший、цве́тший）是标准形式，词形分析器给的 ё 写法不规范
                    if y and not re.search(r"е\u0301[дт]ш", nfc(w)):
                        probs.append((ln, "ё", f"{w}：应写作 {y}"))
        for i, line in enumerate(g.lines):
            ln = g.lineno(i)
            for n in re.findall(r"§(\d+(?:\.\d+)*)", line):
                if n not in secs:
                    probs.append((ln, "引用", f"§{n} 在大纲和各章里都不存在（节号写成 编.章.节）"))
            for t in re.findall(r"\[([^\[\]]+)\]\{[^}]*\.term[^}]*\}", line):
                if strip_markup(t).strip() not in terms:
                    probs.append((ln, "术语", f"“{strip_markup(t)}”不在 docs/语法书术语.md 里"))
            if "【补】" in line:
                probs.append((ln, "旁白", "成品里不留大纲的“【补】”标记"))
            if "\"" in re.sub(r"\{[^}]*\}|<[^>]+>|`[^`]*`", "", line) and re.search(r"[\u4e00-\u9fff]", line):
                probs.append((ln, "标点", "中文里用了半角引号"))
        print(f"== {path.name}（{len(probs)} 个问题）")
        for ln, cat, msg in probs:
            print(f"  第 {ln} 行 [{cat}] {msg}")
        print()
        total += len(probs)
    print(f"共 {total} 个问题")
    return total


def check_exams(paths):
    """试卷册 exams/K*.yaml：书写、ё、{.ru} 标记、题目格式，以及只用 range 末课及以前学过的词。"""
    lessons = [Lesson(b, lid, p) for (b, lid), p in lesson_files()]
    checker = Checker(lessons)
    total = 0
    for path in paths:
        stem = path.stem
        data = load_yaml(path.read_text(encoding="utf-8")) or {}
        last = str(data.get("range", "")).split("-")[-1]
        idx = next((k for k, les in enumerate(lessons) if les.book == 1 and re.fullmatch(r"L\d+", les.id) and re.fullmatch(r"L\d+", last) and int(les.id[1:]) == int(last[1:])), None)
        out = []
        if idx is None:
            out.append((None, "练习", f"range 应写成 L01-L29 这样，实为 {data.get('range')!r}"))
            idx = len(lessons) - 1
        known = Lexicon()
        for lx in checker.own[:idx + 1]:
            known.update(lx)
        probs, ru, zh = check_exercise_yaml(stem, path)
        out += [(None, c, m) for c, m in probs]
        for n in data.get("names") or []:
            known.add(str(n), proper=True)
        for ex in data.get("exercises") or []:      # 随文注出的生词算已知
            for g in ex.get("glossary") or []:
                if isinstance(g, dict) and g.get("ru"):
                    known.add(g["ru"])
            for w in ex.get("known") or []:          # 不印出来、检查时算已学的词：猜词题考的词、故意写错的干扰形式、参考答案里的其他说法
                known.add(str(w))
        agg, used = {}, set()
        for where, s in ru:
            for w, morpheme in tokens(drop_titles(s)):
                for cat, msg in check_word(w, morpheme, True):
                    out.append((where, cat, msg))
                if morpheme:
                    continue
                y = yo_problem(w, checker.everything)
                if y:
                    out.append((where, "ё", f"{w}：应写作 {y}"))
                checker.check_vocab_use(w, where, idx, known, agg, used)
        for where, s in zh:
            segs, rest = ru_segments(s)
            if CYR.search(rest):
                out.append((where, "标记", f"俄语没有放在 {{.ru}} 里：{'、'.join(sorted(set(WORD.findall(nfc(rest)))))}"))
            for seg in segs:
                for w, morpheme in tokens(seg):
                    for cat, msg in check_word(w, morpheme, True):
                        out.append((where, cat, msg))
        for w, later, places in agg.values():
            out.append((None, "提前使用" if later else "漏列",
                        f"{w}：" + (f"到 {later} 才列为新词" if later else "没有列入任何一课的词表") + f"（{'、'.join(places)}）"))
        print(f"== {path.name}（范围 {data.get('range')}，{len(out)} 个问题）")
        for where, cat, msg in out:
            print(f"  {where + '：' if where else ''}[{cat}] {msg}")
        print()
        total += len(out)
    print(f"共 {total} 个问题")
    return total


def need_morph():
    """试卷检查离不开词形还原：没装 pymorphy3 时会把所有变化形式都报成生词，结果没有意义，直接退出。"""
    global STRICT
    STRICT = True
    if MORPH is None:
        sys.exit("没有安装 pymorphy3（及 pymorphy3-dicts-ru），无法把变化形式还原成原形，试卷检查结果没有意义。\n"
                 "请先运行：pip install pymorphy3 pymorphy3-dicts-ru")


def check_midfinal(paths):
    """《第一册期中期末测试》exams/M*.yaml、F*.yaml：书写（重音、ё、{.ru} 标记）、题目格式（选项个数、答案、画线、插入位置……），
    以及只用 range 末课及以前学过的词（names、glossary 放行；题干、选项、情境另放行 docs/试卷题目用语.md 的用语词表）。"""
    sys.path.insert(0, str(Path(__file__).parent))
    import midfinal as mf
    lessons = [Lesson(b, lid, p) for (b, lid), p in lesson_files()]
    checker = Checker(lessons)
    total = 0
    strip = lambda t: re.sub(r"\[([^\[\]]*)\]\{[^}]*\}", r"\1", re.sub(r"(?m)^:::.*$", " ", str(t))).replace("**", " ").replace("|", " ")
    for path in paths:
        data = load_yaml(path.read_text(encoding="utf-8")) or {}
        out = []
        code = mf.paper_code(data, path)
        end = mf.range_end(data)
        idx = next((k for k, les in enumerate(lessons) if les.book == 1 and les.id == end), None)
        if idx is None:
            out.append((None, "格式", f"range 应写成 L01-L50 这样，实为 {data.get('range')!r}"))
            idx = len(lessons) - 1
        if code != path.stem:
            out.append((None, "格式", f"id 应为 {path.stem}"))
        for k in ("title", "range", "minutes", "sections"):
            if not data.get(k):
                out.append((None, "格式", f"缺卷级字段 {k}"))
        known = Lexicon()
        for lx in checker.own[:idx + 1]:
            known.update(lx)
        for n in data.get("names") or []:
            known.add(str(n), proper=True)
        def gloss_all(v):      # 整卷、各题组、各小题的 glossary 都算已学
            if isinstance(v, dict):
                for k, x in v.items():
                    if k == "glossary":
                        for gl in x or []:
                            if isinstance(gl, dict) and gl.get("ru"):
                                known.add(str(gl["ru"]))
                    else:
                        gloss_all(x)
            elif isinstance(v, list):
                for x in v:
                    gloss_all(x)
        gloss_all(data)
        ru, zh = [], []        # ru: (位置, 文字, 是否放行题目用语)

        def addzh(where, *xs):
            for x in xs:
                if x:
                    zh.append((where, str(x)))

        def common(where, it, need_why=True):
            if need_why and not it.get("why"):
                out.append((where, "格式", "缺 why（解析）"))
            ls = it.get("lessons")
            if not ls or not all(re.fullmatch(r"L\d\d+", str(x)) for x in ls):
                out.append((where, "格式", "lessons 应写成 [L24, L31] 这样"))
            elif end and any(int(str(x)[1:]) > int(end[1:]) for x in ls):
                out.append((where, "格式", f"lessons 超出考试范围：{ls}"))
            addzh(where, it.get("why"))

        def opts(where, o, k, ans):
            if not isinstance(o, list) or len(o) != k:
                out.append((where, "格式", f"应有 {k} 个选项"))
                return
            if len({mf.plain(x) for x in o}) != len(o):
                out.append((where, "格式", "选项有重复"))
            if not isinstance(ans, int) or not 0 <= ans < k:
                out.append((where, "格式", f"answer 应为 0–{k - 1} 的下标"))
            for x in o:
                ru.append((where, x, True))

        lay = mf.layout(data)
        keys = [s.get("key") for s in data.get("sections") or []]
        if keys != mf.SEC_ORDER:
            out.append((None, "格式", f"sections 应依次为 {mf.SEC_ORDER}，实为 {keys}"))
        for sec in lay:
            for b in sec["blocks"]:
                it, t = b["item"], b["type"]
                where = f"{it.get('id') or t}"
                limit = 3 if code.startswith("M") else 5
                if t in ("passage", "daily", "forms", "cloze") and len(it.get("glossary") or []) > limit:
                    out.append((where, "注释", f"glossary 有 {len(it['glossary'])} 个，每篇{'期中' if limit == 3 else '期末'}最多 {limit} 个"))
                for gl in it.get("glossary") or []:
                    if not (isinstance(gl, dict) and gl.get("ru") and gl.get("zh")):
                        out.append((where, "格式", "glossary 每项要有 ru 和 zh"))
                    else:
                        known.add(str(gl["ru"]))
                if t in ("passage", "forms", "cloze") and it.get("title"):
                    ru.append((where, it["title"], False))
                if t == "forms":
                    common(where, it)
                    bl = mf.form_blanks(it.get("text", ""))
                    if len(bl) < 5:
                        out.append((where, "格式", "词形变化短文至少 5 个空 {应填形式|原形}"))
                    for a, base in bl:
                        ru.append((where, a.replace("/", " "), False))
                        ru.append((where, base, False))
                        if mf.plain(a).replace("\u0301", "").lower() == mf.plain(base).replace("\u0301", "").lower():
                            out.append((where, "内容", f"空 {a} 与原形相同，不用变形"))
                    ru.append((where, strip(mf.FORM.sub(" ", it.get("text", ""))), False))
                    addzh(where, it.get("passage_zh"))
                    if not it.get("passage_zh"):
                        out.append((where, "格式", "缺 passage_zh"))
                elif t == "cloze":
                    common(where, it)
                    slots = mf.cloze_slots(it.get("text", ""))
                    if slots != list(range(1, len(slots) + 1)):
                        out.append((where, "格式", "完形的空应依次写 {{1}} {{2}} ……"))
                    bls, ans = it.get("blanks") or [], it.get("answer") or []
                    if len(bls) != len(slots) or len(ans) != len(slots):
                        out.append((where, "格式", f"{len(slots)} 个空，blanks {len(bls)} 组、answer {len(ans)} 个"))
                    for i, (o, a) in enumerate(zip(bls, ans), 1):
                        opts(f"{where} 第 {i} 空", o, 4, a)
                    ru.append((where, strip(mf.CLOZE.sub(" ", it.get("text", ""))), False))
                    addzh(where, it.get("passage_zh"))
                    if not it.get("passage_zh"):
                        out.append((where, "格式", "缺 passage_zh"))
                elif t in ("passage", "daily"):
                    text = it.get("text", "") if t == "passage" else it.get("realia", "")
                    if t == "daily":
                        if ".realia" not in str(text):
                            out.append((where, "格式", "realia 应写成 ::: {.realia kind=\"note\"} 块"))
                        addzh(where, it.get("realia_zh"))
                        if not it.get("realia_zh"):
                            out.append((where, "格式", "缺 realia_zh"))
                    else:
                        if not it.get("passage_zh"):
                            out.append((where, "格式", "缺 passage_zh"))
                        addzh(where, it.get("passage_zh"))
                    ru.append((where, strip(mf.INSERT.sub(" ", str(text))), False))
                    pars = mf.paragraphs(mf.unru(text))
                    ins = mf.INSERT.findall(str(text))
                    has_ins = any(q.get("qtype") == "insert" for _, q in b["qs"])
                    if has_ins and sorted(ins) != list("ABCD"):
                        out.append((where, "格式", "有插入题时文中要有 [■A] [■B] [■C] [■D] 各一个"))
                    if ins and not has_ins:
                        out.append((where, "格式", "文中有 ■ 标记但没有插入题"))
                    num = int(code[1:]) if code[1:].isdigit() else 0
                    allowed_q = set(mf.CHOICE_Q | {"insert", "select", "summary", "table"})
                    if code.startswith("M"):
                        if num <= 3:
                            allowed_q = {"fact", "negative", "vocab", "reference", "inference"}
                        elif num <= 7:
                            allowed_q = {"fact", "negative", "vocab", "reference", "inference", "insert", "select"}
                    if t == "passage":
                        qts = [q.get("qtype", "fact") for _, q in b["qs"]]
                        for x in sorted(set(qts) - allowed_q):
                            out.append((where, "题型", f"{code} 还不用 {x}"))
                        if (code.startswith("F") or num >= 8) and not ({"summary", "table"} & set(qts)):
                            out.append((where, "题型", "这一篇要有一道 summary 或 table"))
                    for n, q in b["qs"]:
                        qw = f"{where} 第 {n} 题"
                        qt = q.get("qtype", "fact") if t == "passage" else "daily"
                        common(qw, {**q, "lessons": q.get("lessons") or it.get("lessons")})
                        if t == "passage" and qt not in mf.QTYPES:
                            out.append((qw, "格式", f"qtype 应为 {sorted(mf.QTYPES)} 之一"))
                        if qt == "select":
                            ss = mf.select_sentences(it, q)
                            ru.append((qw, q.get("stem", ""), True))
                            if not ss:
                                out.append((qw, "格式", "select 题的 paragraph 不对"))
                            elif not isinstance(q.get("answer"), int) or not 0 <= q["answer"] < len(ss):
                                out.append((qw, "格式", f"select 题 answer 应为该段句子下标 0–{len(ss) - 1}"))
                            elif len(ss) < 3:
                                out.append((qw, "格式", "select 题所在的段至少要有 3 句"))
                            continue
                        if qt == "summary":
                            o, a = q.get("options") or [], q.get("answer") or []
                            if len(o) != 6 or not isinstance(a, list) or len(set(a)) != 3 or not all(isinstance(x, int) and 0 <= x < 6 for x in a):
                                out.append((qw, "格式", "summary：6 个 options，answer 是 3 个不同的下标"))
                            if not q.get("intro"):
                                out.append((qw, "格式", "summary 缺 intro（导语）"))
                            ru.append((qw, q.get("intro", ""), True))
                            for x in o:
                                ru.append((qw, x, True))
                            continue
                        if qt == "table":
                            cats, sts, a = q.get("categories") or [], q.get("statements") or [], q.get("answer") or []
                            if not 2 <= len(cats) <= 3 or not 5 <= len(sts) <= 7 or len(a) != len(sts) \
                                    or not all(isinstance(x, int) and -1 <= x < len(cats) for x in a):
                                out.append((qw, "格式", "table：2–3 个 categories、5–7 条 statements，answer 每条一个类别下标（-1 = 都不是）"))
                            for x in list(cats) + list(sts):
                                ru.append((qw, x, True))
                            continue
                        if qt == "insert":
                            if q.get("answer") not in list("ABCD"):
                                out.append((qw, "格式", "插入题 answer 写字母 A–D"))
                            if not q.get("sentence"):
                                out.append((qw, "格式", "插入题缺 sentence"))
                            ru.append((qw, q.get("sentence", ""), False))
                            continue
                        ru.append((qw, q.get("stem", ""), True))
                        opts(qw, q.get("options"), 4, q.get("answer"))
                        if qt in ("vocab", "reference"):
                            hl, pn = q.get("highlight"), q.get("paragraph")
                            if not hl or not isinstance(pn, int) or not 1 <= pn <= len(pars) or not mf.find_highlight(pars[pn - 1].replace("\n", " "), hl):
                                out.append((qw, "格式", f"{qt} 题要写 highlight 和 paragraph，且 highlight 在该段里原样出现"))
                else:
                    n = b["n"]
                    qw = f"{where} 第 {n} 题"
                    common(qw, it)
                    if t == "choice":
                        if not mf.BLANK.search(str(it.get("stem", ""))):
                            out.append((qw, "格式", "题干里要有空位 ___"))
                        ru.append((qw, mf.BLANK.sub(" ", str(it.get("stem", ""))), True))
                        opts(qw, it.get("options"), 4, it.get("answer"))
                    elif t == "completion":
                        marks = mf.BLANK_MARK.findall(str(it.get("text", "")))
                        bls, ans = it.get("blanks") or [], it.get("answer") or []
                        if marks != mf.ROMAN[:len(marks)] or not marks or len(bls) != len(marks) or len(ans) != len(marks):
                            out.append((qw, "格式", "文本填空：空位 (i) (ii) (iii) 依次写，blanks、answer 个数与空数相同"))
                        for i, (o, a) in enumerate(zip(bls, ans)):
                            opts(f"{qw} ({mf.ROMAN[i]})", o, (len(o) if len(bls) == 1 and len(o) in (4, 5) else 3) if isinstance(o, list) else 3, a)
                        ru.append((qw, mf.BLANK_MARK.sub(" ", str(it.get("text", ""))), False))
                    elif t == "equivalence":
                        if not mf.BLANK.search(str(it.get("text", ""))):
                            out.append((qw, "格式", "句子里要有空位 ___"))
                        o, a = it.get("options") or [], it.get("answer") or []
                        if len(o) != 6 or not isinstance(a, list) or len(set(a)) != 2 or not all(isinstance(x, int) and 0 <= x < 6 for x in a):
                            out.append((qw, "格式", "句子等价：6 个选项，answer 是 2 个下标"))
                        for x in o:
                            ru.append((qw, x, True))
                        ru.append((qw, mf.BLANK.sub(" ", str(it.get("text", ""))), False))
                    elif t == "errors":
                        text = mf.unru(it.get("text", ""))
                        segs = mf.ERR.findall(text)
                        a = it.get("answer")
                        if len(segs) != 4:
                            out.append((qw, "格式", f"改错题要有 4 处 [[画线]]，实有 {len(segs)} 处"))
                        if not isinstance(a, int) or not 0 <= a < 4:
                            out.append((qw, "格式", "answer 应为 0–3"))
                        elif len(segs) == 4:
                            if not it.get("fix"):
                                out.append((qw, "格式", "缺 fix（改正后的形式）"))
                            k = iter(range(4))
                            fixed = mf.ERR.sub(lambda m: str(it.get("fix", "")) if next(k) == a else m.group(1), text)
                            ru.append((qw, fixed, False))
                            ru.append((qw, segs[a], False))
                    elif t == "build":
                        tiles, a = it.get("tiles") or [], it.get("answer") or []
                        if not 4 <= len(tiles) <= 8 or sorted(a) != list(range(len(tiles))):
                            out.append((qw, "格式", "语序：4–8 个词块，answer 是词块下标的一个排列"))
                        for acc in it.get("accept") or []:
                            if sorted(acc) != list(range(len(tiles))):
                                out.append((qw, "格式", "accept 里每一项都要是完整的排列"))
                        if a == list(range(len(tiles))):
                            out.append((qw, "格式", "词块没有打乱"))
                        ru.append((qw, it.get("context", ""), True))
                        for x in tiles:
                            ru.append((qw, x, False))
                        addzh(qw, it.get("zh"))
                        if not it.get("zh"):
                            out.append((qw, "格式", "缺 zh（整句意思）"))
        terms = Lexicon()
        terms.update(known)
        for w in mf.term_words():
            terms.add(w)
        agg, used = {}, set()
        for where, s, allow in ru:
            s = strip(mf.unru(s))
            if re.search(r"[\u4e00-\u9fff]", s):
                out.append((where, "语言", f"题干、选项、文章里不用汉语：{s[:30]}"))
            for w, morpheme in tokens(drop_titles(s)):
                for cat, msg in check_word(w, morpheme, True):
                    out.append((where, cat, msg))
                if morpheme:
                    continue
                y = yo_problem(w, checker.everything)
                if y:
                    out.append((where, "ё", f"{w}：应写作 {y}"))
                checker.check_vocab_use(w, where, idx, terms if allow else known, agg, used)
        for where, s in zh:
            segs, rest = ru_segments(s)
            if CYR.search(rest):
                out.append((where, "标记", f"俄语没有放在 {{.ru}} 里：{'、'.join(sorted(set(WORD.findall(nfc(rest)))))}"))
            if "\"" in re.sub(r"\{[^}]*\}", "", s):
                out.append((where, "标点", "中文里用了半角引号"))
            for seg in segs:
                for w, morpheme in tokens(seg):
                    for cat, msg in check_word(w, morpheme, True):
                        out.append((where, cat, msg))
        for w, later, places in agg.values():
            out.append((None, "提前使用" if later else "漏列",
                        f"{w}：" + (f"到 {later} 才列为新词" if later else "没有列入任何一课的词表") + f"（{'、'.join(places[:6])}{'……' if len(places) > 6 else ''}）"))
        print(f"== {path.name}（范围 {data.get('range')}，{len(out)} 个问题）")
        for where, cat, msg in out:
            print(f"  {where + '：' if where else ''}[{cat}] {msg}")
        print()
        total += len(out)
    print(f"共 {total} 个问题")
    return total


def main(argv):
    if argv and all(a.rstrip("/").startswith("exams") for a in argv):
        need_morph()
        paths = []
        for a in argv:
            p = ROOT / a
            paths += sorted(p.glob("*.yaml")) if p.is_dir() else [p]
        mf = [p for p in paths if re.fullmatch(r"[MF]\d\d", p.stem)]
        k = [p for p in paths if p not in mf]
        n = check_exams(k) if k else 0
        if mf:
            if k:
                print()
            n += check_midfinal(mf)
        return n
    if argv and all(a.rstrip("/").startswith("grammar") for a in argv):
        paths = []
        for a in argv:
            p = ROOT / a
            paths += sorted(p.glob("*.md")) if p.is_dir() else [p]
        return check_grammar(paths)
    argv = [Path(a).stem if ("/" in a or a.endswith((".md", ".yaml"))) else a for a in argv]
    wanted = {canon(a) for a in argv}
    if None in wanted:
        sys.exit(f"无法识别的课号：{' '.join(a for a in argv if not canon(a))}")
    if MORPH is None:
        print("提示：没有安装 pymorphy3，变化后的词形只能按词表原样匹配，会多报词汇问题。\n")
    files = lesson_files()
    lessons = [Lesson(b, lid, p) for (b, lid), p in files]
    have = {c for c, _ in files}
    checker = Checker(lessons)
    known = Lexicon()
    total = 0
    for k, les in enumerate(lessons):
        known.update(checker.own[k])
        if wanted and (les.book, les.id) not in wanted:
            checker.check_lesson(k, known, full=False)
            continue
        probs = checker.check_lesson(k, known)
        missing = [lid for b, lid in all_ids()
                   if order_key(b, lid) < order_key(les.book, les.id) and (b, lid) not in have]
        print(f"== {les.path.stem}（新词 {len(les.vocab)} 个，{len(probs)} 个问题）")
        if missing:
            print(f"  [提示] 此前有 {len(missing)} 课尚未编写，漏列和提前使用只依据已编写的课判断")
        for where, cat, msg in probs:
            loc = "" if where is None else (f"第 {where} 行 " if isinstance(where, int) else f"{where}：")
            print(f"  {loc}[{cat}] {msg}")
        print()
        total += len(probs)
    print(f"共 {total} 个问题")
    return total


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:]) else 0)
