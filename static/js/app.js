/* PautangPal web client - plain JavaScript, no frameworks. All data is rendered with textContent (XSS-safe). */
(() => {
"use strict";

// ---------------- helpers ----------------
const peso = n => "₱" + Number(n || 0).toLocaleString("en-PH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const todayISO = (plus = 0) => { const d = new Date(); d.setDate(d.getDate() + plus); const p = x => String(x).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`; };

function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "value") e.value = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : document.createTextNode(String(k)));
  return e;
}

async function api(method, url, data) {
  const res = await fetch(url, {
    method, credentials: "same-origin",
    headers: { "X-Requested-With": "UtangPal", ...(data ? { "Content-Type": "application/json" } : {}) },
    body: data ? JSON.stringify(data) : undefined,
  });
  let j = {};
  try { j = await res.json(); } catch (_) { /* non-JSON */ }
  if (res.status === 401 && url !== "/api/login") { state.user = null; showLogin(); throw new Error("Session expired. Please log in again."); }
  if (!res.ok) throw new Error(j.error || `Request failed (${res.status})`);
  return j;
}

function toast(msg, err) {
  const t = h("div", { class: "toast" + (err ? " err" : ""), role: err ? "alert" : "status" }, msg);
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), err ? 6000 : 3500);
}

const ICONS = {
  dash: '<path d="M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z"/>',
  people: '<circle cx="9" cy="8" r="4"/><path d="M2 21c0-4 3-7 7-7s7 3 7 7M17 4a4 4 0 0 1 0 8M22 21c0-3-2-5-4-6"/>',
  funds: '<rect x="2" y="6" width="20" height="13" rx="2"/><path d="M2 10h20M16 15h3"/>',
  pay: '<circle cx="12" cy="12" r="9"/><path d="M15 9.5c-.5-1-1.600-1.500-3-1.500-1.700 0-3 .8-3 2s1.200 1.700 3 2 3 .8 3 2-1.300 2-3 2c-1.400 0-2.500-.5-3-1.500M12 6v2M12 16v2"/>',
  pct: '<path d="M19 5 5 19"/><circle cx="7" cy="7" r="2.500"/><circle cx="17" cy="17" r="2.500"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10 21a2 2 0 0 0 4 0"/>',
};
const icon = k => { const s = h("span"); s.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[k]}</svg>`; return s.firstChild; };

// ---------------- modal ----------------
let modalOpen = 0;
function openModal(title, content, { onClose } = {}) {
  const prev = document.activeElement;
  const box = h("div", { class: "modal", role: "dialog", "aria-modal": "true", "aria-label": title }, h("h3", null, title), content);
  const ov = h("div", { class: "overlay" }, box);
  const close = () => { ov.remove(); modalOpen--; document.removeEventListener("keydown", esc); if (prev && prev.focus) prev.focus(); if (onClose) onClose(); };
  const esc = e => { if (e.key === "Escape") close(); };
  ov.addEventListener("mousedown", e => { if (e.target === ov) close(); });
  document.addEventListener("keydown", esc);
  document.body.append(ov); modalOpen++;
  const first = box.querySelector("input:not([type=checkbox]),select,textarea,button"); if (first) first.focus();
  return close;
}

/** fields: {name,label,type,value,options:[{value,label,disabled}],placeholder,checkbox} */
function openForm({ title, fields, submit = "Save", onSubmit }) {
  const err = h("div", { class: "form-error hidden", role: "alert" });
  const inputs = {};
  const rows = fields.map(f => {
    let inp;
    if (f.type === "select") inp = h("select", { id: "f_" + f.name }, f.options.map(o => h("option", { value: o.value, disabled: o.disabled }, o.label)));
    else inp = h("input", { id: "f_" + f.name, type: f.type || "text", placeholder: f.placeholder, autocomplete: "off", ...(f.inputmode ? { inputmode: f.inputmode } : {}) });
    if (f.value != null) inp.value = f.value;
    if (f.checkbox) inp.checked = !!f.value;
    inputs[f.name] = inp;
    return f.type === "checkbox"
      ? h("label", { class: "checkbox" }, inp, f.label)
      : h("div", { class: "field" }, h("label", { for: "f_" + f.name }, f.label), inp);
  });
  const ok = h("button", { class: "btn", type: "submit" }, submit);
  const cancel = h("button", { class: "btn ghost", type: "button" }, "Cancel");
  const form = h("form", { novalidate: true }, err, rows, h("div", { class: "actions" }, cancel, ok));
  const close = openModal(title, form);
  cancel.onclick = close;
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const v = {}; for (const f of fields) v[f.name] = f.type === "checkbox" ? inputs[f.name].checked : inputs[f.name].value;
    ok.disabled = true; err.classList.add("hidden");
    try { await onSubmit(v); close(); }
    catch (x) { err.textContent = x.message; err.classList.remove("hidden"); ok.disabled = false; }
  });
  return { inputs, close };
}

function confirmBox(title, message, okLabel = "Delete") {
  return new Promise(resolve => {
    let done = false;
    const fin = v => { if (!done) { done = true; resolve(v); } };
    const yes = h("button", { class: "btn red" }, okLabel), no = h("button", { class: "btn ghost" }, "Cancel");
    const close = openModal(title, h("div", null, h("p", null, message), h("div", { class: "actions" }, no, yes)), { onClose: () => fin(false) });
    no.onclick = close; yes.onclick = () => { fin(true); close(); };
  });
}
function info(title, message) {
  const b = h("button", { class: "btn" }, "OK");
  const close = openModal(title, h("div", null, h("p", null, message), h("div", { class: "actions" }, b)));
  b.onclick = close;
}

// ---------------- data table ----------------
function DataTable({ title, columns, tools = [], selectable = false, onSelect, search = true, empty = "No records." }) {
  let rows = [], selId = null, q = "";
  const tbody = h("tbody"), thead = h("tr", null, columns.map(c => h("th", { class: c.num ? "num" : "" }, c.label)));
  const box = h("input", { class: "search", type: "search", placeholder: "Search…", "aria-label": "Search " + title });
  box.addEventListener("input", () => { q = box.value.trim().toLowerCase(); draw(); });
  const el = h("section", { class: "panel" },
    h("div", { class: "panel-head" }, h("h3", null, title), h("div", { class: "tools" }, search ? box : null, tools)),
    h("div", { class: "table-wrap" }, h("table", null, h("thead", null, thead), tbody)));

  function cell(c, r) {
    const v = r[c.key];
    const content = c.render ? c.render(v, r) : v == null || v === "" ? "" : c.money ? peso(v) : v;
    return h("td", { class: c.num || c.money ? "num" : "" }, content);
  }
  function draw() {
    tbody.replaceChildren();
    const vis = q ? rows.filter(r => columns.some(c => String(r[c.key] ?? "").toLowerCase().includes(q))) : rows;
    if (!vis.length) tbody.append(h("tr", null, h("td", { class: "empty", colspan: columns.length }, empty)));
    for (const r of vis) {
      const tr = h("tr", { class: r.id === selId ? "sel" : "", tabindex: selectable ? "0" : null }, columns.map(c => cell(c, r)));
      if (selectable) {
        const pick = () => { selId = selId === r.id && onSelect ? null : r.id; draw(); if (onSelect) onSelect(selId); };
        tr.addEventListener("click", pick);
        tr.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
      }
      tbody.append(tr);
    }
  }
  return {
    el,
    set(data) { rows = data; if (selId != null && !rows.some(r => r.id === selId)) { selId = null; if (onSelect) onSelect(null); } draw(); },
    selected: () => selId,
    row: () => rows.find(r => r.id === selId),
    clear() { selId = null; draw(); if (onSelect) onSelect(null); },
  };
}
const pill = v => h("span", { class: "pill " + v }, v);
const btn = (label, cls, fn) => h("button", { class: "btn " + cls, type: "button", onclick: fn }, label);

// ---------------- state / shell ----------------
const state = { user: null, cfg: {}, page: null, alerted: false };
const root = document.getElementById("app");

function showLogin() {
  state.page = null;
  const user = h("input", { id: "u", placeholder: "Username", autocomplete: "username", "aria-label": "Username" });
  const pass = h("input", { id: "p", type: "password", placeholder: "Password", autocomplete: "current-password", "aria-label": "Password" });
  const err = h("div", { class: "form-error hidden", role: "alert" });
  const go = h("button", { class: "btn block", type: "submit" }, "Login");
  const form = h("form", { novalidate: true }, err, h("div", { class: "field" }, user), h("div", { class: "field" }, pass), go);
  form.addEventListener("submit", async e => {
    e.preventDefault(); go.disabled = true; err.classList.add("hidden");
    try { await api("POST", "/api/login", { username: user.value, password: pass.value }); await boot(); }
    catch (x) { err.textContent = x.message; err.classList.remove("hidden"); go.disabled = false; pass.value = ""; pass.focus(); }
  });
  root.replaceChildren(h("div", { class: "login" },
    h("div", { class: "brand-bg login-left" },
      h("div", { class: "badge" }, h("img", { src: "/static/img/jpcs_logo.png", alt: "JPCS logo" })),
      h("h1", null, "PautangPal"), h("div", { class: "rule" }),
      h("div", { class: "tag" }, "JPCS-OCC  LENDING LEDGER"),
      h("div", { class: "sub" }, "Student Loan and Interest Tracking System")),
    h("div", { class: "login-right" }, h("h2", null, "Welcome back!"), h("p", null, "Sign in to manage the JPCS-OCC lending ledger."), form,
      h("div", { class: "login-foot" }, "Junior Philippine Computer Society", h("br"), "EVSU Ormoc Campus Chapter"))));
  user.focus();
}

const NAV = [
  ["dashboard", "Dashboard", "dash"], ["loans", "Loans", "people"], ["funds", "JPCS Funds Sources", "funds"],
  ["payments", "Payments", "pay"], ["interest", "Interest Log", "pct"], ["notifications", "Notifications", "bell"],
];

function showShell() {
  const main = h("main", { class: "main", id: "main" });
  const side = h("aside", { class: "side", id: "side" },
    h("div", { class: "side-head" }, h("img", { src: "/static/img/jpcs_logo.png", alt: "" }), h("div", null, h("b", null, "PautangPal"), h("span", null, "Hi, " + state.user))),
    h("div", { class: "rule" }),
    NAV.map(([id, label, ic]) => h("button", { class: "nav", "data-route": id, onclick: () => { location.hash = "#/" + id; side.classList.remove("open"); } }, icon(ic), label)),
    h("div", { class: "side-spacer" }),
    btn("Run Auto-Tasks Now", "", runTasks), h("div", null, h("br")),
    btn("Change Password", "navy", changePassword), h("div", null, h("br")),
    btn("Log out", "ghost", logout));
  const top = h("div", { class: "topbar" }, h("b", null, "PautangPal"), h("button", { class: "btn ghost", "aria-label": "Menu", onclick: () => side.classList.toggle("open") }, "☰ Menu"));
  root.replaceChildren(h("div", { class: "shell" }, side, h("div", { class: "content" }, top, main)));
}

const PAGES = { dashboard: pageDashboard, loans: pageLoans, funds: pageFunds, payments: pagePayments, interest: pageInterest, notifications: pageNotifications };

function route() {
  if (!state.user) return;
  const id = (location.hash.replace(/^#\//, "") || "dashboard");
  const key = PAGES[id] ? id : "dashboard";
  document.querySelectorAll(".nav").forEach(n => n.classList.toggle("active", n.dataset.route === key));
  const main = document.getElementById("main"); main.replaceChildren();
  state.page = PAGES[key]();
  main.append(state.page.el);
  refreshPage();
}
async function refreshPage() { try { if (state.page) await state.page.refresh(); } catch (e) { if (state.user) toast(e.message, true); } }

async function boot() {
  const me = await api("GET", "/api/me");
  if (!me.user) return showLogin();
  state.user = me.user; state.cfg = me;
  showShell();
  if (!location.hash) location.hash = "#/dashboard";
  route();
  if (!state.alerted) { state.alerted = true; dueAlert(); }
}

async function logout() { try { await api("POST", "/api/logout"); } catch (_) {} state.user = null; state.alerted = false; location.hash = ""; showLogin(); }

async function dueAlert() {
  try {
    const d = await api("GET", "/api/dashboard");
    if (!d.due_soon.length && !d.overdue.length) return;
    const lines = [];
    if (d.overdue.length) lines.push(`Overdue loans: ${d.overdue.length}`);
    if (d.due_soon.length) lines.push(`Due within ${d.remind_days} days: ${d.due_soon.length}`);
    info("Loans Requiring Attention", lines.join(" · ") + ". Please check the Dashboard.");
  } catch (_) {}
}

async function runTasks() {
  try { const r = await api("POST", "/api/tasks/run"); info("Auto-Tasks", `Loans charged with new interest: ${r.interest_loans}. Reminders sent: ${r.reminders}.`); refreshPage(); }
  catch (e) { toast(e.message, true); }
}

function changePassword() {
  openForm({ title: "Change Password", submit: "Change", fields: [
    { name: "old_password", label: "Current password", type: "password" },
    { name: "new_password", label: "New password (min. 8 characters)", type: "password" },
    { name: "confirm", label: "Confirm new password", type: "password" }],
    onSubmit: async v => { await api("POST", "/api/password", v); toast("Password changed successfully."); } });
}

// ---------------- pages ----------------
function pageDashboard() {
  const defs = [["total_fund", "Total Fund", "#064E3B"], ["available", "Available Fund", "#059669"], ["outstanding", "Outstanding", "#D97706"], ["overdue", "Overdue", "#DC2626"], ["collected", "Total Collected", "#16A34A"]];
  const vals = {};
  const cards = defs.map(([k, label, c]) => { vals[k] = h("strong", null, "-"); const s = h("div", { class: "stat" }, h("small", null, label), vals[k]); s.style.setProperty("--c", c); return s; });
  const cols = [{ key: "id", label: "ID" }, { key: "full_name", label: "Member" }, { key: "balance", label: "Balance", money: true }, { key: "due_date", label: "Due" }];
  const soon = DataTable({ title: "Due Soon", columns: [...cols, { key: "days_left", label: "Days Left", num: true }], empty: "Nothing due soon.", search: false });
  const over = DataTable({ title: "Overdue Loans", columns: [...cols, { key: "status", label: "Status", render: pill }], empty: "No overdue loans.", search: false });
  return {
    el: h("div", null, h("h2", { class: "page-title" }, "Dashboard"), h("div", { class: "stats" }, cards), h("div", { class: "two" }, soon.el, over.el)),
    async refresh() {
      const d = await api("GET", "/api/dashboard");
      for (const [k] of defs) vals[k].textContent = peso(d.stats[k]);
      soon.el.querySelector("h3").textContent = `Due Soon (within ${d.remind_days} days)`;
      soon.set(d.due_soon); over.set(d.overdue);
    },
  };
}

function pageLoans() {
  const lt = DataTable({
    title: "Loans", selectable: true,
    columns: [{ key: "id", label: "ID" }, { key: "full_name", label: "Member" }, { key: "fund_name", label: "Fund Source" }, { key: "principal", label: "Principal", money: true }, { key: "interest", label: "Interest", money: true },
      { key: "total", label: "Total", money: true }, { key: "paid", label: "Paid", money: true }, { key: "balance", label: "Balance", money: true }, { key: "due_date", label: "Due" }, { key: "next_interest_date", label: "Next Interest" },
      { key: "status", label: "Status", render: pill }],
    tools: [btn("+ New Loan", "", () => newLoan(load)), btn("Record Payment", "green", () => recordPayment(lt, load)), btn("Notify", "amber", () => notifyLoan(lt, load)),
      btn("Copy Message", "navy", () => copyMessage(lt))],
  });
  async function load() { lt.set(await api("GET", "/api/loans")); }
  return { el: h("div", null, h("h2", { class: "page-title" }, "Loans"), lt.el), refresh: load };
}

async function newLoan(reload) {
  let ms, fs;
  try { [ms, fs] = await Promise.all([api("GET", "/api/members"), api("GET", "/api/funds")]); } catch (e) { return toast(e.message, true); }
  const paid = ms.filter(m => m.can_borrow), unpaid = ms.filter(m => !m.can_borrow);
  if (!ms.length) return info("New Loan", "No students are registered yet. Register them in the Student Registration system first.");
  if (!paid.length) return info("New Loan", "None of the registered students has paid the org fee yet. Mark the fee as Paid in the Student Registration system first.");
  const fund = fs.find(f => f.source_type === "ORG_FEES");
  const name = m => `${m.full_name} (${m.student_id || "no Student ID"}) - ${m.year_section}`;
  const { inputs } = openForm({ title: `New Loan (${state.cfg.rate}% monthly interest)`, submit: "Create Loan", fields: [
    { name: "registration_id", label: "Registered student", type: "select", options: [
      ...paid.map(m => ({ value: m.registration_id, label: name(m) })),
      ...unpaid.map(m => ({ value: m.registration_id, label: `${name(m)} - ORG FEE UNPAID`, disabled: true }))] },
    { name: "amount", label: `Amount (PHP) - available from org fees ${peso(fund.available)}`, inputmode: "decimal" },
    { name: "due_date", label: "Due date", type: "date", value: todayISO(30) },
    { name: "email", label: "Email", type: "email" },
    { name: "purpose", label: "Purpose" }],
    onSubmit: async v => { await api("POST", "/api/loans", v); toast("Loan created."); reload(); } });
  const fillEmail = () => { inputs.email.value = paid.find(m => m.registration_id === Number(inputs.registration_id.value))?.email || ""; };
  inputs.registration_id.addEventListener("change", fillEmail);
  fillEmail();
}

function recordPayment(lt, reload) {
  const r = lt.row(); if (!r) return toast("Please select a loan from the table.", true);
  if (r.balance <= 0) return info("Record Payment", "This loan is already fully paid.");
  openForm({ title: `Record Payment - ${r.full_name}`, submit: "Record", fields: [
    { name: "amount", label: `Amount (PHP) - balance ${peso(r.balance)}`, value: r.balance.toFixed(2), inputmode: "decimal" },
    { name: "method", label: "Method", type: "select", options: [{ value: "CASH", label: "CASH" }, { value: "GCASH", label: "GCASH" }] },
    { name: "reference", label: "GCash reference no." },
    { name: "verified", label: "Yes, I have seen the receipt / cash", type: "checkbox" }],
    onSubmit: async v => { await api("POST", "/api/payments", { ...v, loan_id: r.id }); toast("Payment recorded."); reload(); } });
}

async function notifyLoan(lt, reload) {
  const id = lt.selected(); if (!id) return toast("Please select a loan from the table.", true);
  toast("Sending…");
  try { const r = await api("POST", `/api/loans/${id}/notify`); info("Notification", r.message); reload(); } catch (e) { toast(e.message, true); }
}

async function copyMessage(lt) {
  const id = lt.selected(); if (!id) return toast("Please select a loan from the table.", true);
  let m; try { m = (await api("GET", `/api/loans/${id}/message`)).message; } catch (e) { return info("Copy Message", e.message); }
  const ta = h("textarea", { readonly: true, rows: 9, "aria-label": "Reminder message" }); ta.value = m;
  const cp = h("button", { class: "btn" }, "Copy to clipboard"), ok = h("button", { class: "btn ghost" }, "Close");
  const wrap = h("div", { class: "field" }, ta);
  const close = openModal("Reminder message - paste it into Messenger or a text", h("div", null, wrap, h("div", { class: "actions" }, ok, cp)));
  ok.onclick = close;
  cp.onclick = async () => {
    try { await navigator.clipboard.writeText(m); } catch (_) { ta.select(); document.execCommand("copy"); }   // fallback for plain-http LAN
    toast("Message copied.");
  };
}

function pageFunds() {
  // Sources typed in before the systems were linked can still be deleted once they have no loans.
  const del = btn("Delete Old Source", "red hidden", async () => { const id = ft.selected(); if (!id) return toast("Please select a fund source first.", true); if (!(await confirmBox("Confirm", "Delete this fund source?"))) return; try { await api("DELETE", `/api/funds/${id}`); ft.clear(); load(); } catch (e) { info("Cannot delete", e.message); } });
  const ft = DataTable({
    title: "JPCS Funds Sources", selectable: true,
    columns: [{ key: "id", label: "ID" }, { key: "name", label: "Source" }, { key: "description", label: "Description" }, { key: "total_amount", label: "Total Fund", money: true }, { key: "lent", label: "Lent Out", money: true }, { key: "collected", label: "Collected", money: true }, { key: "available", label: "Available", money: true }],
    tools: [del],
  });
  const load = async () => { const fs = await api("GET", "/api/funds"); ft.set(fs); del.classList.toggle("hidden", !fs.some(f => f.source_type === "MANUAL")); };
  return { el: h("div", null, h("h2", { class: "page-title" }, "JPCS Funds Sources"), ft.el), refresh: load };
}

function pagePayments() {
  const pt = DataTable({
    title: "Payment History", selectable: true,
    columns: [{ key: "id", label: "ID" }, { key: "full_name", label: "Borrower" }, { key: "amount", label: "Amount", money: true }, { key: "method", label: "Method" }, { key: "reference", label: "Reference" }, { key: "verified", label: "Verified", render: pill }, { key: "recorded_by", label: "Recorded by" }, { key: "paid_at", label: "Date" }],
    tools: [btn("Delete Payment", "red", async () => { const id = pt.selected(); if (!id) return toast("Please select a payment first.", true); if (!(await confirmBox("Confirm", "Delete this payment? The loan balance will increase again."))) return; try { await api("DELETE", `/api/payments/${id}`); pt.clear(); load(); } catch (e) { toast(e.message, true); } })],
  });
  const load = async () => pt.set(await api("GET", "/api/payments"));
  return { el: h("div", null, h("h2", { class: "page-title" }, "Payments"), pt.el), refresh: load };
}

function pageInterest() {
  const t = DataTable({ title: "Interest Log", columns: [{ key: "id", label: "ID" }, { key: "full_name", label: "Borrower" }, { key: "applied_on", label: "Applied On" }, { key: "balance_before", label: "Balance Before", money: true }, { key: "rate", label: "Rate %", num: true }, { key: "amount", label: "Interest", money: true }] });
  return { el: h("div", null, h("h2", { class: "page-title" }, "Interest Log"), t.el), refresh: async () => t.set(await api("GET", "/api/interest")) };
}

function pageNotifications() {
  const t = DataTable({ title: "Notifications Log", columns: [{ key: "id", label: "ID" }, { key: "full_name", label: "Borrower" }, { key: "type", label: "Type" }, { key: "channel", label: "Channel" }, { key: "status", label: "Status", render: pill }, { key: "sent_at", label: "Sent At" }] });
  return { el: h("div", null, h("h2", { class: "page-title" }, "Notifications"), t.el), refresh: async () => t.set(await api("GET", "/api/notifications")) };
}

// ---------------- start ----------------
window.addEventListener("hashchange", route);
setInterval(() => { if (state.user && !modalOpen && !document.hidden) refreshPage(); }, 30000);   // keep other officers' screens fresh
boot().catch(() => showLogin());
})();
