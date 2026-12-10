// Destino Cloudflare com login OAuth: o conector do Claude.ai ou do ChatGPT conecta só com a URL, sem cabeçalho.
// Um Worker só faz os dois papéis (OAuthProvider do @cloudflare/workers-oauth-provider, ainda suportado).
// Na página de autorização a pessoa cola o token da API; ele fica cifrado no KV (props) e só volta
// para o Worker junto do token OAuth válido. A API recebe o token como antes.
//
// wrangler.jsonc: "main": "src/worker-oauth.ts", KV "OAUTH_KV", flag "global_fetch_strictly_public"
// e a var MCP_URL com a URL pública exata do endpoint (ex.: https://minha-api-mcp.<conta>.workers.dev/mcp).
import { AuthorizationError, CimdFetchError, OAuthProvider, type ConsentDescription } from "@cloudflare/workers-oauth-provider";
import { handlerMcp } from "./worker";
import { nomeApi } from "./tools";

type Env = {
  OAUTH_KV: KVNamespace;
  OAUTH_PROVIDER: any;
  MCP_URL: string;
  API_BASE?: string;
  ALLOW_DESTRUCTIVE?: string;
  ALLOWED_HOSTNAMES?: string;
  LEGACY?: string;
  API_AUTH_HEADER?: string; // padrão: authorization
  API_AUTH_PREFIX?: string; // padrão: "Bearer "; "" para chave pura
  // API sem token (pública): defina este secret (wrangler secret put ACCESS_PASSWORD). A página pede a
  // senha em vez do token, e nada é repassado à API. Sem ele, um conector público ficaria aberto a qualquer um.
  ACCESS_PASSWORD?: string;
};
type Props = { apiToken: string };

const esc = (v: string) => v.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const html = (corpo: string, status = 200, headers = new Headers()) => {
  headers.set("Content-Type", "text/html; charset=utf-8");
  return new Response(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(nomeApi)}</title><body style="font:16px system-ui;max-width:32rem;margin:2rem auto;padding:0 1rem">${corpo}</body>`, { status, headers });
};

function pagina(d: ConsentDescription, handle: string, modoSenha: boolean, erro = "") {
  const origem = d.clientDomain ? `Publicado por <strong>${esc(d.clientDomain)}</strong>.` : "Este app se registrou sozinho; o nome dele não é verificado.";
  return `<h1>Conectar ${esc(d.clientName)} a ${esc(nomeApi)}?</h1>
<p>${origem} O acesso vai para <strong>${esc(d.redirectHost)}</strong>.</p>
${d.redirectIsLoopback ? "<p><strong>Isso manda o acesso para um app neste computador.</strong> Continue só se você acabou de pedir a conexão nele.</p>" : ""}
${erro ? `<p style="color:#b00">${esc(erro)}</p>` : ""}
<form method="post">
  <input type="hidden" name="handle" value="${esc(handle)}">
  <label>${modoSenha ? "Senha de acesso" : "Token da API"}<br><input name="token" type="password" autocomplete="off" required style="width:100%;padding:.5rem"></label>
  <p><button name="decision" value="approve">Conectar</button> <button name="decision" value="deny" formnovalidate>Cancelar</button></p>
</form>`;
}

// Identifica o usuário sem guardar o token em claro: hash do token.
const idDoToken = async (t: string) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)))].slice(0, 16).map((b) => b.toString(16).padStart(2, "0")).join("");

const hash = async (t: string) => new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)));
// Compara por hash, em tempo constante (os dois lados têm 32 bytes).
const senhaConfere = async (dada: string, certa: string) => {
  const [a, b] = [await hash(dada), await hash(certa)];
  let dif = 0;
  for (let i = 0; i < a.length; i++) dif |= a[i] ^ b[i];
  return dif === 0;
};

const paginaAutorizar = {
  async fetch(req: Request, env: Env): Promise<Response> {
    if (new URL(req.url).pathname !== "/authorize") return new Response("Não encontrado", { status: 404 });
    const oauth = env.OAUTH_PROVIDER;
    try {
      if (req.method === "GET") {
        const pedido = await oauth.parseAuthRequest(req);
        const d = await oauth.describeConsent(pedido);
        const c = await oauth.beginConsent(pedido);
        return html(pagina(d, c.handle, !!env.ACCESS_PASSWORD), 200, c.headers);
      }
      const form = await req.formData();
      const handle = String(form.get("handle") ?? "");
      if (form.get("decision") !== "approve") {
        const negado = await oauth.denyConsent(req, handle);
        return new Response(null, { status: 302, headers: negado.headers });
      }
      const token = String(form.get("token") ?? "").trim();
      if (!token) return html("<p>Preencha o campo. Volte e comece a conexão de novo.</p>", 400);
      if (env.ACCESS_PASSWORD && !(await senhaConfere(token, env.ACCESS_PASSWORD)))
        return html("<p>Senha errada. Comece a conexão de novo pelo app.</p>", 403);
      const aprovado = await oauth.approveConsent(req, handle, { scope: ["mcp"] });
      const { redirectTo } = await oauth.completeAuthorization({
        request: aprovado.request,
        userId: env.ACCESS_PASSWORD ? "dono" : await idDoToken(token),
        metadata: {},
        scope: aprovado.request.scope,
        props: { apiToken: env.ACCESS_PASSWORD ? "" : token } satisfies Props,
      });
      aprovado.headers.set("Location", redirectTo);
      return new Response(null, { status: 302, headers: aprovado.headers });
    } catch (e) {
      if (e instanceof AuthorizationError && e.redirectTo) return Response.redirect(e.redirectTo, 302);
      if (e instanceof AuthorizationError || e instanceof CimdFetchError) {
        const msg = e instanceof AuthorizationError ? e.description : "Não consegui verificar este app.";
        return html(`<p>${esc(msg ?? "Pedido inválido.")}</p><p>Comece a conexão de novo pelo app.</p>`, 400);
      }
      throw e;
    }
  },
};

const mcp = {
  fetch(req: Request, env: Env, ctx: ExecutionContext & { props?: Props }) {
    const token = ctx.props?.apiToken ?? "";
    const headers = token ? { [(env.API_AUTH_HEADER ?? "authorization").toLowerCase()]: (env.API_AUTH_PREFIX ?? "Bearer ") + token } : {};
    return handlerMcp(env, headers)(req, env, ctx);
  },
};

// O resource precisa da URL pública exata, que só se conhece pelo env: o provider é montado na 1ª requisição.
let provider: OAuthProvider<Env> | undefined;
export default {
  fetch(req: Request, env: Env, ctx: ExecutionContext) {
    if (!env.MCP_URL) return new Response("Configure a var MCP_URL no wrangler.jsonc com a URL pública do /mcp.", { status: 500 });
    provider ??= new OAuthProvider<Env>({
      apiRoute: "/mcp",
      apiHandler: mcp as any,
      defaultHandler: paginaAutorizar as any,
      authorizeEndpoint: "/authorize",
      tokenEndpoint: "/oauth/token",
      scopesSupported: ["mcp", "offline_access"],
      resourceMetadata: { resource: env.MCP_URL, authorization_servers: [new URL(env.MCP_URL).origin] },
      requiredScopes: ["mcp"],
      clientIdMetadataDocumentEnabled: true,
      // DCR ainda é o que muitos clientes usam (o Claude cai nele quando não há CIMD).
      clientRegistrationEndpoint: "/oauth/register",
    } as any);
    return provider.fetch(req, env, ctx);
  },
} satisfies ExportedHandler<Env>;
