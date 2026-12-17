/* web/shared/ru-input.js — 网页内置俄文输入（练习册网页、试卷网页共用；离线可用，不依赖其他文件）

   读者电脑上可能没有俄文输入法。三种方式，在工具条上切换，选择记在 localStorage（rwb-im）：
   - "translit" 音译：用拉丁字母打俄文。每个俄文字母只有一种打法（表 CODES），任何一串字母只能得到一种结果；
     打一个字母立刻变成俄文，后面的字母能和它合成更长的打法时再改过来（s → с，sh → ш，shh → щ）；
     不能接着打的键不起作用，退格先退掉合成里的最后一个拉丁字母；
   - "jcuken"：英文键盘按俄文 ЙЦУКЕН 键位打字（按物理键位，不看系统布局）；
   - "off"：系统输入法，不干预。
   两种自带方式里只有 Shift 决定大小写（按物理键位 e.code 取字母），Caps Lock 不影响；
   系统输入法正在组合文字时（isComposing、keyCode 229）一律不干预。
   屏幕键盘（手机、电脑都能用，点按输入，打开时输入框设 inputmode=none，手机不弹系统键盘）：
   音译方式下是拉丁字母键盘，每个键下大字是按这个键现在得到的字母，小字是以这个键开头的更长打法得到的字母；
   打了一个字母以后，只有还能接着按的键可按，其余变灰；其他方式下是 ЙЦУКЕН 键盘。
   重音：屏幕键盘上的 ´ 键、实体键盘的 = 键（三种方式都能用，包括系统俄语输入法）给光标前的元音加重音符 U+0301；
   前面不是元音或已经有重音时不起作用。= 不在音译表里，不影响音译。
   RuInput.translitCheck() 自检：枚举全部打法（长度 ≤ 3 的全部字母串）逐一编码再解码，并用 Sardinas–Patterson 算法证明编码唯一可译。

   接口（全局对象 RuInput）：
     RuInput.attach(input)        把 <input> 设为俄文答题框（data-ru，关掉自动更正等）
     RuInput.flush(input)         判分前调用（结束正在合成的字母）
     RuInput.mountControls(container)  放“音译 / ЙЦУКЕН / 系统”切换和“键盘”按钮
     RuInput.setMode(m)、RuInput.mode()、RuInput.keyboard(on)
     RuInput.encode(str)、RuInput.decode(latin)   俄文 ⇄ 拉丁字母（测试用）
     RuInput.translitCheck()      → { codes, strings, bad: [[俄文, 打法, 解码结果]], unique: true/false }
   样式在 web/shared/base.css 的“俄文输入”一节（.im、#kbd）。
*/
(function (global) {
  const doc = document;
  const el = (tag, cls, text) => { const e = doc.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const lsGet = (k, d) => { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} };

  /* 音译表：俄文字母 → 唯一的打法。h 只作第二、三个字母（zh ch sh shh eh），y 只作第一个字母（ya yu yo yy） */
  const CODES = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "zh", "з": "z", "и": "i", "й": "j",
    "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "x", "ц": "c", "ч": "ch", "ш": "sh", "щ": "shh", "ъ": "#", "ы": "yy", "ь": "'", "э": "eh", "ю": "yu", "я": "ya",
  };
  const DEC = {}; for (const [r, l] of Object.entries(CODES)) DEC[l] = r;
  const PRE = new Set(); for (const l of Object.keys(DEC)) for (let i = 1; i <= l.length; i++) PRE.add(l.slice(0, i));
  const LETTERS = Object.keys(CODES);
  const up1 = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  function encode(s) {
    return [...String(s)].map((c) => { const lo = c.toLowerCase(), l = CODES[lo]; return l == null ? c : (c !== lo ? up1(l) : l); }).join("");
  }
  /* 解码：每次取最长的打法（唯一可译的编码，最长匹配就是唯一的分法） */
  function decode(x) {
    let out = "", i = 0;
    while (i < x.length) {
      let hit = null;
      for (let n = 3; n >= 1 && !hit; n--) { const t = x.slice(i, i + n).toLowerCase(); if (t.length === n && DEC[t]) hit = [t, n]; }
      if (!hit) { out += x[i]; i++; continue; }
      const r = DEC[hit[0]];
      out += x[i] !== x[i].toLowerCase() ? r.toUpperCase() : r; i += hit[1];
    }
    return out;
  }
  /* 自检：Sardinas–Patterson（码字集合唯一可译）+ 枚举长度 ≤ 3 的全部俄文字母串编码后再解码（另查首字母大写；ъ ь 不在词首，不查大写） */
  function translitCheck() {
    const C = Object.values(CODES), bad = [];
    if (new Set(C).size !== C.length) bad.push(["", "重复的打法", ""]);
    const dang = (A, B) => { const r = new Set(); for (const a of A) for (const b of B) if (b.length > a.length && b.startsWith(a)) r.add(b.slice(a.length)); return r; };
    /* S1 = 码字之间的悬挂后缀；S(i+1) = S(i) 与码字互相的悬挂后缀；某个 S(i) 含码字 ⇔ 不唯一可译 */
    const seen = new Set(); let unique = true, cur = dang(C, C);
    while (cur.size && unique) {
      const next = new Set();
      for (const s of cur) {
        if (C.includes(s)) { unique = false; bad.push([s, "悬挂后缀是码字", ""]); break; }
        if (seen.has(s)) continue;
        seen.add(s);
        for (const x of dang([s], C)) next.add(x);
        for (const x of dang(C, [s])) next.add(x);
      }
      cur = next;
    }
    let n = 0;
    const walk = (w) => {
      if (w) { n++; const l = encode(w), d = decode(l); if (d !== w) bad.push([w, l, d]); if (!/^[ъь]/.test(w)) { const U = up1(w), lu = encode(U); if (decode(lu) !== U) bad.push([U, lu, decode(lu)]); } }
      if (w.length < 3) for (const c of LETTERS) walk(w + c);
    };
    walk("");
    return { codes: C.length, strings: n, unique, bad };
  }

  /* ЙЦУКЕН：物理键位 → 字母 */
  const JC = { Backquote: "ё", KeyQ: "й", KeyW: "ц", KeyE: "у", KeyR: "к", KeyT: "е", KeyY: "н", KeyU: "г", KeyI: "ш", KeyO: "щ", KeyP: "з", BracketLeft: "х", BracketRight: "ъ",
    KeyA: "ф", KeyS: "ы", KeyD: "в", KeyF: "а", KeyG: "п", KeyH: "р", KeyJ: "о", KeyK: "л", KeyL: "д", Semicolon: "ж", Quote: "э",
    KeyZ: "я", KeyX: "ч", KeyC: "с", KeyV: "м", KeyB: "и", KeyN: "т", KeyM: "ь", Comma: "б", Period: "ю" };
  /* 音译方式下物理键 → 拉丁字母（按键位，不看 Caps Lock） */
  const latOf = (e) => {
    if (/^Key[A-Z]$/.test(e.code)) return e.code.slice(3).toLowerCase();
    if (e.code === "Quote" && !e.shiftKey) return "'";
    if (e.code === "Digit3" && e.shiftKey) return "#";
    if (!e.code && e.key && /^[A-Za-z'#]$/.test(e.key)) return e.key.toLowerCase();
    return null;
  };

  /* 音译的合成状态：el 里从 start 起的 len 个字符是正在合成的字母，raw 是它的拉丁字母（首字母的大小写决定结果的大小写） */
  const IM = { el: null, start: 0, len: 0, raw: "" };
  const emit = (t) => t.dispatchEvent(new Event("input", { bubbles: true }));
  const live = (t) => IM.el === t && IM.raw && t.selectionStart === t.selectionEnd && t.selectionStart === IM.start + IM.len;
  /* 结束合成；没打完的串（如单独的 y）不留在框里 */
  const imReset = () => {
    const t = IM.el;
    if (t && t.isConnected && IM.raw && !DEC[IM.raw.toLowerCase()] && t.value.slice(IM.start, IM.start + IM.len) === IM.raw) {
      IM.el = null; t.setRangeText("", IM.start, IM.start + IM.len, "end"); emit(t);
    }
    IM.el = null; IM.raw = ""; IM.len = 0;
  };
  const render = (raw) => { const lo = raw.toLowerCase(), r = DEC[lo]; if (r == null) return raw; return raw[0] !== raw[0].toLowerCase() ? r.toUpperCase() : r; };
  /* 当前能接上的拉丁串（正在合成的串），没有时 "" */
  const pending = (t) => (t && live(t) ? IM.raw.toLowerCase() : "");
  /* 按下拉丁字母 c（小写）、是否大写：接上正在合成的串，或另起一个字母；都不行时返回 false（这个键现在不起作用） */
  function feed(t, c, upper) {
    const p = pending(t);
    if (p && PRE.has(p + c)) {
      IM.raw += c;
    } else {
      if (p && !DEC[p]) return false;          /* 还没打完的串（如 y）后面只能接能合成的键 */
      if (!PRE.has(c)) return false;            /* h、q、w 不能开头 */
      const a = t.selectionStart, b = t.selectionEnd;
      if (b > a) t.setRangeText("", a, b, "end");
      IM.el = t; IM.start = t.selectionStart; IM.len = 0; IM.raw = upper ? c.toUpperCase() : c;
    }
    const txt = render(IM.raw);
    t.setRangeText(txt, IM.start, IM.start + IM.len, "end");
    IM.len = txt.length;
    emit(t);
    return true;
  }
  function back(t) {
    if (!live(t)) return false;
    IM.raw = IM.raw.slice(0, -1);
    const txt = IM.raw ? render(IM.raw) : "";
    t.setRangeText(txt, IM.start, IM.start + IM.len, "end");
    IM.len = txt.length;
    if (!IM.raw) imReset();
    emit(t);
    return true;
  }
  function flush(t) { if (t && IM.el === t) imReset(); }

  const IM_KEY = "rwb-im";
  let mode = lsGet(IM_KEY, "translit");
  if (!["translit", "jcuken", "off"].includes(mode)) mode = "translit";
  let lastInput = null, kbd = null, kShift = false, relabel = () => {}, rkeys = () => {};
  function setMode(m) {
    mode = m; lsSet(IM_KEY, m); imReset();
    doc.querySelectorAll(".im button[data-m]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.m === m)));
    if (kbd) { relabel(); if (!kbd.hidden) doc.body.style.paddingBottom = kbd.offsetHeight + "px"; }
  }
  const isRu = (t) => t && t.matches && t.matches("input[data-ru]");

  /* 重音：给光标前的元音加 U+0301；前面不是元音（ё 本身表示重音）或已经有重音时不起作用 */
  const VOW = /[аеиоуыэюяАЕИОУЫЭЮЯ]/;
  function accent(t) {
    imReset();
    const a = t.selectionStart;
    if (a !== t.selectionEnd || a === 0 || !VOW.test(t.value[a - 1])) return false;
    t.setRangeText("\u0301", a, a, "end");
    emit(t);
    return true;
  }
  doc.addEventListener("keydown", (e) => {
    const t = e.target;
    if (!isRu(t) || e.isComposing || e.keyCode === 229 || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.code === "Equal" && !e.shiftKey) { e.preventDefault(); accent(t); rkeys(); return; }   /* 三种方式（含系统输入法）都用 = 键打重音 */
    if (mode === "translit") {
      const c = latOf(e);
      if (c) { e.preventDefault(); feed(t, c, e.shiftKey && /[a-z]/.test(c)); rkeys(); return; }
      if (e.key === "Backspace" && back(t)) { e.preventDefault(); rkeys(); return; }
      if (!/^(Shift|CapsLock)$/.test(e.key)) imReset();
    } else if (mode === "jcuken") {
      const r = JC[e.code];
      if (r) { e.preventDefault(); put(t, e.shiftKey ? r.toUpperCase() : r); }
    }
  });
  /* 手机的系统键盘不发可用的 keydown：音译方式下在 input 事件里把刚输入的拉丁字母换掉 */
  doc.addEventListener("input", (e) => {
    const t = e.target;
    if (!isRu(t) || mode !== "translit" || e.isComposing || e.inputType !== "insertText" || !e.data || !/^[A-Za-z'#]$/.test(e.data)) return;
    const end = t.selectionStart;
    t.setRangeText("", end - 1, end, "end");
    if (IM.el === t && IM.start + IM.len > t.selectionStart) imReset();
    e.stopImmediatePropagation();
    if (!feed(t, e.data.toLowerCase(), e.data !== e.data.toLowerCase())) emit(t);
    rkeys();
  }, true);
  const put = (t, x) => { imReset(); t.setRangeText(x, t.selectionStart, t.selectionEnd, "end"); emit(t); };
  doc.addEventListener("compositionstart", imReset);
  doc.addEventListener("mousedown", (e) => { if (!(kbd && kbd.contains(e.target))) imReset(); }, true);
  doc.addEventListener("focusout", (e) => { if (isRu(e.target)) { imReset(); rkeys(); } });
  doc.addEventListener("focusin", (e) => { if (isRu(e.target)) { lastInput = e.target; rkeys(); } });

  /* ---------- 屏幕键盘 ---------- */
  const QROWS = ["qwertyuiop", "asdfghjkl'", "zxcvbnm#"];
  /* ЙЦУКЕН 键对应的英文键盘按键（键面左上角小字） */
  const CODE_LAT = { Backquote: "`", BracketLeft: "[", BracketRight: "]", Semicolon: ";", Quote: "'", Comma: ",", Period: "." };
  const LAT_OF = {}; for (const [code, r] of Object.entries(JC)) LAT_OF[r] = CODE_LAT[code] || code.slice(3).toLowerCase();
  const JROWS = ["йцукенгшщзх", "фывапролджэ", "ячсмитьъбю"];
  /* 以拉丁串 s 开头的更长打法得到的字母 */
  const longer = (s) => Object.keys(DEC).filter((l) => l.length > s.length && l.startsWith(s)).sort((a, b) => a.length - b.length || a.localeCompare(b)).map((l) => DEC[l]);
  /* 当前状态下按 c 键：{ main: 直接得到的字母, more: 更长打法的字母 } 或 null（不能按） */
  function keyInfo(p, c) {
    if (p && PRE.has(p + c)) return { main: DEC[p + c] || "", more: longer(p + c) };
    if (p && !DEC[p]) return null;
    if (!PRE.has(c)) return null;
    return { main: DEC[c] || "", more: longer(c) };
  }
  function buildKbd() {
    const k = el("div"); k.id = "kbd"; k.hidden = true; k.setAttribute("aria-label", "屏幕键盘");
    const rows = [0, 1, 2].map(() => el("div", "kr"));
    const bottom = el("div", "kr");
    k.append(...rows, bottom);
    const sp = el("button", "space", "空格"); sp.type = "button"; sp.dataset.act = "space";
    const yo = el("button", "key"); yo.type = "button";
    const ac = el("button", "key acc"); ac.type = "button"; ac.dataset.act = "accent"; ac.append(el("span", "kc", "´")); ac.setAttribute("aria-label", "重音");
    const close = el("button", "wide fn", "收起"); close.type = "button"; close.dataset.act = "close";
    bottom.append(yo, ac, sp, close);
    let keys = [];
    relabel = () => {
      const tr = mode === "translit";
      k.classList.toggle("tr", tr);
      rows.forEach((r) => { r.textContent = ""; });
      keys = [];
      const src = tr ? QROWS : JROWS;
      src.forEach((row, ri) => {
        if (ri === 2) { const sh = el("button", "wide fn", "⇧"); sh.type = "button"; sh.dataset.act = "shift"; sh.setAttribute("aria-pressed", String(kShift)); sh.setAttribute("aria-label", "大写"); rows[ri].append(sh); }
        for (const c of row) {
          const b = el("button", "key"); b.type = "button"; b.dataset.k = c;
          if (tr) { b.append(el("span", "kl", kShift && /[a-z]/.test(c) ? c.toUpperCase() : c), el("span", "km"), el("span", "ks")); b.lang = "ru"; }
          else { b.append(el("span", "kq", LAT_OF[c] || ""), el("span", "kc", kShift ? c.toUpperCase() : c)); b.lang = "ru"; }
          keys.push(b); rows[ri].append(b);
        }
        if (ri === 2) { const bs = el("button", "wide fn", "⌫"); bs.type = "button"; bs.dataset.act = "back"; bs.setAttribute("aria-label", "退格"); rows[ri].append(bs); }
      });
      yo.hidden = tr; yo.dataset.k = "ё"; yo.textContent = ""; yo.append(el("span", "kq", "`"), el("span", "kc", kShift ? "Ё" : "ё")); yo.lang = "ru";
      ac.textContent = ""; ac.append(el("span", "kq", "="), el("span", "kc", "´"));
      rkeys();
    };
    rkeys = () => {
      if (!kbd || kbd.hidden || mode !== "translit") return;
      const t = doc.activeElement && isRu(doc.activeElement) ? doc.activeElement : lastInput;
      const p = pending(t);
      keys.forEach((b) => {
        const info = keyInfo(p, b.dataset.k), [, m, s] = b.children;
        m.textContent = ""; s.textContent = "";
        b.disabled = !info;
        if (!info) return;
        const cs = (x) => (kShift && !(p && PRE.has(p + b.dataset.k)) ? x.toUpperCase() : x);
        m.textContent = cs(info.main);
        s.textContent = info.more.map(cs).join(" ");
      });
      sp.disabled = !!(p && !DEC[p]);
      k.querySelector("[data-act=shift]").disabled = !!(p && !DEC[p]);
    };
    k.addEventListener("pointerdown", (e) => e.preventDefault());
    k.addEventListener("mousedown", (e) => { e.preventDefault(); });
    k.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b || b.disabled) return;
      const act = b.dataset.act;
      if (act === "close") { keyboard(false); return; }
      if (act === "shift") { kShift = !kShift; relabel(); return; }
      const t = lastInput && lastInput.isConnected ? lastInput : doc.querySelector("input[data-ru]");
      if (!t) return;
      if (doc.activeElement !== t) t.focus({ preventScroll: true });
      if (act === "back") {
        if (!back(t)) {
          const a = t.selectionStart, z = t.selectionEnd;
          if (z > a) t.setRangeText("", a, z, "end"); else if (a > 0) t.setRangeText("", a - 1, a, "end");
          imReset(); emit(t);
        }
      } else if (act === "space") put(t, " ");
      else if (act === "accent") accent(t);
      else if (mode === "translit") feed(t, b.dataset.k, kShift && /[a-z]/.test(b.dataset.k));
      else put(t, kShift ? b.dataset.k.toUpperCase() : b.dataset.k);
      if (kShift && act !== "back" && act !== "space" && act !== "accent") { kShift = false; relabel(); }
      rkeys();
    });
    doc.body.append(k);
    return k;
  }
  function keyboard(on) {
    if (!kbd) kbd = buildKbd();
    kbd.hidden = !on;
    relabel();
    doc.querySelectorAll("input[data-ru]").forEach((i) => { if (on) i.setAttribute("inputmode", "none"); else i.removeAttribute("inputmode"); });
    doc.body.style.paddingBottom = on ? kbd.offsetHeight + "px" : "";
    doc.querySelectorAll(".kbd-btn").forEach((b) => b.setAttribute("aria-pressed", String(on)));
  }
  doc.addEventListener("selectionchange", () => { if (kbd && !kbd.hidden) rkeys(); });

  function attach(i) {
    i.dataset.ru = "1"; i.lang = "ru"; i.autocomplete = "off"; i.spellcheck = false;
    i.setAttribute("autocapitalize", "off"); i.setAttribute("autocorrect", "off");
    if (kbd && !kbd.hidden) i.setAttribute("inputmode", "none");
    return i;
  }
  function mountControls(container) {
    const g = el("span", "im"); g.setAttribute("role", "group"); g.setAttribute("aria-label", "输入方式");
    [["translit", "音译", "用拉丁字母打俄文"], ["jcuken", "ЙЦУКЕН", "英文键盘按俄文键位打字"], ["off", "系统", "使用系统输入法"]].forEach(([m, t, title]) => {
      const b = el("button", null, t); b.type = "button"; b.dataset.m = m; b.title = title; b.onclick = () => setMode(m); g.append(b);
    });
    const kb = el("button", "btn ghost kbd-btn", "⌨"); kb.append(el("span", "lbl", " 键盘")); kb.type = "button"; kb.title = "屏幕键盘"; kb.setAttribute("aria-pressed", String(!!(kbd && !kbd.hidden)));
    kb.onclick = () => keyboard(!kbd || kbd.hidden);
    container.append(g, kb);
    setMode(mode);
  }
  global.RuInput = { attach, flush, mountControls, setMode, mode: () => mode, keyboard, encode, decode, translitCheck, CODES };
})(window);
