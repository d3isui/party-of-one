// Sound for the table: the ambience of a place, music for the mood, and short effects for what
// the dice decide. All of it is made here with Web Audio, so it needs no files and never loops
// audibly; where the player has put files of their own in the sounds folder, those play instead.
//
// Everything is scheduled a couple of seconds ahead of the clock (so a busy or hidden tab doesn't
// stutter), and the same code can render to a buffer without a sound card, which is how it is tested.

const rnd = (a, b) => a + Math.random() * (b - a);
const pick = (xs) => xs[Math.floor(Math.random() * xs.length)];
const hz = (midi) => 440 * 2 ** ((midi - 69) / 12);
const kept = new WeakMap();
const store = (ctx) => { if (!kept.has(ctx)) kept.set(ctx, {}); return kept.get(ctx); };

// Five seconds of noise, made so that its end runs into its beginning without a click.
function noiseBuffer(ctx, color) {
  const c = store(ctx);
  if (c[color]) return c[color];
  const n = Math.floor(ctx.sampleRate * 5), lap = 4096, buf = ctx.createBuffer(2, n, ctx.sampleRate);
  for (let ch = 0; ch < 2; ch++) {
    const x = new Float32Array(n + lap);
    let b0 = 0, b1 = 0, b2 = 0, last = 0;
    for (let i = 0; i < x.length; i++) {
      const w = Math.random() * 2 - 1;
      if (color === "white") x[i] = w * 0.5;
      else if (color === "pink") {
        b0 = 0.99765 * b0 + w * 0.0990460; b1 = 0.96300 * b1 + w * 0.2965164; b2 = 0.57000 * b2 + w * 1.0526913;
        x[i] = (b0 + b1 + b2 + w * 0.1848) * 0.12;
      } else { last = (last + 0.02 * w) / 1.02; x[i] = last * 3.2; }
    }
    const d = buf.getChannelData(ch);
    for (let i = 0; i < n; i++) d[i] = i < lap ? x[i] * (i / lap) + x[n + i] * (1 - i / lap) : x[i];
  }
  return (c[color] = buf);
}

// The echo of a room: noise dying away.
function impulse(ctx, seconds) {
  const c = store(ctx), key = `ir${seconds}`;
  if (c[key]) return c[key];
  const n = Math.floor(ctx.sampleRate * seconds), buf = ctx.createBuffer(2, n, ctx.sampleRate);
  for (let ch = 0; ch < 2; ch++) {
    const d = buf.getChannelData(ch);
    for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / n) ** 3.2;
  }
  return (c[key] = buf);
}

function ramp(gain, to, seconds, ctx) {
  const now = ctx.currentTime;
  gain.cancelScheduledValues(now);
  gain.setValueAtTime(gain.value, now);
  gain.linearRampToValueAtTime(to, now + seconds);
}

// ---- two building blocks, each with its own rise and fall: a pitched tone, and a burst of filtered noise
function shape(g, t, gain, attack, dur, release) {
  const peak = Math.max(gain, 0.0002);
  g.gain.setValueAtTime(0.0001, t);
  if (release) {
    g.gain.linearRampToValueAtTime(peak, t + attack);
    g.gain.setValueAtTime(peak, Math.max(t + attack, t + dur - release));
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  } else {
    g.gain.exponentialRampToValueAtTime(peak, t + attack);
    g.gain.exponentialRampToValueAtTime(0.0001, t + Math.max(dur, attack + 0.01));
  }
}
function send(ctx, node, dest, pan) {
  if (pan && ctx.createStereoPanner) { const p = ctx.createStereoPanner(); p.pan.value = pan; node.connect(p); p.connect(dest); } else node.connect(dest);
}
function tone(ctx, dest, t, o) {
  const { f = 440, f2 = 0, dur = 0.2, gain = 0.2, type = "sine", attack = 0.005, release = 0, pan = 0, detune = 0, vib = 0, cut = 0 } = o;
  const osc = ctx.createOscillator(), g = ctx.createGain();
  osc.type = type; osc.frequency.setValueAtTime(f, t); osc.detune.value = detune;
  if (f2) osc.frequency.exponentialRampToValueAtTime(f2, t + dur);
  if (vib) {
    const l = ctx.createOscillator(), lg = ctx.createGain();
    l.frequency.value = 5.2; lg.gain.setValueAtTime(0, t); lg.gain.linearRampToValueAtTime(f * vib, t + Math.min(0.4, dur / 2));
    l.connect(lg); lg.connect(osc.frequency); l.start(t); l.stop(t + dur + 0.1);
  }
  shape(g, t, gain, attack, dur, release);
  let last = osc;
  if (cut) { const lp = ctx.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.value = cut; osc.connect(lp); last = lp; }
  last.connect(g); send(ctx, g, dest, pan);
  osc.start(t); osc.stop(t + dur + 0.1);
}
function burst(ctx, dest, t, o) {
  const { color = "white", type = "bandpass", f = 2000, f2 = 0, q = 1, dur = 0.1, gain = 0.2, attack = 0.002, release = 0, pan = 0 } = o;
  const src = ctx.createBufferSource(), flt = ctx.createBiquadFilter(), g = ctx.createGain();
  src.buffer = noiseBuffer(ctx, color); src.loop = true;
  flt.type = type; flt.frequency.setValueAtTime(f, t); flt.Q.value = q;
  if (f2) flt.frequency.exponentialRampToValueAtTime(f2, t + dur);
  shape(g, t, gain, attack, dur, release);
  src.connect(flt); flt.connect(g); send(ctx, g, dest, pan);
  src.start(t, rnd(0, 4)); src.stop(t + dur + 0.1);
}

