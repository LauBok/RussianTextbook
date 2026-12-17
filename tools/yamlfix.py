#!/usr/bin/env python3
"""把试卷 YAML 里会被误读的单行纯量（含“: ”、以 [ { « 等开头）改写成折叠块 >-，其他写法不动。

    python3 tools/yamlfix.py exams/M01.yaml …
"""
import re
import sys

KEYS = "why|stem|text|context|fix|sentence|zh|intro|title|realia_zh|passage_zh"
PAT = re.compile(rf"^(\s*)(- )?({KEYS}): (?![|>'\"])(.+)$")


def fix(text):
    out = []
    for ln in text.split("\n"):
        m = PAT.match(ln)
        if m:
            ind, dash, key, val = m.groups()
            if ": " in val or " #" in val or re.match(r"[\[\{«*&!%@`]", val):
                pad = ind + ("  " if dash else "")
                out.append(f"{ind}{dash or ''}{key}: >-")
                out.append(f"{pad}  {val}")
                continue
        out.append(ln)
    return "\n".join(out)


if __name__ == "__main__":
    import yaml
    for p in sys.argv[1:]:
        t = open(p, encoding="utf-8").read()
        n = fix(t)
        open(p, "w", encoding="utf-8").write(n)
        yaml.safe_load(n)
        print(p, "ok")
