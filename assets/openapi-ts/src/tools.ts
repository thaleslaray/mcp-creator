// Núcleo compartilhado: OpenAPI (spec.json) → McpServer com uma tool por operação.
// Usado pelos 3 destinos: worker.ts (Cloudflare), stdio.ts (local e .mcpb).
import { CLIENT_CAPABILITIES_META_KEY, McpServer, inputRequired, inputResponse } from "@modelcontextprotocol/server";
import { z } from "zod";
import spec from "./spec.json";

type Param = { name: string; in: string; required?: boolean; description?: string; schema?: any; explode?: boolean };

// GETs que mudam estado: não marcar como só leitura. Ajuste por API.
const GET_QUE_MUDA = /\/(active|inactive|sync-tools)$/;
// Ações sem volta ou que falam com pessoas/gastam créditos: pedem confirmação ao usuário antes de enviar.
// Todo DELETE entra; os POST/PUT abaixo também. Ajuste por API (GPT Maker: mensagens, conversas, formatar).
const PERIGOSO = /(send-message|start-conversation|conversation|\/delete|\/remove|\/clear|doformat|format)/i;
// Em Code Mode o cliente aprova só o bloco de código, não cada chamada dentro dele: por isso a trava mora aqui.
const perigosa = (metodo: string, caminho: string) => metodo === "delete" || (metodo !== "get" && PERIGOSO.test(caminho));
const METODOS = ["get", "post", "put", "patch", "delete"];
const s: any = spec;

const resolver = (x: any): any => {
  if (!x?.$ref) return x;
  return x.$ref.replace(/^#\//, "").split("/").reduce((o: any, k: string) => o?.[k], s);
};

const zodDe = (sch: any = {}, desc?: string): z.ZodTypeAny => {
  sch = resolver(sch) ?? {};
  let t: z.ZodTypeAny;
  const tipo = Array.isArray(sch.type) ? sch.type.find((x: string) => x !== "null") : sch.type;
  if (sch.enum?.length && sch.enum.every((v: any) => typeof v === "string")) t = z.enum(sch.enum as [string, ...string[]]);
  else if (tipo === "integer" || tipo === "number") t = z.number();
  else if (tipo === "boolean") t = z.boolean();
  else if (tipo === "array") t = z.array(z.any());
  else if (tipo === "object") t = z.record(z.string(), z.any());
  else if (tipo === "string") t = z.string();
  else t = z.any();
  const d = desc ?? sch.description;
  return d ? t.describe(d.slice(0, 500)) : t;
};

const nomeTool = (id: string) =>
  id.replace(/\{[^}]+\}/g, "by").replace(/\bv\d+\b/g, "").replace(/[^A-Za-z0-9_-]+/g, "_").replace(/_+/g, "_").replace(/^_|_$/g, "").slice(0, 64);

export const nomeApi: string = s.info?.title ?? "api";

