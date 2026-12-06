"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const state = { status: null, artHash: null, mode: localStorage.getItem("padMode") || "touch" };

// ---------- API ----------
async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const res = await fetch(path, opts);
  let data = {};
  try { data = await res.json(); } catch (e) { /* empty body */ }
  if (!res.ok) throw new Error(data.message || `Error ${res.status}`);
  return data;
}

function tick(ms = 8) { if (navigator.vibrate) navigator.vibrate(ms); }

let toastTimer;
function toast(msg, isError = false) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.toggle("error", isError);
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), isError ? 4000 : 2200);
}

async function send(path, body, okMsg) {
  try {
    const data = await api(path, body || {});
    if (okMsg !== " " && (okMsg || data.message)) toast(okMsg || data.message);
    setTimeout(refresh, 400);
    return data;
  } catch (err) {
    toast(err.message, true);
    if (/paired|Settings/.test(err.message)) openSettings();
    return null;
  }
}

const press = (key, action = "tap") => send(`/api/key/${key}`, { action });

// ---------- Services ----------
const TILE_HTML = {
  netflix: "NETFLIX",
  appletv: "Apple TV",
  disney: "Disney<b>+</b>",
  fibe: '<span>Fibe TV<span class="svc-small">Bell</span></span>',
  prime: "prime <b>video</b>",
  tsn: '<span>TSN<span class="svc-small">Live sports</span></span>',
};

async function loadServices() {
  let services;
  try { services = await api("/api/services"); } catch (e) { return; }
  const box = $("#services");
  box.innerHTML = "";
  for (const s of services) {
    const b = document.createElement("button");
    b.className = `svc svc-${s.id}`;
    b.dataset.service = s.id;
    b.dataset.label = s.label;
    b.setAttribute("aria-label", `Open ${s.label}`);
    b.innerHTML = `<span class="svc-label">${TILE_HTML[s.id] || esc(s.label)}</span>`;
    b.addEventListener("click", async () => {
      tick(12);
      b.classList.add("busy");
      await send(`/api/launch/${s.id}`);
      b.classList.remove("busy");
    });
    box.appendChild(b);
  }
}

