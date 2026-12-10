---
name: mcp-creator
description: "Build MCP servers from API specs (OpenAPI, Postman, SDK codegen JSON). This skill should be used whenever the user asks to \"create an MCP server\", \"build MCP tools\", \"generate MCP from API\", \"wrap an API as MCP\", \"turn this API into tools\", \"make an MCP for [service]\", or mentions converting API specs/documentation into MCP tools. Also trigger when the user has API spec files (JSON, YAML, Postman collections) and wants to expose them through FastMCP, or when building spec-driven code generators for any REST API. Also trigger for publishing an MCP on Cloudflare Workers, packaging an MCP as .mcpb for Claude Desktop, or turning API documentation (no spec) into an MCP. Use this skill even if the user just says \"MCP\" combined with any API name (e.g., \"MCP for Stripe\", \"MCP for GitHub\", \"Shopify MCP\")."
metadata:
  version: 0.4.0
---

# MCP Creator

Build production-ready MCP servers from API specifications using FastMCP with spec-driven code generation.

## Overview

This skill encodes the battle-tested pattern from building meta-ads-mcp-codemode (1,265 tools from 119 specs). The approach: parse API specs → generate async Python tool functions → register with FastMCP → apply Code Mode for large tool counts.

## The Process

### Step 0 — Preflight & Setup (rode ANTES de tudo)

O skill roda dentro do Claude Code, então o Claude **se auto-provisiona** — não faça o usuário instalar nada na mão. Antes de gerar qualquer coisa, garanta os pré-requisitos:

**Caminho padrão (`.mcpb` / via Cloudflare) precisa só de Node 20+** — confira com `node -v` e siga pro
item 2. Python e uv abaixo são SÓ para o caminho Python avançado (Steps 2–8); não rode o setup.sh no caminho padrão.

**Pré-requisito do destino via Cloudflare: plugin oficial da Cloudflare instalado pelo marketplace.**
Confira se as skills `cloudflare:*` (ex.: `cloudflare:wrangler`, `cloudflare:agents-sdk`) aparecem na lista de skills.
Se não aparecerem, peça ao usuário para fazer no navegador, clique a clique:
1. Abrir https://claude.ai/customize/plugins/discover
2. Botão **Adicionar** → **Adicionar marketplace**
3. **Adicionar de um repositório**
4. No campo URL, digitar `cloudflare/skills` e escolher **Usar "cloudflare/skills"**
5. Deixar **Sincronizar automaticamente** ligado → clicar **Sincronizar**

Ao clicar em **Sincronizar**, o plugin "cloudflare" já aparece instalado na aba Plugins — não há passo extra
(confirmado pelo Thales em 15/09/2026). Se por acaso não aparecer, peça para abrir o marketplace sincronizado e adicionar o plugin. Em seguida o usuário fecha e abre o Claude, e você confere
as skills de novo. Você não consegue clicar nisso nem reiniciar o Claude — peça e espere a confirmação.
Não use o login do MCP que vem no plugin pelo Claude Desktop (falha com erro de redirect: a Cloudflare
recusa o endereço de retorno do Desktop desde 07/08/2026); para publicar, basta o
`npx wrangler login`.

**Pré-requisito pra documentação sem spec: Firecrawl.** Quando a plataforma não publica OpenAPI, a extração
depende dele (`references/docs-only-extraction.md`). Confira se há ferramenta `firecrawl_*` neste turno
(`ToolSearch({ query: "firecrawl", max_results: 5 })`) ou o CLI (`which firecrawl`). Se não houver, peça ao usuário para colar isto no Claude Code
(instala CLI, MCP e skills e guia o login por OAuth, sem chave): `Leia e siga as instruções de
https://www.firecrawl.dev/agent-onboarding/SKILL.md — instala tudo (CLI, MCP e skills) e me guia no login por OAuth pelo navegador.` Sem ele, só siga se a spec existir; não improvise raspagem à mão sem avisar a perda de qualidade.

**1. Python 3.10+ e uv** (só caminho Python avançado) — rode via Bash:
```bash
bash ~/.claude/skills/mcp-creator/assets/setup.sh
```
O script confere Python 3.10+ e **instala o `uv` se faltar**. Se o Python for < 3.10, oriente: Mac `brew install python@3.12`, ou python.org/downloads.

**2. Busca de specs (Exa) — caminho principal:**
Confira se a Exa está disponível neste turno: `ToolSearch({ query: "exa", max_results: 5 })`.
- **`web_search_exa` aparece** → use na discovery (o aluno normalmente já conectou a Exa no Kit de Partida da F1).
- **Não aparece** → peça pro usuário conectar (setup único, uma vez só):
  > "Pra achar as specs das APIs eu uso a busca da Exa. Cria uma conta grátis em https://exa.ai (sem cartão) e me cola a API key aqui."

  Com a key, conecte por ele no **terminal puro** (fora do Claude):
  ```bash
  claude mcp add --transport http exa "https://mcp.exa.ai/mcp?tools=web_search_exa,web_fetch_exa&exaApiKey=SUA_KEY"
  ```
  Depois reabra o Claude.
- **Rede de segurança:** se o usuário não quiser conectar agora, **NÃO trave** — caia pro `WebSearch` nativo na discovery (Níveis 1/2/3). A busca nativa acha specs bem o suficiente; só perde a consistência/qualidade da Exa.

Só depois do preflight, siga pro Step 1.

