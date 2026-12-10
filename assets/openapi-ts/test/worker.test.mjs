// Testes do Worker (wrangler dev) por HTTP, nas duas eras. URL em MCP_URL (padrão http://localhost:8787/mcp).
import fs from "node:fs";
const URL_ = process.env.MCP_URL ?? "http://localhost:8787/mcp";
const LOG = new URL("./calls.log", import.meta.url);
const V = "2026-07-28"; let id = 0, falhas = 0;
const ok = (c, n, x = "") => { if (!c) falhas++; console.log(`${c ? "OK   " : "FALHA"} ${n}${x ? " — " + x : ""}`); };
const limpa = () => fs.writeFileSync(LOG, ""); const chamadas = () => fs.readFileSync(LOG, "utf8").trim().split("\n").filter(Boolean);
const corpo = async (res) => { const t = await res.text(); if (t.startsWith("event:") || t.includes("\ndata:") || t.startsWith("data:")) { const d = t.split("\n").filter((l) => l.startsWith("data:")).map((l) => JSON.parse(l.slice(5))); return d.at(-1); } return t ? JSON.parse(t) : null; };
const caps = { elicitation: { form: {} } };
async function rpc2026(method, params = {}, { auth = "Bearer segredo", c = caps, headers = {} } = {}) {
  const res = await fetch(URL_, { method: "POST", headers: { "content-type": "application/json", accept: "application/json, text/event-stream", "mcp-protocol-version": V, "mcp-method": method, ...(params.name ? { "mcp-name": params.name } : {}), ...(auth ? { authorization: auth } : {}), ...headers },
    body: JSON.stringify({ jsonrpc: "2.0", id: ++id, method, params: { ...params, _meta: { "io.modelcontextprotocol/protocolVersion": V, "io.modelcontextprotocol/clientCapabilities": c, "io.modelcontextprotocol/clientInfo": { name: "t", version: "1" } } } }) });
  return { status: res.status, body: await corpo(res) };
}
const txt = (r) => r.body?.result?.content?.[0]?.text ?? JSON.stringify(r.body);

const d = await rpc2026("server/discover");
ok(d.status === 200 && JSON.stringify(d.body).includes(V), "worker 2026: server/discover", JSON.stringify(d.body?.result ?? d.body).slice(0, 100));
const l = await rpc2026("tools/list");
ok(l.body?.result?.tools?.length === 4, "worker 2026: tools/list 4 tools");
limpa();
const g = await rpc2026("tools/call", { name: "get_item", arguments: { id: "3" } });
ok(!g.body.result.isError && chamadas()[0]?.includes("auth=Bearer segredo"), "worker 2026: GET repassa o token à API", chamadas()[0]);
limpa();
const r1 = await rpc2026("tools/call", { name: "delete_item", arguments: { id: "4" } });
ok(r1.body?.result?.resultType === "input_required", "worker 2026: DELETE pede confirmação (MRTR)", JSON.stringify(r1.body?.result).slice(0, 90));
ok(chamadas().length === 0, "worker 2026: nada chegou à API antes de confirmar");
const rs = r1.body?.result?.requestState ? { requestState: r1.body.result.requestState } : {};
const dec = await rpc2026("tools/call", { name: "delete_item", arguments: { id: "4" }, inputResponses: { confirmar: { action: "decline" } }, ...rs });
ok(txt(dec).startsWith("Cancelado") && chamadas().length === 0, "worker 2026: recusar cancela");
const acc = await rpc2026("tools/call", { name: "delete_item", arguments: { id: "4" }, inputResponses: { confirmar: { action: "accept", content: { confirmar: true } } }, ...rs });
ok(!acc.body.result.isError && chamadas().some((c) => c.startsWith("DELETE /items/4")), "worker 2026: confirmar executa", txt(acc).slice(0, 60));
limpa();
const nc = await rpc2026("tools/call", { name: "delete_item", arguments: { id: "4" } }, { c: {} });
ok(txt(nc).startsWith("Bloqueado") && chamadas().length === 0, "worker 2026 sem elicitation: bloqueia");
const sa = await rpc2026("tools/call", { name: "get_item", arguments: { id: "1" } }, { auth: null });
ok(sa.body?.result?.isError && txt(sa).includes("token foi recusado"), "worker 2026 sem token: API recusa com dica", txt(sa).slice(0, 70));
const host = await fetch(URL_, { method: "POST", headers: { host: "malicioso.example.com", "content-type": "application/json", accept: "application/json, text/event-stream" }, body: "{}" });
ok(host.status >= 400, "worker: Host estranho é recusado", String(host.status));
const orig = await rpc2026("tools/list", {}, { headers: { origin: "https://site-malicioso.example.com" } });
ok(orig.status >= 400, "worker: Origin de navegador estranho é recusado", String(orig.status));

// era 2025 (legacy stateless): initialize + chamadas sem sessão
const leg = async (method, params, extra = {}) => { const res = await fetch(URL_, { method: "POST", headers: { "content-type": "application/json", accept: "application/json, text/event-stream", authorization: "Bearer segredo", ...extra }, body: JSON.stringify({ jsonrpc: "2.0", id: ++id, method, params }) }); return { status: res.status, body: await corpo(res), sid: res.headers.get("mcp-session-id") }; };
const ini = await leg("initialize", { protocolVersion: "2025-11-25", capabilities: caps, clientInfo: { name: "t", version: "1" } });
ok(ini.body?.result?.protocolVersion === "2025-11-25", "worker 2025: initialize", ini.body?.result?.protocolVersion);
const pv = { "mcp-protocol-version": "2025-11-25", ...(ini.sid ? { "mcp-session-id": ini.sid } : {}) };
const lg = await leg("tools/call", { name: "get_item", arguments: { id: "8" } }, pv);
ok(!lg.body?.result?.isError, "worker 2025: GET funciona", JSON.stringify(lg.body).slice(0, 80));
limpa();
const ld = await leg("tools/call", { name: "delete_item", arguments: { id: "8" } }, pv);
ok(ld.body?.result?.isError && chamadas().length === 0, "worker 2025: DELETE não executa sem confirmação", txt(ld).slice(0, 90));
console.log(falhas ? `\n${falhas} FALHA(S)` : "\nTUDO OK"); process.exit(falhas ? 1 : 0);