// ---------- Status ----------
function fmt(sec) {
  if (sec == null || isNaN(sec)) return "";
  sec = Math.max(0, Math.round(sec));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(s).padStart(2, "0")}`;
}

async function refresh() {
  let st;
  try { st = await api("/api/status"); } catch (e) {
    st = { connected: false, paired: true, error: "Remote server isn't running", name: "Apple TV" };
  }
  state.status = st;
  $("#deviceName").textContent = st.name || "Apple TV";
  const dot = $("#dot");
  dot.className = "dot " + (st.connected ? (st.power === "off" ? "warn" : "on") : "");
  let sub;
  if (!st.paired) sub = "Tap to set up";
  else if (!st.connected) sub = st.error || "Connecting…";
  else if (st.power === "off") sub = "Asleep";
  else sub = st.app ? st.app : "Connected";
  if (st.demo) sub += " · demo";
  $("#deviceSub").textContent = sub;
  $("#powerBtn").classList.toggle("off", st.connected && st.power === "off");

  const p = st.playing;
  const now = $("#now");
  if (st.connected && p && p.title) {
    now.hidden = false;
    $("#nowTitle").textContent = p.title;
    const sub2 = [];
    if (p.series) sub2.push(p.series + (p.season ? ` · S${p.season}` : "") + (p.episode ? ` E${p.episode}` : ""));
    else if (p.artist) sub2.push(p.artist);
    if (st.app) sub2.push(st.app);
    $("#nowSub").textContent = sub2.join(" — ");
    const pct = p.total ? Math.min(100, (p.position / p.total) * 100) : 0;
    $("#bar").style.width = pct + "%";
    $("#nowPos").textContent = fmt(p.position);
    $("#nowLeft").textContent = p.total ? "-" + fmt(p.total - p.position) : "";
    if (p.hash !== state.artHash) {
      state.artHash = p.hash;
      const img = $("#artImg");
      if (p.hash) img.src = `/api/artwork?h=${encodeURIComponent(p.hash)}`;
      else img.removeAttribute("src");
    }
  } else {
    now.hidden = true;
  }
  const playing = p && p.state === "playing";
  $("#playIcon").setAttribute("href", playing ? "#i-pause" : "#i-play");

  $$(".svc").forEach(b => {
    const label = (b.dataset.label || "").toLowerCase();
    const app = (st.app || "").toLowerCase();
    b.classList.toggle("current", !!app && (app === label || app.includes(label.split(" ")[0])));
  });

  // The TV opened a text box: offer the keyboard.
  if (st.keyboard && !state.kbWasOpen && $("#keyboard").hidden && $("#voice").hidden && $("#settings").hidden) {
    openKeyboard(true);
  }
  state.kbWasOpen = !!st.keyboard;
  if (!st.paired && !state.autoSetupShown) { state.autoSetupShown = true; openSettings(); }
}

let pollTimer;
function startPolling() {
  clearInterval(pollTimer);
  refresh();
  pollTimer = setInterval(() => { if (!document.hidden) refresh(); }, 2000);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

// ---------- Touchpad ----------
function setupTouchpad() {
  const pad = $("#touchpad"), dot = $("#touchDot");
  const STEP = 60;           // px of travel per arrow press
  let start = null, moved = false, holdTimer = null, held = false;

  const flash = dir => {
    const el = $(`#arrow${dir[0].toUpperCase()}${dir.slice(1)}`);
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 160);
  };

  pad.addEventListener("pointerdown", e => {
    pad.setPointerCapture(e.pointerId);
    const r = pad.getBoundingClientRect();
    start = { x: e.clientX, y: e.clientY, ox: e.clientX, oy: e.clientY, t: Date.now(), r };
    moved = false; held = false;
    pad.classList.add("pressed");
    dot.style.left = (e.clientX - r.left) + "px";
    dot.style.top = (e.clientY - r.top) + "px";
    dot.classList.add("show");
    holdTimer = setTimeout(() => {
      if (!moved) { held = true; tick(30); press("select", "hold"); toast("Hold"); }
    }, 650);
  });

  pad.addEventListener("pointermove", e => {
    if (!start) return;
    dot.style.left = (e.clientX - start.r.left) + "px";
    dot.style.top = (e.clientY - start.r.top) + "px";
    const dx = e.clientX - start.x, dy = e.clientY - start.y;
    if (Math.abs(e.clientX - start.ox) > 10 || Math.abs(e.clientY - start.oy) > 10) {
      moved = true; clearTimeout(holdTimer);
    }
    if (Math.abs(dx) >= STEP || Math.abs(dy) >= STEP) {
      let dir;
      if (Math.abs(dx) > Math.abs(dy)) { dir = dx > 0 ? "right" : "left"; start.x += Math.sign(dx) * STEP; start.y = e.clientY; }
      else { dir = dy > 0 ? "down" : "up"; start.y += Math.sign(dy) * STEP; start.x = e.clientX; }
      tick(6); flash(dir); press(dir);
    }
  });

  const end = e => {
    if (!start) return;
    clearTimeout(holdTimer);
    pad.classList.remove("pressed");
    dot.classList.remove("show");
    const dt = Date.now() - start.t;
    const dist = Math.hypot(e.clientX - start.ox, e.clientY - start.oy);
    if (!moved && !held && dist < 12 && dt < 600 && e.type === "pointerup") {
      tick(14); press("select");
    } else if (moved && dt < 300 && dist > 25) {
      // quick flick shorter than one step still counts as one move
      const dx = e.clientX - start.ox, dy = e.clientY - start.oy;
      if (Math.max(Math.abs(dx), Math.abs(dy)) < STEP) {
        const dir = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "right" : "left") : (dy > 0 ? "down" : "up");
        tick(6); flash(dir); press(dir);
      }
    }
    start = null;
  };
  pad.addEventListener("pointerup", end);
  pad.addEventListener("pointercancel", end);
}