// ---- a layer of sound: steady beds that run for as long as it lasts, and streams of events scheduled ahead
class Layer {
  constructor(ctx, dest, t0, { level = 1, tail = 2.4, room = 0.2 } = {}) {
    this.ctx = ctx; this.t0 = t0; this.streams = []; this.running = [];
    this.out = ctx.createGain(); this.out.connect(dest);
    const trim = ctx.createGain(); trim.gain.value = level; trim.connect(this.out);
    const rev = ctx.createConvolver(); rev.buffer = impulse(ctx, tail); rev.connect(trim);
    this.dry = ctx.createGain(); this.dry.connect(trim);
    const share = ctx.createGain(); share.gain.value = room; this.dry.connect(share); share.connect(rev);
    this.wet = ctx.createGain(); this.wet.connect(rev);          // for sounds that are far off, or in a big space
    const near = ctx.createGain(); near.gain.value = 0.5; this.wet.connect(near); near.connect(trim);
  }
  bed({ color = "pink", type = "bandpass", freq = 1000, q = 0.7, gain = 0.2, swell = null, sweep = null, to = this.dry }) {
    const { ctx, t0 } = this, src = ctx.createBufferSource(), flt = ctx.createBiquadFilter(), g = ctx.createGain();
    src.buffer = noiseBuffer(ctx, color); src.loop = true;
    flt.type = type; flt.frequency.value = freq; flt.Q.value = q; g.gain.value = gain;
    src.connect(flt); flt.connect(g); g.connect(to);
    src.start(t0, rnd(0, 4)); this.running.push(src);
    if (swell) this.wobble(g.gain, swell.rate, swell.depth * gain);
    if (sweep) this.wobble(flt.frequency, sweep.rate, sweep.depth);
  }
  hum({ f = 60, type = "sine", gain = 0.1, swell = null, to = this.dry }) {
    const { ctx, t0 } = this, osc = ctx.createOscillator(), g = ctx.createGain();
    osc.type = type; osc.frequency.value = f; g.gain.value = gain; osc.connect(g); g.connect(to);
    osc.start(t0); this.running.push(osc);
    if (swell) this.wobble(g.gain, swell.rate, swell.depth * gain);
  }
  wobble(param, rate, depth) {
    const l = this.ctx.createOscillator(), lg = this.ctx.createGain();
    l.frequency.value = rate * rnd(0.85, 1.15); lg.gain.value = depth; l.connect(lg); lg.connect(param);
    l.start(this.t0); this.running.push(l);
  }
  every(min, max, fn, first) { this.streams.push({ min, max, fn, next: this.t0 + (first === undefined ? rnd(0, max) : first) }); }
  schedule(to) {
    for (const s of this.streams) while (s.next < to) { s.fn(Math.max(s.next, this.ctx.currentTime), this); s.next += rnd(s.min, s.max); }
  }
  fade(to, seconds) { ramp(this.out.gain, to, seconds, this.ctx); }
  end(seconds = 2.5) {
    this.fade(0, seconds); this.streams = [];
    const at = this.ctx.currentTime + seconds + 0.2;
    for (const n of this.running) { try { n.stop(at); } catch { /* already stopped */ } }
    setTimeout(() => { try { this.out.disconnect(); } catch { /* gone */ } }, (seconds + 3) * 1000);
  }
}