### Step 1: Research & Discovery (3 níveis)

**Caminho curto — o usuário só passou uma URL.** Se a invocação foi `/mcp-creator <url>` (ou uma URL solta
na mensagem), NÃO faça perguntas antes de tentar. Baixe a URL e resolva sozinho:

| O que você precisa | De onde tirar sem perguntar |
|---|---|
| A spec | A própria URL. Se ela devolver HTML em vez de JSON/YAML, tente `/openapi.json`, `/swagger.json`, `/openapi.yaml`, `/v3/api-docs`, `/api-reference/openapi.json` (Mintlify), `/llms.txt` na mesma origem, e procure link pra spec no HTML. **Confira o conteúdo, não o status**: SPA devolve 200 com HTML pra tudo. Nada achado → `references/docs-only-extraction.md` |
| Nome do MCP | `info.title` da spec, em kebab-case (ex.: "API Operação" → `operacao`) |
| URL base | `servers[0].url` da spec; se faltar, a origem da URL informada |
| Precisa de token? | Três sinais, nesta ordem: (1) `security`/`securitySchemes` da spec; (2) a documentação (página de autenticação, exemplos de `curl` com `Authorization`/`x-api-key`); (3) **a prova**: chame 1 GET sem token — `401`/`403` = precisa, mesmo que a spec não declare; `200` com dados = não precisa. Se discordarem, vale a prova, e diga a divergência ao usuário. |
| Nomes das tools | `operationId` da spec. Sem ele (ex.: GPT Maker), o nome sai do endereço e fica ruim (`get_agent_by_list-behavior-history`). Se a documentação for Mintlify, case a `description` de cada operação com as linhas do `/llms.txt` e use o slug da página como `operationId` (GPT Maker: 71 de 72 automáticos, set/2026). Ajuste também `info.title`: é o nome que aparece no Desktop. |

Só pergunte se sobrar dúvida real: a spec exige auth e você não tem a credencial, ou a URL não devolveu
spec nenhuma. Exceção fixa: o **destino** (Step 1.5) é sempre perguntado, logo depois da spec pronta. Pergunte **uma vez**, com o que já descobriu na mão — nunca um questionário antes de tentar.

O objetivo é que `/mcp-creator https://exemplo.com/openapi.json` funcione de ponta a ponta sem mais
nenhuma digitação. Isso é usado ao vivo, em aula, com gente leiga.

Se o usuário já tem specs prontas, detectar o formato e pular pro Step 2:

| Source | Format | Adapter |
|--------|--------|---------|
| OpenAPI/Swagger | JSON/YAML with `paths` | OpenAPI adapter |
| Postman Collection | JSON with `item[].request` | Postman adapter |
| SDK Codegen | JSON with `apis[]` and `fields[]` | Direct (native format) |
| Raw docs/URL | HTML/Markdown | Diagnóstico → ferramenta → extração → prova 401/404 → OpenAPI (`references/docs-only-extraction.md`) |

**Spec guardada ou oficial também passa pela prova** (chamada sem token: 401 ou 403 = existe — o GPT Maker responde 403; rota inventada = 404). Spec envelhece: a da Hotmart de maio tinha 2 rotas que hoje dão 404.

Se a spec já veio pronta (URL direta ou arquivo), pule os 3 níveis abaixo. Se não tem specs, rodar o **pipeline de 3 níveis** (consultar `references/spec-discovery.md` para detalhes completos):

**Nível 1 — Busca de Specs** (paralelo): APIs.guru + Postman + vendor repos + SwaggerHub + GitHub. Todas as fontes ao mesmo tempo via Exa (`web_search_exa`). Apresentar achados ao usuário para aprovação antes de prosseguir.

**Nível 2 — Busca de Contexto** (paralelo, após aprovação): docs oficiais da API, changelog, rate limits, auth patterns, SDKs existentes, enum definitions. Entender a API profundamente antes de gerar código. Apresentar resumo ao usuário.

**Nível 3 — Complemento** (após primeiro draft): gaps identificados durante geração — endpoints faltando, enums incompletos, edge cases. Busca cirúrgica nos pontos específicos.

Human-in-the-loop entre cada nível: apresentar o que achou, usuário aprova antes de prosseguir.

### Step 1.5: Escolher o destino (SEMPRE pergunte, uma vez, aqui)

**Momento exato:** depois que a spec está pronta como **OpenAPI JSON validado** (baixada, ou extraída da
documentação e convertida) e ANTES de montar qualquer projeto. Nunca antes — o aluno escolhe vendo o que
foi achado. Vale também no caminho curto (`/mcp-creator <url>`): essa é a única pergunta obrigatória.

Pergunte com o que já sabe na mão, em linguagem de gente:

> "Achei a API de {nome}, com {N} funções. Onde você usa o Claude?
> 1. **Só no Claude Desktop deste computador** → arquivo `.mcpb` (2 cliques para instalar)
> 2. **No navegador, no celular, no Claude Code ou em mais de um computador** → via Cloudflare
> 3. **Os dois** → gero o `.mcpb` e publico via Cloudflare"

Na opção 3, faça os dois destinos com a mesma spec e avise ao entregar: **não ligue os dois no mesmo Claude Desktop**
(as ferramentas duplicam). Uso típico: `.mcpb` para mandar a outras pessoas que só usam o Desktop, Cloudflare para
o próprio uso no navegador/celular.

São só essas três opções. O destino local NÃO entra na pergunta (ver nota avançada no fim desta seção).

