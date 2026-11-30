// WorkBuddy 웹 화면. 서버는 아무것도 저장하지 않고, 대화와 계산 입력값(slots)은 이 탭의 sessionStorage에만 둔다.
(() => {
  "use strict";
  const S = window.WB_STRINGS;
  const KEY = "wb.chat.v1";
  const MAX = 1000;
  const REQUIRED = ["hourly_wage", "weekly_hours", "industry", "absent_this_week"];
  const FLAGS = ["small_workplace", "monthly_salary", "hours_vary_by_week", "leaves_before_next_workday", "contract_includes_holiday_pay"];
  const desktop = window.matchMedia("(min-width: 1024px)");

  // ── 상태 (탭을 닫으면 사라짐) ─────────────────────────────
  const fresh = () => ({ items: [], slots: {} });
  let state = load() || fresh();
  let busy = false;
  let panel = { sources: [], active: null, note: "" };
  let lastFocus = null;
  function load() { try { const r = sessionStorage.getItem(KEY); return r ? JSON.parse(r) : null; } catch (e) { return null; } }
  function save() { try { sessionStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* 저장 못 해도 화면은 동작 */ } }

  // ── DOM 도우미 (모든 글은 textContent로: HTML로 해석하지 않음) ──
  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const k of kids.flat()) if (k != null && k !== false) n.append(k.nodeType ? k : document.createTextNode(String(k)));
    return n;
  }
  const svg = (paths, size = 20) => {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("width", size); s.setAttribute("height", size); s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("fill", "none"); s.setAttribute("aria-hidden", "true");
    s.innerHTML = paths; // 고정 아이콘만 (사용자 글 아님)
    return s;
  };
  const ICON = {
    calc: '<rect x="5" y="3" width="14" height="18" rx="2" stroke="currentColor" stroke-width="2"/><path d="M8 7h8M8 12h2M14 12h2M8 16h2M14 16h2" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    book: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2V5z" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M8 7h7" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    bank: '<path d="M3 10l9-6 9 6M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    chevron: '<path d="M9 6l6 6-6 6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    down: '<path d="M6 9l6 6 6-6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    phone: '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a1 1 0 0 1-1 1A16 16 0 0 1 4 5a1 1 0 0 1 1-1z" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>',
    info: '<circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="2"/><path d="M12 7v6M12 16.5v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    lock: '<rect x="5" y="11" width="14" height="9" rx="2" stroke="currentColor" stroke-width="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3" stroke="currentColor" stroke-width="2"/>',
    retry: '<path d="M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
  };
  const fmt = n => Number(n).toLocaleString("en-US");
  const $ = id => document.getElementById(id);
  const msgs = $("messages"), input = $("input"), send = $("send"), composer = $("composer");

  // ── 고정 문구 채우기 ───────────────────────────────────────
  document.querySelectorAll("[data-s]").forEach(n => { n.textContent = S[n.dataset.s]; });
  input.placeholder = S.placeholder;
  $("help-lines").textContent = S.helpLines.join("\n");
  S.topicItems.forEach(t => $("topics").append(el("button", { type: "button", text: t.label, onclick: () => ask(t.ask) })));

  // ── 서버 호출 ──────────────────────────────────────────────
  // 접속 코드 (배포에서만). 이 탭에만 두고 요청 헤더로 보낸다
  const CODE_KEY = "wb.code.v1";
  let needCode = false;
  const getCode = () => { try { return sessionStorage.getItem(CODE_KEY) || ""; } catch (e) { return ""; } };
  const setCode = c => { try { sessionStorage.setItem(CODE_KEY, c); } catch (e) { /* 무시 */ } };

  async function post(path, body) {
    const headers = { "Content-Type": "application/json" };
    const code = getCode();
    if (code) headers["X-Access-Code"] = code;
    const r = await fetch(path, { method: "POST", headers, body: JSON.stringify(body), credentials: "same-origin" });
    let data = null;
    try { data = await r.json(); } catch (e) { /* 본문 없음 */ }
    if (!r.ok) {
      const kind = data && data.detail && data.detail.error_code;
      const err = new Error(kind === "rate_limited" ? S.rateLimited : kind === "access" ? S.accessWrong : (data && data.error) || S.networkError);
      err.kind = kind || null;
      throw err;
    }
    return data;
  }

  async function ask(message, route, isRetry) {
    message = (message || "").trim();
    if (!message || busy || message.length > MAX) return;
    let uIdx;
    if (!route && !isRetry) { state.items.push({ role: "user", text: message }); uIdx = state.items.length - 1; }
    else uIdx = state.items.map(it => it.role === "user" && it.text === message).lastIndexOf(true);
    const history = historyBefore(uIdx < 0 ? state.items.length : uIdx);
    await run({ message, route }, () => post("/api/chat", { message, route: route || undefined, slots: state.slots, history: history.length ? history : undefined }), uIdx);
  }

  // 최근 대화 요약 (후속 질문의 "it" 같은 말을 서버가 이해하도록). 이 탭에만 있고 요청에 같이 보낼 뿐 서버는 저장하지 않음
  function historyBefore(end) {
    const cut = t => (t || "").replace(/\s+/g, " ").trim().slice(0, 300);
    const out = [];
    for (const it of state.items.slice(0, end)) {
      if (it.role === "user") { out.push({ role: "user", text: cut(it.text) }); continue; }
      if (it.role !== "bot") continue;
      const r = it.reply, x = r.result || {};
      let t = null;
      if (r.kind === "answer") t = (r.parts && (r.parts.answer || r.parts.notice)) || r.text;
      else if (r.kind === "calc" && x.decision === "calculated") t = `Calculated the weekly holiday allowance: ${fmt(x.amount)} won (hourly wage ${fmt(x.hourly_wage)} won, ${x.paid_hours} paid hours).`;
      else if (r.kind === "calc") t = r.text;
      else if (r.kind === "confirm" || r.kind === "edit") t = "Asked the user to check the values for the weekly holiday allowance calculation.";
      else if (r.kind === "choices") t = "Asked the user to choose a topic.";
      else if (r.kind === "out") t = "Said it cannot help with this question and gave contact numbers.";
      if (t) out.push({ role: "bot", text: cut(t) });
    }
    return out.slice(-6);
  }

  async function calculate(form, summary) {
    if (busy) return;
    state.items.push({ role: "user", text: summary });
    await run(null, () => post("/api/calc", { slots: state.slots, form }));
  }

  async function run(retry, call, uIdx) {
    busy = true; save(); render(); setComposer();
    try {
      const reply = await call();
      if (reply.slots) state.slots = reply.slots;
      if (reply.understood_as && uIdx >= 0 && state.items[uIdx]) state.items[uIdx].understood = reply.understood_as;
      state.items.push({ role: "bot", reply, q: retry ? retry.message : null });
    } catch (e) {
      if (e.kind === "access") { needCode = true; pendingRetry = retry; if (retry && !retry.route) state.items.pop(); }
      else state.items.push({ role: "error", text: e.message || S.networkError, retry });
    }
    busy = false; save(); render(); setComposer();
  }

  // ── 그리기 ────────────────────────────────────────────────
  function render() {
    msgs.replaceChildren();
    if (needCode) { msgs.append(accessCard()); requestAnimationFrame(() => { const f = $("access-code"); if (f) f.focus(); }); }
    if (!state.items.length) msgs.append(welcome());
    else msgs.append(el("div", { class: "date", text: S.today }));
    const lastForm = lastFormIndex();
    state.items.forEach((it, i) => {
      if (it.role === "user") msgs.append(el("div", { class: "msg user" }, el("div", { class: "bubble", text: it.text }),
        it.understood && el("div", { class: "understood" }, el("span", { class: "k", text: `${S.understoodAs}: ` }), it.understood)));
      else if (it.role === "error") msgs.append(errorMsg(it, i === state.items.length - 1));
      else msgs.append(botMsg(it, i === lastForm));
    });
    if (busy) msgs.append(el("div", { class: "msg bot" }, el("div", { class: "typing", "aria-label": S.finding }, el("i"), el("i"), el("i")), el("div", { class: "muted xsmall", text: S.finding })));
    const latest = [...state.items].reverse().find(it => it.role === "bot" && it.reply.kind === "answer");
    if (latest && desktop.matches && panel.sources !== latest.reply.sources) setPanel(latest.reply.sources || [], null, latest.reply.sources_note);
    if (!latest && desktop.matches) setPanel([], null, "");
    requestAnimationFrame(() => { msgs.scrollTop = msgs.scrollHeight; });
  }

  function lastFormIndex() {
    for (let i = state.items.length - 1; i >= 0; i--) {
      const it = state.items[i];
      if (it.role !== "bot") continue;
      const r = it.reply;
      if (r.kind === "confirm" || r.kind === "edit" || (r.kind === "calc" && r.result && r.result.decision === "ask")) return i;
      if (r.kind === "calc") return -1;
    }
    return -1;
  }

  function welcome() {
    return el("div", { class: "msg bot", style: "max-width:100%" },
      el("div", { class: "card welcome" },
        el("h1", { text: S.welcomeTitle }),
        el("p", { text: S.welcomeBody }),
        el("div", { class: "muted small", text: S.tryAsking }),
        el("div", { class: "chips col" }, S.examples.map(x => el("button", { class: "chip", type: "button", onclick: () => ask(x.text) }, `${x.icon}  ${x.text}`)))),
      el("div", { class: "privacy" }, svg(ICON.lock, 16), el("span", { text: S.privacy })),
      el("p", { class: "muted xsmall", style: "margin:0", text: S.notAdvice }));
  }

  function withCitations(text, sources, note) {
    const box = el("div", { class: "bubble" });
    const byN = Object.fromEntries((sources || []).map(s => [s.n, s]));
    text.split(/(\[\d+\])/).forEach(part => {
      const m = part.match(/^\[(\d+)\]$/);
      if (m && byN[m[1]]) box.append(el("button", { class: "cite", type: "button", "aria-label": `Source ${m[1]}: ${byN[m[1]].label}`, onclick: () => openSource(sources, +m[1], note) }, m[1]));
      else box.append(document.createTextNode(part));
    });
    return box;
  }

  const phones = text => [...new Set((text.match(/\b1\d{3}(?:-\d{4})?\b/g) || []))];
  const callButtons = numbers => el("div", { class: "chips" }, numbers.map(n => el("a", { class: "call", href: `tel:${n.replace(/-/g, "")}` }, svg(ICON.phone, 18), `${S.call} ${n}`)));

  function botMsg(it, formActive) {
    const r = it.reply, box = el("div", { class: "msg bot" });
    if (r.kind === "answer") {
      const p = r.parts || { answer: r.text };
      if (p.answer) box.append(withCitations(p.answer, r.sources, r.sources_note));
      if (p.notice) box.append(el("div", { class: "card warn" },
        el("div", { class: "head" }, svg(ICON.info, 18), el("span", { text: p.notice })),
        p.general_label && el("div", { class: "label", text: p.general_label }),
        p.general_info && el("div", { text: p.general_info })));
      if (p.contact) box.append(el("div", { class: "card" }, el("div", { text: p.contact }), callButtons(phones(p.contact))));
      if (r.sources && r.sources.length) box.append(el("div", { class: "sources-row" }, el("span", { class: "muted xsmall", text: S.sources }),
        r.sources.map(s => el("button", { class: "src-chip", type: "button", onclick: () => openSource(r.sources, s.n, r.sources_note) }, `[${s.n}] ${s.label}`))));
      if (p.guide) box.append(el("div", { class: "card" }, el("div", { class: "small", text: p.guide }),
        el("button", { class: "chip", type: "button", onclick: () => ask(it.q || S.calcMyPay, "CALC") }, S.calcMyPay)));
    } else if (r.kind === "choices") {
      box.append(el("div", { class: "bubble", text: r.text }));
      const icons = { CALC: ICON.calc, LABOR_QA: ICON.book, FINANCE_QA: ICON.bank };
      box.append(el("div", { class: "chips col", style: "width:100%" }, r.options.map(o =>
        el("button", { class: "option", type: "button", onclick: () => ask(it.q, o.route) }, svg(icons[o.route] || ICON.book), el("span", { text: o.label }), svg(ICON.chevron, 18)))));
      if (r.note) box.append(el("div", { class: "card muted small", text: r.note }));
    } else if (r.kind === "out") {
      box.append(el("div", { class: "bubble", text: r.text }), callButtons(phones(r.text)));
    } else if (r.kind === "confirm" || r.kind === "edit") {
      box.append(el("div", { class: "bubble", text: r.text }), form(state.items.indexOf(it), r.slots || {}, {}, !formActive, r.form && r.form.industries));
    } else if (r.kind === "calc") {
      box.append(...result(r, formActive));
    }
    return box;
  }

  function result(r, formActive) {
    const x = r.result || {};
    if (x.decision === "ask") {
      const errs = {};
      for (const [f, code] of Object.entries(x.errors || {})) errs[f] = code === "over_40" ? (r.text.split("\n\n").pop()) : S.checkValue;
      for (const f of x.missing_fields || []) errs[f] = errs[f] || "";
      const intro = (r.text || "").split("\n\n").filter(t => !Object.values(errs).includes(t)).join("\n\n");
      return [intro && el("div", { class: "bubble", text: intro }), form(-1, r.slots || {}, errs, !formActive)];
    }
    const basis = (x.legal_basis || []).length ? `${S.basedOn}: ${x.legal_basis.join(", ")}${x.as_of && x.as_of.length ? ` · ${S.asOf} ${x.as_of.join(", ")}` : ""}` : null;
    const actions = el("div", { class: "chips" },
      el("button", { class: "chip", type: "button", onclick: () => edit() }, S.changeValues),
      el("button", { class: "chip", type: "button", onclick: () => input.focus() }, S.askAnother));
    if (x.decision === "calculated") {
      return [el("div", { class: "card result" },
        el("div", { class: "muted small", text: S.yourPay }),
        el("div", { class: "amount", text: `${fmt(x.amount)} won` }),
        el("div", { class: "muted small", text: S.paidHoursTimes(x.paid_hours, fmt(x.hourly_wage)) }),
        el("div", { class: "divider" }),
        el("div", { class: "small", style: "white-space:pre-wrap", text: r.text }),
        basis && el("div", { class: "muted xsmall", text: basis })), actions];
    }
    const warn = x.decision === "check_needed";
    return [el("div", { class: warn ? "card warn" : "card quiet" },
      el("div", { class: "head" }, warn && svg(ICON.info, 18), el("span", { text: warn ? S.checkNeeded : S.notEligible })),
      el("div", { style: "white-space:pre-wrap", text: r.text }),
      warn && callButtons(phones(r.text)),
      basis && el("div", { class: "muted xsmall", text: basis })), actions];
  }

  function edit() {
    if (busy) return;
    state.items.push({ role: "bot", reply: { kind: "edit", text: S.editIntro, slots: state.slots } });
    save(); render();
  }

  // ── 확인 폼 ───────────────────────────────────────────────
  function form(idx, slots, errors, disabled, industries) {
    const L = S.fieldLabels, inds = industries || S.industries;
    const val = f => (slots[f] ? slots[f].value : null);
    const badge = f => {
      if (errors[f] !== undefined && REQUIRED.includes(f) && (val(f) == null)) return el("span", { class: "badge need", text: S.badgeNeeded });
      const st = slots[f] && slots[f].status;
      if (st === "extracted") return el("span", { class: "badge", text: S.badgeExtracted });
      if (st === "confirmed") return el("span", { class: "badge ok", text: S.badgeConfirmed });
      if (REQUIRED.includes(f) && val(f) == null) return el("span", { class: "badge need", text: S.badgeNeeded });
      return null;
    };
    const uid = `f${idx}-${Math.random().toString(36).slice(2, 7)}`;
    const numField = (f, opts = {}) => {
      const id = `${uid}-${f}`;
      const bad = errors[f] !== undefined && errors[f] !== "";
      const inp = el("input", { id, name: f, type: "text", inputmode: opts.int ? "numeric" : "decimal", value: val(f) == null ? "" : (opts.int ? fmt(val(f)) : String(val(f))), "aria-invalid": bad ? "true" : null, "aria-describedby": bad ? `${id}-err` : null });
      return el("div", { class: `field${bad ? " bad" : ""}` }, el("label", { for: id }, L[f], badge(f)), inp, bad && el("div", { class: "err", id: `${id}-err`, text: errors[f] }));
    };
    const indId = `${uid}-industry`;
    const sel = el("select", { id: indId, name: "industry" }, el("option", { value: "", text: S.chooseOne }),
      Object.entries(inds).map(([k, v]) => el("option", { value: k, text: v, selected: val("industry") === k })));
    let absent = val("absent_this_week");
    const yn = el("div", { class: `yesno${absent == null ? " need" : ""}`, role: "group", "aria-label": L.absent_this_week },
      [[true, S.yes], [false, S.no]].map(([v, t]) => el("button", { type: "button", "aria-pressed": absent === v ? "true" : "false",
        onclick: e => { absent = v; yn.classList.remove("need"); yn.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", b === e.currentTarget ? "true" : "false")); } }, t)));
    const flagsOn = FLAGS.some(f => val(f) === true);
    const toggles = el("div", { class: "toggles" }, FLAGS.map(f => {
      const id = `${uid}-${f}`;
      return el("label", { class: "toggle", for: id }, el("span", { text: L[f] }), el("input", { id, name: f, type: "checkbox", role: "switch", class: "switch", checked: val(f) === true }));
    }));
    const more = el("details", { class: "more", open: flagsOn || null },
      el("summary", {}, el("span", { class: "t" }, el("div", { class: "strong small", style: "font-size:14px", text: S.moreQuestions }), el("div", { class: "muted xsmall", text: S.moreHint })), svg(ICON.down, 18)),
      toggles, el("div", { class: "muted xsmall", style: "margin-top:8px", text: S.notSure }));
    const day = numField("hours_per_day"), days = numField("days_per_week"), weekly = numField("weekly_hours");
    const wIn = weekly.querySelector("input");
    let auto = !wIn.value;
    wIn.addEventListener("input", () => { auto = !wIn.value; });
    const recalc = () => {
      if (!auto) return;
      const a = parseFloat(day.querySelector("input").value), b = parseFloat(days.querySelector("input").value);
      wIn.value = a > 0 && b > 0 ? String(Math.round(a * b * 100) / 100) : "";
    };
    day.addEventListener("input", recalc); days.addEventListener("input", recalc);
    const submit = el("button", { class: "btn primary block", type: "submit", text: S.confirm });
    const f = el("form", { class: "form", novalidate: true },
      numField("hourly_wage", { int: true }),
      el("div", { class: "two" }, day, days), weekly,
      el("div", { class: `field${errors.industry ? " bad" : ""}` }, el("label", { for: indId }, L.industry, badge("industry")), sel),
      el("div", { class: "field" }, el("div", { class: "flabel" }, L.absent_this_week, badge("absent_this_week")), yn),
      more, submit);
    f.addEventListener("submit", e => {
      e.preventDefault();
      const fd = new FormData(f), out = {};
      for (const k of ["hourly_wage", "hours_per_day", "days_per_week", "weekly_hours"]) out[k] = String(fd.get(k) || "").replace(/,/g, "").trim();
      out.industry = fd.get("industry") || "";
      out.absent_this_week = absent == null ? "" : absent;
      for (const k of FLAGS) out[k] = fd.get(k) === "on";
      const parts = [out.hourly_wage && `${fmt(out.hourly_wage)} won`, out.weekly_hours && `${out.weekly_hours} ${S.hoursUnit}`,
        out.industry && (inds[out.industry] || out.industry).split(" (")[0], absent === true ? S.absent : absent === false ? S.notAbsent : null].filter(Boolean);
      calculate(out, `${S.confirmedSummary}  ${parts.join(" · ")}`);
    });
    if (disabled) f.querySelectorAll("input, select, button").forEach(n => { n.disabled = true; });
    return f;
  }

  function errorMsg(it, last) {
    return el("div", { class: "msg bot" }, el("div", { class: "card error" }, el("div", { text: it.text || S.networkError }),
      last && it.retry && el("button", { class: "chip", type: "button", onclick: () => { state.items.pop(); ask(it.retry.message, it.retry.route, true); } }, svg(ICON.retry, 16), " ", S.tryAgain)));
  }

  // ── 출처: 휴대폰은 아래 시트, PC는 오른쪽 패널 ──────────────
  function sourceBody(s) {
    const box = el("div", { style: "display:flex;flex-direction:column;gap:12px" });
    const text = el("p", { class: "src-text", text: s.text });
    if (s.korean) {
      const tabs = el("div", { class: "tabs", role: "tablist" });
      const mk = (label, ko) => el("button", { type: "button", role: "tab", "aria-selected": ko ? "false" : "true", class: ko ? "ko" : null,
        onclick: e => { tabs.querySelectorAll("button").forEach(b => b.setAttribute("aria-selected", b === e.currentTarget ? "true" : "false")); text.textContent = ko ? s.korean : s.text; text.classList.toggle("ko", ko); text.lang = ko ? "ko" : "en"; } }, label);
      tabs.append(mk(S.english, false), mk(S.korean, true));
      box.append(tabs);
    }
    box.append(text);
    return box;
  }
  const sub = s => [s.title, s.as_of && `${S.asOf} ${s.as_of}`].filter(Boolean).join(" · ");

  function openSource(sources, n, note) {
    const s = sources.find(x => x.n === n);
    if (!s) return;
    if (desktop.matches) { setPanel(sources, n, note); return; }
    lastFocus = document.activeElement;
    $("sheet-title").textContent = `[${s.n}] ${s.label}`;
    $("sheet-sub").textContent = sub(s);
    $("sheet-body").replaceChildren(sourceBody(s));
    $("sheet-note").textContent = note || "";
    $("sheet-note").hidden = !note;
    $("sheet").hidden = $("sheet-overlay").hidden = false;
    $("sheet").querySelector("[data-action=close-sheet]").focus();
  }
  function closeSheet() { $("sheet").hidden = $("sheet-overlay").hidden = true; if (lastFocus) lastFocus.focus(); }

  function setPanel(sources, active, note) {
    panel = { sources, active, note: note != null ? note : panel.note };
    const list = $("panel-list");
    list.replaceChildren();
    if (!sources.length) list.append(el("p", { class: "muted small", text: S.sourcesEmpty }));
    sources.forEach(s => {
      const card = el("article", { class: `src-card${(active == null ? s.n === sources[0].n : s.n === active) ? " active" : ""}`, id: `src-${s.n}` },
        el("h3", { text: `[${s.n}] ${s.label}` }), el("div", { class: "muted xsmall", text: sub(s) }), sourceBody(s));
      list.append(card);
    });
    $("panel-note").textContent = sources.length ? (panel.note || "") : "";
    if (active != null) { const c = $(`src-${active}`); if (c) c.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
  }

  // ── 입력창 ────────────────────────────────────────────────
  function setComposer() {
    const len = input.value.length, over = len > MAX;
    $("length-warning").hidden = !over;
    $("count").textContent = `${fmt(len)} / ${fmt(MAX)}`;
    composer.classList.toggle("too-long", over);
    send.disabled = busy || over || !input.value.trim() || needCode;
    input.placeholder = busy ? S.placeholderWait : S.placeholder;
  }
  input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 140) + "px"; setComposer(); });
  input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && desktop.matches) { e.preventDefault(); composer.requestSubmit(); } });
  composer.addEventListener("submit", e => { e.preventDefault(); const v = input.value; if (busy || !v.trim() || v.length > MAX) return; input.value = ""; input.style.height = "auto"; ask(v); });

  // ── 새 대화 ───────────────────────────────────────────────
  function openDialog() { if (!state.items.length) return; lastFocus = document.activeElement; $("dialog").hidden = $("dialog-overlay").hidden = false; $("dialog").querySelector("[data-action=cancel-new]").focus(); }
  function closeDialog() { $("dialog").hidden = $("dialog-overlay").hidden = true; if (lastFocus) lastFocus.focus(); }
  function newChat() { state = fresh(); try { sessionStorage.removeItem(KEY); } catch (e) { /* 무시 */ } closeDialog(); closeSheet(); render(); setComposer(); input.focus(); }

  document.addEventListener("click", e => {
    const a = e.target.closest("[data-action]");
    if (!a) return;
    ({ "new-chat": openDialog, "cancel-new": closeDialog, "confirm-new": newChat, "close-sheet": closeSheet })[a.dataset.action]?.();
  });
  $("sheet-overlay").addEventListener("click", closeSheet);
  $("dialog-overlay").addEventListener("click", closeDialog);
  document.addEventListener("keydown", e => { if (e.key === "Escape") { if (!$("dialog").hidden) closeDialog(); else if (!$("sheet").hidden) closeSheet(); } });
  desktop.addEventListener("change", () => { closeSheet(); render(); });

  // ── 접속 코드 화면 ─────────────────────────────────────────
  let pendingRetry = null;
  function accessCard() {
    const inp = el("input", { id: "access-code", type: "password", autocomplete: "off", "aria-describedby": "access-msg", style: "height:44px;padding:0 12px;border:1px solid var(--border);border-radius:10px;background:var(--primary-tint);font-size:16px" });
    const msg = el("div", { id: "access-msg", class: "xsmall", style: "color:var(--danger)", role: "alert" });
    const btn = el("button", { class: "btn primary", type: "submit", text: S.accessEnter });
    const f = el("form", { class: "card", style: "gap:10px" },
      el("div", { class: "strong", text: S.accessTitle }), el("div", { class: "small muted", text: S.accessBody }),
      el("label", { class: "visually-hidden", for: "access-code", text: S.accessTitle }), inp, msg, btn);
    f.addEventListener("submit", async e => {
      e.preventDefault();
      const code = inp.value.trim();
      if (!code) return;
      btn.disabled = true;
      try {
        await post("/api/auth", { code });
        setCode(code); needCode = false; render(); setComposer();
        const r = pendingRetry; pendingRetry = null;
        if (r) ask(r.message, r.route);
        else input.focus();
      } catch (err) { msg.textContent = err.message; btn.disabled = false; inp.select(); }
    });
    return el("div", { class: "msg bot", style: "max-width:100%" }, f);
  }

  render(); setComposer();
  fetch("/api/health").then(r => r.json()).then(h => {
    if (h && h.access_required && !getCode()) { needCode = true; render(); setComposer(); }
  }).catch(() => { /* 오프라인이면 보낼 때 다시 알림 */ });
})();