// ---- things that make up a place
const side = () => rnd(-0.8, 0.8);
function fire(L, amt = 1) {
  L.bed({ color: "brown", type: "lowpass", freq: 260, gain: 0.5 * amt, swell: { rate: 0.4, depth: 0.35 } });
  L.every(0.03, 0.42, (t) => burst(L.ctx, L.dry, t, { f: rnd(1400, 5200), q: 2.5, dur: rnd(0.008, 0.035), gain: rnd(0.05, 0.3) * amt, pan: rnd(-0.3, 0.3) }));
  L.every(2, 7, (t) => { for (let i = 0; i < 4; i++) burst(L.ctx, L.dry, t + i * rnd(0.03, 0.09), { f: rnd(900, 2600), q: 1.5, dur: 0.05, gain: 0.3 * amt }); });
}
function wind(L, amt = 1) {
  L.bed({ color: "pink", freq: 520, q: 1.1, gain: 0.5 * amt, swell: { rate: 0.11, depth: 0.55 }, sweep: { rate: 0.07, depth: 260 } });
  L.every(7, 22, (t) => burst(L.ctx, L.dry, t, { color: "pink", f: rnd(260, 420), f2: rnd(700, 1100), q: 1.4, dur: rnd(4, 7), attack: 2, gain: 0.5 * amt, pan: side() }));
}
function leaves(L, amt = 1) {
  L.bed({ color: "pink", type: "highpass", freq: 2600, q: 0.5, gain: 0.16 * amt, swell: { rate: 0.13, depth: 0.7 } });
  L.bed({ color: "pink", freq: 700, q: 0.6, gain: 0.14 * amt, swell: { rate: 0.09, depth: 0.5 } });
}
function birds(L, amt = 1, gap = 1) {
  const call = (t) => {
    const pan = side(), base = rnd(2100, 4300), kind = pick(["chirp", "chirp", "whistle", "trill"]), g = rnd(0.05, 0.12) * amt;
    if (kind === "chirp") for (let i = 0, n = pick([2, 3, 3, 5]); i < n; i++) tone(L.ctx, L.wet, t + i * 0.13, { f: base, f2: base * rnd(1.25, 1.6), dur: 0.075, gain: g, pan });
    else if (kind === "whistle") { tone(L.ctx, L.wet, t, { f: base * 0.7, f2: base * 0.55, dur: 0.38, gain: g, attack: 0.03, pan }); tone(L.ctx, L.wet, t + 0.5, { f: base * 0.62, f2: base * 0.8, dur: 0.3, gain: g, attack: 0.03, pan }); }
    else for (let i = 0, n = pick([8, 11, 14]); i < n; i++) tone(L.ctx, L.wet, t + i * 0.055, { f: i % 2 ? base : base * 1.18, dur: 0.045, gain: g * 0.8, pan });
  };
  L.every(1.2 * gap, 6.5 * gap, call); L.every(2.5 * gap, 9 * gap, call);
}
function crickets(L, amt = 1) {
  for (const [f, step, pan] of [[4300, 0.62, -0.6], [4750, 0.71, 0.5], [3950, 0.55, 0.1]]) {
    L.every(step, step * 1.04, (t) => { if (Math.random() < 0.85) for (let k = 0; k < 3; k++) tone(L.ctx, L.dry, t + k * 0.034, { f, dur: 0.024, gain: 0.035 * amt, pan }); });
  }
  L.bed({ color: "white", type: "bandpass", freq: 6200, q: 3, gain: 0.02 * amt });
}
function owl(L) {
  L.every(18, 46, (t) => { const pan = side(); for (const [dt, d] of [[0, 0.3], [0.5, 0.18], [0.75, 0.5]]) tone(L.ctx, L.wet, t + dt, { f: 345, f2: 320, dur: d, gain: 0.11, attack: 0.04, pan }); });
}
function frogs(L) {
  for (const f of [96, 128, 152]) L.every(1.8, 7, (t) => { const pan = side(); for (let k = 0; k < pick([2, 3, 4]); k++) tone(L.ctx, L.wet, t + k * 0.16, { type: "sawtooth", f, f2: f * 0.92, dur: 0.11, gain: 0.07, cut: 650, pan }); });
}
function drips(L, gap = 1) {
  L.every(1.4 * gap, 6.5 * gap, (t) => {
    const f = rnd(900, 1900), pan = side();
    tone(L.ctx, L.wet, t, { f, f2: f * 0.62, dur: rnd(0.06, 0.11), gain: 0.22, pan });
    if (Math.random() < 0.3) tone(L.ctx, L.wet, t + rnd(0.12, 0.3), { f: f * 1.2, f2: f * 0.8, dur: 0.07, gain: 0.12, pan });
  });
}
function waves(L, amt = 1) {
  L.bed({ color: "brown", type: "lowpass", freq: 420, gain: 0.34 * amt, swell: { rate: 0.08, depth: 0.4 } });
  L.every(6.5, 10.5, (t) => {
    const pan = rnd(-0.4, 0.4);
    burst(L.ctx, L.dry, t, { color: "pink", type: "lowpass", f: 600, f2: 1700, q: 0.4, dur: rnd(6, 8), attack: 2.8, gain: 0.75 * amt, pan });
    burst(L.ctx, L.dry, t + 2.6, { color: "white", type: "highpass", f: 3200, dur: 4.6, attack: 1.2, gain: 0.1 * amt, pan });
  }, 0.2);
}
function water(L, amt = 1) {
  L.bed({ color: "pink", freq: 1300, q: 0.5, gain: 0.34 * amt, swell: { rate: 0.5, depth: 0.2 } });
  L.bed({ color: "white", type: "highpass", freq: 3600, gain: 0.05 * amt });
  L.every(0.04, 0.24, (t) => { const f = rnd(420, 1500); tone(L.ctx, L.dry, t, { f, f2: f * rnd(1.3, 1.8), dur: rnd(0.03, 0.08), gain: rnd(0.03, 0.08) * amt, pan: side() }); });
}
function rain(L, amt = 1) {
  L.bed({ color: "white", type: "highpass", freq: 1900, q: 0.4, gain: 0.26 * amt });
  L.bed({ color: "pink", freq: 520, q: 0.5, gain: 0.2 * amt, swell: { rate: 0.1, depth: 0.25 } });
  L.every(0.02, 0.13 / amt, (t) => burst(L.ctx, L.dry, t, { f: rnd(2400, 7200), q: 3, dur: rnd(0.008, 0.02), gain: rnd(0.06, 0.2), pan: side() }));
}
function thunder(L) {
  L.every(16, 44, (t) => {
    const pan = rnd(-0.5, 0.5);
    if (Math.random() < 0.5) burst(L.ctx, L.wet, t, { f: 1900, q: 0.6, dur: 0.3, gain: 0.3, pan });
    burst(L.ctx, L.wet, t + 0.12, { color: "brown", type: "lowpass", f: 150, f2: 55, dur: rnd(5, 9), attack: 0.2, gain: 1.6, pan });
  }, rnd(3, 9));
}
// A room full of people talking: a handful of voices, each a buzz shaped by a mouth-like filter and broken into syllables.
// A room of people talking, heard as a blur. Each "voice" is breath-noise shaped by two mouth resonances
// that rises and falls in soft syllables, a phrase at a time. Nothing in it has a pitch or a sharp start:
// the first version was a run of short buzzes through a narrow filter, and that is also how you make the
// sound of someone slapping the end of a pipe.
function murmur(L, amt = 1, voices = 6) {
  const ctx = L.ctx;
  for (let v = 0; v < voices; v++) {
    const src = ctx.createBufferSource(), g = ctx.createGain(), upper = ctx.createGain();
    const low = ctx.createBiquadFilter(), high = ctx.createBiquadFilter(), soft = ctx.createBiquadFilter();
    const deep = Math.random() < 0.55;                       // a lower or a higher speaker
    src.buffer = noiseBuffer(ctx, "pink"); src.loop = true;
    low.type = "bandpass"; low.frequency.value = deep ? rnd(360, 540) : rnd(520, 760); low.Q.value = 1.1;
    high.type = "bandpass"; high.frequency.value = deep ? rnd(1000, 1400) : rnd(1300, 1900); high.Q.value = 1.3;
    upper.gain.value = 0.35; soft.type = "lowpass"; soft.frequency.value = 2200; g.gain.value = 0;
    src.connect(low); src.connect(high); low.connect(g); high.connect(upper); upper.connect(g); g.connect(soft);
    send(ctx, soft, L.wet, side());                          // across the room, not at your elbow
    src.start(L.t0, rnd(0, 4)); L.running.push(src);
    L.wobble(low.frequency, rnd(0.25, 0.6), 80);             // the mouth keeps moving
    L.every(1.6, 6, (t) => {
      let at = t;
      const loud = rnd(0.5, 1) * amt * MURMUR;
      for (let i = 0, n = pick([4, 5, 7, 9, 12]); i < n; i++) {
        const d = rnd(0.14, 0.3), top = loud * rnd(0.55, 1);
        g.gain.setTargetAtTime(top, at, 0.035);              // each syllable swells over a tenth of a second…
        g.gain.setTargetAtTime(top * 0.2, at + d * 0.55, 0.05);   // …and sinks, never to nothing
        at += d;
      }
      g.gain.setTargetAtTime(0, at, 0.12);                   // the phrase trails off
    }, rnd(0, 2.5));
  }
  L.bed({ color: "pink", freq: 650, q: 0.8, gain: 0.09 * amt, swell: { rate: 0.2, depth: 0.5 } });
}
const MURMUR = 0.6;
function clinks(L) {
  L.every(4, 13, (t) => { const f = rnd(2200, 3600), pan = side(); tone(L.ctx, L.wet, t, { f, dur: 0.25, gain: 0.05, pan }); tone(L.ctx, L.wet, t + 0.005, { f: f * 1.51, dur: 0.18, gain: 0.03, pan }); });
  // a mug set down: dull and far off, not a knock
  L.every(10, 28, (t) => burst(L.ctx, L.wet, t, { color: "brown", type: "lowpass", f: 170, dur: 0.16, gain: 0.2, attack: 0.012, pan: side() }));
}
function creaks(L, gap = 1, gain = 0.035) {
  L.every(9 * gap, 30 * gap, (t) => tone(L.ctx, L.wet, t, { type: "sawtooth", f: rnd(170, 250), f2: rnd(110, 160), dur: rnd(0.35, 0.8), gain, attack: 0.08, cut: 900, pan: side() }));
}
function bell(L) {
  L.every(35, 80, (t) => { for (let k = 0; k < pick([1, 2, 3]); k++) for (const [m, g, d] of [[1, 0.05, 4.5], [2.0, 0.025, 3.2], [2.76, 0.02, 2.4], [5.4, 0.008, 1.2]]) tone(L.ctx, L.wet, t + k * 1.9, { f: 392 * m, dur: d, gain: g, pan: 0.4 }); }, rnd(5, 20));
}
function hooves(L) {
  L.every(14, 40, (t) => { const from = pick([-1, 1]), n = pick([8, 10, 14]); for (let i = 0; i < n; i++) burst(L.ctx, L.dry, t + i * 0.27 + (i % 2) * 0.05, { f: rnd(700, 1300), q: 2, dur: 0.04, gain: 0.1 * Math.sin(Math.PI * (i + 0.5) / n), pan: from * (1 - 2 * i / n) * 0.8 }); });
}
function whispers(L) {
  L.every(4, 13, (t) => burst(L.ctx, L.wet, t, { color: "pink", f: rnd(1200, 2700), q: 5, dur: rnd(2, 4.2), attack: 1.2, gain: 0.3, pan: side() }));
  L.every(22, 60, (t) => burst(L.ctx, L.wet, t, { color: "brown", type: "lowpass", f: 150, dur: 0.5, gain: 0.9, pan: side() }));
  L.every(18, 50, (t) => { const f = pick([1318, 1480, 1760]); tone(L.ctx, L.wet, t, { f, dur: 3.5, gain: 0.02, pan: side() }); tone(L.ctx, L.wet, t, { f: f * 1.498, dur: 2.5, gain: 0.012 }); });
}

