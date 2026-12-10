# Changelog

Formato [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/), versões [SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.4.0] - 2026-12-10

Primeira versão publicada como release no GitHub.

### Adicionado
- Instalação com um prompt (`INSTALL.md`) e release automática com a skill compactada.
- Code Mode empacotado como `.mcpb` para o Claude Desktop (manifesto 0.4 com uv), modelo em `assets/mcpb-uv/`.
- README, CHANGELOG, CONTRIBUTING, SECURITY, licença MIT e modelos de issue e PR.
- Modo senha (`ACCESS_PASSWORD`) no login OAuth para APIs sem token.
- Avaliação com login OAuth (JSONPlaceholder) em `evals/evals.json`.

### Corrigido
- Lista em parâmetro de busca agora repete o parâmetro (`tags=a&tags=b`) em vez de juntar como `a,b`.

### Alterado
- Revisão: em API pública de terceiros, o teste de carga é reduzido em vez de pulado; listas são testadas com dois ou mais valores.

## [0.3.0] - 2026-12-10

### Adicionado
- Protocolo MCP 2026-07-28 nos dois templates, mantendo 2025-11-25.
- Confirmação de ação destrutiva por MRTR (`input_required`).
- Variante com login OAuth na Cloudflare (`worker-oauth.ts`), testada de ponta a ponta no claude.ai.
- Testes automáticos do template (stdio, Worker, OAuth, SDK oficial).

### Alterado
- Node 20+, Python 3.11+, FastMCP 4.2.8 com `max_feed_duration_secs` e categorias como fábrica.
- Instalação no Claude Code com `claude mcp add-json`.

## [0.2.2] - 2026-12-10

Versão anterior ao histórico deste arquivo.
