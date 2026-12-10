# Revisão antes de entregar: os três testes

Um smoke test (3 meta-tools + 1 chamada) prova que o MCP sobe, não que funciona. No bmcc-mcp (câmera
Blackmagic, 226 tools, set/2026) o smoke passava e a revisão achou: 1 comando que derrubava o aparelho
inteiro, 9 tools quebradas desde a geração, um congelamento do servidor, a busca em português acertando
22%. Por isso a revisão é parte da entrega, não um extra.

O usuário leigo não escolhe nem configura teste. Você roda e mostra só o checklist do fim.

## Índice
1. Aguenta o uso? (estresse)
2. Tudo funciona? (teste completo contra o alvo real)
3. O Claude acha as funções? (modelo buscando)
4. O checklist para o usuário
5. Armadilhas medidas

Modelos prontos em `assets/revisao/` (vieram do bmcc-mcp: adapte nomes de endpoints, não a estrutura).

---

## 1. Aguenta o uso? — estresse, só leitura

Pergunta: o MCP continua de pé com uso pesado, repetido e simultâneo? Não muda nada no alvo.

Modelo: `assets/revisao/stress_test.py`. Cobre:
- 200 leituras seguidas e 20 simultâneas (latência p50/p95, erros)
- cliente novo a cada chamada (primeira chamada após ociosidade)
- alvo fora do ar (tempo até falhar + a mensagem é útil?)

API pública de terceiros (demonstração, gratuita): não pule o teste para "não martelar" o serviço; reduza para
30 leituras seguidas e 10 simultâneas. É pouco para o serviço e ainda mostra se o MCP aguenta chamadas ao mesmo
tempo (avaliação de 10/12/2026: um agente pulou a carga inteira na Petstore). Se um parâmetro da busca aceita
lista, chame com dois ou mais valores (ex.: duas tags) e confira o resultado: com um valor só, o defeito de
juntar a lista como "a,b" passa despercebido.
- pelo MCP de verdade, com `fastmcp.Client` via stdio: laço dentro de um `execute`, laço acima do limite de
  chamadas, cliente desistindo no meio (o servidor para o laço?), vários `execute` em paralelo,
  argumentos errados (mensagem clara, nada chega ao alvo)
- se houver canal de eventos (WebSocket/SSE): assinar algo que muda rápido e NÃO ler. No bmcc-mcp a fila de
  1000 eventos encheu em 14 s e o próximo pedido travou o servidor inteiro a 100% de CPU.

Um teste que pode congelar o processo precisa de vigia: `faulthandler.dump_traceback_later(N, exit=True)`
e o relatório gravado ANTES de cada teste, senão o travamento apaga o resultado.

## 2. Tudo funciona? — teste completo contra o alvo real

Pergunta: cada tool faz o que promete? Aqui o alvo muda de verdade, então a segurança vem primeiro.

Modelo: `assets/revisao/full_test.py`. Estrutura que funcionou:
1. **Foto do estado antes:** chame todo `get_*` com parâmetros descobertos do próprio alvo e salve em arquivo
   (se o teste morrer no meio, é o que permite devolver tudo).
2. **Leituras:** todas as tools de leitura. Separe "recusado com motivo" (4xx com mensagem) de "defeito"
   (exceção que não é o erro do cliente = bug da tool).
3. **Vaivém em cada ajuste:** muda para outro valor válido → lê de volta → restaura → lê de novo. A restauração
   precisa levar os parâmetros de caminho (canal, tela): esquecer isso deixou o áudio alterado.
   Ajustes lentos: espere até o valor aparecer (troca de modo levou 1–3 s).
4. **Valores inválidos:** recusado com mensagem, aceito e ignorado, ou ACEITO E APLICADO (o pior).
5. **Carga de escrita:** 50 mudanças seguidas e 10 diferentes ao mesmo tempo, depois restaura.
6. **Fluxos completos** que o domínio tiver (gravar e baixar, transmitir, salvar/carregar preset).
7. **Foto do estado depois** e comparação. Ignore campos voláteis (relógio, sensores).

