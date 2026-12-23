"use strict";

const byId = (id) => document.getElementById(id);
const url = new URL("/ws", location.href);
url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
const device = byId("device");
const held = byId("held");
const recent = byId("recent");
const docs = byId("docs");
const lights = new Map();
const flashes = new Map();

for (const node of document.querySelectorAll("[data-key]")) {
  const name = node.dataset.key;
  if (!lights.has(name)) lights.set(name, []);
  lights.get(name).push(node);
}

function text(node, value) {
  if (node.textContent !== value) node.textContent = value;
}

function status(id, live, label) {
  const node = byId(id);
  node.classList.toggle("live", live);
  text(node.querySelector("span"), label);
}

function highlight(keys, pressed) {
  for (const [name, nodes] of lights) {
    for (const node of nodes) node.classList.toggle("on", keys.includes(name));
    if (!pressed.includes(name)) continue;
    for (const node of nodes) node.classList.add("flash");
    clearTimeout(flashes.get(name));
    flashes.set(name, setTimeout(() => {
      for (const node of nodes) node.classList.remove("flash");
      flashes.delete(name);
    }, 210));
  }
}

let latest = null;
let recentTimer;
let lastPress = "";
const label = (name) => name.replace("_", " ");
function render(frame) {
  latest = frame;
  const online = Boolean(frame?.online);
  const keys = online ? frame.held : [];
  const pressed = online && frame.type === "change" ? frame.pressed : [];
  const connected = Boolean(frame?.receiver);
  device.classList.toggle("online", online);
  status("connection", online, online ? "Live" : frame ? "Deck offline" : "Reconnecting");
  status("receiver", connected, connected ? "Strix connected" : frame ? "Strix offline" : "Strix unknown");
  if (!online || frame.type === "snapshot") {
    clearTimeout(recentTimer);
    lastPress = "";
    for (const timer of flashes.values()) clearTimeout(timer);
    flashes.clear();
    for (const node of document.querySelectorAll(".flash")) node.classList.remove("flash");
  }
  highlight(keys, pressed);
  if (pressed.length) {
    clearTimeout(recentTimer);
    lastPress = pressed.length > 3 ? pressed.length + " keys" : pressed.map(label).join(" + ");
    recentTimer = setTimeout(() => {
      lastPress = "";
      if (latest?.online && !latest.held.length) text(recent, "Waiting for input");
    }, 6000);
  }
  const names = keys.map(label).join(" + ");
  held.classList.toggle("active", keys.length > 0);
  held.classList.toggle("multiple", names.length > 9);
  held.classList.toggle("many", names.length > 22);
  held.classList.toggle("all", names.length > 65);
  if (online) {
    text(held, names || "No keys pressed");
    const count = keys.length === 1 ? "1 key held" : keys.length + " keys held";
    text(recent, keys.length ? count : lastPress ? "Last · " + lastPress : "Waiting for input");
  } else {
    text(held, frame ? "Deck offline" : "Reconnecting");
    text(recent, frame ? "Waiting for controller" : "Waiting for Bazzite");
  }
  if (docs.open) showFrame();
}

let socket;
let retry;
let watchdog;
let delay = 250;
function connect() {
  clearTimeout(retry);
  const ws = new WebSocket(url);
  socket = ws;
  const timeout = () => {
    clearTimeout(watchdog);
    watchdog = setTimeout(() => {
      if (socket !== ws) return;
      render(null);
      ws.close();
      connect();
    }, 5000);
  };
  timeout();
  ws.onmessage = (message) => {
    if (socket !== ws) return;
    try {
      const frame = JSON.parse(message.data);
      if (frame.v !== 1 || !Array.isArray(frame.held) || !Array.isArray(frame.pressed)
          || !frame.held.every((k) => lights.has(k))) throw new Error("Invalid button frame");
      render(frame);
      delay = 250;
      timeout();
    } catch {
      ws.close();
    }
  };
  ws.onclose = () => {
    if (socket !== ws) return;
    clearTimeout(watchdog);
    render(null);
    retry = setTimeout(connect, delay + Math.random() * 200);
    delay = Math.min(delay * 2, 8000);
  };
}
window.addEventListener("pagehide", () => {
  clearTimeout(watchdog);
  clearTimeout(retry);
  socket?.close();
  socket = null;
});
window.addEventListener("pageshow", () => { if (!socket) connect(); });

function selectSide(side) {
  if (device.dataset.side === side || device.classList.contains("flipping")) return;
  const setSide = () => {
    device.dataset.side = side;
    byId("show-front").setAttribute("aria-pressed", String(side === "front"));
    byId("show-back").setAttribute("aria-pressed", String(side === "back"));
  };
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return setSide();
  device.classList.add("flipping");
  setTimeout(setSide, 180);
  setTimeout(() => device.classList.remove("flipping"), 370);
}
byId("show-front").onclick = () => selectSide("front");
byId("show-back").onclick = () => selectSide("back");

const expand = byId("expand");
if (document.fullscreenEnabled) {
  expand.hidden = false;
  expand.onclick = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {
      expand.hidden = true;
    }
  };
  document.addEventListener("fullscreenchange", () => {
    const active = Boolean(document.fullscreenElement);
    expand.setAttribute("aria-pressed", String(active));
    expand.title = active ? "Exit fullscreen" : "Enter fullscreen";
    expand.setAttribute("aria-label", expand.title);
  });
}

function showFrame() {
  text(byId("frame"), latest ? JSON.stringify(latest, null, 2) : "Waiting for the feed");
}
byId("api").onclick = () => {
  showFrame();
  docs.showModal();
};
byId("close").onclick = () => docs.close();
docs.onclick = (e) => {
  if (e.target === docs) {
    const r = docs.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) docs.close();
  }
};
text(byId("socket-url"), url.href);
byId("copy").onclick = async () => {
  let success = false;
  try {
    await navigator.clipboard.writeText(url.href);
    success = true;
  } catch {
    // LAN HTTP typically lacks the secure-context clipboard API.
    getSelection().selectAllChildren(byId("socket-url"));
    success = document.execCommand("copy");
    if (success) getSelection().removeAllRanges();
  }
  text(byId("copy"), success ? "Copied" : "Selected");
  setTimeout(() => text(byId("copy"), "Copy"), 1800);
};