// How loud each recipe comes out is evened up with `level` (measured by rendering them), so that
// moving from a cave to a tavern changes the sound and not the volume.
const PLACES = {
  tavern: { level: 1.25, room: 0.25, make(L) { L.bed({ color: "brown", type: "lowpass", freq: 300, gain: 0.3 }); fire(L, 0.45); murmur(L, 1, 7); clinks(L); } },
  town: { level: 4.0, room: 0.12, make(L, o) { wind(L, 0.25); if (o.night) { crickets(L, 0.7); murmur(L, 0.35, 2); } else { murmur(L, 0.7, 5); birds(L, 0.6, 2.2); hooves(L); } bell(L); } },
  forest: { level: 3.0, room: 0.3, make(L, o) { leaves(L, 1); wind(L, 0.25); if (o.night) { crickets(L, 1); owl(L); } else birds(L, 1, 1); } },
  plains: { level: 2.7, room: 0.1, make(L, o) { wind(L, 0.75); if (o.night) crickets(L, 0.9); else birds(L, 0.5, 2.5); } },
  mountain: { level: 1.3, room: 0.35, tail: 3.5, make(L) { wind(L, 1.5); L.bed({ color: "white", type: "highpass", freq: 4200, gain: 0.03, swell: { rate: 0.1, depth: 0.8 } }); } },
  swamp: { level: 6.0, room: 0.3, make(L) { frogs(L); crickets(L, 0.7); L.bed({ color: "pink", freq: 420, q: 0.6, gain: 0.12 }); L.every(0.6, 3.5, (t) => { const f = rnd(180, 420); tone(L.ctx, L.dry, t, { f, f2: f * 1.7, dur: 0.07, gain: 0.07, pan: side() }); }); } },
  sea: { level: 1.15, room: 0.1, make(L) { waves(L, 1); wind(L, 0.3); } },
  river: { level: 2.3, room: 0.15, make(L, o) { water(L, 1); if (o.night) crickets(L, 0.5); else birds(L, 0.45, 2.5); } },
  ship: { level: 1.4, room: 0.15, make(L) { waves(L, 0.8); wind(L, 0.35); creaks(L, 0.3, 0.07); } },
  cave: { level: 2.4, room: 0.5, tail: 4.5, make(L) { L.bed({ color: "brown", type: "lowpass", freq: 130, gain: 0.2, swell: { rate: 0.06, depth: 0.4 } }); L.bed({ color: "pink", freq: 260, q: 3, gain: 0.1, sweep: { rate: 0.05, depth: 80 } }); drips(L, 1); } },
  crypt: { level: 1.6, room: 0.5, tail: 4.5, make(L) { L.hum({ f: 55, gain: 0.035, swell: { rate: 0.05, depth: 0.5 } }); L.hum({ f: 110.6, gain: 0.02 }); L.hum({ f: 57.3, gain: 0.03 }); L.bed({ color: "brown", type: "lowpass", freq: 110, gain: 0.14 }); whispers(L); drips(L, 3); } },
  camp: { level: 1.0, room: 0.1, make(L, o) { fire(L, 1); wind(L, 0.2); if (o.night !== false) crickets(L, 0.6); } },
  indoors: { level: 1.15, room: 0.3, make(L) { L.bed({ color: "brown", type: "lowpass", freq: 210, gain: 0.26, swell: { rate: 0.05, depth: 0.3 } }); fire(L, 0.16); creaks(L, 1); } },
};
const WEATHER = {
  rain: { level: 0.9, make(L) { rain(L, 1); } },
  storm: { level: 0.75, tail: 4, make(L) { rain(L, 1.6); wind(L, 0.9); thunder(L); } },
  wind: { level: 1.6, make(L) { wind(L, 1.1); } },
  snow: { level: 2.3, make(L) { wind(L, 0.5); L.bed({ color: "white", type: "highpass", freq: 5200, gain: 0.02, swell: { rate: 0.07, depth: 0.7 } }); } },
};
// Heard from indoors, weather is duller and quieter.
const MUFFLED = new Set(["tavern", "cave", "crypt", "indoors"]);

function layer(ctx, dest, t0, recipe, opts, gain = 1) {
  const L = new Layer(ctx, dest, t0, { level: recipe.level * gain, tail: recipe.tail || 2.4, room: recipe.room === undefined ? 0.2 : recipe.room });
  recipe.make(L, opts);
  return L;
}
function ambience(ctx, dest, t0, want) {
  const parts = [];
  if (PLACES[want.ambience]) parts.push(layer(ctx, dest, t0, PLACES[want.ambience], want));
  if (WEATHER[want.weather]) {
    if (MUFFLED.has(want.ambience)) {
      const dull = ctx.createBiquadFilter(); dull.type = "lowpass"; dull.frequency.value = 900; dull.connect(dest);
      parts.push(layer(ctx, dull, t0, WEATHER[want.weather], want, 0.6));
    } else parts.push(layer(ctx, dest, t0, WEATHER[want.weather], want));
  }
  return parts;
}

// ---- music: a small band that makes up its part as it goes, bar by bar, within a mood's key, pace and habits
const SCALES = { dorian: [0, 2, 3, 5, 7, 9, 10], mixolydian: [0, 2, 4, 5, 7, 9, 10], lydian: [0, 2, 4, 6, 7, 9, 11],
  phrygian: [0, 1, 3, 5, 7, 8, 10], aeolian: [0, 2, 3, 5, 7, 8, 10], whole: [0, 2, 4, 6, 8, 10, 12] };
const MOODS = {
  calm: { level: 1.25, bpm: 66, root: 50, scale: "dorian", chords: [0, 3, 0, 6, 0, 3, 4, 0], pad: 0.05, bass: 0.16, pluck: { p: 0.42, steps: 8, gain: 0.14 }, lead: { p: 0.3, gain: 0.1, voice: "flute" } },
  merry: { level: 1.05, bpm: 112, root: 55, scale: "mixolydian", chords: [0, 0, 3, 0, 6, 3, 0, 0], bass: 0.2, strum: 0.11, pluck: { p: 0.3, steps: 8, gain: 0.1 }, lead: { p: 0.75, gain: 0.13, voice: "flute", quick: true }, drums: "dance" },
  wonder: { level: 1.55, bpm: 58, root: 53, scale: "lydian", chords: [0, 1, 0, 4], pad: 0.065, bass: 0.12, harp: 0.11, bells: 0.5 },
  tense: { level: 1.7, bpm: 70, root: 40, scale: "phrygian", chords: [0, 1, 0, 0, 5, 1, 0, 0], drone: 0.07, cluster: 0.05, pluck: { p: 0.1, steps: 8, gain: 0.1, high: true }, drums: "heart" },
  eerie: { level: 2.0, bpm: 48, root: 49, scale: "whole", chords: [0, 2, 1, 3], drone: 0.06, glass: 0.75, pad: 0.03 },
  sombre: { level: 1.3, bpm: 54, root: 45, scale: "aeolian", chords: [0, 5, 3, 4], pad: 0.06, bass: 0.15, lead: { p: 0.55, gain: 0.12, voice: "flute", slow: true } },
  battle: { level: 0.92, bpm: 138, root: 38, scale: "aeolian", chords: [0, 0, 5, 6, 0, 0, 3, 4], ostinato: 0.13, brass: 0.08, drums: "war", lead: { p: 0.35, gain: 0.1, voice: "horn", quick: true } },
};

