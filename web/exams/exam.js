/* web/exams/exam.js — 《第一册期中期末测试》网页版：托福、GRE 机考式作答、计时、交卷判分、逐题回看（离线可用）。

   数据：页面里的 window.EXAM（由 tools/exam_web.py 生成：sections、screens、ctx、units、lessonTitles）；
   目录页 window.EXAM_INDEX（各套 id、标题、范围、题数、时限、满分）；EXAM.gloss 是题目用语和注释词 [词, 汉语]，
   页面里写成 <span class="gw" data-g="下标">，点开小浮窗（靠近屏幕边缘时换到另一侧）。
   页面上只显示题目说明和题目本身；题型名、参考译文、解析只在交卷后的回看里出现。
   存储：localStorage 的 rexam-<id>-state（作答进度、各部分剩余时间、当前题）、rexam-<id>-result（成绩）；读写都包在 try/catch 里。
   依赖：../shared/grade.js（RuGrade，词形变化判分：忽略重音、ё/е、大小写、标点）、../shared/ru-input.js（RuInput，俄文输入）。 */
(function () {
  "use strict";
  const E = window.EXAM, IDX = window.EXAM_INDEX;
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const h = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const L = "ABCDEFGHI";
  const lsGet = (k) => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : null; } catch (e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} };
  const lsDel = (k) => { try { localStorage.removeItem(k); } catch (e) {} };
  const fmt = (s) => { const neg = s < 0; s = Math.abs(Math.round(s)); return (neg ? "+" : "") + String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0"); };
  const localTime = () => { const d = new Date(), p = (x) => String(x).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; };
  /* 链接：多页版是 K01.html、index.html；单文件版由页面给出 window.EXAM_LINK（#K01、#） */
  const link = (id) => (window.EXAM_LINK ? window.EXAM_LINK(id) : (id ? id + ".html" : "index.html"));
  const pct = (a, b) => (b ? Math.round((a / b) * 1000) / 10 : 0);
  const QT = { fact: "事实细节", negative: "否定事实", inference: "推断", purpose: "作者意图", vocab: "词义", reference: "指代", insert: "句子插入",
    daily: "日常材料", forms: "词形变化", cloze: "完形填空", choice: "单项选择",
    completion: "文本填空", equivalence: "句子等价", errors: "语法改错", build: "语序" };

  /* 题目用语、文章注释词：<span class="gw" data-g="i"> → EXAM.gloss[i] = [词, 汉字, 汉语]，点开小浮窗 */
  let gpop = null;
  function closeGloss() {
    if (gpop) { gpop.parentNode.removeChild(gpop); gpop = null; }
    $$(".gw.on").forEach((x) => x.classList.toggle("on", false));
  }
  function openGloss(w) {
    const g = ((window.EXAM && window.EXAM.gloss) || [])[+w.dataset.g];
    if (!g) return;
    const was = w.classList.contains("on");
    closeGloss();
    if (was) return;
    w.classList.add("on");
    gpop = h("div", "gpop", `<b lang="ru">${esc(g[0])}</b><span class="gzh">${esc(g[1])}</span>`);
    gpop.setAttribute("role", "tooltip");
    document.body.append(gpop);
    const r = w.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = window.innerHeight;
    const pw = gpop.offsetWidth, ph = gpop.offsetHeight;
    /* 默认在词的下方、左端对齐；右边放不下就右端对齐，下方放不下就换到上方 */
    let left = r.left;
    if (left + pw > vw - 8) left = r.right - pw;
    left = Math.max(8, Math.min(left, vw - pw - 8));
    const below = r.bottom + 6 + ph <= vh - 4 || r.top - 6 - ph < 4;
    gpop.classList.add(below ? "below" : "above");
    gpop.style.left = left + window.scrollX + "px";
    gpop.style.top = (below ? r.bottom + 6 : r.top - 6 - ph) + window.scrollY + "px";
  }
  document.addEventListener("click", (e) => {
    const w = e.target.closest && e.target.closest(".gw");
    if (w) { e.preventDefault(); e.stopPropagation(); openGloss(w); return; }
    if (gpop && !gpop.contains(e.target)) closeGloss();
  }, true);
  window.addEventListener("resize", closeGloss);
  document.addEventListener("scroll", () => closeGloss(), true);
  document.addEventListener("keydown", (e) => {
    const w = e.target.closest && e.target.closest(".gw");
    if (w && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openGloss(w); }
  });

  if (!E) { if (IDX) renderIndex(); return; }

  const KEY = "rexam-" + E.id;
  if (E.base) { lsDel(KEY + "-state"); lsDel(KEY + "-result"); }   /* 错题本每次从头做 */
  const app = $("#app");
  let S = lsGet(KEY + "-state") || fresh();
  let R = lsGet(KEY + "-result");
  let view = "intro", timer = null, warned = {};

  function fresh() { return { ans: {}, left: E.sections.map((s) => s.minutes * 60), cur: 0, started: false, submitted: false }; }
  const save = () => lsSet(KEY + "-state", S);
  const scr = () => E.screens[S.cur];
  const unitsOf = (i) => E.units.filter((u) => u.scr === i);

  /* ---------- 判分 ---------- */
  const eqArr = (a, b) => Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((x, i) => x === b[i]);
  function blankOf(s, n) { return (s.blanks || []).find((b) => b.n === n); }
  function score(u) {
    const s = E.screens[u.scr], v = S.ans[u.id];
    if (s.k === "forms") {
      const b = blankOf(s, u.n);
      if (v == null || !String(v).trim()) return 0;
      return RuGrade.same(v, b.acc) ? 1 : 0;
    }
    if (s.k === "cloze") return v === blankOf(s, u.n).answer ? 1 : 0;
    if (v == null) return 0;
    switch (s.k === "q" ? s.qt : s.k) {
      case "summary": { const c = (v || []).filter((x) => s.answer.includes(x)).length; return c >= 3 ? 2 : c === 2 ? 1 : 0; }
      case "table": { if (!Array.isArray(v)) return 0; const w = s.answer.filter((a, i) => v[i] !== a).length; return w === 0 ? 2 : w === 1 ? 1 : 0; }
      case "completion": return eqArr(v, s.answer) ? 1 : 0;
      case "equivalence": return Array.isArray(v) && v.length === 2 && v.every((x) => s.answer.includes(x)) ? 1 : 0;
      case "build": return eqArr(v, s.answer) || (s.accept || []).some((a) => eqArr(v, a)) ? 1 : 0;
      default: return v === s.answer ? 1 : 0;
    }
  }
  function answered(u) {
    const v = S.ans[u.id];
    if (v == null) return false;
    if (typeof v === "string") return v.trim() !== "";
    if (Array.isArray(v)) return v.some((x) => x != null);
    return true;
  }
  function grade() {
    const secs = E.sections.map((s) => ({ title: s.title, no: s.no, got: 0, max: 0 }));
    const per = {}, miss = {};
    let got = 0, max = 0;
    E.units.forEach((u) => {
      const g = score(u);
      per[u.id] = g; got += g; max += u.pts; secs[u.sec].got += g; secs[u.sec].max += u.pts;
      if (g < u.pts) u.lessons.forEach((l) => { (miss[l] = miss[l] || []).push(u.n); });
    });
    const lessons = Object.keys(miss).sort((a, b) => miss[b].length - miss[a].length || a.localeCompare(b, "en", { numeric: true }))
      .map((l) => ({ l, nums: miss[l] }));
    return { got, max, pct: pct(got, max), secs, per, lessons, date: localTime() };
  }

  /* ---------- 视图切换 ---------- */
  function go(v) { view = v; closePop(); render(); window.scrollTo(0, 0); }
  function render() {
    stopTimer();
    app.innerHTML = "";
    closeGloss();
    if (view === "intro") return renderIntro();
    if (view === "result") return renderResult();
    renderTop();
    renderScreen();
    if (view === "exam") startTimer();
  }

  function renderIntro() {
    const w = h("div", "wrap intro");
    w.append(h("p", "sub", '<a href="' + link("") + '">第一册期中期末测试</a>'));
    w.append(h("h1", null, esc(E.title)));
    const total = E.sections.reduce((a, s) => a + s.points, 0), mins = E.sections.reduce((a, s) => a + s.minutes, 0);
    w.append(h("p", "sub", `考试范围：${esc(E.span)}　满分 ${total} 分　时间 ${mins} 分钟`));
    const t = h("table");
    t.innerHTML = "<tr><th>部分</th><th>内容</th><th class='n'>题数</th><th class='n'>分值</th><th class='n'>时间</th></tr>" +
      E.sections.map((s) => `<tr><td>第${s.no}部分</td><td>${esc(s.title)}</td><td class="n">${s.count}</td><td class="n">${s.points}</td><td class="n">${s.minutes} 分钟</td></tr>`).join("");
    w.append(t);
    const a = h("div", "acts");
    if (S.submitted && R) {
      a.append(btn("查看成绩", () => go("result"), "btn big-btn solid"));
      a.append(btn("重做", redo, "btn big-btn"));
    } else {
      a.append(btn(S.started ? "继续作答" : "开始", () => { S.started = true; save(); go("exam"); }, "btn big-btn solid"));
      if (S.started) a.append(btn("从头再做", redo, "btn big-btn ghost"));
    }
    w.append(a);
    if (R && !S.submitted) w.append(h("p", "sub", `上次成绩：${R.got} / ${R.max}（${R.pct}%），${esc(R.date)}`));
    app.append(w);
  }

  function redo() {
    S = fresh(); S.started = true; warned = {}; save(); go("exam");
  }

  /* ---------- 顶部条和计时 ---------- */
  function renderTop() {
    const s = scr(), sec = E.sections[s.sec];
    const bar = h("div", "topbar");
    bar.append(h("span", "t-title", esc(E.title)), h("span", "t-sec", `第${sec.no}部分 ${esc(sec.title)}`));
    const nums = s.nums || [s.n];
    const last = E.units[E.units.length - 1].n;
    bar.append(h("span", "t-prog", `第 ${nums.length > 1 ? nums[0] + "–" + nums[nums.length - 1] : nums[0]} 题 / 共 ${last} 题`));
    bar.append(h("span", "sp"));
    if (view === "exam") {
      const tm = h("span", "t-timer", fmt(S.left[s.sec])); tm.id = "timer"; tm.title = "本部分剩余时间";
      bar.append(tm, btn("暂停", pause));
    } else {
      bar.append(h("span", "t-sec", "回看"), btn("成绩", () => go("result")));
    }
    bar.append(btn("题目总览", overview));
    const pv = btn("上一题", () => move(-1)); pv.disabled = S.cur === 0;
    const atEnd = S.cur === E.screens.length - 1;
    const nx = atEnd && view === "exam" ? btn("交卷", submitAsk, "primary") : btn("下一题", () => move(1), "primary");
    if (atEnd && view !== "exam") nx.disabled = true;
    bar.append(pv, nx);
    app.append(bar);
    if (view === "exam" && S.left[s.sec] <= 0) app.append(overBanner(s.sec));
  }
  function overBanner(si) {
    const b = h("div", "banner", `第${E.sections[si].no}部分时间到`);
    b.append(btn("交卷", submitAsk));
    return b;
  }
  function startTimer() {
    timer = setInterval(() => {
      if (document.hidden) return;
      const si = scr().sec;
      S.left[si] -= 1;
      const t = $("#timer");
      if (t) { t.textContent = fmt(S.left[si]); t.classList.toggle("over", S.left[si] <= 0); }
      if (S.left[si] === 0 && !warned[si]) { warned[si] = true; const top = $(".topbar"); if (top) top.after(overBanner(si)); }
      if (S.left[si] % 5 === 0) save();
    }, 1000);
  }
  function stopTimer() { if (timer) clearInterval(timer); timer = null; }
  function pause() {
    stopTimer(); save();
    const p = h("div", "pause", "<div>已暂停</div>");
    p.append(btn("继续", () => { p.remove(); startTimer(); }, "btn big-btn solid"));
    document.body.append(p);
  }
  function move(d) {
    flushInputs();
    S.cur = Math.max(0, Math.min(E.screens.length - 1, S.cur + d)); save(); closePop(); render(); window.scrollTo(0, 0);
  }
  function jump(i) { flushInputs(); S.cur = i; save(); closeModal(); closePop(); render(); window.scrollTo(0, 0); }
  function flushInputs() { $$("input.fw").forEach((i) => { if (window.RuInput) RuInput.flush(i); if (view === "exam") S.ans["q" + i.dataset.n] = i.value; }); }

  /* ---------- 总览、交卷 ---------- */
  let modal = null;
  function closeModal() { if (modal) modal.remove(); modal = null; }
  function overview() {
    flushInputs(); closeModal();
    modal = h("div", "modal");
    const c = h("div", "card");
    c.append(h("h2", null, view === "exam" ? "题目总览" : "逐题回看"));
    E.sections.forEach((sec, si) => {
      c.append(h("h3", null, `第${sec.no}部分　${esc(sec.title)}`));
      const g = h("div", "grid");
      E.units.filter((u) => u.sec === si).forEach((u) => {
        const b = btn(String(u.n), () => jump(u.scr));
        if (view === "exam") { if (answered(u)) b.classList.add("done"); }
        else { const sc = R.per[u.id]; b.classList.add(sc >= u.pts ? "ok" : sc > 0 ? "part" : "no"); }
        if (u.scr === S.cur) b.classList.add("cur");
        g.append(b);
      });
      c.append(g);
    });
    const a = h("div", "acts");
    a.append(btn("关闭", closeModal, "btn ghost"));
    if (view === "exam") a.append(btn("交卷", submitAsk, "btn solid"));
    c.append(a); modal.append(c);
    modal.onclick = (e) => { if (e.target === modal) closeModal(); };
    document.body.append(modal);
  }
  function submitAsk() {
    flushInputs(); save(); closeModal();
    const left = E.units.filter((u) => !answered(u)).map((u) => u.n);
    modal = h("div", "modal");
    const c = h("div", "card");
    c.append(h("h2", null, "交卷"));
    if (left.length) c.append(h("p", null, `未作答：第 ${left.slice(0, 20).join("、")}${left.length > 20 ? "……" : ""} 题`));
    const a = h("div", "acts");
    a.append(btn("继续作答", closeModal, "btn ghost"), btn("确认交卷", () => { closeModal(); submit(); }, "btn solid"));
    c.append(a); modal.append(c); document.body.append(modal);
  }
  function submit() {
    stopTimer();
    R = grade(); S.submitted = true;
    /* 错题本（分级复习）：键 rexam-wrong = { 卷号: { 题的 id: { lv, due, n } } }。答错（没拿满分）回到第 0 级、马上复习；
       在错题本里答对升一级，下次复习隔 1、3、7、14 天；到第 4 级算“已掌握”，不自动移出 */
    const base = E.base || E.id, W = lsGet("rexam-wrong") || {}, now = Date.now(), DAY = 864e5, GAP = [1, 3, 7, 14];
    const M = W[base] && !Array.isArray(W[base]) ? W[base] : {};
    E.units.forEach((u) => {
      const w = M[u.id];
      if (R.per[u.id] < u.pts) M[u.id] = { lv: 0, due: now, n: ((w && w.n) || 0) + 1 };
      else if (E.base && w) { const lv = Math.min((w.lv || 0) + 1, 4); M[u.id] = Object.assign(w, { lv, due: now + GAP[lv - 1] * DAY }); }
    });
    if (Object.keys(M).length) W[base] = M; else delete W[base];
    lsSet("rexam-wrong", W);
    lsSet(KEY + "-result", { got: R.got, max: R.max, pct: R.pct, date: R.date, secs: R.secs });
    save(); go("result");
  }

  function renderResult() {
    if (!R || !R.per) R = grade();
    const w = h("div", "wrap result");
    w.append(h("p", "sub", '<a href="' + link("") + '">第一册期中期末测试</a>'));
    w.append(h("h1", null, esc(E.title) + "　成绩"));
    w.append(h("div", "big", `<span>得分 <b>${R.got}</b> / ${R.max}</span><span>正确率 <b>${R.pct}%</b></span>`));
    const t = h("table");
    t.innerHTML = "<tr><th>部分</th><th></th><th class='n'>得分</th><th class='n'>满分</th><th class='n'>正确率</th></tr>" +
      R.secs.map((s) => `<tr><td>第${s.no}部分</td><td>${esc(s.title)}</td><td class="n">${s.got}</td><td class="n">${s.max}</td><td class="n">${pct(s.got, s.max)}%</td></tr>`).join("") +
      `<tr><td><b>合计</b></td><td></td><td class="n"><b>${R.got}</b></td><td class="n">${R.max}</td><td class="n"><b>${R.pct}%</b></td></tr>`;
    w.append(t);
    if (R.lessons.length) {
      w.append(h("h2", "sub", "<b>建议回看的课</b>"));
      const ul = h("ul", "lesson-list");
      R.lessons.forEach((x) => ul.append(h("li", null, `<span>${esc(E.lessonTitles[x.l] || x.l)}</span><span class="cnt">错 ${x.nums.length} 题：第 ${x.nums.join("、")} 题</span>`)));
      w.append(ul);
    } else w.append(h("p", null, "全部答对。"));
    w.append(h("h2", "sub", "<b>逐题回看</b>"));
    E.sections.forEach((sec, si) => {
      w.append(h("p", "sub", `第${sec.no}部分　${esc(sec.title)}`));
      const g = h("div", "grid");
      E.units.filter((u) => u.sec === si).forEach((u) => {
        const sc = R.per[u.id];
        const b = btn(String(u.n), () => { S.cur = u.scr; go("review"); });
        b.classList.add(sc >= u.pts ? "ok" : sc > 0 ? "part" : "no");
        g.append(b);
      });
      w.append(g);
    });
    const a = h("div", "acts");
    a.append(btn("从第 1 题开始回看", () => { S.cur = 0; go("review"); }, "btn big-btn solid"), btn("重做", redo, "btn big-btn"));
    w.append(a);
    app.append(w);
  }

  /* ---------- 题目 ---------- */
  const review = () => view === "review";
  function renderScreen() {
    const s = scr();
    const stage = h("main", "stage" + (review() ? " review" : ""));
    let task = s.task;
    for (let i = S.cur - 1; !task && i >= 0 && E.screens[i].sec === s.sec; i--) task = E.screens[i].task;   /* 同一组题每屏都显示题目说明 */
    const tk = () => task ? h("div", "task", task) : "";
    if (s.k === "q") {
      const tb = h("div", "taskbar"); tb.append(tk()); stage.append(tb);
      const sp = h("div", "split");
      const left = h("div", "left"), right = h("div", "right");
      renderCtx(left, s); renderQ(right, s);
      sp.append(left, right); stage.append(sp);
    } else {
      const one = h("div", "single"); one.append(tk());
      ({ forms: renderForms, cloze: renderCloze, choice: renderChoice, completion: renderCompletion,
        equivalence: renderEquivalence, errors: renderErrors, build: renderBuild })[s.k](one, s);
      stage.append(one);
    }
    app.append(stage);
    fitSplit();
  }
  /* 窄窗口：文章区域限高、单独滚动；题干和选项放不下时再压低文章区域，保证同屏可见 */
  function fitSplit() {
    const left = $(".split > .left"), right = $(".split > .right");
    if (!left || !right) return;
    left.style.maxHeight = "";
    if (window.innerWidth > 860) return;
    const top = left.getBoundingClientRect().top + window.scrollY;
    const need = right.scrollHeight;
    const room = window.innerHeight - top - need - 4;
    const cur = left.getBoundingClientRect().height;
    if (room < cur) left.style.maxHeight = Math.max(110, room) + "px";
  }
  window.addEventListener("resize", () => { if (view !== "intro" && view !== "result") fitSplit(); });
  function qhead(s, n) {
    const nums = n == null ? s.nums : [n];
    const d = h("div", "qhead", `<span>第 ${nums.length > 1 ? nums[0] + "–" + nums[nums.length - 1] : nums[0]} 题</span>${review() ? `<span class="qt">${QT[s.k === "q" ? s.qt : s.k] || ""}</span>` : ""}`);
    if (review()) {
      const us = unitsOf(S.cur).filter((u) => u.n === n || n == null);
      const got = us.reduce((a, u) => a + R.per[u.id], 0), max = us.reduce((a, u) => a + u.pts, 0);
      d.append(h("span", "mark " + (got >= max ? "ok" : got > 0 ? "part" : "no"), (got >= max ? "✓ " : got > 0 ? "◐ " : "✗ ") + `${got} / ${max} 分`));
    }
    return d;
  }
  function why(el, s, extra) {
    if (!review()) return;
    if (extra) el.append(h("div", "right-ans", extra));
    if (s.why) { const d = h("details", "why"); d.open = true; d.innerHTML = "<summary>解析</summary><div class='body'>" + s.why + "</div>"; el.append(d); }
  }
  function zh(el, html, label) {
    if (!review() || !html) return;
    const d = h("details", "zh"); d.innerHTML = `<summary>${label || "参考译文"}</summary><div class="body">${html}</div>`; el.append(d);
  }
  function setAns(id, v) { if (review()) return; S.ans[id] = v; save(); }

  function optList(opts, sel, right, onPick, square) {
    const box = h("div", "opts");
    opts.forEach((o, i) => {
      const b = h("button", "opt" + (square ? " sq" : ""), `<span class="lt">${L[i]}</span><span>${o}</span>`);
      b.type = "button";
      const isSel = Array.isArray(sel) ? sel.includes(i) : sel === i;
      if (review()) {
        const isRight = Array.isArray(right) ? right.includes(i) : right === i;
        if (isRight) b.classList.add("right"); else if (isSel) b.classList.add("wrong");
      } else {
        if (isSel) b.classList.add("sel");
        b.onclick = () => onPick(i);
      }
      box.append(b);
    });
    return box;
  }

  function renderCtx(left, s) {
    const c = E.ctx[s.ctx];
    const body = h("div", c.kind === "daily" ? "ctx-daily" : "ctx-passage", c.html);
    left.append(body);
    zh(left, c.zh, c.kind === "daily" ? "材料参考译文" : "文章参考译文");
    const v = S.ans["q" + s.n];
    if (s.hl != null) {
      const m = $(`.hl[data-q="${s.hl}"]`, body);
      if (m) { m.classList.add("on"); setTimeout(() => scrollInto(left, m), 0); }
    }
    if (s.qt === "select") {
      body.classList.add("pick-mode");
      const sents = $$(`.sent[data-p="${s.paragraph}"]`, body);
      if (sents[0]) { sents[0].closest("p").classList.add("focus"); setTimeout(() => scrollInto(left, sents[0]), 0); }
      sents.forEach((x) => {
        const i = +x.dataset.s;
        if (review()) { if (i === s.answer) x.classList.add("right"); else if (i === v) x.classList.add("wrong"); return; }
        x.classList.add("pick"); x.tabIndex = 0; x.setAttribute("role", "button");
        if (i === v) x.classList.add("sel");
        const pick = () => { sents.forEach((y) => y.classList.remove("sel")); x.classList.add("sel"); setAns("q" + s.n, i); updateSel(); };
        x.onclick = (e) => { if (e.target.closest(".gw")) return; pick(); };
        x.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } };
      });
    }
    if (s.qt === "insert") {
      body.classList.add("show-ins");
      const show = (k, cls) => {
        $$(".ins-preview", body).forEach((x) => x.remove());
        $$(".ins", body).forEach((b) => b.classList.remove("sel"));
        const b = $(`.ins[data-k="${k}"]`, body);
        if (!b) return;
        b.classList.add(cls);
        const p = h("span", "ins-preview", " " + s.sentence + " ");
        b.after(p);
      };
      if (review()) {
        if (v && v !== s.answer) { const w = $(`.ins[data-k="${v}"]`, body); if (w) w.classList.add("wrong"); }
        show(s.answer, "right");
      } else {
        if (v) show(v, "sel");
        $$(".ins", body).forEach((b) => (b.onclick = () => { setAns("q" + s.n, b.dataset.k); show(b.dataset.k, "sel"); updateSel(); }));
      }
      const first = $(".ins", body); if (first) setTimeout(() => scrollInto(left, first), 0);
    }
  }
  function scrollInto(box, el) {
    const r = el.getBoundingClientRect(), br = box.getBoundingClientRect();
    if (box.scrollHeight > box.clientHeight + 4) box.scrollTop += r.top - br.top - box.clientHeight / 3;
  }
  let updateSel = () => {};

  function renderQ(right, s) {
    right.append(qhead(s, s.n));
    if (s.stem) right.append(h("div", "stem", s.stem));
    const id = "q" + s.n, v = S.ans[id];
    updateSel = () => {};
    if (s.qt === "insert") {
      right.append(h("div", "box", s.sentence));
      const box = h("div", "opts");
      const opts = ["A", "B", "C", "D"].map((k) => {
        const b = h("button", "opt", `<span class="lt">${k}</span><span>■${k}</span>`); b.type = "button";
        if (review()) { if (k === s.answer) b.classList.add("right"); else if (k === S.ans[id]) b.classList.add("wrong"); }
        else b.onclick = () => { setAns(id, k); const w = $(`.ins[data-k="${k}"]`); if (w) w.click(); };
        box.append(b); return b;
      });
      updateSel = () => { const x = S.ans[id]; opts.forEach((b, i) => b.classList.toggle("sel", !review() && "ABCD"[i] === x)); };
      updateSel(); right.append(box);
      why(right, s, null);
      return;
    }
    if (s.qt === "select") {
      const st = h("p", "hint");
      updateSel = () => { const x = S.ans[id]; st.innerHTML = x != null ? `<span class="ru">${s.opts[x]}</span>` : ""; };
      updateSel(); right.append(st);
      why(right, s, review() ? `正确答案：<span class="ru">${s.opts[s.answer]}</span>` : null);
      return;
    }
    if (s.qt === "summary") {
      right.append(h("div", "box", s.intro));
      const sel = Array.isArray(v) ? v : [];
      const slots = h("div", "slots");
      for (let i = 0; i < 3; i++) slots.append(sel[i] != null ? h("div", "slot", s.opts[sel[i]]) : h("div", "slot empty", ""));
      right.append(slots);
      right.append(optList(s.opts, sel, s.answer, (i) => {
        const x = sel.slice(); const k = x.indexOf(i);
        if (k >= 0) x.splice(k, 1); else if (x.length < 3) x.push(i); else return;
        setAns(id, x); rerender();
      }, true));
      why(right, s, review() ? "正确答案：" + s.answer.map((i) => L[i]).join("、") : null);
      return;
    }
    if (s.qt === "table") {
      const sel = Array.isArray(v) ? v : [];
      const t = h("table", "cls");
      const hr = h("tr"); hr.append(h("th")); s.cats.forEach((c) => hr.append(h("th", null, c))); t.append(hr);
      s.rows.forEach((r, ri) => {
        const tr = h("tr"); tr.append(h("td", null, `${L[ri]}. ${r}`));
        s.cats.forEach((c, ci) => {
          const val = ci === s.cats.length - 1 ? -1 : ci;
          const td = h("td", "c"), b = h("button", "cell"); b.type = "button"; b.setAttribute("aria-label", `${L[ri]} → ${c.replace(/<[^>]+>/g, "")}`);
          if (review()) { if (s.answer[ri] === val) b.classList.add("right"); if (sel[ri] === val && s.answer[ri] !== val) b.classList.add("wrong"); else if (sel[ri] === val) b.classList.add("sel"); }
          else { if (sel[ri] === val) b.classList.add("sel"); b.onclick = () => { const x = s.rows.map((_, i) => (sel[i] === undefined ? null : sel[i])); x[ri] = val; setAns(id, x); rerender(); }; }
          td.append(b); tr.append(td);
        });
        t.append(tr);
      });
      right.append(t);
      why(right, s, review() ? "正确答案：" + s.answer.map((a, i) => L[i] + " " + (a < 0 ? "都不是" : s.cats[a].replace(/<[^>]+>/g, ""))).join("；") : null);
      return;
    }
    right.append(optList(s.opts, v, s.answer, (i) => { setAns(id, i); rerender(); }));
    why(right, s, null);
  }
  function rerender() {
    const st = $(".stage"); const y = window.scrollY;
    const left = $(".split > .left"); const ly = left ? left.scrollTop : 0;
    st.remove(); renderScreen();
    window.scrollTo(0, y); const l2 = $(".split > .left"); if (l2) l2.scrollTop = ly;
  }

  function renderForms(el, s) {
    el.append(qhead(s, null));
    if (!review() && window.RuInput) {
      const bar = h("div", "imbar");
      el.append(bar); RuInput.mountControls(bar);
    }
    const body = h("div", null, s.html); el.append(body);
    $$("input.fw", body).forEach((inp) => {
      const n = +inp.dataset.n, id = "q" + n;
      inp.value = S.ans[id] || "";
      inp.before(h("sup", "fwn", String(n)));
      if (window.RuInput) RuInput.attach(inp);
      if (review()) {
        inp.readOnly = true;
        const ok = R.per[id] > 0;
        inp.classList.add(ok ? "ok" : "no");
        if (!ok) inp.after(h("span", "rt", esc(blankOf(s, n).acc.map((a) => RuGrade.plain(a)).join(" / "))));
        else { const fx = RuGrade.stressFix(inp.value, blankOf(s, n).acc); if (fx) inp.after(h("span", "rt st", "重音：" + esc(RuGrade.plain(fx)))); }
      } else {
        inp.addEventListener("input", () => { S.ans[id] = inp.value; save(); });
        inp.addEventListener("blur", () => { if (window.RuInput) RuInput.flush(inp); S.ans[id] = inp.value; save(); });
        inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); const all = $$("input.fw", body); const k = all.indexOf(inp); if (all[k + 1]) all[k + 1].focus(); } });
      }
    });
    why(el, s, null); zh(el, s.zh);
  }

  /* 完形：点空位弹出选项 */
  let pop = null;
  function closePop() { if (pop) { pop.remove(); pop = null; } $$(".cz.open").forEach((b) => b.classList.remove("open")); }
  document.addEventListener("click", (e) => { if (pop && !pop.contains(e.target) && !e.target.closest(".cz")) closePop(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closePop(); closeModal(); } });
  function renderCloze(el, s) {
    el.append(qhead(s, null));
    const body = h("div", null, s.html); el.append(body);
    $$(".cz", body).forEach((b) => {
      const n = +b.dataset.n, bl = blankOf(s, n), id = "q" + n, v = S.ans[id];
      const val = $(".czv", b);
      val.innerHTML = v != null ? bl.opts[v] : "";
      if (review()) {
        b.classList.add(v === bl.answer ? "right" : "wrong");
        if (v !== bl.answer) b.append(h("span", "czr", bl.opts[bl.answer]));
        return;
      }
      b.onclick = (e) => {
        e.stopPropagation();
        const was = b.classList.contains("open"); closePop(); if (was) return;
        b.classList.add("open");
        pop = h("div", "pop"); pop.append(h("div", "h", `第 ${n} 题`));
        pop.append(optList(bl.opts, S.ans[id], null, (i) => { setAns(id, i); val.innerHTML = bl.opts[i]; closePop(); }));
        document.body.append(pop);
        const r = b.getBoundingClientRect();
        pop.style.top = (window.scrollY + r.bottom + 4) + "px";
        pop.style.left = Math.max(8, Math.min(window.scrollX + r.left, window.scrollX + document.documentElement.clientWidth - pop.offsetWidth - 8)) + "px";
      };
    });
    if (review()) {
      const lines = s.blanks.map((bl) => `${bl.n}. ${L[bl.answer]}. ${bl.opts[bl.answer]}`).join("　");
      el.append(h("div", "right-ans", "正确答案：" + lines));
    }
    why(el, s, null); zh(el, s.zh);
  }

  function renderChoice(el, s) {
    el.append(qhead(s, s.n));
    el.append(h("div", "sentence", s.stem));
    const id = "q" + s.n;
    el.append(optList(s.opts, S.ans[id], s.answer, (i) => { setAns(id, i); rerender(); }));
    why(el, s, null);
  }

  function renderCompletion(el, s) {
    el.append(qhead(s, s.n));
    const id = "q" + s.n, v = Array.isArray(S.ans[id]) ? S.ans[id] : s.blanks.map(() => null);
    const sent = h("div", "sentence", s.html); el.append(sent);
    $$(".cb", sent).forEach((cb) => {
      const b = +cb.dataset.b, x = v[b];
      if (x != null) { cb.innerHTML = s.blanks[b][x]; cb.classList.add("filled"); }
      if (review()) cb.classList.add(x === s.answer[b] ? "right" : "wrong");
    });
    let k = 0;
    if (s.blanks.length === 1) {
      el.append(optList(s.blanks[0], v[0], s.answer[0], (i) => { setAns(id, [i]); rerender(); }));
    } else {
      const cols = h("div", "cols");
      s.blanks.forEach((bl, b) => {
        const col = h("div", "col", `<div class="h">空 (${["i", "ii", "iii"][b]})</div>`);
        const list = optList(bl, v[b], s.answer[b], (i) => { const x = v.slice(); x[b] = i; setAns(id, x); rerender(); });
        $$(".lt", list).forEach((lt, j) => (lt.textContent = L[k + j]));
        k += bl.length;
        col.append(list); cols.append(col);
      });
      el.append(cols);
    }
    why(el, s, null);
  }

  function renderEquivalence(el, s) {
    el.append(qhead(s, s.n));
    el.append(h("div", "sentence", s.html));
    const id = "q" + s.n, v = Array.isArray(S.ans[id]) ? S.ans[id] : [];
    el.append(optList(s.opts, v, s.answer, (i) => {
      const x = v.slice(); const k = x.indexOf(i);
      if (k >= 0) x.splice(k, 1); else if (x.length < 2) x.push(i); else return;
      setAns(id, x); rerender();
    }, true));
    why(el, s, null);
  }

  function renderErrors(el, s) {
    el.append(qhead(s, s.n));
    const id = "q" + s.n, v = S.ans[id];
    const sent = h("div", "sentence", s.html); el.append(sent);
    $$(".eseg", sent).forEach((b) => {
      const k = +b.dataset.k; b.dataset.l = L[k];
      if (review()) { if (k === s.answer) b.classList.add("right"); else if (k === v) b.classList.add("wrong"); return; }
      if (k === v) b.classList.add("sel");
      const pick = () => { setAns(id, k); rerender(); };
      b.onclick = pick;
      b.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } };
    });
    why(el, s, review() ? `正确答案：${L[s.answer]}　${s.segs[s.answer]} → ${s.fix}` : null);
  }

  function renderBuild(el, s) {
    el.append(qhead(s, s.n));
    el.append(h("div", "ctxline", s.context));
    const id = "q" + s.n, v = Array.isArray(S.ans[id]) ? S.ans[id] : [];
    const tray = h("div", "tray answer");
    v.forEach((ti, pos) => {
      const b = h("button", "tile", s.tiles[ti]); b.type = "button";
      if (review()) b.classList.add(R.per[id] ? "right" : "wrong");
      else { b.title = "放回"; b.onclick = () => { const x = v.slice(); x.splice(pos, 1); setAns(id, x); rerender(); }; }
      tray.append(b);
    });
    for (let i = v.length; i < s.tiles.length; i++) tray.append(h("span", "tile slot", "　"));
    el.append(tray);
    if (!review()) {
      const bank = h("div", "tray");
      s.tiles.forEach((t, ti) => {
        if (v.includes(ti)) return;
        const b = h("button", "tile", t); b.type = "button";
        b.onclick = () => { setAns(id, v.concat([ti])); rerender(); };
        bank.append(b);
      });
      el.append(bank);
      const rb = h("div", "row-btns");
      rb.append(btn("撤回一块", () => { setAns(id, v.slice(0, -1)); rerender(); }, "btn ghost"), btn("清空", () => { setAns(id, []); rerender(); }, "btn ghost"));
      el.append(rb);
    }
    if (review()) {
      const right = s.answer.map((i) => s.tiles[i]).join(" ");
      const alt = (s.accept || []).map((a) => a.map((i) => s.tiles[i]).join(" "));
      why(el, s, `正确答案：<span lang="ru" class="ru">${right}</span>` + (alt.length ? `<br>也可：<span lang="ru" class="ru">${alt.join("；")}</span>` : "") + (s.zh ? `<br>${s.zh}` : ""));
    }
  }

  function btn(text, fn, cls) { const b = h("button", cls || "", esc(text)); b.type = "button"; b.onclick = fn; return b; }
  function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]); }

  window.addEventListener("beforeunload", () => { flushInputs(); save(); });
  if (S.submitted && R) view = "intro";
  render();

  /* ---------- 目录页 ---------- */
  function renderIndex() {
    const root = document.getElementById("app");
    const w = h("div", "wrap");
    w.append(h("p", "sub", "俄语教程"));
    w.append(h("h1", null, "第一册期中期末测试"));
    [["期中", "期中测试（第 1–50 课）"], ["期末", "期末测试（第 1–100 课）"]].forEach(([k, t]) => {
      const xs = IDX.filter((x) => x.kind === k);
      if (!xs.length) return;
      w.append(h("h2", "grp", esc(t)));
      const cards = h("div", "cards");
      xs.forEach((x) => {
        const a = h("a", "ecard"); a.href = link(x.id);
        const r = lsGet("rexam-" + x.id + "-result"), st = lsGet("rexam-" + x.id + "-state");
        let status = "未做";
        if (r) status = `成绩 <b>${r.got} / ${r.max}</b>（${r.pct}%）<br><span class="muted">${esc(r.date)}</span>`;
        else if (st && st.started) status = "作答中";
        const WM = (lsGet("rexam-wrong") || {})[x.id], ws = WM && !Array.isArray(WM) ? Object.values(WM) : [];
        const wn = ws.length, wd = ws.filter((w) => (w.lv || 0) < 4 && (w.due || 0) <= Date.now()).length;
        if (wn) status += `<br><span class="wl" data-h="~wrong">今天复习 ${wd} 题</span> <span class="wl" data-h="~wrongall">错题本全部 ${wn} 题</span>`;
        a.innerHTML = `<div class="nm">${esc(x.title)}</div>` +
          `<div class="meta">${x.count} 题　${x.points} 分　${x.minutes} 分钟</div><div class="st">${status}</div>`;
        cards.append(a);
        a.querySelectorAll(".wl").forEach((wl) => { wl.onclick = (e) => { e.preventDefault(); location.href = link(x.id + wl.dataset.h); }; });
      });
      w.append(cards);
    });
    root.append(w);
  }
})();
