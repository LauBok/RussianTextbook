#!/usr/bin/env python3
"""列出第一册到某课为止学过的词（生词表的词条，按课排列），写题时查词用。

    python3 tools/known_words.py L50 > build/词表-L50.txt
    python3 tools/known_words.py L50 сло́во ещё …   → 逐个查这些词（变格变位形式也认）是否已学，没学的给出第几课才学
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check as C  # noqa: E402


def main(argv):
    end = argv[0]
    lessons = [C.Lesson(b, l, p) for (b, l), p in C.lesson_files()]
    ch = C.Checker(lessons)
    idx = next(k for k, l in enumerate(lessons) if l.book == 1 and l.id == end)
    if len(argv) > 1:
        known = C.Lexicon()
        for lx in ch.own[:idx + 1]:
            known.update(lx)
        for w in argv[1:]:
            print(w, "已学" if known.knows(w) else f"未学（{ch.where_listed(w, idx) or '各册词表里都没有'}）")
        return
    for les in lessons[:idx + 1]:
        ws = [C.strip_markup(v[0]) for v in les.vocab]
        if ws:
            print(f"{les.path.stem}: " + "；".join(ws))


if __name__ == "__main__":
    main(sys.argv[1:])