class Music {
  constructor(ctx, dest, t0, mood) {
    const m = MOODS[mood] || MOODS.calm;
    this.L = new Layer(ctx, dest, t0, { level: m.level, tail: 3, room: 0.3 });
    this.ctx = ctx; this.m = m; this.out = this.L.out; this.next = t0 + 0.1; this.bar = 0; this.at = 4;
    this.scale = SCALES[m.scale];
    if (m.drone) {                              // a held low note under everything, kept high enough for small speakers to carry
      const low = hz(m.root >= 48 ? m.root - 12 : m.root);
      this.L.hum({ f: low, gain: m.drone, swell: { rate: 0.07, depth: 0.4 } }); this.L.hum({ f: low * 1.006, type: "triangle", gain: m.drone * 0.6 }); this.L.hum({ f: low * 2.003, gain: m.drone * 0.3 });
    }
  }
  note(deg, oct = 0) { const n = this.scale.length; return this.m.root + this.scale[((deg % n) + n) % n] + 12 * (Math.floor(deg / n) + oct); }
  schedule(to) { while (this.next < to) { this.compose(Math.max(this.next, this.ctx.currentTime)); this.next += (60 / this.m.bpm) * 4; this.bar++; } this.L.schedule(to); }
  fade(to, s) { this.L.fade(to, s); }
  end(s) { this.L.end(s); }

  compose(t) {
    const { m, ctx } = this, d = this.L.dry, w = this.L.wet, beat = 60 / m.bpm, len = beat * 4;
    const deg = m.chords[this.bar % m.chords.length], chord = [0, 2, 4].map((k) => this.note(deg + k));
    const phraseEnd = this.bar % 4 === 3;
    if (m.pad) for (const n of chord) for (const cents of [-7, 7]) tone(ctx, w, t, { type: "sawtooth", f: hz(n + 12), detune: cents, dur: len * 1.15, gain: m.pad, attack: len * 0.3, release: len * 0.4, cut: 900 });
    if (m.bass) tone(ctx, d, t, { type: "triangle", f: hz(this.note(deg, -1)), dur: len * 0.95, gain: m.bass, attack: 0.04, release: len * 0.5 });
    if (m.cluster && this.bar % 2 === 0) for (const k of [0, 1]) tone(ctx, w, t, { type: "sawtooth", f: hz(this.note(deg + k, 1)), dur: len * 2, gain: m.cluster, attack: len * 0.9, release: len * 0.8, cut: 1400, vib: 0.004 });
    if (m.strum) for (let b = 0; b < 4; b++) chord.forEach((n, i) => this.pluck(t + b * beat + i * 0.018, n + 12, m.strum * (b % 2 ? 0.6 : 1), 0.5));
    if (m.pluck) for (let s = 0; s < m.pluck.steps; s++) if (Math.random() < m.pluck.p) this.pluck(t + s * len / m.pluck.steps, pick(chord) + (m.pluck.high ? 24 : 12) + (m.pluck.high ? pick([0, 1]) : 0), m.pluck.gain, m.pluck.high ? 2.2 : 1.3);
    if (m.harp) { const run = [0, 2, 4, 7, 9, 7, 4, 2].map((k) => this.note(deg + k)); run.forEach((n, i) => { if (i < 6 || Math.random() < 0.6) this.pluck(t + i * len / 8, n + 12, m.harp * (i ? 0.8 : 1), 2.4); }); }
    if (m.bells && Math.random() < m.bells) { const n = this.note(deg + pick([0, 2, 4, 6]), 3); for (const [mul, g] of [[1, 0.035], [2.76, 0.012]]) tone(ctx, w, t + pick([0, 1, 2, 3]) * beat, { f: hz(n) * mul, dur: 3.5, gain: g, pan: side() }); }
    if (m.glass) for (let k = 0; k < 2; k++) if (Math.random() < m.glass) { const n = this.note(pick([0, 1, 2, 3, 4, 5]) + deg, pick([2, 3])); tone(ctx, w, t + rnd(0, len), { f: hz(n), dur: rnd(3, 6), gain: 0.04, attack: 0.6, vib: 0.006, pan: side() }); }
    if (m.ostinato) for (let s = 0; s < 8; s++) tone(ctx, d, t + s * beat / 2, { type: "sawtooth", f: hz(this.note(deg + (s % 4 === 3 ? 4 : 0), s % 8 === 6 ? 0 : -0)), dur: beat * 0.42, gain: m.ostinato * (s % 2 ? 0.75 : 1), attack: 0.01, cut: 1300 });
    if (m.brass && this.bar % 2 === 0) for (const n of chord) tone(ctx, w, t, { type: "sawtooth", f: hz(n + 12), dur: beat * 1.7, gain: m.brass, attack: 0.06, release: beat * 0.8, cut: 1700 });
    if (m.lead && (this.phrase > 0 || Math.random() < m.lead.p)) this.melody(t, beat, deg, chord, phraseEnd);
    if (m.drums) this.drum(t, beat, m.drums, phraseEnd);
  }
  pluck(t, midi, gain, ring = 1.2) {
    tone(this.ctx, this.L.dry, t, { type: "triangle", f: hz(midi), dur: ring, gain, attack: 0.004, pan: rnd(-0.3, 0.3) });
    tone(this.ctx, this.L.dry, t, { type: "sawtooth", f: hz(midi), dur: ring * 0.35, gain: gain * 0.25, attack: 0.003, cut: 2600 });
  }
  melody(t, beat, deg, chord, closing) {
    const l = this.m.lead, w = this.L.wet;
    const lens = l.slow ? [2, 2] : l.quick ? pick([[1, 0.5, 0.5, 1, 1], [0.5, 0.5, 1, 1, 1], [1, 1, 1, 1], [1.5, 0.5, 2]]) : pick([[2, 1, 1], [1, 1, 2], [3, 1], [1.5, 0.5, 2]]);
    let at = t;
    lens.forEach((n, i) => {
      this.at = Math.max(1, Math.min(10, this.at + pick([-2, -1, -1, 1, 1, 2])));
      let midi = this.note(this.at, 1);
      if (i === lens.length - 1 && closing) { midi = chord[0] + 24 > midi + 6 ? chord[0] + 12 : chord[0] + 24; this.at = 4; }   // come home at the end of a phrase
      const dur = n * beat;
      if (l.voice === "horn") tone(this.ctx, w, at, { type: "sawtooth", f: hz(midi - 12), dur: dur * 0.95, gain: l.gain, attack: 0.05, release: dur * 0.3, cut: 1500 });
      else {
        tone(this.ctx, w, at, { f: hz(midi), dur: dur * 0.98, gain: l.gain, attack: 0.07, release: dur * 0.35, vib: dur > 0.5 ? 0.007 : 0 });
        tone(this.ctx, w, at, { f: hz(midi) * 2, dur: dur * 0.9, gain: l.gain * 0.18, attack: 0.07, release: dur * 0.3 });
        burst(this.ctx, w, at, { f: hz(midi) * 2, q: 1.2, dur: 0.09, gain: l.gain * 0.25, attack: 0.02 });
      }
      at += dur;
    });
    this.phrase = closing ? 0 : (this.phrase || pick([1, 2])) - 1;
  }
  drum(t, beat, kind, closing) {
    const { ctx } = this, d = this.L.dry;
    const boom = (at, g = 0.6, f = 110) => { tone(ctx, d, at, { f, f2: f * 0.42, dur: 0.38, gain: g }); burst(ctx, d, at, { color: "brown", type: "lowpass", f: 420, dur: 0.1, gain: g * 0.7 }); };
    const tap = (at, g = 0.16) => burst(ctx, d, at, { f: 1900, q: 1.5, dur: 0.07, gain: g, pan: 0.25 });
    const shake = (at, g = 0.06) => burst(ctx, d, at, { type: "highpass", f: 6200, dur: 0.05, gain: g, pan: -0.3 });
    if (kind === "heart") { boom(t, 0.3, 62); boom(t + 0.3, 0.2, 58); if (closing) boom(t + beat * 2, 0.16, 62); }
    else if (kind === "dance") { for (let b = 0; b < 4; b++) { if (b % 2 === 0) boom(t + b * beat, 0.32, 150); else tap(t + b * beat, 0.2); shake(t + b * beat + beat / 2); } }
    else {                                        // war drums: a low pattern in sixteenths, taps between, and a roll into each new phrase
      "x..x..x.x..x.xx.".split("").forEach((c, i) => { const at = t + i * beat / 4; if (c === "x") boom(at, i % 4 === 0 ? 0.75 : 0.5, i % 8 === 0 ? 86 : 104); else if (i % 2 === 0) tap(at, 0.1); });
      if (closing) { for (let i = 0; i < 8; i++) boom(t + beat * 3 + i * beat / 8, 0.25 + i * 0.05, 130); burst(ctx, this.L.wet, t + beat * 2, { type: "highpass", f: 5200, dur: beat * 2, attack: beat * 1.9, gain: 0.16 }); }
    }
  }
}

