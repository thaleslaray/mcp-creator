// API falsa: registra cada chamada em calls.log para provar o que chegou (ou não) à API.
import http from "node:http"; import fs from "node:fs";
const LOG = new URL("./calls.log", import.meta.url);
http.createServer((q, r) => { let b = ""; q.on("data", (d) => (b += d)); q.on("end", () => {
  fs.appendFileSync(LOG, `${q.method} ${q.url} auth=${q.headers.authorization ?? "-"} ${b}\n`);
  if (q.headers.authorization !== "Bearer segredo") { r.writeHead(401); return r.end('{"error":"unauthorized"}'); }
  r.writeHead(200, { "content-type": "application/json" }); r.end(JSON.stringify({ ok: true, method: q.method, url: q.url, body: b || null }));
}); }).listen(8799, "127.0.0.1", () => console.log("mock 8799"));
