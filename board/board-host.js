"use strict";
// Mynah's Sound board window: runs the same Sound board as the AI Coding Manager
// (sfx.js, copied from it), talking to Mynah's voice server on this PC.
// This file supplies the few things sfx.js expects from its host app.
window.SFX_HOST = "mynah";
const TOKEN = "";
const page = "chat";
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function toast(msg, isErr) {
  const t = document.createElement("div");
  t.className = "toast" + (isErr ? " error" : "");
  t.textContent = msg;
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), isErr ? 7000 : 3500);
}
function modal(html, onMount) {
  $("#modalBox").classList.remove("wide", "wide-ish");
  $("#modalBox").innerHTML = html;
  $("#modal").hidden = false;
  const close = () => ($("#modal").hidden = true);
  $("#modalBox").querySelectorAll("[data-close]").forEach((b) => (b.onclick = close));
  onMount && onMount(close);
  const first = $("#modalBox input");
  first && first.focus();
}
function confirmBox(title, text, okLabel, danger) {
  return new Promise((res) => {
    modal(`<h2>${esc(title)}</h2><p>${esc(text)}</p>
      <div class="actions"><button class="btn" data-close>Cancel</button>
      <button class="btn ${danger ? "danger" : "primary"}" id="mOk">${esc(okLabel)}</button></div>`, (close) => {
      $("#mOk").onclick = () => { close(); res(true); };
      $("#modalBox").querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => res(false)));
    });
  });
}
// No chats here.
const S = { config: { chatOptions: {} } };
const chat = { chars: [], cur: null };
const chatOpts = () => ({});
const castOf = () => [], idForName = () => undefined, voiceForChar = () => "", currentVoice = () => "", charById = () => null;
async function loadChars() {}
function stopReading() {}
function drawCast() {}
async function api() { return null; }

// Every request to Mynah carries its client header; the board's paths map onto Mynah's.
const _fetch = window.fetch.bind(window);
window.fetch = (url, opts = {}) => {
  let u = String(url);
  for (const [a, b] of [["/api/voice/speak", "/api/speak"], ["/api/voice/convert", "/api/convert"], ["/api/voice/listen", "/api/listen"]]) if (u.startsWith(a)) u = b + u.slice(a.length);
  if (u.startsWith("/api/voice/win-wav"))
    return Promise.resolve(new Response(JSON.stringify({ error: "Windows voices are in the AI Coding Manager's Sound board; here, use your Mynah voices" }), { status: 503, headers: { "Content-Type": "application/json" } }));
  const h = new Headers(opts.headers || {});
  h.delete("X-AICM-Token");
  h.set("X-Mynah-Client", window.MYNAH_LIVE_APP ? "Mynah Live" : "Mynah Sound board");
  return _fetch(u, { ...opts, headers: h });
};
const voice = { info: null, winVoices: [], status: null };
const mynahVoices = () => (voice.status && voice.status.voices) || [];
async function refreshStatus() {
  try {
    const s = await (await fetch("/api/status")).json();
    voice.status = s;
    const feats = s.features || [];
    voice.info = { running: true, canConvert: feats.includes("convert"), canListen: feats.includes("listen"), mynah: { tagsWork: !!s.tagsWork, features: feats, ready: !!s.ready } };
    const st = $("#mynahState");
    if (st) st.textContent = s.ready ? `${s.engine || ""} ready · ${mynahVoices().length} voices` : s.stage || "Starting the voice engine…";
  } catch {
    voice.info = null;
    const st = $("#mynahState");
    if (st) st.textContent = "Mynah isn't running: open Mynah (this window needs it)";
  }
  return voice.info;
}
async function voiceReady() {
  for (let i = 0; i < 240; i++) {
    const inf = await refreshStatus();
    if (inf && inf.mynah.ready) return true;
    if (inf && voice.status.lazy && !i) fetch("/api/load", { method: "POST", body: "{}" }).catch(() => {});   // Mynah Live: loaded only when needed
    if (!inf && i > 3) { toast("Mynah isn't running. Open Mynah, then try again", true); return false; }
    await new Promise((r) => setTimeout(r, 1000));
  }
  return false;
}
const ensureMynahNow = () => voiceReady();
function warmVoice(sel) { fetch("/api/warm", { method: "POST", body: JSON.stringify({ voice: String(sel).replace(/^mynah:/, "") }) }).catch(() => {}); }
async function act(action, extra = {}) {
  try {
    if (action === "sfx-open") return await (await fetch("/api/sfx/open", { method: "POST", body: JSON.stringify(extra) })).json();
    if (action === "open-url") { window.open(extra.url, "_blank"); return null; }
    if (action === "win-voices") return [];
    if (action === "sfx-hotkeys") {
      const r = await fetch("/api/sfx/hotkeys", { method: "POST", body: JSON.stringify(extra) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || "Couldn't set the hotkeys");
      return j;
    }
  } catch (e) { toast(e.message || String(e), true); }
  return null;
}
async function boardStart() {
  await refreshStatus();
  const sig = () => mynahVoices().join("|") + "|" + !!(voice.status && voice.status.liveInstalled);
  let known = sig();
  SFX.toggle(true);
  if (window.MYNAH_LIVE_APP) {
    await SFX.openLive();
    for (let i = 0; !voice.status && i < 20; i++) { await new Promise((r) => setTimeout(r, 500)); await refreshStatus(); }
    SFX.draw();
    SFX.autoLive();
    setTimeout(() => SFX.updCheck(false), 3000);   // quietly: a banner shows if there's a new version
  } else if (location.hash === "#live") SFX.openLive();
  // new voices made in Mynah (and a finished live voice install) show up here
  setInterval(async () => { await refreshStatus(); const now = sig(); if (now !== known) { known = now; SFX.draw(); } }, 4000);
}