export function createServer(headers: Record<string, string>, apiBase?: string, permitirPerigosas = false, ondeToken = "no campo da extensão (Claude Desktop → Configurações → Extensões)", comoLiberar = 'ligue "Permitir ações irreversíveis" nas configurações da extensão') {
  const server = new McpServer({ name: nomeApi, version: s.info?.version ?? "1.0.0" });
  const base = (apiBase ?? s.servers?.[0]?.url ?? "").replace(/\/$/, "");
  const usados = new Set<string>();

  for (const [caminho, item] of Object.entries<any>(s.paths ?? {})) {
    for (const metodo of METODOS) {
      const op = item[metodo];
      if (!op) continue;
      const params: Param[] = [...(item.parameters ?? []), ...(op.parameters ?? [])].map(resolver);
      const corpo = resolver(resolver(op.requestBody)?.content?.["application/json"]?.schema);
      const props = resolver(corpo)?.properties ?? {};
      const obrigCorpo = new Set<string>(resolver(corpo)?.required ?? []);

      // Spec com nome trocado entre o caminho e o parâmetro (GPT Maker: caminho {id}, parâmetro agentId) mandava
      // o endereço com o campo vazio. Se sobrar um {x} do caminho sem parâmetro e um parâmetro de caminho sem {x},
      // liga um ao outro (medido 28/09/2026: transfer_rules_list ia para /agent//transfer-rules).
      const noCaminho = [...caminho.matchAll(/\{([^}]+)\}/g)].map((m) => m[1]);
      const deCaminho = params.filter((p) => p.in === "path").map((p) => p.name);
      const soltosCaminho = noCaminho.filter((n) => !deCaminho.includes(n));
      const soltosParam = deCaminho.filter((n) => !noCaminho.includes(n));
      const apelido: Record<string, string> = soltosCaminho.length === 1 && soltosParam.length === 1 ? { [soltosCaminho[0]]: soltosParam[0] } : {};

      const input: Record<string, z.ZodTypeAny> = {};
      for (const p of params) {
        if (p.in !== "path" && p.in !== "query") continue;
        const t = zodDe(p.schema, p.description);
        input[p.name] = p.required || p.in === "path" ? t : t.optional();
      }
      const camposCorpo: string[] = [];
      for (const [k, v] of Object.entries<any>(props)) {
        if (input[k]) continue;
        camposCorpo.push(k);
        input[k] = obrigCorpo.has(k) ? zodDe(v) : zodDe(v).optional();
      }
      // Corpo que não é objeto com campos (ex.: lista): usa o tipo da spec. Antes, z.record recusava listas
      // (Petstore createUsersWithListInput, medido 28/09/2026).
      if (corpo && !Object.keys(props).length) input.body = zodDe(corpo, "Corpo JSON da requisição").optional();

      let nome = nomeTool(op.operationId ?? `${metodo}_${caminho}`);
      while (usados.has(nome)) nome = nomeTool(nome + "_");
      usados.add(nome);

      server.registerTool(
        nome,
        {
          description: (perigosa(metodo, caminho) ? "DESTRUCTIVE: pede confirmação ao usuário antes. " : "") + ([op.summary, op.description].filter(Boolean).join(" — ").slice(0, 1000) || `${metodo.toUpperCase()} ${caminho}`),
          inputSchema: input,
          // GET que muda estado (ex.: GPT Maker .../active, .../sync-tools) entra em GET_QUE_MUDA.
          annotations: { readOnlyHint: metodo === "get" && !GET_QUE_MUDA.test(caminho), destructiveHint: perigosa(metodo, caminho), openWorldHint: true },
        },
        async (args: Record<string, any>, ctx: any) => {
          const url = new URL(base + caminho.replace(/\{([^}]+)\}/g, (_, n) => encodeURIComponent(String(args[apelido[n] ?? n] ?? ""))));
          // Lista na query: padrão OpenAPI (style form, explode true) repete o parâmetro (tags=a&tags=b);
          // String(lista) mandava "a,b" e findPetsByTags com 2 tags falhava (avaliação de 10/12/2026).
          for (const p of params) {
            const v = args[p.name];
            if (p.in !== "query" || v === undefined) continue;
            if (Array.isArray(v) && p.explode !== false) for (const item of v) url.searchParams.append(p.name, String(item));
            else url.searchParams.set(p.name, Array.isArray(v) ? v.join(",") : String(v));
          }
          let body: string | undefined;
          if (corpo) {
            const b = Object.keys(props).length ? Object.fromEntries(camposCorpo.filter((k) => args[k] !== undefined).map((k) => [k, args[k]])) : args.body ?? {};
            body = JSON.stringify(b);
          }
          if (perigosa(metodo, caminho) && !permitirPerigosas) {
            // Protocolo 2026-07-28 (MRTR): devolve input_required e o cliente repete a chamada com a resposta.
            // Na era 2025 o SDK traduz isso sozinho em elicitation/create na mesma sessão (legacy shim).
            // Cliente sem elicitation (ou Worker na era 2025, que não tem sessão): bloqueia com instrução.
            const resp = inputResponse(ctx?.mcpReq?.inputResponses, "confirmar");
            if (resp.kind === "missing") {
              const caps = (ctx?.mcpReq?.envelope as any)?.[CLIENT_CAPABILITIES_META_KEY] ?? server.server.getClientCapabilities?.();
              if (!caps?.elicitation) return { content: [{ type: "text" as const, text: `Bloqueado: ${nome} não tem volta e não consegui pedir confirmação ao usuário neste cliente. Pergunte a ele; para liberar sem perguntar, ${comoLiberar}.` }], isError: true };
              const alvo = Object.entries(args).filter(([, v]) => typeof v !== "object").map(([k, v]) => `${k}=${v}`).join(", ");
              return inputRequired({
                inputRequests: {
                  confirmar: inputRequired.elicit({
                    message: `Ação sem volta: ${nome}${alvo ? ` (${alvo})` : ""}. Confirmar?`,
                    requestedSchema: { type: "object", properties: { confirmar: { type: "boolean", title: "Sim, pode fazer" } }, required: ["confirmar"] },
                  }),
                },
              }) as any;
            }
            if (resp.kind !== "elicit" || resp.action !== "accept" || resp.content?.confirmar !== true) return { content: [{ type: "text" as const, text: `Cancelado pelo usuário: nada foi feito (${nome}).` }], isError: true };
          }
          let res: Response;
          try {
            res = await fetch(url, { method: metodo.toUpperCase(), headers: { Accept: "application/json", "User-Agent": "mcp-server/1.0", ...headers, ...(body ? { "Content-Type": "application/json" } : {}) }, body });
          } catch (e: any) {
            // API fora do ar: mensagem clara em vez de exceção crua (medido 28/09/2026).
            return { content: [{ type: "text" as const, text: `Não consegui falar com ${url.host} (${e?.cause?.code ?? e?.message ?? e}). Confira a internet ou se o serviço está fora do ar.` }], isError: true };
          }
          const text = await res.text();
          // Muitas APIs respondem 403 (não 401) para token ausente ou errado (GPT Maker).
          const dica = res.status === 401 || res.status === 403 ? ` — o token foi recusado: confira o token da API ${ondeToken}.` : "";
          return { content: [{ type: "text" as const, text: res.ok ? text : `Erro ${res.status}: ${text}${dica}` }], isError: !res.ok };
        }
      );
    }
  }
  return server;
}
