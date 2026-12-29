// Any audio the browser can decode -> a mono 16-bit WAV, at the rate and length asked for.
export async function toWav(blob, rate = 24000, maxSeconds = 30) {
  const Ctx = window.AudioContext || window.webkitAudioContext;
  const ctx = new Ctx();
  let decoded;
  try { decoded = await ctx.decodeAudioData(await blob.arrayBuffer()); }
  catch { throw new Error("The browser couldn't read that audio. Try a WAV, MP3 or OGG file."); }
  finally { ctx.close(); }
  const seconds = Math.min(decoded.duration, maxSeconds);
  const off = new OfflineAudioContext(1, Math.max(1, Math.ceil(seconds * rate)), rate);
  const src = off.createBufferSource();
  src.buffer = decoded;
  src.connect(off.destination);
  src.start();
  const mono = (await off.startRendering()).getChannelData(0);
  const out = new DataView(new ArrayBuffer(44 + mono.length * 2));
  const text = (at, s) => { for (let i = 0; i < s.length; i++) out.setUint8(at + i, s.charCodeAt(i)); };
  text(0, "RIFF"); out.setUint32(4, 36 + mono.length * 2, true); text(8, "WAVEfmt ");
  out.setUint32(16, 16, true); out.setUint16(20, 1, true); out.setUint16(22, 1, true);
  out.setUint32(24, rate, true); out.setUint32(28, rate * 2, true); out.setUint16(32, 2, true); out.setUint16(34, 16, true);
  text(36, "data"); out.setUint32(40, mono.length * 2, true);
  let peak = 0;
  for (let i = 0; i < mono.length; i++) {
    const v = Math.max(-1, Math.min(1, mono[i]));
    if (Math.abs(v) > peak) peak = Math.abs(v);
    out.setInt16(44 + i * 2, v * 32767, true);
  }
  return { wav: new Uint8Array(out.buffer), seconds, peak };
}