Se o usuário já disse o destino no pedido, não pergunte de novo. Depois da escolha: `.mcpb` → confira Node 20+ (`node -v`; o SDK do MCP exige 20);
Cloudflare → confira o plugin da Cloudflare (pré-requisito no Step 0) e o login do wrangler (`npx wrangler whoami`). Mais de ~80 funções → avise e ofereça cortar a spec na mesma pergunta.

Descoberta e spec são as mesmas. Um **modelo TypeScript único** (`assets/openapi-ts/`) lê o OpenAPI
e cria uma tool por operação; o mesmo núcleo (`src/tools.ts`) sai em 2 destinos:

| Destino | Para quem | Onde aparece | Token fica |
|---|---|---|---|
| **.mcpb** | só usa o Claude Desktop, num computador | só no Desktop daquela máquina | campo seguro do Desktop |
| **Via Cloudflare** (plano grátis) | navegador, celular, Claude Code ou vários computadores; compartilhar e manter | conector em todo lugar | no conector (cabeçalho) ou, com OAuth, cifrado no KV |

Plano grátis da Cloudflare: 100 mil requisições/dia e **10 ms de CPU por requisição**. Medido 15/09/2026:
montar 74 tools custa ~3 ms (relógio) / ~6,7 ms (CPU somada) por requisição — cabe, mas com pouca folga.
Muitas funções → ofereça "só leitura" na mesma pergunta. Não validado ainda numa conta grátis real.

Validado em 15/09/2026 com a spec do GPT Maker (74 operações naquele dia; 72 em 28/09/2026) nos 3 destinos: `tools/list` = 74,
sem token volta o erro da API, com token `get_workspaces` e `get_workspace_by_credits` OK — incluindo
o servidor de dentro do `.mcpb` desempacotado e o Worker publicado.

Pré-requisito: **Node 20+** (o `@modelcontextprotocol/server` 2.x exige `node >=20`; o Claude Desktop já traz Node para rodar `.mcpb`; para gerar, o aluno precisa do Node).
API gigante (centenas de endpoints) → filtre a spec ou use o caminho Python com Code Mode (Steps 2–8).

#### Montar (comum aos destinos)

```bash
cp -R ~/.claude/skills/mcp-creator/assets/openapi-ts <nome>-mcp && cd <nome>-mcp
cp <spec-openapi.json> src/spec.json          # OpenAPI 3.x em JSON (YAML: converter antes)
sed -i '' 's/openapi-mcp/<nome>-mcp/' wrangler.jsonc wrangler.oauth.jsonc package.json mcpb/manifest.json
npm install
npm run check                                 # wrangler types + tsc: tem que sair sem erro
```

npm 11.20+ não roda scripts de instalação sem aprovação. O `package.json` já traz `allowScripts` para o `esbuild` e o
`workerd` (o motor do `wrangler dev`). Se o `npm install` avisar de outro pacote, ou se mudar a versão do wrangler:
`npm install-scripts approve esbuild workerd`. Sem isso o `esbuild` e o `wrangler dev` quebram.

**Protocolo (medido 10/12/2026):** a spec do MCP está na revisão **2026-07-28** (sem estado: sem `initialize` nem
sessão; cada pedido leva versão e capacidades em `_meta`; `server/discover` obrigatório; elicitation vira
`input_required`). O modelo atende as **duas eras**: `serveStdio` no stdio e `createMcpHandler` no Worker escolhem
pela forma do pedido; clientes da era 2025 (`initialize`) continuam funcionando. Não volte para
`server.connect(new StdioServerTransport())`: isso só fala a era 2025.

**API sem token** (spec sem `security`): no `mcpb/manifest.json` apague `user_config` e o `env` de `mcp_config`
(senão o Desktop pede um token obrigatório que não existe); no claude.ai o conector entra com "Sem login" e sem cabeçalho.
Validado 15/09/2026 com a API Operação (23 funções GET): `.mcpb` e Cloudflare responderam `listar_produtos`.

Auth pelo `securitySchemes`: `http bearer` → padrão. `apiKey` em header → Cloudflare: `"vars": {"AUTH_HEADERS": "x-api-key"}`;
local/.mcpb: env `API_AUTH_HEADER=x-api-key` e `API_AUTH_PREFIX=""`. URL base errada → `API_BASE`.
Token que expira via client credentials (ex.: Hotmart) → o modelo NÃO resolve; precisa gerar e renovar o token no servidor.

#### Destino — via Cloudflare

```bash
npx wrangler dev --port 8799     # teste local: tools/list + 1 chamada read-only com token (curl em /mcp,
                                 # headers Content-Type: application/json e Accept: application/json, text/event-stream)
npx wrangler deploy              # → https://<nome>-mcp.<conta>.workers.dev/mcp  (repita o teste na URL publicada)
```

Ações perigosas na Cloudflare: com cliente da era 2026-07-28 (o Claude Code e o SDK atual negociam ela) a trava
**pergunta** ao usuário pelo `input_required`, igual ao `.mcpb`. Cliente da era 2025 no Worker não tem sessão, então
a trava **bloqueia** com instrução. Liberar sem perguntar = `"vars": {"ALLOW_DESTRUCTIVE": "true"}` no
`wrangler.jsonc` (fica gravado para as próximas publicações). Publicar com o mesmo `name` substitui o Worker
anterior no mesmo endereço.

