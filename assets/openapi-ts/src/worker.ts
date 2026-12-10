// Destino Cloudflare: MCP remoto sem estado (createMcpHandler, recomendado pela Cloudflare; o McpAgent está obsoleto).
// Atende as duas eras do protocolo: 2026-07-28 (sem sessão) e 2025 (legacy "stateless").
// O token chega no cabeçalho do conector e é repassado para a API. Para login OAuth, veja src/worker-oauth.ts.
import { createMcpHandler } from "agents/mcp/server";
import { createServer } from "./tools";

type Env = {
  API_BASE?: string;
  AUTH_HEADERS?: string;
  ALLOW_DESTRUCTIVE?: string;
  // Domínio próprio (ex.: "mcp.minhaempresa.com"). Em *.workers.dev a proteção de Host já vem ligada.
  ALLOWED_HOSTNAMES?: string;
  // "reject" recusa clientes da era 2025 (só 2026-07-28). Padrão: aceita os dois.
  LEGACY?: string;
};

const lista = (v?: string) => (v ?? "").split(",").map((x) => x.trim().toLowerCase()).filter(Boolean);
const ligado = (v?: string) => ["1", "true", "yes"].includes((v ?? "").trim().toLowerCase());

// Repassa à API só os cabeçalhos de credencial escolhidos (padrão: Authorization).
export function cabecalhosDaApi(request: Request, env: Env): Record<string, string> {
  const headers: Record<string, string> = {};
  for (const h of lista(env.AUTH_HEADERS ?? "authorization")) {
    const v = request.headers.get(h);
    if (v) headers[h] = v;
  }
  return headers;
}

export function handlerMcp(env: Env, headers: Record<string, string>) {
  const hosts = lista(env.ALLOWED_HOSTNAMES);
  return createMcpHandler(
    () => createServer(headers, env.API_BASE, ligado(env.ALLOW_DESTRUCTIVE), "no cadastro do conector (claude.ai → Configurações → Conectores)", "defina ALLOW_DESTRUCTIVE=true nas vars do wrangler.jsonc e publique de novo"),
    { ...(hosts.length ? { allowedHostnames: hosts } : {}), ...(env.LEGACY === "reject" ? { legacy: "reject" as const } : {}) }
  );
}

export default {
  fetch(request, env, ctx) {
    return handlerMcp(env, cabecalhosDaApi(request, env))(request, env, ctx);
  },
} satisfies ExportedHandler<Env>;
