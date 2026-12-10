// Fluxo OAuth completo contra o Worker OAuth local (wrangler dev em :8788), sem navegador.
import crypto from "node:crypto"; import fs from "node:fs";
const B = process.env.BASE ?? "http://localhost:8788", MCP = B + "/mcp", REDIR = "http://localhost:9999/callback";
const LOG = new URL("./calls.log", import.meta.url);
// SENHA=segredo: Worker subido com --var ACCESS_PASSWORD:segredo (API sem token); nada vai para a API.
const SENHA = process.env.SENHA;
let falhas = 0; const ok = (c, n, x = "") => { if (!c) falhas++; console.log(`${c ? "OK   " : "FALHA"} ${n}${x ? " — " + x : ""}`); };
const b64u = (b) => Buffer.from(b).toString("base64url");
// 1) sem token: 401 com metadados do recurso
const r401 = await fetch(MCP, { method: "POST", headers: { "content-type": "application/json", accept: "application/json, text/event-stream" }, body: "{}" });
const www = r401.headers.get("www-authenticate") ?? "";
ok(r401.status === 401 && www.includes("resource_metadata"), "sem token: 401 com WWW-Authenticate resource_metadata", www.slice(0, 90));
const rm = await (await fetch(B + "/.well-known/oauth-protected-resource/mcp")).json().catch(() => null);
ok(rm?.resource === MCP, "metadados do recurso: resource igual à URL do /mcp", JSON.stringify(rm)?.slice(0, 120));
const as = await (await fetch(B + "/.well-known/oauth-authorization-server")).json();
ok(as.code_challenge_methods_supported?.includes("S256") && as.registration_endpoint, "servidor de autorização: PKCE S256 e registro dinâmico", `iss=${as.issuer}`);
ok(as.client_id_metadata_document_supported === true, "servidor de autorização: aceita CIMD");
// 2) registro dinâmico
const reg = await (await fetch(as.registration_endpoint, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ client_name: "Teste <script>", redirect_uris: [REDIR], token_endpoint_auth_method: "none", grant_types: ["authorization_code", "refresh_token"], response_types: ["code"] }) })).json();
ok(!!reg.client_id, "registro dinâmico devolve client_id");
// 3) /authorize GET
const verifier = b64u(crypto.randomBytes(32)), challenge = b64u(crypto.createHash("sha256").update(verifier).digest());
const q = new URLSearchParams({ response_type: "code", client_id: reg.client_id, redirect_uri: REDIR, scope: "mcp offline_access", state: "abc", code_challenge: challenge, code_challenge_method: "S256", resource: MCP });
const g = await fetch(as.authorization_endpoint + "?" + q);
const page = await g.text(); const cookie = (g.headers.getSetCookie?.() ?? []).map((c) => c.split(";")[0]).join("; ");
const handle = page.match(/name="handle" value="([^"]+)"/)?.[1];
ok(g.status === 200 && handle && page.includes('type="password"'), "página de autorização pede o token da API");
ok(!page.includes("<script>") && page.includes("&#60;script&#62;"), "nome do cliente é escapado (sem XSS)");
ok(/frame-ancestors|DENY/i.test((g.headers.get("content-security-policy") ?? "") + (g.headers.get("x-frame-options") ?? "")), "página não pode ser embutida em frame");
// 3b) POST sem cookie (outro navegador) é recusado
const semCookie = await fetch(as.authorization_endpoint, { method: "POST", redirect: "manual", headers: { "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ handle, decision: "approve", token: "segredo" }) });
ok(semCookie.status === 400, "aprovar sem o cookie do navegador é recusado", String(semCookie.status));
// 4) POST approve
if (SENHA) {
  ok(page.includes("Senha de acesso"), "modo senha: página pede a senha de acesso");
  const errada = await fetch(as.authorization_endpoint, { method: "POST", redirect: "manual", headers: { "content-type": "application/x-www-form-urlencoded", cookie }, body: new URLSearchParams({ handle, decision: "approve", token: "errada" }) });
  ok(errada.status === 403, "modo senha: senha errada é recusada", String(errada.status));
}
const p = await fetch(as.authorization_endpoint, { method: "POST", redirect: "manual", headers: { "content-type": "application/x-www-form-urlencoded", cookie }, body: new URLSearchParams({ handle, decision: "approve", token: "segredo" }) });
const loc = new URL(p.headers.get("location") ?? "http://x/");
ok(p.status === 302 && loc.searchParams.get("code") && loc.searchParams.get("state") === "abc" && loc.searchParams.get("iss"), "aprovar redireciona com code, state e iss (RFC 9207)", loc.origin + loc.pathname);
// 5) troca do código (PKCE errado falha, certo funciona)
const troca = (v) => fetch(as.token_endpoint, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ grant_type: "authorization_code", code: loc.searchParams.get("code"), redirect_uri: REDIR, client_id: reg.client_id, code_verifier: v, resource: MCP }) });
const errado = await troca(b64u(crypto.randomBytes(32)));
ok(errado.status === 400, "PKCE errado é recusado");
const tk = await (await troca(verifier)).json();
ok(!!tk.access_token, "troca do código com PKCE devolve access_token", `refresh=${!!tk.refresh_token}`);
// 6) MCP com o token OAuth: token da API chega à API
const V = "2026-07-28";
const rpc = async (method, params, at = tk.access_token) => { const r = await fetch(MCP, { method: "POST", headers: { authorization: `Bearer ${at}`, "content-type": "application/json", accept: "application/json, text/event-stream", "mcp-protocol-version": V, "mcp-method": method, ...(params.name ? { "mcp-name": params.name } : {}) }, body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params: { ...params, _meta: { "io.modelcontextprotocol/protocolVersion": V, "io.modelcontextprotocol/clientCapabilities": {}, "io.modelcontextprotocol/clientInfo": { name: "t", version: "1" } } } }) }); const t = await r.text(); return { status: r.status, body: t.includes("data:") ? JSON.parse(t.split("\n").filter((l) => l.startsWith("data:")).at(-1).slice(5)) : JSON.parse(t || "null") }; };
const tl = await rpc("tools/list", {});
ok(tl.body?.result?.tools?.length === 4, "MCP com token OAuth: tools/list");
fs.writeFileSync(LOG, "");
const gc = await rpc("tools/call", { name: "get_item", arguments: { id: "42" } });
const log = fs.readFileSync(LOG, "utf8");
// No modo senha a API falsa responde 401 (ela exige Bearer segredo): aqui só importa o que chegou.
ok((SENHA || !gc.body?.result?.isError) && log.includes(SENHA ? "GET /items/42 auth=-" : "GET /items/42 auth=Bearer segredo"), SENHA ? "modo senha: a senha não é repassada à API" : "token da API colado na página chega à API", log.trim());
const falso = await rpc("tools/list", {}, "token-inventado");
ok(falso.status === 401, "token OAuth inventado é recusado", String(falso.status));
// 7) refresh
if (tk.refresh_token) { const rf = await (await fetch(as.token_endpoint, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ grant_type: "refresh_token", refresh_token: tk.refresh_token, client_id: reg.client_id, resource: MCP }) })).json(); ok(!!rf.access_token && rf.refresh_token !== tk.refresh_token, "refresh devolve token novo e gira o refresh_token"); }
// 8) negar
const g2 = await fetch(as.authorization_endpoint + "?" + q); const pg2 = await g2.text(); const ck2 = (g2.headers.getSetCookie?.() ?? []).map((c) => c.split(";")[0]).join("; ");
const neg = await fetch(as.authorization_endpoint, { method: "POST", redirect: "manual", headers: { "content-type": "application/x-www-form-urlencoded", cookie: ck2 }, body: new URLSearchParams({ handle: pg2.match(/name="handle" value="([^"]+)"/)[1], decision: "deny" }) });
ok(new URL(neg.headers.get("location")).searchParams.get("error") === "access_denied", "cancelar devolve access_denied ao cliente");
console.log(falhas ? `\n${falhas} FALHA(S)` : "\nTUDO OK"); process.exit(falhas ? 1 : 0);