function setupDpad() {
  $$("[data-repeat]").forEach(btn => {
    let delay, rep;
    const stop = () => { clearTimeout(delay); clearInterval(rep); };
    btn.addEventListener("pointerdown", () => {
      const key = btn.dataset.repeat;
      tick(8); press(key);
      delay = setTimeout(() => { rep = setInterval(() => { tick(4); press(key); }, 170); }, 420);
    });
    ["pointerup", "pointerleave", "pointercancel"].forEach(ev => btn.addEventListener(ev, stop));
  });
  holdable($("#okBtn"), () => press("select"), () => press("select", "hold"));
}

function setMode(mode) {
  state.mode = mode;
  localStorage.setItem("padMode", mode);
  $$(".seg").forEach(s => s.classList.toggle("active", s.dataset.mode === mode));
  $("#touchpad").hidden = mode !== "touch";
  $("#dpad").hidden = mode !== "dpad";
  $("#padHint").textContent = mode === "touch"
    ? "Swipe to move · Tap to select · Hold for more"
    : "Hold an arrow to keep moving";
}

// Tap runs onTap; press and hold runs onHold.
function holdable(el, onTap, onHold, ms = 600) {
  let timer, fired = false;
  el.addEventListener("pointerdown", () => {
    fired = false;
    timer = setTimeout(() => { fired = true; tick(30); onHold(); }, ms);
  });
  el.addEventListener("pointerup", () => { clearTimeout(timer); if (!fired) { tick(10); onTap(); } });
  ["pointerleave", "pointercancel"].forEach(ev => el.addEventListener(ev, () => clearTimeout(timer)));
}

// ---------- Buttons ----------
function setupButtons() {
  $$("[data-key]").forEach(b => b.addEventListener("click", () => { tick(10); press(b.dataset.key); }));
  $$("[data-skip]").forEach(b => b.addEventListener("click", () => {
    tick(10); send("/api/action", { type: "skip", seconds: Number(b.dataset.skip) });
  }));
  $$("[data-volume]").forEach(b => {
    let rep, delay;
    const go = () => send("/api/action", { type: "volume", direction: b.dataset.volume, steps: 1 }, " ");
    b.addEventListener("pointerdown", () => { tick(8); go(); delay = setTimeout(() => { rep = setInterval(go, 250); }, 450); });
    ["pointerup", "pointerleave", "pointercancel"].forEach(ev => b.addEventListener(ev, () => { clearTimeout(delay); clearInterval(rep); }));
  });
  // Home: tap = Home, hold = Control Center, double tap = app switcher
  holdable($("#homeBtn"), () => press("home"), () => press("control_center"));
  $("#powerBtn").addEventListener("click", () => {
    const st = state.status || {};
    const on = st.power === "off";
    tick(20);
    send("/api/action", { type: "power", on }, on ? "Turning on" : "Going to sleep");
  });
  $$(".seg").forEach(s => s.addEventListener("click", () => setMode(s.dataset.mode)));
  $("#settingsBtn").addEventListener("click", openSettings);
  $("#deviceBtn").addEventListener("click", openSettings);
  $("#kbBtn").addEventListener("click", () => openKeyboard(false));
  $("#micBtn").addEventListener("click", startVoice);
  $$("[data-close]").forEach(b => b.addEventListener("click", () => closeSheets()));
  $$(".sheet-bg").forEach(bg => bg.addEventListener("click", e => { if (e.target === bg) closeSheets(); }));
  $$("#suggest span").forEach(s => s.addEventListener("click", () => runCommand(s.textContent)));
}

function closeSheets() {
  $$(".sheet-bg").forEach(s => (s.hidden = true));
  stopVoice();
}

