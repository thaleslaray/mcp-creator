"""Can the Code Mode search find every tool from a natural request, in English and Portuguese?

    .venv/bin/python scripts/search_test.py [top_n] [queries.json]
One en + one pt request per tool, each set written by an agent that saw only the tool summaries.
search_queries_tuning.json guided the Portuguese glossary (ptbr.py); search_queries.json (default) was
written afterwards and never used for tuning: it is the honest measure. A hit = tool in the first top_n.
"""

import asyncio
import json
import re
import sys
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

ROOT = Path(__file__).resolve().parent.parent


async def main(top: int) -> None:
    cases = json.loads((ROOT / "scripts" / QUERIES).read_text())
    t = StdioTransport(command=str(ROOT / ".venv/bin/bmcc-mcp"), args=[], cwd=str(ROOT))
    misses = {"en": [], "pt": []}
    async with Client(t) as c:
        for case in cases:
            for lang in ("en", "pt"):
                r = await c.call_tool("search", {"query": case[lang], "limit": top})
                names = re.findall(r"^- ([a-z_0-9]+):", r.content[0].text, re.M)
                if case["name"] not in names:
                    misses[lang].append({"tool": case["name"], "query": case[lang], "got": names[:3]})
    n = len(cases)
    report = {"top": top, "tools": n, "en_hits": n - len(misses["en"]), "pt_hits": n - len(misses["pt"]),
              "misses": misses}
    (ROOT / "docs/search-test-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(f"top {top}: inglês {report['en_hits']}/{n}, português {report['pt_hits']}/{n}")


QUERIES = sys.argv[2] if len(sys.argv) > 2 else "search_queries.json"

if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 5))