Proteções já ligadas: Host e Origin de navegador estranhos são recusados (400/403) em `*.workers.dev`. Domínio
próprio → `"vars": {"ALLOWED_HOSTNAMES": "mcp.empresa.com"}`. Só aceitar a era nova → `"LEGACY": "reject"`.
`observability` (logs e traces) já vem ligado no `wrangler.jsonc`.

claude.ai → Configurações → Conectores → Adicionar personalizado → URL → Request headers:
`authorization` = `Bearer <token>` (vai exatamente como digitado; não dá para editar depois).

**Com login OAuth (para o ChatGPT, ou para não pedir cabeçalho):** use `src/worker-oauth.ts` e
`wrangler.oauth.jsonc`. O conector entra só com a URL; o Claude/ChatGPT abre a página `/authorize`, a pessoa cola o
token da API ali e ele fica **cifrado no KV** (`props`), voltando ao Worker só com o token OAuth válido. Um Worker
faz os dois papéis (`OAuthProvider` do `@cloudflare/workers-oauth-provider`, ainda suportado; a Cloudflare recomenda
separar em dois Workers quando houver mais de um recurso). Tem PKCE S256, CIMD e registro dinâmico, `iss` (RFC 9207),
renovação girando o refresh token, página que não abre em frame e nome do cliente escapado.

```bash
npx wrangler kv namespace create OAUTH_KV      # cole o id em wrangler.oauth.jsonc
# em wrangler.oauth.jsonc: MCP_URL = URL pública exata do /mcp (o Claude confere que é igual)
npx wrangler deploy -c wrangler.oauth.jsonc
```

**API sem token (pública):** a página não teria o que pedir e o conector ficaria aberto a qualquer um com a URL.
Guarde uma senha de acesso com `npx wrangler secret put ACCESS_PASSWORD -c wrangler.oauth.jsonc`: a página
passa a pedir essa senha (comparada por hash, em tempo constante) e nada é repassado à API. Não invente outro
login; esse modo já vem no `worker-oauth.ts` (avaliação de 10/12/2026: sem ele, os agentes criavam um cada um).

Teste local do fluxo inteiro (registro → página → token → PKCE → MCP → refresh → negar), sem navegador:
`npx wrangler dev -c wrangler.oauth.jsonc --port 8788 --var MCP_URL:http://localhost:8788/mcp` e
`node test/oauth.test.mjs`. Modo senha: acrescente `--var ACCESS_PASSWORD:segredo` e rode com `SENHA=segredo`.

#### Destino — .mcpb (Claude Desktop)

Ajuste `display_name`, `description` e o título do campo `api_token` em `mcpb/manifest.json`. Coloque também
`author` (quem entrega, ex. "Thales Laray") e `icon: "icon.png"` com o logo da marca em `mcpb/icon.png`: 512×512,
**fundo transparente e logo encostando nas bordas** (o Desktop já põe caixa e margem; fundo ou margem própria deixa o
logo minúsculo — ver `generator-lessons.md` §8). Trocar o `author` cria outra extensão no Desktop: avise para remover a
anterior. Depois:

```bash
npm run pack                                   # gera mcpb/server/index.js (bundle único) + <nome>.mcpb
npx -y @anthropic-ai/mcpb@2.1.2 validate mcpb/manifest.json
```

Teste antes de entregar: `mcpb unpack` e rode `node unpacked/server/index.js` com `API_TOKEN=<token>`
nas duas eras (`assets/revisao/rpc.mjs`: `init()` para 2025, `discover()` para 2026-07-28 → tools/list → 1 chamada). Depois faça a **Revisão** (Step 6.5) antes de entregar. Instalar: dar dois cliques no `.mcpb` (ou arrastar para Claude Desktop
→ Configurações → Extensões) e colar o token no campo. O pacote sai **sem assinatura** — o Desktop avisa; é esperado.

#### Nota avançada — Local (fora do menu; só se o usuário pedir explicitamente)

Faz sentido só quando a API existe apenas no computador/rede da empresa, quando os dados não podem passar
por servidor na nuvem, ou para API gigante com Code Mode sem plano pago (caminho Python, Steps 2–8).
Claude Code comum deve usar a opção via Cloudflare (conecta pela URL).

```bash
npm run build:stdio
```

Registrar com `claude mcp add-json` (mesmo procedimento do Step 7):
`claude mcp add-json <nome>-mcp '{"type":"stdio","command":"node","args":["/caminho/absoluto/<nome>-mcp/mcpb/server/index.js"],"env":{"API_TOKEN":"<token>"}}' -s user`
Depois `claude mcp list` e pedir para o usuário fechar e abrir o Claude Code.

### Step 2: Scaffold the Project

Create the project structure. Consult `references/architecture.md` for the full layout.

```bash
mkdir -p my-api-mcp/{specs,src/my_api_mcp/tools,scripts,tests}
touch my-api-mcp/src/my_api_mcp/__init__.py my-api-mcp/src/my_api_mcp/tools/__init__.py
```

Key files to create:
1. **`pyproject.toml`** — Package metadata + dependencies
2. **`src/my_api_mcp/client.py`** — Async HTTP client (start from `assets/client_template.py`)
3. **`src/my_api_mcp/generator.py`** — Spec parser + code generator
4. **`src/my_api_mcp/server.py`** — FastMCP entry point

