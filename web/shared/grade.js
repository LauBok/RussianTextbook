/* web/shared/grade.js — 俄语答案的规范化与判分（练习册网页、试卷网页共用；离线可用，不依赖其他文件）

   规则与教材交互课页 web/template.html 的“答案比对”一段、CLAUDE.md“练习答案”一节相同：
   忽略重音符号（U+0301）、ё/е 差别、大小写、标点和破折号、首尾空白和连续空格。
   答案里的标记（[шко́ла]{.ru}）比较前去掉。改判分规则时两处一起改。

   接口（全局对象 RuGrade）：
     RuGrade.norm(s)          → 规范化后的字符串（比较用）
     RuGrade.same(v, list)    → v 是否与 list 中某个答案相同
     RuGrade.expand(a)        → 一条答案展开成全部可接受的写法：“со́здана / создана́”两种都算，
                                “перейти́ (че́рез) у́лицу”括号里的词可有可无，“до́лгие (до́лгих)”括号里的词可以替换前一个词
     RuGrade.check(v, list)   → { ok, warn }：warn 是输入有问题（拉丁字母、汉字）时的提示，此时不判分
     RuGrade.isDash(a)        → 答案是“—”（表示没有这个形式）
     RuGrade.plain(s)         → 去掉 Markdown 标记，保留重音
*/
(function (global) {
  const PUNCT = /[.,!?;:—–\-«»"„“”‘’'()（）\[\]…。，、？！：；\/]/g;
  function unmark(s) {
    let prev; s = String(s == null ? "" : s);
    do { prev = s; s = s.replace(/\[([^\[\]]*)\]\{[^}]*\}/g, "$1"); } while (s !== prev);
    return s.replace(/\\(.)/g, "$1");
  }
  function norm(s) {
    return unmark(s).normalize("NFD").replace(/[\u0300\u0301]/g, "").normalize("NFC")
      .toLowerCase().replace(/ё/g, "е").replace(PUNCT, " ").replace(/\s+/g, " ").trim();
  }
  const PREPS = /^(через|в|во|на|по|с|со|к|ко|о|об|у|от|до|за|из|для|при|без|над|под|перед)$/;
  const isDash =(a) => /^\s*[—–-]\s*$/.test(unmark(a));
  function expand(a) {
    const t = unmark(a).trim();
    const out = new Set([t]);
    const alts = t.split(/\s+\/\s+/);
    const base = alts.length > 1 ? alts : [t];
    base.forEach((x) => {
      out.add(x);
      const m = /^(.*?)(\S+)\s+\(([^()]+)\)(.*)$/.exec(x);
      if (m) {
        const sp = (s) => s.replace(/\s+/g, " ").trim();
        out.add(sp(m[1] + m[2] + m[4]));                                     /* 括号里的不写 */
        if (PREPS.test(norm(m[3]))) out.add(sp(m[1] + m[2] + " " + m[3] + m[4]));   /* 可有可无的前置词：照写 */
        else out.add(sp(m[1] + m[3] + m[4]));                                /* 另一种形式：替换前一个词 */
      }
    });
    return [...out];
  }
  const same = (v, list) => {
    if (list.some(isDash)) return isDash(v);
    const n = norm(v);
    return list.some((x) => expand(x).some((y) => norm(y) === n));
  };
  function check(v, list) {
    const all = list.map(unmark).join(" ");
    if (/[A-Za-z]/.test(v) && !/[A-Za-z]/.test(all)) return { ok: false, warn: "答案里有拉丁字母。可以在上方选“音译”，用拉丁字母打俄文。" };
    if (/[㐀-鿿]/.test(v) && !/[㐀-鿿]/.test(all)) return { ok: false, warn: "答案里有汉字，请用俄文作答。" };
    return { ok: same(v, list), warn: null };
  }
  const plain = (t) => unmark(t);
  global.RuGrade = { norm, same, expand, check, isDash, unmark, plain };
})(typeof window !== "undefined" ? window : globalThis);
