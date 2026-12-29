// Router and frame.
import { api } from "./api.js";
import { h, clear, toast } from "./util.js";
import { home } from "./home.js";
import { newAdventure } from "./builder.js";
import { play } from "./play.js";
import { settings } from "./settings.js";
import { setup } from "./setup.js";
import { logs } from "./logs.js";

const app = document.getElementById("app");
const pill = h("a", { class: "model-pill", href: "#/settings", title: "Model settings" }, "…");
const title = h("span", { class: "title" });
const extraSlot = h("span", { style: "display:contents" });
const bar = h("header", { class: "topbar" },
  h("a", { class: "wordmark", href: "#/" }, "Party ", h("em", {}, "of"), " One"), title, h("span", { class: "spacer" }), extraSlot, pill,
  h("a", { class: "btn quiet small", href: "#/setup" }, "Setup"),
  h("a", { class: "btn quiet small", href: "#/settings" }, "Settings"),
  h("a", { class: "btn quiet small", href: "#/logs", title: "What's running under the hood, and what it has been doing" }, "Logs"));
const main = h("main", {});
app.append(bar, main);

let status = null;
let leave = null;

async function refreshStatus() {
  try {
    status = await api.get("/api/status");
    pill.className = "model-pill " + (status.backend === "demo" ? "demo" : status.ready ? "ok" : "bad");
    pill.textContent = status.backend === "demo" ? "Demo narrator" : status.ready ? (status.label || status.model) : status.connected ? "Choose a model" : "No model server";
    pill.href = status.ready || status.backend === "demo" ? "#/settings" : "#/setup";
    pill.title = "";
    const g = status.gpu;
    if (status.ready && g && g.known && g.loaded) {       // say where the model is actually running
      pill.textContent += g.ok ? " on GPU" : g.percent ? ` ${g.percent}% on GPU` : " on CPU";
      pill.title = g.ok ? `On the graphics card (${g.percent}%)` : g.detail;
      if (!g.ok) { pill.className = "model-pill bad"; pill.href = "#/setup"; }
    }
  } catch { pill.className = "model-pill bad"; pill.textContent = "Offline"; }
  return status;
}

const go = (hash) => { if (location.hash === hash) route(); else location.hash = hash; };

async function route() {
  if (leave) { try { leave(); } catch { /* ignore */ } leave = null; }
  const [, page, arg] = (location.hash || "#/").split("/");
  title.textContent = "";
  document.body.classList.toggle("playing", page === "play" && !!arg);
  clear(extraSlot);
  clear(main);
  window.scrollTo(0, 0);
  try {
    if (page === "new") await newAdventure(main, go);
    else if (page === "play" && arg) leave = await play(main, arg, { go, setTitle: (t) => { title.textContent = t; document.title = t ? `${t} — Party of One` : "Party of One"; }, slot: extraSlot, getStatus: () => status, refreshStatus });
    else if (page === "settings") leave = await settings(main, go, refreshStatus);
    else if (page === "setup") { document.title = "Setup — Party of One"; leave = await setup(main, go, refreshStatus); }
    else if (page === "logs") { document.title = "Logs — Party of One"; leave = await logs(main); }
    else { document.title = "Party of One"; await home(main, go, status || await refreshStatus()); }
  } catch (e) {
    console.error(e);
    clear(main).append(h("div", { class: "page narrow" }, h("div", { class: "notice bad" }, h("p", {}, h("strong", {}, "That didn't load. "), e.message),
      h("p", {}, h("a", { href: "#/" }, "Back to your adventures")))));
  }
}

window.addEventListener("hashchange", route);
window.addEventListener("unhandledrejection", (e) => { if (e.reason && e.reason.name !== "AbortError") toast(e.reason.message || String(e.reason), true); });
refreshStatus().then((st) => {
  // first time here: nothing is chosen yet, so start at Setup
  if (st && st.backend !== "demo" && !st.model && (!location.hash || location.hash === "#/")) location.hash = "#/setup";
  route();
});
setInterval(refreshStatus, 30000);