// ---------- Keyboard ----------
let kbTimer;
function openKeyboard(auto) {
  closeSheets();
  $("#keyboard").hidden = false;
  $("#kbNote").textContent = auto
    ? "The TV is asking for text. Type here, or tap the keyboard’s mic to dictate."
    : "Text appears on the TV as you type. Open a search screen on the TV first.";
  const input = $("#kbInput");
  input.value = "";
  setTimeout(() => input.focus(), 50);
}
function setupKeyboard() {
  const input = $("#kbInput");
  input.addEventListener("input", () => {
    clearTimeout(kbTimer);
    kbTimer = setTimeout(() => {
      const text = input.value;
      if (text) send("/api/action", { type: "text", text }, " ");
      else send("/api/action", { type: "text_clear" }, " ");
    }, 350);
  });
  input.addEventListener("keydown", e => { if (e.key === "Enter") { closeSheets(); press("select"); } });
  $("#kbClear").addEventListener("click", () => { input.value = ""; send("/api/action", { type: "text_clear" }, "Cleared"); input.focus(); });
  $("#kbDone").addEventListener("click", () => closeSheets());
}

// ---------- Voice ----------
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recog = null;

function startVoice() {
  closeSheets();
  $("#voice").hidden = false;
  $("#reply").textContent = "";
  $("#reply").className = "reply";
  const orb = $("#orb");
  if (!Recognition) {
    orb.className = "orb idle";
    $("#heard").textContent = "What would you like to do?";
    $("#voiceForm").hidden = false;
    $("#reply").textContent = window.isSecureContext
      ? "Voice isn't available in this browser. Type, or use the keyboard’s mic."
      : "Voice needs the app opened at http://localhost. Type, or use the keyboard’s mic.";
    setTimeout(() => $("#voiceInput").focus(), 50);
    return;
  }
  $("#voiceForm").hidden = true;
  recog = new Recognition();
  recog.lang = localStorage.getItem("voiceLang") || "en-CA";
  recog.interimResults = true;
  recog.maxAlternatives = 1;
  recog.continuous = false;
  let finalText = "";
  orb.className = "orb listening";
  $("#heard").textContent = "Listening…";
  tick(15);
  recog.onresult = e => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const t = e.results[i][0].transcript;
      if (e.results[i].isFinal) finalText += t; else interim += t;
    }
    $("#heard").textContent = (finalText + interim) || "Listening…";
  };
  recog.onerror = e => {
    orb.className = "orb idle";
    const msg = {
      "not-allowed": "Microphone access is blocked. Allow it in Chrome’s site settings.",
      "no-speech": "I didn't hear anything. Tap the mic and try again.",
      "network": "Voice needs an internet connection.",
    }[e.error] || `Voice error: ${e.error}`;
    $("#reply").textContent = msg;
    $("#reply").className = "reply error";
    $("#voiceForm").hidden = false;
  };
  recog.onend = () => {
    recog = null;
    if (finalText.trim()) runCommand(finalText.trim());
    else if (orb.className.includes("listening")) {
      orb.className = "orb idle";
      if (!$("#reply").textContent) $("#reply").textContent = "Tap a suggestion, or close and tap the mic again.";
    }
  };
  try { recog.start(); } catch (e) { /* already started */ }
}

function stopVoice() {
  if (recog) { try { recog.abort(); } catch (e) {} recog = null; }
}

async function runCommand(text) {
  stopVoice();
  $("#voice").hidden = false;
  const orb = $("#orb"), reply = $("#reply");
  $("#heard").textContent = `“${text}”`;
  orb.className = "orb thinking";
  reply.className = "reply";
  reply.textContent = "";
  try {
    const data = await api("/api/command", { text });
    reply.textContent = data.message;
    if (!data.ok) { reply.className = "reply error"; orb.className = "orb idle"; return; }
    tick(20);
    orb.className = "orb idle";
    setTimeout(refresh, 500);
    setTimeout(() => { if (!$("#voice").hidden && !recog) $("#voice").hidden = true; }, 1600);
  } catch (err) {
    reply.textContent = err.message;
    reply.className = "reply error";
    orb.className = "orb idle";
  }
}

function setupVoiceForm() {
  $("#voiceForm").addEventListener("submit", e => {
    e.preventDefault();
    const v = $("#voiceInput").value.trim();
    if (v) { $("#voiceInput").value = ""; runCommand(v); }
  });
  $("#orb").addEventListener("click", startVoice);
}