Customize the client template:
- Replace `{{API_NAME}}`, `{{BASE_URL}}`, `{{API_VERSION}}`, `{{ENV_VAR_TOKEN}}`
- Adapt auth strategy (bearer token, API key, OAuth2)
- Adapt pagination pattern (cursor-based, offset, link headers)

### Step 3: Write the Generator

The generator is the core — it reads spec files and outputs Python async functions. Consult `references/generator-patterns.md` for complete patterns.

Key decisions:
1. **Function naming**: `{method}_{entity}_{edge}` (e.g., `get_campaign_adsets`)
2. **Parameter handling**: Required params as positional, optional as keyword with `None` default
3. **Reserved words**: Use `_safe_param_name()` to append `_` to Python keywords
4. **Enum values**: Include ALL enum values in docstrings — never truncate. This is critical because agents discover valid parameter values through `get_schema`, and truncated values mean the agent can't find what it needs
5. **Field hints**: For GET endpoints, list available fields in the `fields` parameter docstring
6. **Lições que viraram defeito real** (corpo XML/arquivo/campo único/oneOf, chave da API ≠ nome Python,
   resposta que não é JSON, tabelas de correção, trava de irreversíveis, anotações): leia
   `references/generator-lessons.md` antes de escrever o gerador.
7. **Structured output (condicional)**: emit `outputSchema` só quando a spec fornece o schema de resposta (OpenAPI). SDK codegen/Postman/GET fields-driven → mantém `-> str`. Ver `references/generator-patterns.md` §9.

### Step 4: Instalar o ambiente e gerar as tools (NESTA ORDEM)

**A ordem importa.** Com layout `src/`, o pacote só existe depois do install editável. Rodar o gerador
antes disso falha SEMPRE com `ModuleNotFoundError: No module named '<pacote>'` — erro determinístico,
não é ambiente do usuário. Instale primeiro:

```bash
cd <project-dir>
uv venv && uv pip install -e .        # cria o pacote; sem isso o passo seguinte quebra
.venv/bin/python -m <pacote>.generator
```

Se por algum motivo precisar gerar antes de instalar, use `PYTHONPATH=src python3 -m <pacote>.generator`.
Nunca chame `python -m <pacote>.generator` cru numa pasta recém-criada.

Verify:
- Each module has the right function count
- Functions have proper signatures and docstrings
- Enum values appear in docstrings
- No duplicate function names across modules

### Step 5: Configure the Server

```python
from fastmcp import FastMCP
from fastmcp.experimental.transforms.code_mode import CodeMode, MontySandboxProvider

mcp = FastMCP("my-api", instructions="...")

# Code Mode is always enabled — collapses all tools into 3 meta-tools
# (search, get_schema, execute) for a consistent agent interface
# pydantic-monty 1.x: o tempo é max_feed_duration_secs (max_duration_secs não existe mais e quebra todo execute).
# Sem limits, o padrão já é max_feed_duration_secs=30 e max_memory=100 MB.
sandbox = MontySandboxProvider(
    limits={"max_feed_duration_secs": 30, "max_memory": 100_000_000},
)
mcp.add_transform(CodeMode(sandbox_provider=sandbox))

def main():
    """CLI entry point — called by the [project.scripts] command."""
    mcp.run()
```

Com muitas tools, acrescente a 4ª meta-tool `categories` e termos em português nas descrições
(`references/generator-lessons.md` §7): só com `search`, pedidos em português acharam a tool certa 22% das vezes.
A `categories` pronta está em `assets/categorias.py` (é uma **fábrica**: `discovery_tools` recebe funções que
recebem `get_catalog` e devolvem um `Tool`; passar a função crua quebra o servidor ao subir). Cada tool ganha a
categoria em `tags={"..."}`:

```python
from fastmcp.experimental.transforms.code_mode import CodeMode, MontySandboxProvider, Search, GetSchemas
from .categorias import categories
mcp.add_transform(CodeMode(discovery_tools=[Search(), categories, GetSchemas()], sandbox_provider=sandbox))
```

**Code Mode is always enabled by default.** It collapses all tools into 3 meta-tools (`search`, `get_schema`, `execute`), which scales better regardless of tool count and provides a consistent interface for agents.

**Convenção do `execute` — documente isso para quem for usar (medido em fastmcp 3.4.7, 4.0.10 e 4.2.8):**
dentro do código enviado ao `execute`, as funções geradas **NÃO** existem soltas no escopo. Só existe
`call_tool(nome: str, params: dict)`, e a saída sai por `return`. Chamar a função direto devolve
`NameError: name '<tool>' is not defined` — o erro mais comum de quem testa Code Mode pela primeira vez.

```python
# certo
r = await call_tool("listar_vendas", {"status": "aprovada", "limite": 5})
return r

# errado -> NameError
r = await listar_vendas(status="aprovada")
```

O `get_schema` recebe o argumento `tools` (lista de nomes), não `tool_names`. Limite: 50 `call_tool()` por `execute`
(o 51º falha com `Tool call limit exceeded`; medido 10/12/2026 no 4.2.8). O FastMCP 4.2.8 (SDK `mcp` 2.3) já fala
a revisão 2026-07-28 do protocolo (`server/discover` responde).

### Step 6: Test (você roda, não o usuário)

**Quem roda os testes é VOCÊ via Bash. Não cole comandos pro usuário rodar manualmente.**

**Passo 1 — Smoke test sem token** (só confere imports e CodeMode):

