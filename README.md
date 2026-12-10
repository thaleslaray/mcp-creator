<div align="center">

# mcp-creator

**Skill do Claude Code que transforma a spec de uma API em um servidor MCP testado e pronto para instalar.**

[![Versão](https://img.shields.io/badge/vers%C3%A3o-0.3.0-blue)](CHANGELOG.md)
[![Protocolo MCP](https://img.shields.io/badge/MCP-2026--07--28-6f42c1)](https://modelcontextprotocol.io/specification)
[![Node](https://img.shields.io/badge/node-%E2%89%A520-339933)](https://nodejs.org)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green)](LICENSE)

<img src="docs/fluxo.svg" alt="Spec da API vira servidor MCP, testado e entregue no Claude Desktop, claude.ai ou Claude Code" width="760">

</div>

<details>
<summary>Sumário</summary>

- [Por que usar](#por-que-usar)
- [Instalação](#instalação)
- [Uso](#uso)
- [Destinos](#destinos)
- [Como ele testa antes de entregar](#como-ele-testa-antes-de-entregar)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Limites conhecidos](#limites-conhecidos)
- [Contribuindo](#contribuindo)

</details>

## Por que usar

Você aponta uma API e recebe um MCP que **já foi testado contra ela**: cada função chamada de verdade, carga
simultânea, API fora do ar e confirmação antes de qualquer ação que apaga ou envia algo. No fim vem um checklist
de três linhas em português, sem jargão, dizendo o que funciona e o que depende de você.

- Fala as duas versões do protocolo: **2026-07-28** (sem sessão, confirmação por MRTR) e **2025-11-25**.
- Funciona com spec OpenAPI, coleção Postman ou só a documentação do site.
- Login OAuth pronto para conectar no claude.ai e no ChatGPT pela Cloudflare.

## Instalação

```bash
git clone https://github.com/thaleslaray/mcp-creator.git ~/.claude/skills/mcp-creator
```

Abra o Claude Code de novo. A skill aparece como `mcp-creator`. Para atualizar:

```bash
git -C ~/.claude/skills/mcp-creator pull
```

> [!NOTE]
> O caminho padrão precisa só de Node 20 ou mais novo. Python 3.11 e uv só entram no caminho avançado (Code Mode).

## Uso

Peça em linguagem normal, no Claude Code:

```text
Cria um MCP da BrasilAPI, só CEP, CNPJ e feriados, para o Claude Desktop.
```

```text
Faz um MCP da API da Hotmart para usar no claude.ai com login, rodando na Cloudflare.
```

Se você não disser o destino, a skill pergunta.

## Destinos

| Destino | Para quem | Login |
|---|---|---|
| `.mcpb` | Claude Desktop neste computador | Token da API no formulário de instalação |
| Cloudflare Worker | claude.ai, ChatGPT, Claude Code remoto | Token fixo no cabeçalho ou OAuth (token da API ou senha de acesso para API pública) |
| Python com Code Mode | APIs com dezenas ou centenas de funções | Variáveis de ambiente |

> [!WARNING]
> Funções que apagam, enviam ou cobram pedem confirmação ao usuário antes de executar. Num cliente que não sabe
> perguntar, elas ficam bloqueadas, a não ser que você ligue "Permitir ações irreversíveis".

## Como ele testa antes de entregar

| Teste | O que prova |
|---|---|
| Aguenta o uso | Leituras repetidas e simultâneas, API fora do ar com mensagem clara |
| Tudo funciona | Cada função chamada contra a API real, com limpeza do que criou |
| O Claude acha | Busca de funções por um modelo (só acima de 50 funções) |

Os testes do próprio template ficam em [`assets/openapi-ts/test/`](assets/openapi-ts/test/). As avaliações da skill
(pedidos de exemplo e critérios) ficam em [`evals/evals.json`](evals/evals.json).

## Estrutura do repositório

```text
SKILL.md                  instruções que o Claude segue
references/               leitura sob demanda (arquitetura, revisão, lições)
assets/openapi-ts/        template TypeScript: stdio, Worker, OAuth e testes
assets/revisao/           roteiros de teste usados na revisão
evals/evals.json          pedidos de exemplo para avaliar a skill
```

## Limites conhecidos

- Envio de arquivo (`multipart/form-data`, `application/octet-stream`) não funciona: o template só manda JSON.
- A confirmação de ação destrutiva dentro do claude.ai e a conexão no ChatGPT ainda não foram testadas.
- O `.mcpb` foi validado e testado desempacotado, mas não instalado pela tela do Claude Desktop.

## Contribuindo

Veja [CONTRIBUTING.md](CONTRIBUTING.md). Mudanças estão em [CHANGELOG.md](CHANGELOG.md).

## Licença

[MIT](LICENSE).
