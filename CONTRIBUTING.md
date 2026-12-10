# Contribuindo

1. Abra uma issue descrevendo o problema ou a ideia (há um modelo para defeitos).
2. Mudança no template (`assets/openapi-ts/`): rode os testes antes do PR.

   ```bash
   cd assets/openapi-ts && npm install && cp test/spec.test.json src/spec.json
   npm run check && npm run build:stdio
   node test/mock.mjs &
   MCP_SERVER=$PWD/mcpb/server/index.js node test/stdio.test.mjs
   ```

   Para o OAuth, veja a seção "Destino — Cloudflare" do [SKILL.md](SKILL.md).
3. Mudança no `SKILL.md`: rode pelo menos um pedido de [`evals/evals.json`](evals/evals.json) com a skill nova.
4. Anote a mudança em [CHANGELOG.md](CHANGELOG.md), na seção "Não lançado".

Escreva em português, sem jargão nas mensagens que o usuário final vê.
