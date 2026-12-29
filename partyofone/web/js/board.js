// The battle map: a grid of 5-foot squares over a generated map, with a token for
// everyone in the fight. Drag a token to move it; the distance shows as you go.
import { h, svg } from "./util.js";

const CELL = 64;
const SIDE = { party: "#2f6b57", enemy: "#8a2f2a", neutral: "#6b5a2f" };
const BIG = { large: 1.5, huge: 1.9, gargantuan: 2.3 };

function initials(name) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
}

export function renderBoard(combat, scene, opts = {}) {
  const W = combat.cols * CELL, H = combat.rows * CELL;
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "board", role: "img",
    "aria-label": `Battle map, round ${combat.round}` });
  const defs = svg("defs", {});
  root.append(defs);

  if (scene.map) {
    root.append(svg("image", { href: scene.map, x: 0, y: 0, width: W, height: H, preserveAspectRatio: "xMidYMid slice" }));
    root.append(svg("rect", { x: 0, y: 0, width: W, height: H, fill: "#0b1210", opacity: 0.12 }));
  } else {
    root.append(svg("rect", { x: 0, y: 0, width: W, height: H, fill: "#1b2a25" }));
  }
  let grid = "";
  for (let x = 0; x <= combat.cols; x++) grid += `M${x * CELL} 0V${H}`;
  for (let y = 0; y <= combat.rows; y++) grid += `M0 ${y * CELL}H${W}`;
  root.append(svg("path", { d: grid, stroke: scene.map ? "#ffffff" : "#9db5a6", "stroke-width": 1, opacity: scene.map ? 0.16 : 0.13, fill: "none" }));

  const ruler = svg("g", { visibility: "hidden", "pointer-events": "none" });
  const rulerLine = svg("line", { stroke: "#d2a24c", "stroke-width": 3, "stroke-dasharray": "8 6" });
  const rulerBg = svg("rect", { rx: 6, fill: "#121d19", opacity: 0.9, height: 30 });
  const rulerText = svg("text", { fill: "#d2a24c", "font-size": 20, "font-weight": 700, "text-anchor": "middle", "font-family": "Alegreya Sans, sans-serif" });
  ruler.append(rulerLine, rulerBg, rulerText);

  const toPoint = (ev) => {
    const pt = root.createSVGPoint();
    pt.x = ev.clientX; pt.y = ev.clientY;
    return pt.matrixTransform(root.getScreenCTM().inverse());
  };
  const cellOf = (p) => [Math.max(0, Math.min(combat.cols - 1, Math.floor(p.x / CELL))), Math.max(0, Math.min(combat.rows - 1, Math.floor(p.y / CELL)))];

  // defeated first so the living are drawn on top; the current creature last
  const rows = combat.order.filter((r) => r.pos).slice().sort((a, b) =>
    (a.status !== "ok" ? -1 : 0) - (b.status !== "ok" ? -1 : 0) || (a.id === combat.current ? 1 : 0) - (b.id === combat.current ? 1 : 0));
  for (const r of rows) {
    const out = r.status !== "ok";
    const scale = BIG[r.size] || 1;
    const rad = CELL * 0.43 * scale;
    const cx = r.pos[0] * CELL + CELL / 2, cy = r.pos[1] * CELL + CELL / 2;
    const g = svg("g", { class: "token" + (out ? " out" : "") + (r.id === combat.current ? " now" : ""), transform: `translate(${cx} ${cy})`,
      tabindex: 0, role: "button", "aria-label": `${r.name}, ${out ? "defeated" : r.side}` });
    g.append(svg("title", {}, `${r.name}${out ? " (defeated)" : ""}`));
    if (r.id === combat.current && !out) g.append(svg("circle", { r: rad + 7, fill: "none", stroke: "#d2a24c", "stroke-width": 5 }));
    g.append(svg("circle", { r: rad, fill: SIDE[r.side] || SIDE.neutral, stroke: "#0b1210", "stroke-width": 3 }));
    if (r.portrait) {
      const id = `clip-${r.id}`;
      const clip = svg("clipPath", { id });
      clip.append(svg("circle", { r: rad - 3 }));
      defs.append(clip);
      g.append(svg("image", { href: r.portrait, x: -rad, y: -rad, width: rad * 2, height: rad * 2, "clip-path": `url(#${id})`, preserveAspectRatio: "xMidYMid slice" }));
    } else {
      const t = svg("text", { y: rad * 0.28, "text-anchor": "middle", "font-size": rad * 0.8, "font-weight": 800, fill: "#eef2e6", "font-family": "Alegreya, serif" });
      t.textContent = initials(r.name);
      g.append(t);
    }
    if (out) g.append(svg("path", { d: `M${-rad * 0.6} ${-rad * 0.6}L${rad * 0.6} ${rad * 0.6}M${rad * 0.6} ${-rad * 0.6}L${-rad * 0.6} ${rad * 0.6}`, stroke: "#e98c82", "stroke-width": 6, "stroke-linecap": "round" }));
    if (!out && (r.kind === "pc" || opts.showEnemyHp)) {
      const f = Math.max(0, Math.min(1, r.hp / Math.max(1, r.max_hp)));
      g.append(svg("rect", { x: -rad, y: rad + 5, width: rad * 2, height: 7, rx: 3, fill: "#0b1210", opacity: 0.75 }));
      g.append(svg("rect", { x: -rad, y: rad + 5, width: rad * 2 * f, height: 7, rx: 3, fill: f <= 0.25 ? "#c8423b" : f <= 0.6 ? "#d2a24c" : "#7fc79a" }));
    }
    const label = svg("text", { y: -rad - 9, "text-anchor": "middle", "font-size": 19, "font-weight": 700, fill: "#eef2e6", stroke: "#0b1210", "stroke-width": 4, "paint-order": "stroke", "font-family": "Alegreya Sans, sans-serif" });
    label.textContent = r.kind === "pc" || r.name.length > 14 ? r.name.split(" ")[0] : r.name;
    g.append(label);

    if (!out && opts.onMove && !opts.locked) {
      g.style.cursor = "grab";
      let start = null;
      g.addEventListener("pointerdown", (ev) => {
        ev.preventDefault();
        g.setPointerCapture(ev.pointerId);
        start = { cell: r.pos.slice() };
        g.style.cursor = "grabbing";
        root.append(g, ruler);
      });
      g.addEventListener("pointermove", (ev) => {
        if (!start) return;
        const p = toPoint(ev);
        g.setAttribute("transform", `translate(${p.x} ${p.y})`);
        const [x, y] = cellOf(p);
        const feet = Math.max(Math.abs(x - start.cell[0]), Math.abs(y - start.cell[1])) * 5;
        rulerLine.setAttribute("x1", cx); rulerLine.setAttribute("y1", cy); rulerLine.setAttribute("x2", p.x); rulerLine.setAttribute("y2", p.y);
        rulerText.textContent = `${feet} ft`;
        rulerText.setAttribute("x", p.x); rulerText.setAttribute("y", p.y - rad - 34);
        rulerBg.setAttribute("x", p.x - 38); rulerBg.setAttribute("y", p.y - rad - 56); rulerBg.setAttribute("width", 76);
        ruler.setAttribute("visibility", "visible");
      });
      const drop = (ev) => {
        if (!start) return;
        const [x, y] = cellOf(toPoint(ev));
        const moved = x !== start.cell[0] || y !== start.cell[1];
        start = null;
        g.style.cursor = "grab";
        ruler.setAttribute("visibility", "hidden");
        g.setAttribute("transform", `translate(${(moved ? x : r.pos[0]) * CELL + CELL / 2} ${(moved ? y : r.pos[1]) * CELL + CELL / 2})`);
        if (moved) opts.onMove(r.id, x, y);
      };
      g.addEventListener("pointerup", drop);
      g.addEventListener("pointercancel", drop);
      g.addEventListener("keydown", (ev) => {
        const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[ev.key];
        if (!step) return;
        ev.preventDefault();
        opts.onMove(r.id, Math.max(0, Math.min(combat.cols - 1, r.pos[0] + step[0])), Math.max(0, Math.min(combat.rows - 1, r.pos[1] + step[1])));
      });
    }
    root.append(g);
  }
  root.append(ruler);
  return h("div", { class: "board-wrap" }, root);
}
