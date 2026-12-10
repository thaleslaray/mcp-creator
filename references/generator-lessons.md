# Lições do gerador e boas práticas (medidas no bmcc-mcp, set/2026)

Complementa `generator-patterns.md`. Cada item aqui virou defeito real numa API de 231 endpoints.

## 1. Corpos que não são um objeto JSON com campos
O gerador só lia `application/json` com `properties`; o resto virava tool sem parâmetro que mandava corpo
vazio. 5 tools nunca funcionaram. Trate os 4 formatos:

| Spec | Parâmetro da tool | Envio |
|---|---|---|
| `application/xml` | `xml: str` | `content=xml.encode()`, `Content-Type: application/xml` |
| `application/octet-stream` | `file_path: str` | bytes do arquivo + `Content-Disposition: attachment; filename="…"` |
| objeto com `maxProperties: 1` + `additionalProperties` e `{property}` no caminho | `value` | `{property: value}` |
| `oneOf` | todos os campos das variantes, opcionais | JSON |

Rode o gerador antes e depois e faça `diff`: só as tools corrigidas podem mudar.

## 2. Nome no Python ≠ nome na API
`safe_name("input") = "input_"` estava certo na assinatura e errado no corpo: a tool mandava `{"input_": …}`.
Guarde a chave original junto do nome Python e use a chave no corpo. Teste unitário: capture o corpo enviado
(`httpx.MockTransport`) e compare com o esperado.

## 3. Respostas que não são JSON
`resp.json()` quebrava em arquivo (preset binário, XML). Olhe o `Content-Type`: JSON → json; texto/XML →
`{"text": …}`; binário → salvar em arquivo e devolver caminho e tamanho (não jogue bytes para o modelo).

## 4. Tabelas de correção que sobrevivem à regeneração
Nunca edite o código gerado à mão. Quatro tabelas num `errata.py`, aplicadas pelo gerador:
- `EXCLUDED_ENDPOINTS`: 501 no aparelho, duplicatas (PUT e POST que fazem o mesmo), o que o alvo sempre recusa,
  leituras que são só o inverso de outra.
- `RENAMES`: nome derivado da spec → nome que diz o que faz (`set_frame_grids_put` →
  `set_display_frame_grids_on`, `*_description` → `*_range`). Aplique no nome que ficou no código (regex em
  `async def X(`), depois da deduplicação, e compare a deduplicação pelo nome ORIGINAL (senão gera duplicatas).
- `SUMMARIES`: primeira linha da descrição onde a vizinha confunde, dizendo a diferença e a alternativa.
- `CRASHING_REQUESTS`: combinações que derrubam o alvo, recusadas no cliente HTTP antes de enviar (vale para
  qualquer tool que monte aquele caminho).
Notas de comportamento (valores aceitos e ignorados, resposta de erro que aplica parcialmente, efeito
atrasado) vão em `ENDPOINT_NOTES`, anexadas à descrição.

## 5. Trava de ações irreversíveis no servidor
Em Code Mode o cliente aprova só o `execute`, não as chamadas dentro dele. Então a confirmação mora no
servidor: lista de endpoints destrutivos, pedido ao usuário por elicitation ("A câmera vai apagar… Confirmar?"),
sem canal de diálogo → recusa, com variável de ambiente para liberar. A descrição da tool começa com
`DESTRUCTIVE:` (aparece no `search`). Teste unitário que falha se a regeneração perder uma trava. Ações fora da
API (ex.: apagar arquivo via FTP) entram na mesma lista.