// ---------- Settings / pairing ----------
function openSettings() {
  closeSheets();
  $("#settings").hidden = false;
  $("#setPin").hidden = true;
  $("#setFind").hidden = false;
  const st = state.status || {};
  const card = $("#setStatus");
  if (st.demo) card.innerHTML = "<b>Demo mode.</b> Buttons are logged by the server, not sent to a TV.";
  else if (st.connected) card.innerHTML = `<b>Connected to ${esc(st.name)}.</b> To switch Apple TVs, search again below.`;
  else if (st.paired) card.innerHTML = `<b>${esc(st.name)}</b> is paired but not connected. ${esc(st.error || "")}`;
  else card.innerHTML = "<b>Let’s connect your Apple TV.</b> This takes about a minute and only happens once.";
  $("#forgetBtn").hidden = !st.paired || st.demo;
}

function esc(s) { return String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]); }

async function scan() {
  const btn = $("#scanBtn"), list = $("#devices");
  const host = $("#ipInput").value.trim();
  btn.disabled = true; btn.textContent = "Searching…";
  list.innerHTML = "";
  try {
    const { devices } = await api("/api/scan", { host: host || null });
    if (!devices.length) {
      list.innerHTML = `<p class="muted">Nothing found. Check the Apple TV is awake, then enter its IP address and search again.</p>`;
    }
    for (const d of devices) {
      const row = document.createElement("button");
      row.className = "device-row";
      row.innerHTML = `<span><b>${esc(d.name)}</b><small>${esc(d.model || "")} · ${esc(d.address)}</small></span><span class="go">Pair</span>`;
      row.addEventListener("click", () => pairStart(d));
      list.appendChild(row);
    }
  } catch (err) {
    list.innerHTML = `<p class="muted">${esc(err.message)}</p>`;
  } finally {
    btn.disabled = false; btn.textContent = "Search";
  }
}

async function pairStart(d) {
  toast(`Connecting to ${d.name}…`);
  try {
    const res = await api("/api/pair/start", { identifier: d.identifier, host: d.address });
    showPairStep(res);
  } catch (err) { toast(err.message, true); }
}

function showPairStep(res) {
  if (res.state === "done") {
    toast(res.message);
    closeSheets();
    refresh();
    return;
  }
  $("#setFind").hidden = true;
  $("#setPin").hidden = false;
  $("#pinTitle").textContent = res.steps > 1 ? `Enter code (${res.step} of ${res.steps})` : "Enter code";
  $("#pinMsg").textContent = res.message;
  const input = $("#pinInput");
  input.value = "";
  setTimeout(() => input.focus(), 50);
}

async function pairPin() {
  const pin = $("#pinInput").value.trim();
  if (!/^\d{4}$/.test(pin)) { toast("Enter the 4-digit code from the TV", true); return; }
  $("#pinOk").disabled = true;
  try {
    showPairStep(await api("/api/pair/pin", { pin }));
  } catch (err) {
    toast(err.message, true);
    $("#setPin").hidden = true;
    $("#setFind").hidden = false;
  } finally { $("#pinOk").disabled = false; }
}

function setupSettings() {
  $("#scanBtn").addEventListener("click", scan);
  $("#ipInput").addEventListener("keydown", e => { if (e.key === "Enter") scan(); });
  $("#pinOk").addEventListener("click", pairPin);
  $("#pinInput").addEventListener("input", e => { if (/^\d{4}$/.test(e.target.value)) pairPin(); });
  $("#pinCancel").addEventListener("click", () => { $("#setPin").hidden = true; $("#setFind").hidden = false; });
  $("#forgetBtn").addEventListener("click", async () => {
    if (!confirm("Forget this Apple TV? You'll need to pair again.")) return;
    await send("/api/forget", {}, "Forgotten");
    openSettings();
  });
}

// ---------- Start ----------
setupButtons();
setupTouchpad();
setupDpad();
setupKeyboard();
setupVoiceForm();
setupSettings();
setMode(state.mode);
loadServices();
startPolling();
if ("serviceWorker" in navigator && window.isSecureContext) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}
