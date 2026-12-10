<div align="center">

# mcp-creator

**Skill do Claude Code que transforma a spec de uma API em um servidor MCP testado e pronto para instalar.**

[![Versão](https://img.shields.io/badge/vers%C3%A3o-0.4.0-blue)](CHANGELOG.md)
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
- [Os três modos](#os-três-modos)
- [Como ele testa antes de entregar](#como-ele-testa-antes-de-entregar)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Limites conhecidos](#limites-conhecidos)
- [Segurança](#segurança)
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

### Instalar com um prompt

Abra o **Claude Code** (ou a aba **Code** do Claude Desktop), cole o texto abaixo e envie:

```text
Instale a skill mcp-creator seguindo o guia
https://raw.githubusercontent.com/thaleslaray/mcp-creator/main/INSTALL.md
Leia o guia inteiro antes de rodar qualquer comando e me diga o que vai fazer.
```

### Instalação manual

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

## Os três modos

A skill entrega o MCP de um destes três jeitos. Se você não disser qual, ela pergunta.

| | `.mcpb` | Cloudflare | Code Mode |
|---|---|---|---|
| Roda onde | No seu computador | Na nuvem da Cloudflare | No seu computador |
| Usa em | Claude Desktop | claude.ai, ChatGPT, Claude Code | Claude Code, Claude Desktop |
| Melhor para | Uso pessoal, sem servidor | Usar no navegador, no celular ou com a equipe | APIs com mais de 50 funções |
| Login | Token no formulário de instalação | Token fixo ou login OAuth | Variáveis de ambiente |
| Precisa de | Node 20+ | Node 20+ e conta Cloudflare (grátis) | uv (ele baixa o Python 3.11+) |

### `.mcpb`: um arquivo para o Claude Desktop

O MCP vira um único arquivo `.mcpb`. Você dá dois cliques, o Claude Desktop abre um formulário pedindo o token
da API e pronto: as funções aparecem no Claude. Tudo roda no seu computador, o token fica guardado nele e nada
passa por servidor de terceiros. É o caminho mais simples, mas só funciona no Claude Desktop daquele computador;
não aparece no claude.ai nem no celular.

### Cloudflare: um endereço para conectar em qualquer lugar

O MCP vira um Worker na Cloudflare, com um endereço público terminado em `/mcp`. Você cola esse endereço em
Configurações → Conectores do claude.ai (ou do ChatGPT) e o MCP passa a funcionar no navegador, no app do
celular e para quem mais você der acesso. O plano gratuito da Cloudflare costuma bastar. Há duas formas de login:

- **Token fixo no cabeçalho:** mais simples, para clientes que aceitam cabeçalho (Claude Code, claude.ai).
- **Login OAuth:** o cliente abre uma página do seu Worker, a pessoa cola o token da API e o Worker guarda cifrado.
  Funciona no claude.ai e no ChatGPT sem colar token em lugar nenhum. Se a API não tem token, a página pede uma
  senha de acesso que só você sabe, para o endereço não ficar aberto a qualquer um.

### Code Mode: para APIs gigantes

Quando a API tem dezenas ou centenas de funções, mostrar todas ao Claude enche a conversa e ele escolhe pior.
No Code Mode o servidor (Python, com FastMCP) mostra só três ferramentas: **buscar** a função certa, **ver** como
ela é chamada e **executar** um pequeno programa que chama várias funções de uma vez. Foi assim que a API do Meta
Ads, com 1.265 funções, coube num MCP só. Cada execução faz até 50 chamadas; pedidos maiores são divididos.

No Claude Code ele entra com `claude mcp add-json`. No Claude Desktop ele entra como `.mcpb` com
`"manifest_version": "0.4"` e `"server": {"type": "uv"}`: o Desktop roda o Python pelo
[uv](https://docs.astral.sh/uv/) instalado no computador e baixa as dependências sozinho. Conferido em 10/12/2026 com um MCP de câmera de 215 funções instalado assim: busca e execução
funcionaram dentro do Claude Desktop. A skill monta esse pacote a partir do modelo em
[`assets/mcpb-uv/`](assets/mcpb-uv/).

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

## Segurança

Achou uma falha? Veja [SECURITY.md](SECURITY.md) antes de abrir uma issue pública.

## Contribuindo

Veja [CONTRIBUTING.md](CONTRIBUTING.md). Mudanças estão em [CHANGELOG.md](CHANGELOG.md).

## Licença

[MIT](LICENSE).