```bash
cd <project-dir> && uv venv && uv pip install -e .
.venv/bin/python -c "
from <package>.server import mcp
import asyncio
async def check():
    tools = await mcp.list_tools()
    assert len(tools) == 3, f'Esperava 3 meta-tools (CodeMode), achei {len(tools)}'
    print('✓ CodeMode OK — 3 meta-tools registradas')
asyncio.run(check())
"
```

Se o `uv pip install` falhar na resolução citando `pydantic-monty`, confira que o `pyproject.toml` **não** tem pin próprio desse pacote — o extra `[code-mode]` já traz a faixa certa (fastmcp 4.2.x → `pydantic-monty>=1.1,<2`). Se o `execute` falhar com `Unsupported Monty resource limits: 'max_duration_secs'`, troque por `max_feed_duration_secs` (mudou no monty 1.x).

**Passo 2 — Live test com token** (uma chamada real contra a API):

1. Pedir o token ao usuário **uma única vez** com mensagem do tipo: *"Cola seu `<NOME>_API_TOKEN` que eu rodo um smoke test contra a API real e em seguida registro o servidor no Claude Code."*

2. Criar `scripts/smoke_test.py` com 1-2 chamadas read-only (ex.: `list_*` com `limit=2`).

3. **Você** roda o script via Bash, passando o token inline:

```bash
cd <project-dir> && <NOME>_API_TOKEN="<valor-colado>" .venv/bin/python scripts/smoke_test.py
```

4. Apresentar a saída ao usuário. Se houver erro 401/403, o token tá errado — pedir de novo. Se 200, prosseguir pro Step 7 **com o mesmo token** (não pedir de novo).

### Step 6.5: Revisão antes de entregar (vale para todos os destinos)

O smoke test prova que sobe; a revisão prova que funciona. Rode os três testes você mesmo e mostre ao usuário
só um checklist de três linhas — ele não escolhe nem configura teste. Detalhes, modelos e armadilhas em
`references/revisao.md`; roteiros prontos em `assets/revisao/`.

1. **Aguenta o uso?** — repetição, chamadas simultâneas, alvo fora do ar. Só leitura.
2. **Tudo funciona?** — cada tool contra o alvo real: muda, confere, restaura, e compara o estado antes e
   depois. Registra cada passo, para se o alvo cair, nunca chama os proibidos, só apaga o que o teste criou.
3. **O Claude acha as funções?** — só com mais de ~50 tools. Um agente busca como o Claude a partir de pedidos
   inéditos em português e inglês. **Custa ~200–350 mil tokens na versão enxuta (40 tools sorteadas); a completa
   (todas as tools) custou ~660 mil com 72 tools. Diga o número antes de rodar.** Repita só se ficar abaixo de 95%,
   e rode de novo sempre que mudar nome ou descrição das tools (ex.: depois de pôr a trava).

Checklist para o usuário (formato fixo, linguagem de gente):
> **Revisão do seu MCP**
> ✅ **Aguenta o uso:** …
> ✅ **Tudo funciona:** X de Y comandos testados de verdade; N precisam de você (abaixo)
> ✅ **O Claude acha as funções:** X de Y (ou "não se aplica: poucas funções")

Depois, uma linha por item que depende dele ("Não testei X porque apaga tudo. Testo num item de teste?").

### Step 7: Registrar localmente no Claude Code (OBRIGATÓRIO)

Use **`claude mcp add-json`**: recebe a configuração inteira num JSON e valida antes de gravar. Não use
`claude mcp add ... -e`: a flag `-e` é variadic e engole o nome do server (`missing required argument 'name'`).
Também não edite `~/.claude.json` à mão: pula a validação do CLI.

**Procedimento:**

1. **Reusar o token coletado no Step 6** — não pedir de novo. Se chegou aqui, o smoke test live passou com esse token, então tá certo.

2. Registrar no escopo do usuário (vale em qualquer pasta):

```bash
claude mcp add-json <nome-do-mcp> '{"type":"stdio","command":"/caminho/absoluto/.venv/bin/<entry-point>","args":[],"env":{"<API_TOKEN_ENV>":"<valor-coletado-do-usuario>"}}' -s user
```

Já existe um com o mesmo nome → `claude mcp remove <nome-do-mcp> -s user` antes. Validado 10/12/2026
(`add-json` com stdio e `claude -p` chamando a tool de verdade).

3. Verificar com `claude mcp list | grep <nome-do-mcp>` — esperar `✓ Connected` no output.

4. Avisar o usuário que precisa **sair e abrir de novo o Claude Code** (`/exit`) pra carregar o servidor — sem isso ele não aparece nas tools.

### Step 7.5: Entregar no Claude Desktop (.mcpb com uv), quando o destino for o Desktop

O servidor Python com Code Mode também vira um `.mcpb`: manifesto 0.4 com `"server": {"type": "uv"}`. O Desktop
roda o servidor com o **uv instalado no computador** (log de 10/12/2026: `[UV Runtime] Launching:
~/.local/bin/uv`), cria o `.venv` a partir do `uv.lock` na primeira vez e baixa o Python se faltar. O usuário não
instala dependências, mas precisa ter o uv: confira com `uv --version` e, se faltar, peça para instalar
(`curl -LsSf https://astral.sh/uv/install.sh | sh`). Não testado: computador sem uv. Modelo: `assets/mcpb-uv/`.