O modelo `openapi-ts` já traz a trava (`tools.ts`): todo DELETE, mais POST/PUT cujo caminho casa com `PERIGOSO`
(mandar mensagem, abrir conversa, apagar, limpar, formatar) — ajuste a regex para a API da vez. Pergunta ao
usuário por elicitation; sem janela → "Bloqueado"; "não" → "Cancelado". A opção `allow_destructive` do
manifesto ("Permitir ações irreversíveis", desligada por padrão) vira `ALLOW_DESTRUCTIVE` e libera sem perguntar.
Medido no GPT Maker (28/09/2026): as 4 situações e um apagar real confirmado se comportaram como esperado.
**Limite:** na aba Code do Claude Desktop em modo "auto" a confirmação volta "sim" sem janela (2 testes reais,
28/09/2026; causa inferida: o próprio modo responde). Ali a trava não protege. Diga isso ao usuário; se ele quiser
proteção em qualquer cliente, a alternativa é esconder as tools perigosas até ligar a opção.
**Na Cloudflare (atualizado 10/12/2026):** com a revisão 2026-07-28 do protocolo a pergunta deixou de depender de
sessão: a tool devolve `inputRequired({ inputRequests: { confirmar: inputRequired.elicit(...) } })` e lê a resposta
com `inputResponse(ctx.mcpReq.inputResponses, "confirmar")` quando o cliente repete a chamada. Assim o Worker
**pergunta** a cliente da era 2026 (Claude Code e SDK atual). Cliente da era 2025 no Worker continua sem sessão e
**bloqueia** (testado 28/09/2026 e 10/12/2026). O mesmo código serve o stdio nas duas eras: na 2025 o SDK traduz o
`input_required` em `elicitation/create` (legacy shim). Capacidade do cliente: na era 2026 ela vem no envelope do
pedido (`ctx.mcpReq.envelope[CLIENT_CAPABILITIES_META_KEY]`), não em `getClientCapabilities()` (que fica vazio).
Liberar sem perguntar continua sendo `"vars": {"ALLOW_DESTRUCTIVE": "true"}` no `wrangler.jsonc`.
A dica de token recusado muda por destino (`createServer(..., ondeToken)`): Desktop aponta para a extensão,
Cloudflare para o cadastro do conector.

## 5b. Nome trocado entre o caminho e o parâmetro
Spec com `/agent/{id}/...` e parâmetro de caminho chamado `agentId` gera tool que monta `/agent//...` (404).
O modelo `openapi-ts` liga automaticamente quando sobra exatamente um de cada lado; no gerador Python, faça o
mesmo. Achado só no teste ao vivo (GPT Maker, `transfer_rules_list`, 28/09/2026).

## 6. Anotações e erros úteis (boas práticas do mcp-builder)
- Anotações em toda tool: `readOnlyHint` para leituras, `destructiveHint` para as travadas, `idempotentHint`,
  `openWorldHint`. O modelo `openapi-ts` já emite: GET = só leitura; destrutiva = todo DELETE + o que casa com `PERIGOSO`. GET que muda estado
  (GPT Maker `.../active`, `.../sync-tools`) vai em `GET_QUE_MUDA` no `tools.ts`.
- Mensagem para API fora do ar e dica de token no 401/403: já no modelo `openapi-ts`.
- Erro que diz o que fazer: o motivo da API + dica ("400: Invalid value 'Banana'. Must be one of: …. Confira
  com get_schema"; "Não alcanço a câmera em X. Confira se está ligada ou defina BMCC_HOST").
- Instruções do servidor com os limites do `execute` e o jeito de achar tools.

## 7. Encontrar as tools com Code Mode
A busca do FastMCP é BM25: casa palavras. Três reforços, medidos juntos de 85% → 100% com modelo buscando:
- **4ª meta-tool `categories`** (padrão da Cloudflare: percorrer por estrutura em vez de só ranquear).
  Cada tool recebe uma tag de categoria com nome em PT/EN; `categories()` lista as categorias,
  `categories(name="lente")` lista as tools daquela com a primeira linha da descrição (≥170 caracteres, senão
  corta a frase que diferencia). A `GetTags` pronta do FastMCP despeja o catálogo inteiro — não serve.
  Precisa receber `ctx: Context` tipado, senão falha com `'NoneType' object has no attribute 'fastmcp'`.
  E entra em `discovery_tools` como **fábrica** (recebe `get_catalog`, devolve `Tool.from_function(...)`); a função
  crua derruba o servidor ao subir (`'coroutine' object has no attribute 'name'`). Pronta em `assets/categorias.py`
  (retestada no fastmcp 4.2.8 em 10/12/2026).
- **Termos em português** anexados à descrição na hora de registrar (`PT: …`), vindos de um glossário do
  domínio (não dos pedidos de teste). Busca crua em português: 22% → 75%.
- **Instrução:** "busque em inglês; tente 2–3 formulações; depois abra a categoria".

## 8. Ícone do .mcpb
O Claude Desktop já desenha uma caixa escura e põe o ícone dentro com margem. Então o `icon.png` (512×512) vai
**com fundo transparente e o logo encostando nas bordas** (o lado maior ocupa 100%). Fundo branco ou margem própria
vira "caixa dentro da caixa" e o logo fica minúsculo — aconteceu no bmcc-mcp e de novo no GPT Maker (28/09/2026).
Logo oficial: `firecrawl_scrape` com `formats: ["branding"]` no site da marca (o favicon SVG costuma ser o símbolo).
