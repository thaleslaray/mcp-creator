# Guia de instalação para o agente

Este arquivo é para o **agente de código** (Claude Code ou a aba Code do Claude Desktop) instalar a skill **mcp-creator** no computador da pessoa. Se você é uma pessoa, a [instalação manual do README](https://github.com/thaleslaray/mcp-creator#instalação-manual) é mais simples.

A skill só gera código no computador da pessoa; ela não publica nada nem pede senha durante a instalação.

## Regras (valem do começo ao fim)

1. **Antes do primeiro comando**, mande à pessoa esta mensagem e espere ela dizer que pode:
   > Vou instalar a skill mcp-creator em `~/.claude/skills/mcp-creator`, baixando do GitHub. Posso começar?
2. **Pare e pergunte** quando a pasta de destino já existir, quando um comando pedir senha, `sudo` ou login, ou quando um comando falhar.
3. **Não use `sudo`.**
4. Use **só** o endereço deste guia: `https://github.com/thaleslaray/mcp-creator.git`.
5. Fale com a pessoa em português do Brasil, em frases curtas e sem jargão.

## O que este guia escreve

| Caminho | O que é |
|---|---|
| `~/.claude/skills/mcp-creator` | A skill (uma cópia do repositório) |

## Passo 1: conferir se já existe

macOS ou Linux:

```bash
test -d ~/.claude/skills/mcp-creator && echo JA_EXISTE || echo LIVRE
```

Windows (PowerShell):

```powershell
if (Test-Path "$env:USERPROFILE\.claude\skills\mcp-creator") { "JA_EXISTE" } else { "LIVRE" }
```

Se der `JA_EXISTE`, pergunte à pessoa se ela quer **atualizar** (passo 2B) ou parar.

## Passo 2A: instalar

macOS ou Linux:

```bash
mkdir -p ~/.claude/skills && git clone https://github.com/thaleslaray/mcp-creator.git ~/.claude/skills/mcp-creator
```

Windows (PowerShell):

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.claude\skills" | Out-Null; git clone https://github.com/thaleslaray/mcp-creator.git "$env:USERPROFILE\.claude\skills\mcp-creator"
```

## Passo 2B: atualizar (só se a pessoa pediu)

```bash
git -C ~/.claude/skills/mcp-creator pull --ff-only
```

Se o `pull` recusar por mudança local, pare e conte à pessoa: não apague nada.

## Passo 3: dizer à pessoa o que fazer agora

> Pronto. Feche e abra o Claude Code (ou comece uma conversa nova na aba Code) e peça, por exemplo: "Cria um MCP da BrasilAPI, só CEP e feriados, para o Claude Desktop." O caminho padrão precisa do Node 20 ou mais novo.
