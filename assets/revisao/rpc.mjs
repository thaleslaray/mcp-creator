// Cliente JSON-RPC mínimo por stdio para o servidor desempacotado do .mcpb.
// Fala as duas eras do protocolo:
//   init()        → era 2025 (initialize + notifications/initialized)
//   discover()    → era 2026-07-28 (server/discover; cada pedido leva versão e capacidades em _meta)
// MCP_SERVER=/caminho/index.js troca o servidor (padrão: ../unpacked/server/index.js).
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
const SERVER = process.env.MCP_SERVER ?? fileURLToPath(new URL("../unpacked/server/index.js", import.meta.url));
export const V2025 = "2025-11-25", V2026 = "2026-07-28";
export function start(env = {}, { capabilities = { elicitation: { form: {} } } } = {}) {
  const p = spawn("node", [SERVER], { env: { PATH: "/usr/bin:/bin:" + process.execPath.replace(/\/node$/, ""), ...env }, stdio: ["pipe", "pipe", "pipe"] });
  let buf = "", id = 0, era = null; const wait = new Map(); const pedidos = [];
  let responder = null; // (pedido do servidor) => resultado; usado na era 2025 para elicitation/create
  const write = (m) => p.stdin.write(JSON.stringify(m) + "\n");
  p.stdout.on("data", (d) => { buf += d; let i; while ((i = buf.indexOf("\n")) >= 0) { const l = buf.slice(0, i); buf = buf.slice(i + 1); if (!l.trim()) continue; const m = JSON.parse(l);
    if (m.method && m.id !== undefined) { pedidos.push(m); Promise.resolve(responder ? responder(m) : { action: "cancel" }).then((result) => write({ jsonrpc: "2.0", id: m.id, result })); continue; }
    if (m.id !== undefined) { wait.get(m.id)?.(m); wait.delete(m.id); } } });
  const meta = () => era === V2026 ? { _meta: { "io.modelcontextprotocol/protocolVersion": V2026, "io.modelcontextprotocol/clientCapabilities": capabilities, "io.modelcontextprotocol/clientInfo": { name: "t", version: "1" } } } : {};
  const req = (method, params = {}) => new Promise((r) => { const n = ++id; wait.set(n, r); write({ jsonrpc: "2.0", id: n, method, params: { ...params, ...meta() } }); });
  const init = async () => { era = V2025; const r = await req("initialize", { protocolVersion: V2025, capabilities, clientInfo: { name: "t", version: "1" } }); write({ jsonrpc: "2.0", method: "notifications/initialized" }); return r; };
  const discover = async () => { era = V2026; return req("server/discover", {}); };
  return { p, req, init, discover, pedidos, onRequest: (f) => (responder = f), call: (name, args = {}, extra = {}) => req("tools/call", { name, arguments: args, ...extra }), close: () => p.kill() };
}
