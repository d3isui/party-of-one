// The front door: your adventures, and a way to start a new one.
import { api } from "./api.js";
import { h, clear, ago, confirmBox, toast, put } from "./util.js";

export async function home(root, go, status) {
  const list = await api.get("/api/campaigns");
  const page = h("div", { class: "page" });
  clear(root).append(page);
  put(page, h("div", { class: "home-head" },
    h("div", {}, h("h1", {}, "Pull up a chair."),
      h("p", { class: "lede", style: "margin-top:.6rem" }, "A full table for one: an AI Dungeon Master, companions who play their own characters, and real dice and rules keeping everyone honest.")),
    h("a", { class: "btn primary big", href: "#/new" }, "Start a new adventure")));

  if (status && !status.ready) {
    put(page, h("div", { class: "notice" + (status.connected ? "" : " bad") },
      h("p", {}, h("strong", {}, status.connected ? "Choose a model to run the game. " : "No model server found. "),
        status.connected ? "The server is reachable, but no model is selected yet." : "The Dungeon Master needs a language model running on this machine."),
      h("p", {}, h("a", { href: "#/setup" }, "Open Setup"), " and the game will install and run one for you. To connect your own server, or to try the table with the demo narrator first, use ", h("a", { href: "#/settings" }, "Settings"), ".")));
  } else if (status && status.backend === "demo") {
    put(page, h("div", { class: "notice" }, h("p", {}, h("strong", {}, "Demo narrator is on. "),
      "It follows simple keywords so you can try the dice, sheets and combat. For a real Dungeon Master, ", h("a", { href: "#/settings" }, "connect a model"), ".")));
  }

  if (!list.length) {
    put(page, h("div", { class: "empty" }, h("h2", {}, "No adventures yet"),
      h("p", {}, "Describe the story you want, build a character, and the table is yours."),
      h("a", { class: "btn primary", href: "#/new" }, "Start a new adventure")));
    return;
  }
  const grid = h("div", { class: "dossiers" });
  for (const c of list) {
    const card = h("a", { class: "dossier", href: `#/play/${c.id}` },
      h("span", { class: "when" }, ago(c.updated)),
      h("h3", {}, c.title),
      h("p", {}, c.pitch || "An adventure in progress."),
      h("div", { class: "roster" }, c.party.map((p) => `${p.name.split(" ")[0]}, ${p.class_name} ${p.level}`).join("  /  "),
        c.location ? h("div", {}, "Last seen: ", c.location) : null),
      h("button", { class: "trash", title: "Delete this adventure", "aria-label": `Delete ${c.title}`, onclick: async (e) => {
        e.preventDefault(); e.stopPropagation();
        if (await confirmBox("Delete this adventure?", `“${c.title}” and its whole history will be removed. This can't be undone.`, "Delete")) {
          try { await api.del(`/api/campaigns/${c.id}`); card.remove(); } catch (err) { toast(err.message, true); }
        }
      } }, "Delete"));
    put(grid, card);
  }
  put(page, grid);
}
