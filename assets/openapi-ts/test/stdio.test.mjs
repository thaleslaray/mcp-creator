// Testes do servidor stdio nas duas eras. Saída: uma linha por caso, OK/FALHA.
import fs from "node:fs";
import { start, V2026 } from "../../revisao/rpc.mjs";
const LOG = new URL("./calls.log", import.meta.url);
const env = { API_TOKEN: "segredo" };
let falhas = 0;
const ok = (c, nome, extra = "") => { if (!c) falhas++; console.log(`${c ? "OK   " : "FALHA"} ${nome}${extra ? " — " + extra : ""}`); };
const limpa = () => fs.writeFileSync(LOG, "");
const chamadas = () => fs.readFileSync(LOG, "utf8").trim().split("\n").filter(Boolean);
const texto = (r) => r.result?.content?.[0]?.text ?? JSON.stringify(r.result ?? r.error);

// ---------- era 2026-07-28 ----------
{
  const s = start(env);
  const d = await s.discover();
  ok(d.result?.supportedVersions?.includes(V2026) || JSON.stringify(d.result).includes(V2026), "2026: server/discover anuncia 2026-07-28", JSON.stringify(d.result).slice(0, 160));
  const l = await s.req("tools/list");
  const nomes = l.result?.tools?.map((t) => t.name) ?? [];
  ok(nomes.length === 4, "2026: tools/list tem 4 tools", nomes.join(","));
  const del = l.result.tools.find((t) => t.name === "delete_item");
  ok(del?.annotations?.destructiveHint === true && del.annotations.readOnlyHint === false, "2026: delete marcado destrutivo");
  ok(l.result.tools.find((t) => t.name === "get_item")?.annotations?.readOnlyHint === true, "2026: get marcado só leitura");
  limpa();
  const g = await s.call("get_item", { id: "7" });
  ok(!g.result.isError && texto(g).includes('"/items/7"'), "2026: GET chega à API com token", texto(g).slice(0, 80));
  limpa();
  const gl = await s.call("get_item", { id: "8", tags: ["a", "b"] });
  ok(!gl.result.isError && chamadas()[0]?.includes("/items/8?tags=a&tags=b"), "2026: lista na query repete o parâmetro", chamadas()[0]);
  limpa();
  const r1 = await s.call("delete_item", { id: "9" });
  ok(r1.result?.resultType === "input_required" && r1.result.inputRequests?.confirmar?.method === "elicitation/create", "2026: DELETE devolve input_required");
  ok(chamadas().length === 0, "2026: nada chegou à API antes de confirmar");
  const rs = r1.result.requestState ? { requestState: r1.result.requestState } : {};
  const dec = await s.call("delete_item", { id: "9" }, { inputResponses: { confirmar: { action: "decline" } }, ...rs });
  ok(dec.result.isError && texto(dec).startsWith("Cancelado"), "2026: recusa cancela", texto(dec));
  const fals = await s.call("delete_item", { id: "9" }, { inputResponses: { confirmar: { action: "accept", content: { confirmar: false } } }, ...rs });
  ok(fals.result.isError && texto(fals).startsWith("Cancelado"), "2026: aceitar com false cancela");
  ok(chamadas().length === 0, "2026: recusas não chegaram à API");
  const acc = await s.call("delete_item", { id: "9" }, { inputResponses: { confirmar: { action: "accept", content: { confirmar: true } } }, ...rs });
  ok(!acc.result.isError && chamadas().some((c) => c.startsWith("DELETE /items/9")), "2026: confirmar executa o DELETE", texto(acc).slice(0, 80));
  limpa();
  const post = await s.call("create_item", { name: "x" });
  ok(!post.result.isError && chamadas()[0]?.includes('{"name":"x"}'), "2026: POST comum não pede confirmação e manda corpo");
  const sm = await s.call("send_message", { text: "oi" });
  ok(sm.result?.resultType === "input_required", "2026: POST perigoso (send-message) pede confirmação");
  s.close();
}
{ // 2026 sem capacidade de elicitation
  const s = start(env, { capabilities: {} }); await s.discover(); limpa();
  const r = await s.call("delete_item", { id: "1" });
  ok(r.result.isError && texto(r).startsWith("Bloqueado"), "2026 sem elicitation: bloqueia", texto(r).slice(0, 60));
  ok(chamadas().length === 0, "2026 sem elicitation: nada chegou à API");
  s.close();
}
{ // ALLOW_DESTRUCTIVE
  const s = start({ ...env, ALLOW_DESTRUCTIVE: "true" }); await s.discover(); limpa();
  const r = await s.call("delete_item", { id: "2" });
  ok(!r.result.isError && chamadas()[0]?.startsWith("DELETE /items/2"), "ALLOW_DESTRUCTIVE=true executa direto");
  s.close();
}
{ // token errado e API fora do ar
  const s = start({ API_TOKEN: "errado" }); await s.discover();
  const r = await s.call("get_item", { id: "1" });
  ok(r.result.isError && texto(r).includes("token foi recusado"), "token errado: dica clara", texto(r).slice(0, 90));
  s.close();
  const s2 = start({ ...env, API_BASE: "http://127.0.0.1:1" }); await s2.discover();
  const r2 = await s2.call("get_item", { id: "1" });
  ok(r2.result.isError && texto(r2).startsWith("Não consegui falar"), "API fora do ar: mensagem clara", texto(r2).slice(0, 80));
  s2.close();
}
// ---------- era 2025 ----------
{
  const s = start(env); const i = await s.init();
  ok(i.result?.protocolVersion === "2025-11-25", "2025: initialize negocia 2025-11-25", i.result?.protocolVersion);
  limpa();
  s.onRequest(() => ({ action: "accept", content: { confirmar: true } }));
  const a = await s.call("delete_item", { id: "5" });
  ok(s.pedidos.some((m) => m.method === "elicitation/create"), "2025: servidor manda elicitation/create (shim)");
  ok(!a.result.isError && chamadas().some((c) => c.startsWith("DELETE /items/5")), "2025: aceitar executa", texto(a).slice(0, 60));
  limpa(); s.onRequest(() => ({ action: "decline" }));
  const d = await s.call("delete_item", { id: "6" });
  ok(d.result.isError && texto(d).startsWith("Cancelado") && chamadas().length === 0, "2025: recusar cancela e nada chega");
  s.close();
}
{
  const s = start(env, { capabilities: {} }); await s.init(); limpa();
  const r = await s.call("delete_item", { id: "1" });
  ok(r.result.isError && texto(r).startsWith("Bloqueado") && chamadas().length === 0, "2025 sem elicitation: bloqueia", texto(r).slice(0, 60));
  s.close();
}
console.log(falhas ? `\n${falhas} FALHA(S)` : "\nTUDO OK");
process.exit(falhas ? 1 : 0);