// ---- effects: one short sound for each thing the dice can decide
const run = (ctx, d, t, notes, o) => notes.forEach((n, i) => tone(ctx, d, t + i * (o.gap || 0.08), { ...o, f: hz(n) }));
export const EFFECTS = {
  dice(ctx, d, t) { let at = t; for (let i = 0; i < 7; i++) { burst(ctx, d, at, { f: rnd(1700, 4300), q: 6, dur: 0.03, gain: 0.5 * (1 - i / 9), pan: rnd(-0.4, 0.4) }); tone(ctx, d, at, { f: rnd(900, 1500), dur: 0.02, gain: 0.07 }); at += rnd(0.03, 0.075) * (1 + i * 0.12); } },
  hit(ctx, d, t) { tone(ctx, d, t, { f: 150, f2: 48, dur: 0.2, gain: 0.7 }); burst(ctx, d, t, { f: 2600, q: 0.8, dur: 0.06, gain: 0.4 }); for (const f of [620, 1183, 1790, 2410]) tone(ctx, d, t, { f, dur: 0.4, gain: 0.07 }); },
  crit(ctx, d, t) { EFFECTS.hit(ctx, d, t); tone(ctx, d, t, { f: 92, f2: 34, dur: 0.7, gain: 0.8 }); for (const f of [1320, 1980, 2637, 3520]) tone(ctx, d, t + 0.03, { f, dur: 1.5, gain: 0.05 }); },
  miss(ctx, d, t) { burst(ctx, d, t, { color: "pink", f: 600, f2: 2600, q: 1.2, dur: 0.3, attack: 0.13, gain: 0.5, pan: -0.3 }); },
  hurt(ctx, d, t) { tone(ctx, d, t, { f: 120, f2: 40, dur: 0.28, gain: 0.8 }); burst(ctx, d, t, { color: "brown", type: "lowpass", f: 500, dur: 0.16, gain: 0.7 }); tone(ctx, d, t, { type: "sawtooth", f: 196, f2: 130, dur: 0.3, gain: 0.08, cut: 900 }); },
  spell(ctx, d, t) { run(ctx, d, t, [76, 79, 83, 86, 91, 95], { gap: 0.055, dur: 0.6, gain: 0.07 }); burst(ctx, d, t, { type: "highpass", f: 1800, f2: 8200, dur: 0.75, attack: 0.5, gain: 0.12 }); },
  heal(ctx, d, t) { run(ctx, d, t, [72, 76, 79, 84], { gap: 0.13, dur: 1.3, gain: 0.09, attack: 0.03 }); tone(ctx, d, t + 0.4, { f: hz(96), dur: 1.2, gain: 0.02 }); },
  success(ctx, d, t) { run(ctx, d, t, [76, 81], { gap: 0.11, dur: 0.5, gain: 0.09, type: "triangle" }); },
  failure(ctx, d, t) { run(ctx, d, t, [60, 56], { gap: 0.14, dur: 0.45, gain: 0.11, type: "triangle", cut: 900 }); },
  coins(ctx, d, t) { for (let i = 0; i < 6; i++) { const f = rnd(2500, 4400); tone(ctx, d, t + i * rnd(0.035, 0.075), { f, dur: 0.16, gain: 0.07, pan: rnd(-0.3, 0.3) }); tone(ctx, d, t + i * 0.05, { f: f * 1.47, dur: 0.1, gain: 0.03 }); } },
  initiative(ctx, d, t) { for (const [dt, g] of [[0, 0.8], [0.22, 0.6], [0.44, 0.9]]) { tone(ctx, d, t + dt, { f: 100, f2: 40, dur: 0.5, gain: g }); burst(ctx, d, t + dt, { color: "brown", type: "lowpass", f: 400, dur: 0.12, gain: g * 0.6 }); } burst(ctx, d, t + 0.44, { type: "highpass", f: 4800, dur: 1.6, gain: 0.14 }); },
  turn(ctx, d, t) { tone(ctx, d, t, { f: 1568, dur: 0.9, gain: 0.08 }); tone(ctx, d, t, { f: 3136, dur: 0.5, gain: 0.025 }); },
  victory(ctx, d, t) { [67, 72, 76, 79].forEach((n, i) => tone(ctx, d, t + i * 0.16, { type: "sawtooth", f: hz(n), dur: 0.22, gain: 0.1, attack: 0.02, cut: 2000 })); for (const n of [60, 64, 67, 72, 84]) tone(ctx, d, t + 0.68, { type: "sawtooth", f: hz(n), dur: 1.6, gain: 0.07, attack: 0.04, release: 0.9, cut: 2000 }); },
  defeat(ctx, d, t) { [57, 53, 50].forEach((n, i) => tone(ctx, d, t + i * 0.5, { type: "triangle", f: hz(n), dur: 1.1, gain: 0.12, attack: 0.05, cut: 800 })); tone(ctx, d, t + 1.0, { f: 70, f2: 30, dur: 1.4, gain: 0.6 }); },
  rest(ctx, d, t) { run(ctx, d, t, [62, 64, 67, 69, 72, 74, 79, 81], { gap: 0.075, dur: 1.4, gain: 0.07, type: "triangle" }); },
  page(ctx, d, t) { burst(ctx, d, t, { type: "highpass", f: 3200, dur: 0.2, attack: 0.07, gain: 0.12 }); burst(ctx, d, t + 0.12, { f: 2400, q: 0.8, dur: 0.12, gain: 0.08 }); },
};

const TRIM = { dice: 3, miss: 3, spell: 2, heal: 1.5, success: 1.8, failure: 1.8, coins: 2.5, turn: 1.5, page: 2.2, victory: 1.3, rest: 1.5, initiative: 0.75 };
function playEffect(ctx, dest, name, t) {
  const g = ctx.createGain();
  g.gain.value = TRIM[name] || 1; g.connect(dest);
  EFFECTS[name](ctx, g, t);
}