Regras de segurança do roteiro (cada uma nasceu de um erro real):
- **Registro de cada passo ANTES de executar**, em arquivo com fsync. Quando o alvo cair, você sabe o comando.
- **Depois de cada escrita, confira se o alvo responde**; se não, pare tudo. Sem isso, o teste seguiu
  mandando comandos a um aparelho travado.
- **Lista de proibidos no próprio roteiro** (formatar, apagar tudo, alimentação elétrica, botões sem saber o que
  fazem). A restauração automática casava `get_x` com `set_x` pelo nome e tentou chamar "formatar mídia":
  só falhou por falta de parâmetro.
- **Teste a trava de confirmação** (modelo `openapi-ts`, roteiro `assets/revisao/guard_test.py`): com identificador inventado, confira sem janela →
  bloqueado, "não" → cancelado, "sim" → chega à API, opção ligada → passa direto; leitura nunca pergunta.
- **Apagar só o que o próprio teste criou**, e só com autorização do usuário nesta conversa.
- Avise antes de rodar algo que pode travar o alvo; se travar, diga o comando exato e peça o religamento.

**Sem credencial, ou credencial recusada pelo sistema de permissões:** rode o que não precisa dela (a prova de
autenticação, o erro claro sem token, a carga só de leitura contra rotas públicas) e entregue o item com ⚠️:
"0 de N testados de verdade — precisa do seu token". Não procure o token do usuário no computador. Com o token,
peça também um espaço de testes (no GPT Maker: um workspace) onde escrever à vontade; fora dele, só leitura, e
nunca mandar mensagem a pessoas reais nem gastar créditos.

**A spec mente; só o teste ao vivo mostra** (GPT Maker, set/2026): campo "opcional" que a API exige
(`jobDescription` ao criar agente, `year` no consumo de créditos) e nome trocado entre caminho e parâmetro
(caminho `{id}`, parâmetro `agentId` → a chamada ia para `/agent//transfer-rules`; o modelo agora liga os dois
sozinho). Marque o campo como obrigatório no `src/spec.json` do projeto (`required` do corpo ou `required: true` no
parâmetro) e reempacote: o MCP passa a recusar sem o campo e o Claude acerta de primeira. No Desktop, o Claude errou
a criação 1–2 vezes antes dessa correção.

O que aparece aqui e vira correção: tools que nunca funcionaram, comandos que derrubam o alvo (bloqueie no
cliente), manias do alvo (anote na descrição da tool), comandos que o alvo recusa sempre (contorne ou tire).

## 3. O Claude acha as funções? — modelo buscando

Pergunta: com as tools escondidas atrás do Code Mode, um modelo acha a certa a partir de um pedido natural?

**Só para MCP grande (mais de ~50 tools).** Com poucas, o Claude vê todas de uma vez e o teste não agrega.

**Dois caminhos, duas ferramentas de busca:**
- Caminho Python com Code Mode: `discovery_cli.py` (usa `search`/`categories` do servidor).
- Caminho padrão `.mcpb`/Cloudflare (modelo `openapi-ts`, tools soltas, sem meta-tools): `discovery_cli.mjs` +
  `rpc.mjs` (buscam por palavras no `tools/list` do servidor montado). Aqui o teste mede se nome e descrição
  bastam para escolher entre dezenas de tools. GPT Maker, 72 tools, set/2026: 80 de 80, ~270 mil tokens.

**Custo — anuncie antes, com o número:** cada agente consome ~130–200 mil tokens. Rodada completa (todas as
tools × 2 línguas): GPT Maker, 72 tools, 28/09/2026 — 1 agente escrevendo 144 pedidos + 4 buscando 36 cada =
5 agentes, ~660 mil tokens, 144 de 144. Pontue com o gabarito (`requests_key.json`) contra as respostas. O padrão da skill é a rodada enxuta: **~40 tools sorteadas,
1 pedido em português e 1 em inglês cada, 1 agente escrevendo pedidos + 1 agente buscando ≈ 200–350 mil**.
Repita só se o acerto ficar abaixo de 95%.

