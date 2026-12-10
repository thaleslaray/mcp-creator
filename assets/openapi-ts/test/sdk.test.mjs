// Interoperabilidade: cliente OFICIAL do SDK (@modelcontextprotocol/client 2.4.0) contra stdio e Worker, nas duas eras.
import fs from "node:fs";
import { Client, StreamableHTTPClientTransport } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";
const LOG = new URL("./calls.log", import.meta.url);
let falhas = 0; const ok = (c, n, x = "") => { if (!c) falhas++; console.log(`${c ? "OK   " : "FALHA"} ${n}${x ? " — " + x : ""}`); };
const SERVER = new URL("../mcpb/server/index.js", import.meta.url).pathname;
async function caso(nome, transporte, modo, resposta) {
  const c = new Client({ name: "t", version: "1" }, { capabilities: { elicitation: { form: {} } }, versionNegotiation: { mode: modo } });
  c.setRequestHandler("elicitation/create", async () => resposta);
  await c.connect(transporte());
  const era = c.getProtocolEra?.();
  const tools = (await c.listTools()).tools.length;
  fs.writeFileSync(LOG, "");
  const r = await c.callTool({ name: "delete_item", arguments: { id: "77" } });
  const chegou = fs.readFileSync(LOG, "utf8").includes("DELETE /items/77");
  await c.close();
  return { era, tools, r, chegou };
}
const stdio = () => new StdioClientTransport({ command: process.execPath, args: [SERVER], env: { API_TOKEN: "segredo", PATH: process.env.PATH } });
const http = () => new StreamableHTTPClientTransport(new URL("http://localhost:8787/mcp"), { requestInit: { headers: { authorization: "Bearer segredo" } } });
const sim = { action: "accept", content: { confirmar: true } }, nao = { action: "decline" };
for (const [nome, t] of [["stdio", stdio], ["worker", http]]) {
  for (const modo of ["auto", "legacy"]) {
    const a = await caso(nome, t, modo, sim);
    const esperaExec = !(nome === "worker" && modo === "legacy"); // Worker sem sessão na era 2025 não consegue perguntar: bloqueia
    ok(a.tools === 4 && (esperaExec ? (!a.r.isError && a.chegou) : (a.r.isError && !a.chegou)), `SDK oficial ${nome} modo=${modo} (era ${a.era}): confirmar ${esperaExec ? "executa" : "bloqueia com segurança"}`, a.r.content?.[0]?.text?.slice(0, 70));
    const n = await caso(nome, t, modo, nao);
    ok(n.r.isError && !n.chegou, `SDK oficial ${nome} modo=${modo}: recusar não executa`);
  }
}
console.log(falhas ? `\n${falhas} FALHA(S)` : "\nTUDO OK"); process.exit(falhas ? 1 : 0);