// Which effects a slip of paper from the table calls for.
export function effectsFor(card, isParty) {
  switch (card && card.kind) {
    case "attack": return ["dice", card.outcome === "miss" ? "miss" : card.outcome === "crit" ? "crit" : isParty(card.who) ? "hit" : "hurt"];
    case "check": case "save": return card.outcome === "success" ? ["dice", "success"] : card.outcome === "failure" ? ["dice", "failure"] : ["dice"];
    case "roll": case "damage": return ["dice"];
    case "spell": return ["spell"];
    case "heal": return ["heal"];
    case "reward": return ["coins"];
    case "initiative": return ["initiative"];
    case "turn": return isParty(String(card.title || "").replace(/[’']s turn$/, "")) ? ["turn"] : [];
    case "journal": case "memory": return ["page"];
    case "info":
      if (/^Combat over/.test(card.title || "")) return [/defeat|party fled|party_fled/i.test(card.title) ? "defeat" : "victory"];
      return /rest$/i.test(card.title || "") ? ["rest"] : [];
    default: return [];
  }
}

function chain(ctx) {
  const master = ctx.createGain(), press = ctx.createDynamicsCompressor();
  master.gain.value = 0.9; press.threshold.value = -16; press.ratio.value = 5; press.attack.value = 0.01; press.release.value = 0.3;
  master.connect(press); press.connect(ctx.destination);
  return master;
}

// A sound file (the player's own, or a composed track) played round and round, with the same handles
// as a made-up layer. Two copies take turns, one fading in from the top as the other nears its end,
// so a track that wasn't written to loop still has no seam.
function fileLayer(ctx, dest, url, lap = 4) {
  const out = ctx.createGain();
  out.connect(dest);
  const players = [0, 1].map(() => {
    const el = new Audio(), g = ctx.createGain();
    el.preload = "auto"; g.gain.value = 0;
    ctx.createMediaElementSource(el).connect(g); g.connect(out);
    return { el, g };
  });
  let cur = 0, over = false;
  const begin = (i, rise) => { const p = players[i]; if (!p.el.src.endsWith(url)) p.el.src = url; p.el.currentTime = 0; p.el.play().catch(() => {}); ramp(p.g.gain, 1, rise, ctx); };
  const watch = setInterval(() => {
    const p = players[cur], d = p.el.duration;
    if (over || !d || !isFinite(d)) return;
    if (d <= lap * 3) { p.el.loop = true; return; }          // a short clip simply repeats
    if (p.el.currentTime > d - lap) { ramp(p.g.gain, 0, lap, ctx); cur = 1 - cur; begin(cur, lap); }
  }, 400);
  begin(0, 0.05);
  return { out, file: url, schedule() {}, fade(to, s) { ramp(out.gain, to, s, ctx); },
    end(s = 2.5) {
      over = true; clearInterval(watch); ramp(out.gain, 0, s, ctx);
      setTimeout(() => { for (const p of players) { p.el.pause(); p.el.removeAttribute("src"); } try { out.disconnect(); } catch { /* gone */ } }, (s + 0.3) * 1000);
    } };
}

// The composed track a scene calls for: one per kind of place and mood, and one for any fight.
export const trackKey = (w) => (w.music === "battle" ? "battle" : `${w.ambience || "indoors"}-${w.music}`);

export const DEFAULTS = { on: true, ambience: 0.45, music: 0.5, effects: 0.8 };

export function createSound() {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem("po1-sound") || "{}"); } catch { /* use the defaults */ }
  const vol = { ...DEFAULTS, ...saved };
  let ctx = null, master = null, timer = null, files = null, want = null, played = 0, busyUntil = 0, ducked = false;
  const bus = {}, clips = new Map();
  let amb = { key: "", parts: [] }, mus = { key: "", mood: "", part: null };
  const chosen = new Map();                        // which of several files was picked, so it stays picked
  const keep = () => { try { localStorage.setItem("po1-sound", JSON.stringify(vol)); } catch { /* private window */ } };
  const level = (k) => vol[k] * (ducked && k !== "effects" ? (k === "music" ? 0.35 : 0.6) : 1);

  function wake() {                                // browsers only let sound begin from a click or a key press
    if (!vol.on) return;
    if (!ctx) {
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      master = chain(ctx);
      for (const k of ["ambience", "music", "effects"]) { bus[k] = ctx.createGain(); bus[k].gain.value = level(k); bus[k].connect(master); }
      timer = setInterval(tick, 400);
      refresh();
    }
    if (ctx.state === "suspended") ctx.resume().then(apply).catch(() => {}); else apply();
  }
  function tick() {
    if (!ctx || ctx.state !== "running") return;
    const to = ctx.currentTime + 2.5;
    for (const p of amb.parts) p.schedule(to);
    if (mus.part) mus.part.schedule(to);
  }
  const mine = (kind, name) => {
    const list = files && files[kind] && files[kind][name];
    if (!list || !list.length) return null;
    const id = `${kind}/${name}`;
    if (!chosen.has(id) || !list.includes(chosen.get(id))) chosen.set(id, pick(list));
    return chosen.get(id);
  };
  // Look again at what files there are (the player's own, and tracks composed so far) and use any that fit what is playing.
  function refresh() {
    return fetch("/api/sounds").then((r) => (r.ok ? r.json() : null)).then((j) => {
      if (!j) return;
      files = j;
      const loop = want && (want.loop || want.ambience);
      if (want && (mine("ambience", want.ambience) || mine("ambience", want.weather) || (want.night && mine("ambience", "night"))
        || mine("generated_ambience", loop) || mine("generated_ambience", `${loop}-night`) || mine("generated_ambience", want.weather))) amb.key = "?";
      apply();
    }).catch(() => {});
  }
  function apply() {
    if (!ctx || ctx.state !== "running") return;
    const w = vol.on && want ? want : { ambience: "", weather: "", night: false, music: "" };
    const loop = w.loop || w.ambience;               // the loop recorded for this kind of place: the player's own version when they have steered it
    const aKey = w.ambience ? `${loop}|${w.weather}|${w.night ? "night" : "day"}` : w.weather ? `|${w.weather}|` : "";
    if (aKey !== amb.key) {
      amb.parts.forEach((p) => p.end(2.5));
      const parts = [], t0 = ctx.currentTime + 0.05;
      if (aKey) {
        // the player's own file first, then a loop recorded for this kind of place (its night version by night), then the built-in sound
        const byNight = w.night && files && files.generated_ambience && files.generated_ambience[`${loop}-night`] ? `${loop}-night` : loop;
        const place = w.ambience && (mine("ambience", w.ambience) || mine("generated_ambience", byNight));
        const sky = w.weather && (mine("ambience", w.weather) || mine("generated_ambience", w.weather)), dark = w.night && mine("ambience", "night");
        if (place) parts.push(fileLayer(ctx, bus.ambience, place));
        if (sky) parts.push(fileLayer(ctx, bus.ambience, sky));
        if (dark) parts.push(fileLayer(ctx, bus.ambience, dark));
        parts.push(...ambience(ctx, bus.ambience, t0, { ambience: place ? "" : w.ambience, weather: sky ? "" : w.weather, night: w.night }));
      }
      parts.forEach((p) => { p.out.gain.value = 0; p.fade(1, 2.5); });
      amb = { key: aKey, parts };
    }
    // music: the player's own file for the mood, else a track composed for this kind of scene, else the built-in band
    const track = w.music ? mine("music", w.music) || mine("generated", w.track || trackKey(w)) : null;
    const mKey = w.music ? `${w.music}|${track || "built-in"}` : "";
    if (mKey !== mus.key) {
      if (mus.part) mus.part.end(mus.mood === "battle" ? 3.5 : 2);
      let part = null;
      if (w.music) {
        part = track ? fileLayer(ctx, bus.music, track) : new Music(ctx, bus.music, ctx.currentTime + (w.music === "battle" ? 0.6 : 1.2), w.music);
        part.out.gain.value = 0; part.fade(1, w.music === "battle" ? 0.4 : 2.5);
      }
      mus = { key: mKey, mood: w.music || "", part };
    }
    tick();
  }
  async function clip(url) {
    if (!clips.has(url)) clips.set(url, fetch(url).then((r) => r.arrayBuffer()).then((b) => ctx.decodeAudioData(b)).catch(() => null));
    return clips.get(url);
  }
  function effect(name, delay = 0) {
    if (!ctx || ctx.state !== "running" || !vol.on || !EFFECTS[name]) return;
    const t = ctx.currentTime + 0.03 + delay, own = mine("effects", name);
    played++;
    if (own) clip(own).then((buf) => { if (!buf) return; const s = ctx.createBufferSource(); s.buffer = buf; s.connect(bus.effects); s.start(Math.max(t, ctx.currentTime)); });
    else playEffect(ctx, bus.effects, name, t);
  }

  window.addEventListener("pointerdown", wake, true);
  window.addEventListener("keydown", wake, true);
  // if the player has already clicked something on the way here, sound may start at once
  if (navigator.userActivation && navigator.userActivation.hasBeenActive) setTimeout(wake, 0);

  return {
    wake, effect, refresh,
    scene(s) { want = s && s.ambience !== undefined ? s : null; apply(); },
    // A slip of paper from the table: roll the dice, then the sound of how it came out. Slips that
    // arrive in a rush (a monster's three attacks) are spaced out, and a pile-up is thinned.
    card(card, isParty) {
      if (!ctx || ctx.state !== "running" || !vol.on) return;
      const names = effectsFor(card, isParty);
      if (!names.length) return;
      const now = ctx.currentTime, start = Math.max(now, busyUntil);
      if (start - now > 2.4) return;
      names.forEach((n, i) => effect(n, start - now + i * 0.42));
      busyUntil = start + 0.35 + (names.length - 1) * 0.42;
    },
    // Play this file for its slot from now on (a take the player just asked for), in place of whichever was picked.
    prefer(kind, name, url) { chosen.set(`${kind}/${name}`, url); return refresh(); },
    playing() { return { ambience: amb.key, files: amb.parts.concat(mus.part || []).filter((p) => p.file).map((p) => p.file), music: mus.mood, track: mus.part && mus.part.file ? mus.part.file : "" }; },
    duck(on) { ducked = !!on; if (ctx) for (const k of ["ambience", "music"]) ramp(bus[k].gain, level(k), on ? 0.3 : 1.2, ctx); },
    get on() { return vol.on; },
    toggle(on = !vol.on) {
      vol.on = on; keep();
      if (on) wake(); else if (ctx) { apply(); setTimeout(() => { if (!vol.on && ctx) ctx.suspend(); }, 2800); }
      return vol.on;
    },
    volume(kind, v) { if (v !== undefined) { vol[kind] = Math.max(0, Math.min(1, v)); keep(); if (ctx && bus[kind]) ramp(bus[kind].gain, level(kind), 0.1, ctx); } return vol[kind]; },
    debug() { return { state: ctx ? ctx.state : "asleep", on: vol.on, ambience: amb.key, music: mus.mood, track: mus.part && mus.part.file ? mus.part.file : "", effects: played, layers: amb.parts.length + (mus.part ? 1 : 0), own: amb.parts.concat(mus.part || []).filter((p) => p.file).map((p) => p.file), ducked }; },
    stop() {
      window.removeEventListener("pointerdown", wake, true); window.removeEventListener("keydown", wake, true);
      clearInterval(timer);
      if (ctx) { amb.parts.forEach((p) => p.end(0.3)); if (mus.part) mus.part.end(0.3); const c = ctx; ctx = null; setTimeout(() => c.close().catch(() => {}), 800); }
    },
  };
}

export const SOUNDS = { places: Object.keys(PLACES), weather: Object.keys(WEATHER), moods: Object.keys(MOODS), effects: Object.keys(EFFECTS) };

// Make a stretch of sound without a sound card, and say how loud it is. Used to test the recipes and to even them up.
export async function render(kind, name, seconds = 8, opts = {}) {
  const rate = 44100, ctx = new OfflineAudioContext(2, Math.floor(rate * seconds), rate), master = chain(ctx);
  const parts = [];
  const add = (k, n, o, gain) => {
    const b = ctx.createGain(); b.gain.value = gain; b.connect(master);
    if (k === "ambience") parts.push(...ambience(ctx, b, 0, { ambience: PLACES[n] ? n : "", weather: WEATHER[n] ? n : o.weather || "", night: !!o.night }));
    else if (k === "music") parts.push(new Music(ctx, b, 0.05, n));
    else playEffect(ctx, b, n, 0.05);
  };
  if (kind === "mix") { add("ambience", name, opts, DEFAULTS.ambience); add("music", opts.music, opts, DEFAULTS.music); const fx = ctx.createGain(); fx.gain.value = DEFAULTS.effects; fx.connect(master); (opts.effects || []).forEach(([n, at]) => playEffect(ctx, fx, n, at)); }
  else add(kind, name, opts, opts.raw ? 1 : DEFAULTS[kind === "effect" ? "effects" : kind]);
  parts.forEach((p) => p.schedule(seconds));
  const buf = await ctx.startRendering(), a = buf.getChannelData(0), b = buf.getChannelData(1);
  let peak = 0, sum = 0, quiet = 0, windows = 0;
  const win = Math.floor(rate / 10);
  for (let i = 0; i < a.length; i += win) {
    let s = 0;
    for (let j = i; j < Math.min(i + win, a.length); j++) { const m = (a[j] + b[j]) / 2; s += m * m; peak = Math.max(peak, Math.abs(a[j]), Math.abs(b[j])); }
    sum += s; windows++; if (Math.sqrt(s / win) < 0.0008) quiet++;
  }
  const out = { peak: +peak.toFixed(3), rms: +Math.sqrt(sum / a.length).toFixed(4), quiet: +(quiet / windows).toFixed(2) };
  if (opts.wav) {
    const pcm = new Int16Array(a.length * 2);
    for (let i = 0; i < a.length; i++) { pcm[2 * i] = Math.max(-1, Math.min(1, a[i])) * 32767; pcm[2 * i + 1] = Math.max(-1, Math.min(1, b[i])) * 32767; }
    const bytes = new Uint8Array(pcm.buffer); let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    out.pcm = btoa(s);
  }
  return out;
}
