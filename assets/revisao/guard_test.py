"""Testa a trava de confirmação do modelo openapi-ts (GPT Maker, 28/09/2026). Nada real é apagado: usa id inventado.

    API_TOKEN=... python guard_test.py <server/index.js> <tool_de_apagar> <parametro_id> [tool_de_leitura]
Esperado: sem janela -> Bloqueado; "não" -> Cancelado; "sim" -> chega à API (404 do id falso);
ALLOW_DESTRUCTIVE=true -> passa direto; leitura nunca pergunta. Precisa do fastmcp (cliente com elicitation).
"""
import asyncio, os, sys
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

SERVER, TOOL, PARAM = sys.argv[1:4]
READ = sys.argv[4] if len(sys.argv) > 4 else None
FAKE = {PARAM: "0" * 32}
asked = []


def client(env=None, answer=None):
    t = StdioTransport(command="node", args=[SERVER], env={**os.environ, **(env or {})})
    if answer is None:
        return Client(t)

    async def handler(message, response_type, params, context):
        asked.append(message)
        return answer
    return Client(t, elicitation_handler=handler)


async def run(c, tool, args):
    r = await c.call_tool(tool, args, raise_on_error=False)
    return " ".join(getattr(x, "text", "") for x in r.content)[:160]


async def main():
    async with client({"ALLOW_DESTRUCTIVE": "false"}) as c:
        print("1 sem janela   =>", await run(c, TOOL, FAKE))
    async with client({"ALLOW_DESTRUCTIVE": "false"}, {"confirmar": False}) as c:
        print("2 usuário não  =>", await run(c, TOOL, FAKE))
    async with client({"ALLOW_DESTRUCTIVE": "false"}, {"confirmar": True}) as c:
        print("3 usuário sim  =>", await run(c, TOOL, FAKE))
        if READ:
            n = len(asked); await run(c, READ, {}); print("  leitura perguntou?", len(asked) > n)
    async with client({"ALLOW_DESTRUCTIVE": "true"}) as c:
        print("4 opção ligada =>", await run(c, TOOL, FAKE))
    print("janelas:", len(asked))

asyncio.run(main())