1. No `pyproject.toml`, o comando do servidor em `[project.scripts]` (ex.: `minha-api-mcp = "minha_api_mcp.server:main"`)
   e `main()` chamando `mcp.run()`. Gere o `uv.lock` (`uv lock`): é ele que fixa as versões no computador do usuário.
2. Copie `assets/mcpb-uv/manifest.json` e `assets/mcpb-uv/.mcpbignore` para a raiz do projeto. Troque `NOME-mcp`
   (nome do comando em `[project.scripts]`), `NOME_mcp` (pasta do pacote), `display_name`, `description`,
   `author`, o texto do token e as variáveis de `env` que o servidor lê. `icon.png` segue a regra do destino .mcpb.
   API sem token: tire `api_token` do `user_config` e do `env`.
3. Empacote e valide:

```bash
npx -y @anthropic-ai/mcpb@2.1.2 validate manifest.json
npx -y @anthropic-ai/mcpb@2.1.2 pack . <nome>.mcpb       # o .mcpbignore deixa .venv e testes de fora
```

4. Teste o pacote como o Desktop roda: desempacote (`unzip -q <nome>.mcpb -d unpacked`) e rode
   `uv run --directory unpacked <nome>` com o token no ambiente: `initialize` → `tools/list` (deve listar
   `search`, `get_schema`, `execute`) → um `execute` que chama uma função de verdade. Depois a Revisão (Step 6.5).
   Testado em 10/12/2026: pacote de 98 kB instalado no Claude Desktop por dois cliques, subiu em ~2 s e listou
   `search`, `get_schema`, `execute`; numa conversa do Desktop, o Claude achou a função pela busca e a
   executou (o log do Desktop não registra as chamadas, só a subida). Caso real: o MCP da câmera Blackmagic (215 funções) roda assim no Desktop.

Instalar: dois cliques no `.mcpb` e colar o token no formulário, como no destino .mcpb do Node.

### Step 8: Package and Document

1. Update `pyproject.toml` version
2. Write CHANGELOG.md
3. Add maintenance scripts (`scripts/update_and_regenerate.sh`)
4. Document in README: setup, Claude Desktop config, endpoint coverage table

## Decisões e limites (registrados em 15/09/2026; dependências atualizadas e testadas em 10/12/2026)

- **Dependências:** o modelo `openapi-ts` trava versões (`@modelcontextprotocol/server` 2.4.0, `agents` 0.35.1,
  `@cloudflare/workers-oauth-provider` 1.4.2, wrangler 4.172.1, zod 4.6.7, esbuild 0.28.2, typescript 7.0.2). Ao
  atualizar, mantenha o `@modelcontextprotocol/server` igual ao que o `agents` pede como peer dependency
  (`npm view agents@<versão> peerDependencies`); no `agents` 0.35.1 continua a 2.4.0, mesmo com a 2.5.0 publicada.
  Testado em 10/12/2026 (spec de teste + API falsa que registra cada chamada; `assets/openapi-ts/test/`):
  stdio 23/23 nas duas eras, Worker local 14/14, OAuth 17/17, cliente oficial do SDK 8/8, `.mcpb` validado e
  desempacotado 23/23, e o Claude Code (`claude -p`) chamando por stdio e por HTTP. Para rodar de novo:
  `cp test/spec.test.json src/spec.json`, `node test/mock.mjs &`, `npm run build:stdio`, então
  `MCP_SERVER=$PWD/mcpb/server/index.js node test/stdio.test.mjs`; com `npx wrangler dev --port 8787 --var
  API_BASE:http://127.0.0.1:8799` → `node test/worker.test.mjs`. Worker publicado e `.mcpb` ficam congelados
  com o código do dia — nada quebra sozinho. Atualize só por falha de segurança ou mudança na API.
  O caminho Python (FastMCP) é o que exige atenção a atualização.
- **Code Mode na Cloudflare** exige Dynamic Workers: beta aberto só para conta **paga** de Workers
  (taxa de US$ 0,002/Worker carregado suspensa no beta). Aluno no plano grátis não usa. Code Mode reduz
  contexto, mas **não** tira o risco de apagar/alterar.
- **Funções destrutivas:** o modelo já traz a **trava de confirmação** (`generator-lessons.md` §5): no `.mcpb`
  e no Worker pergunta antes de apagar/mandar mensagem (era 2026-07-28: `inputRequired`; era 2025 no stdio: o SDK
  traduz para `elicitation/create`), com a opção "Permitir ações irreversíveis". Limites: na aba Code em modo
  "auto" a pergunta é respondida sozinha (não protege, medido 28/09/2026); `claude -p` recusa sozinho (nada
  executa, medido 10/12/2026); cliente da era 2025 no Worker não tem sessão e **bloqueia** — pergunte ao usuário se
  libera (`"vars": {"ALLOW_DESTRUCTIVE": "true"}` no `wrangler.jsonc`). Na era 2026 a resposta volta do cliente
  sem prova criptográfica, como na era 2025: o servidor confia no cliente para representar o usuário. Proteção em qualquer cliente só com "só leitura": filtrar `src/spec.json` à mão (ainda
  não automatizado).
