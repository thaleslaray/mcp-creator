"""The MCP's discovery tools from the shell, for the agent-in-the-loop search test.

    .venv/bin/python scripts/discovery_cli.py search "white balance"
    .venv/bin/python scripts/discovery_cli.py categories [name]
Talks to the real server over stdio; never calls execute (no camera access).
"""

import asyncio
import sys
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

ROOT = Path(__file__).resolve().parent.parent


async def main(cmd: str, arg: str | None) -> None:
    if cmd not in ("search", "categories"):
        sys.exit("use: search <query> | categories [name]")
    args = {"query": arg or "", "limit": 8} if cmd == "search" else ({"name": arg} if arg else {})
    async with Client(StdioTransport(command=str(ROOT / ".venv/bin/bmcc-mcp"), args=[], cwd=str(ROOT))) as c:
        r = await c.call_tool(cmd, args, raise_on_error=False)
        print(r.content[0].text)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2] if len(sys.argv) > 2 else None))
