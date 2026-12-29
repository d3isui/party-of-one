// Talking to the local server.

async function parse(res) {
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) throw new Error((data && (data.error || data.detail && JSON.stringify(data.detail))) || `Request failed (${res.status})`);
  return data;
}

export const api = {
  get: (url) => fetch(url).then(parse),
  send: (method, url, body) => fetch(url, {
    method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
  }).then(parse),
  post: (url, body) => api.send("POST", url, body ?? {}),
  put: (url, body) => api.send("PUT", url, body),
  patch: (url, body) => api.send("PATCH", url, body),
  del: (url) => api.send("DELETE", url),

  // POST and read newline-delimited JSON events as they arrive.
  async stream(url, body, onEvent, signal) {
    const res = await fetch(url, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}), signal,
    });
    if (!res.ok) return parse(res);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (line) onEvent(JSON.parse(line));
      }
    }
    if (buf.trim()) onEvent(JSON.parse(buf));
  },
};
