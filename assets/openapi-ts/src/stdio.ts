// Destino local (Claude Code) e .mcpb (Claude Desktop): servidor stdio.
// O token vem da variável de ambiente API_TOKEN (no .mcpb, preenchida pelo campo do Claude Desktop).
//   API_AUTH_HEADER  cabeçalho usado (padrão: authorization)
//   API_AUTH_PREFIX  prefixo do valor (padrão: "Bearer "; use "" para chave pura)
//   API_BASE         sobrescreve servers[0].url da spec
//   ALLOW_DESTRUCTIVE "true"/"1" libera ações sem volta sem perguntar (campo "Permitir ações irreversíveis")
import { serveStdio } from "@modelcontextprotocol/server/stdio";
import { createServer } from "./tools";

const token = process.env.API_TOKEN?.trim();
const header = (process.env.API_AUTH_HEADER ?? "authorization").toLowerCase();
const prefixo = process.env.API_AUTH_PREFIX ?? "Bearer ";
const headers: Record<string, string> = token ? { [header]: prefixo + token } : {};

const permitir = ["1", "true", "yes"].includes((process.env.ALLOW_DESTRUCTIVE ?? "").trim().toLowerCase());
// serveStdio atende as duas eras do protocolo (2025 com initialize e 2026-07-28 sem estado).
serveStdio(() => createServer(headers, process.env.API_BASE || undefined, permitir));