- **ChatGPT:** `.mcpb` não é instalado pelo ChatGPT. Ele conecta MCP remoto por URL com OAuth (CIMD ou registro
  dinâmico, PKCE S256, `iss`) ou sem login, sem token fixo em cabeçalho: use a variante OAuth (`worker-oauth.ts`).
  O fluxo OAuth foi testado localmente contra a spec (17/17, 10/12/2026) e publicado de verdade
  (Worker de teste, 18/18 pela internet). No claude.ai a conexão real funcionou de ponta a ponta em 10/12/2026:
  o claude.ai se identifica por CIMD (`client_id=https://claude.ai/oauth/mcp-oauth-client-metadata`), usa PKCE
  S256 com `scope=mcp offline_access` e `resource`, lista as tools separando leitura e gravação pelas
  annotations, e o token colado na página chegou à API. Não testados: a confirmação de tool destrutiva dentro
  do claude.ai e a conexão no ChatGPT.
- **Nome das tools:** spec sem `operationId` gera nome a partir do endereço (`get_workspace_by_credits`). Funciona;
  para nomes melhores, preencha `operationId` antes de montar (Mintlify: pelo `/llms.txt`, ver Step 1).
- **Mais de um destino ligado ao mesmo tempo** duplica as tools (Claude vê 74×N e escolhe qualquer uma). Um por ambiente.
- **Remover depois:** Cloudflare → `npx wrangler delete --name <nome>-mcp --force` e remover o conector no claude.ai;
  `.mcpb` → Claude Desktop → Configurações → Extensões → Desinstalar; local → `claude mcp remove <nome> -s user`. OAuth → apagar também o KV (`npx wrangler kv namespace delete`).

## Common Pitfalls

| Pitfall | Solution |
|---------|----------|
| Install falha na resolução citando `pydantic-monty` | Remova qualquer pin próprio de `pydantic-monty` do pyproject.toml. O extra `[code-mode]` do fastmcp traz a faixa certa (4.2.x → `>=1.1,<2`); um pin paralelo colide com ele. Medido 10/12/2026 |
| `execute` falha com `Unsupported Monty resource limits: 'max_duration_secs'` | No pydantic-monty 1.x o nome é `max_feed_duration_secs` (ou omita `limits`: o padrão já é 30 s e 100 MB). Medido 10/12/2026 |
| Servidor não sobe: `'coroutine' object has no attribute 'name'` | Um item de `discovery_tools` não é fábrica. Use `assets/categorias.py` |
| Agent can't find enum values | Include ALL values in docstrings, never truncate |
| `SyntaxError` from reserved words | Use `_safe_param_name()` for all parameter names |
| `list<enum>` not resolved | Extract inner name: `ptype[5:-1]` from `list<name>` |
| Duplicate function names | Prefix with entity name: `get_campaign_adsets` not `get_adsets` |
| Rate limits during generation | Generator creates static code — rate limits only affect runtime |
| `firecrawl map` / sitemap acham menos endpoints que o menu | Menu renderizado por JS: percorra o menu no navegador. Hotmart: map 21/30, sitemap 8/30 |
| MCP da API com token que expira falha depois de um tempo | Ler a página de autenticação; client credentials → servidor gera e renova o token no 401 |
| Envio de arquivo (`application/octet-stream`, `multipart/form-data`) volta 400 | O modelo só manda JSON: avise no checklist que essa função não funciona, ou tire-a da spec (Petstore `uploadFile`) |

## Additional Resources

### Reference Files
- **`references/architecture.md`** — Project structure, pipeline, dependencies, design decisions
- **`references/generator-patterns.md`** — Spec parsing, function generation, adapters for OpenAPI/Postman
- **`references/docs-only-extraction.md`** — Quando só há documentação (ou a spec pode estar velha): diagnóstico, ferramenta, erros comuns de doc, prova 401/404, OpenAPI com origem
- **`references/revisao.md`** — Os três testes antes de entregar (estresse, teste completo contra o alvo, modelo buscando), custo, checklist para o usuário, armadilhas medidas
- **`references/generator-lessons.md`** — Defeitos reais de gerador e como evitar; tabelas de correção; trava de irreversíveis; anotações; `categories` e termos em português
- **`references/example-brasilapi.md`** — Exemplo trabalhado e rodável: spec da BrasilAPI (12 grupos) → 16 tools geradas → Code Mode, com exemplos de uso reais pra demo

### Asset Files
- **`assets/client_template.py`** — Starter HTTP client with auth, pagination, rate limiting
- **`assets/openapi-ts/`** — OpenAPI (`src/spec.json`) → MCP com o mesmo núcleo: via Cloudflare (`worker.ts`) e `.mcpb` (`stdio.ts`); local só como nota avançada
- **`assets/revisao/`** — Roteiros da revisão vindos do bmcc-mcp (adapte endpoints, mantenha a estrutura): `stress_test.py`, `full_test.py` (foto do estado, vaivém, registro de passos, parada se o alvo cair, lista de proibidos, `--restore`), `discovery_cli.py` + `score_agent_search.py` (modelo buscando, caminho Python), `discovery_cli.mjs` + `rpc.mjs` (modelo buscando, caminho `.mcpb`: copie para `<projeto>/scripts/`, lê `unpacked/server/index.js`), `search_test.py` (busca crua, barato), `guard_test.py` (trava de confirmação do modelo `openapi-ts`, id inventado)
- **`assets/docs_to_openapi_example.py`** — Páginas de doc raspadas → OpenAPI 3.1 com `x-origem` (formato da doc Hotmart; adaptar regex)

### Reference Implementation
Public starter repo: **https://github.com/thaleslaray/meta-ads-claude-starter** — demonstrates every pattern in this skill (spec-driven generation, Code Mode, FastMCP setup). Use como base de comparação quando estiver construindo MCPs complexos.