Como rodar (modelos em `assets/revisao/`):
1. `discovery_cli.py` dá ao agente só `search` e `categories` do MCP real (nada de `execute`).
2. Um agente escreve os pedidos a partir da lista de tools (nome, categoria, resumo), sem ver respostas nem
   glossário. Peça: pedido de ler soa como pergunta, de mudar soa como ação; evite "mostra/show" (serve para os
   dois e mede ambiguidade do pedido, não a busca).
3. Outro agente faz o papel do Claude (no caminho `.mcpb` só há `search`, sem categorias): busca em inglês, abre a categoria do candidato e compara as vizinhas
   antes de responder (é o que um assistente cuidadoso faz antes de chamar), e responde TODO pedido.
4. `score_agent_search.py` compara com o gabarito e recalcula a partir dos arquivos salvos.
5. Cada rodada usa pedidos novos. Ajustar em cima dos erros e medir de novo com os mesmos pedidos infla o número.

O que os erros ensinam (medido no bmcc-mcp, 85% → 100% em 9 rodadas):
- **Tools gêmeas com nome que não diz a diferença** (`set_frame_grids` × `set_frame_grids_put`): renomeie
  pelo que faz. Foi a maior fonte de erro.
- **Resumo de uma linha vago:** reescreva dizendo em que difere da vizinha ("para um cartão use X").
- **Duas tools que fazem a mesma coisa:** tire uma. O modelo escolhe qualquer uma e o gabarito diz que errou.
- **Pedido em português sem palavra em comum com a descrição:** termos em português (ver
  `generator-lessons.md`).

`search_test.py` é a versão barata (sem modelo: pedido cru na busca). Serve para medir o glossário, mas
subestima o uso real — o modelo reformula e navega.

## 4. O checklist para o usuário

Mostre só isto, em linguagem de gente. Nada de "estresse", "BM25", "p95".

> **Revisão do seu MCP**
> ✅ **Aguenta o uso:** 200 pedidos seguidos e 20 ao mesmo tempo, nenhum erro
> ✅ **Tudo funciona:** 99 de 107 comandos testados de verdade; 8 precisam de você (abaixo)
> ⚠️ **O Claude acha as funções:** 38 de 40. Corrigi os nomes de 2 e testei de novo: 40 de 40

Depois, só o que depende dele, uma linha cada: "Não testei 'formatar cartão' porque apaga tudo. Quer que eu
teste num cartão vazio?". Se o terceiro teste não rodou (MCP pequeno), escreva "não se aplica: poucas
funções, o Claude vê todas".

## 5. Armadilhas medidas

- **Teste o pacote atual, não uma cópia velha.** `rpc.mjs`/`discovery_cli.mjs` leem `unpacked/`; depois de cada
  `npm run pack`, apague e desempacote de novo. No GPT Maker o `unpacked/` estava sem a trava e o teste mediria a
  versão errada.
- **Confira qual servidor atendeu.** Com dois MCPs do mesmo serviço, o Claude escolhe qualquer um. A conversa da
  aba Code fica em `~/.claude/projects/<pasta>/<sessão>.jsonl` (nome da tool chamada e resultado); o chat do
  Desktop registra em `~/Library/Logs/Claude/mcp-server-<nome>.log`.

- **Permissão do sistema depende de quem roda o servidor.** No macOS, captura de câmera funcionou pela
  extensão do Claude Desktop e dava "tempo esgotado" em 100% das vezes pelo Claude Code (sem permissão de
  câmera). Teste pelo mesmo app que o usuário vai usar, e faça a mensagem de erro citar a permissão.
- **Extensão instalada ≠ código do repositório.** Mesmo número de versão, arquivos diferentes. Suba a versão
  a cada pacote e teste o pacote desempacotado, com PATH mínimo, como o Desktop roda.
- **Limites do `execute` (fastmcp 4.x, retestado no 4.2.8 em 10/12/2026):** 50 `call_tool()` por bloco (o 51º dá
  `Tool call limit exceeded`) e ~60 s por pedido no cliente; passou,
  o bloco inteiro falha e perde o parcial. Escreva isso nas instruções do servidor.
- **pytest coleta roteiros de `scripts/`** se tiverem funções `test_*`: fixe `testpaths = ["tests"]`, senão
  a suíte unitária bate no alvo real.
