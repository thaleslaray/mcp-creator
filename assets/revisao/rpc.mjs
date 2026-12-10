// Cliente JSON-RPC mínimo por stdio para o servidor desempacotado do .mcpb.
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
const SERVER = fileURLToPath(new URL("../unpacked/server/index.js", import.meta.url));
export function start(env = {}) {
  const p = spawn("node", [SERVER], { env: { PATH: "/usr/bin:/bin:" + process.execPath.replace(/\/node$/, ""), ...env }, stdio: ["pipe", "pipe", "pipe"] });
  let buf = "", id = 0; const wait = new Map();
  p.stdout.on("data", (d) => { buf += d; let i; while ((i = buf.indexOf("\n")) >= 0) { const l = buf.slice(0, i); buf = buf.slice(i + 1); if (!l.trim()) continue; const m = JSON.parse(l); wait.get(m.id)?.(m); wait.delete(m.id); } });
  const req = (method, params) => new Promise((r) => { const n = ++id; wait.set(n, r); p.stdin.write(JSON.stringify({ jsonrpc: "2.0", id: n, method, params }) + "\n"); });
  const init = async () => { const r = await req("initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "t", version: "1" } }); p.stdin.write(JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }) + "\n"); return r; };
  return { p, req, init, call: (name, args = {}) => req("tools/call", { name, arguments: args }), close: () => p.kill() };
}
