"""Stress test for bmcc-mcp against the live camera. READ-ONLY: never changes a camera setting.

    .venv/bin/python scripts/stress_test.py              # every test
    .venv/bin/python scripts/stress_test.py rest ws      # only tests whose name contains a word

Covers what the unit tests and evals don't: repetition, concurrency, cold start, unreachable
camera, WebSocket back-pressure, and the Code Mode `execute` path (long loops, client-side
timeouts, parallel calls, bad arguments). Frame capture is NOT exercised here: it needs macOS
Camera permission, which only the Claude Desktop extension has, and a capture loop can wedge
the camera's USB feed (seen 2026-09-27 after ~20 captures in 20 s).

Results are printed and saved to docs/stress-report.json.
"""

import asyncio
import json
import os
import socket
import statistics
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from bmcc_mcp.client import BMCCClient, CameraError  # noqa: E402
from bmcc_mcp.ws import WSManager  # noqa: E402

HOST = os.environ.get("BMCC_HOST", "Cinema-Camera-6K.local")
READS = ["/video/iso", "/video/whiteBalance", "/video/shutter", "/lens/iris",
         "/transports/0/timecode", "/system/product", "/media/active", "/transports/0/record"]


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    return round(values[min(len(values) - 1, int(len(values) * p))] * 1000, 1)


def latency(values: list[float]) -> dict:
    return {"n": len(values), "p50_ms": pct(values, 0.5), "p95_ms": pct(values, 0.95),
            "max_ms": pct(values, 1.0)}


async def timed_get(client: BMCCClient, path: str) -> tuple[float, str | None]:
    t = time.perf_counter()
    try:
        await client.get(path)
        return time.perf_counter() - t, None
    except Exception as e:  # noqa: BLE001 — we are counting every failure
        return time.perf_counter() - t, f"{type(e).__name__}: {str(e)[:120]}"


# --- REST -------------------------------------------------------------------------------------

async def test_rest_sequential(n: int = 200) -> dict:
    client = BMCCClient()
    times, errors = [], []
    for i in range(n):
        dt, err = await timed_get(client, READS[i % len(READS)])
        times.append(dt)
        if err:
            errors.append(err)
    await client.close()
    return {"requests": n, "errors": len(errors), "first_errors": errors[:3], **latency(times)}


async def test_rest_concurrent(width: int = 20, rounds: int = 3) -> dict:
    client = BMCCClient()
    times, errors = [], []
    t0 = time.perf_counter()
    for _ in range(rounds):
        results = await asyncio.gather(*(timed_get(client, READS[i % len(READS)]) for i in range(width)))
        for dt, err in results:
            times.append(dt)
            if err:
                errors.append(err)
    await client.close()
    return {"parallel": width, "rounds": rounds, "errors": len(errors), "first_errors": errors[:3],
            "wall_s": round(time.perf_counter() - t0, 2), **latency(times)}


async def test_rest_cold_start(n: int = 10) -> dict:
    """A fresh client per request, as after an idle period or a server restart."""
    out = {}
    try:
        ip = socket.getaddrinfo(HOST, 80, socket.AF_INET)[0][4][0]
    except OSError as e:
        ip = None
        out["resolve_error"] = str(e)
    for label, host in (("by_name", HOST), ("by_ip", ip)):
        if host is None:
            continue
        times, errors = [], []
        for _ in range(n):
            client = BMCCClient(host=host)
            dt, err = await timed_get(client, "/system/product")
            await client.close()
            times.append(dt)
            if err:
                errors.append(err)
            await asyncio.sleep(0.5)
        out[label] = {"host": host, "errors": len(errors), "first_errors": errors[:2], **latency(times)}
    return out


async def test_rest_unreachable() -> dict:
    out = {}
    for label, host in (("unknown_local_name", "nao-existe-bmcc.local"), ("silent_ip", "10.255.255.1")):
        client = BMCCClient(host=host)
        dt, err = await timed_get(client, "/video/iso")
        await client.close()
        out[label] = {"seconds_to_fail": round(dt, 1), "error": err}
    return out


# --- WebSocket --------------------------------------------------------------------------------

async def test_ws_concurrent_requests() -> dict:
    """Two different requests in flight at once: does each caller get its own answer?"""
    mgr = WSManager()
    asked = ["listSubscriptions", "listProperties", "listSubscriptions", "listProperties"]
    calls = [mgr.list_subscriptions() if a == "listSubscriptions" else mgr.list_properties() for a in asked]
    results = await asyncio.gather(*calls, return_exceptions=True)
    got = [r.get("data", {}).get("action") if isinstance(r, dict) else f"{type(r).__name__}" for r in results]
    await mgr.close()
    return {"asked": asked, "got": got, "mismatches": sum(a != g for a, g in zip(asked, got))}


async def test_ws_backpressure(wait_s: int = 45) -> dict:
    """Subscribe to fast-changing properties and don't poll, like an agent that forgot to."""
    mgr = WSManager()
    props = ["/transports/0/timecode", "/camera/motionSensor/euler"]
    await mgr.subscribe(props)
    t0 = time.perf_counter()
    samples = []
    while time.perf_counter() - t0 < wait_s:
        await asyncio.sleep(5)
        samples.append({"t": round(time.perf_counter() - t0), "buffered": len(mgr._changes)})
    # What an agent gets from the next poll: the oldest queued event, not the current value.
    oldest = await mgr.poll(timeout=1)
    # Printed now because the next request may freeze the process (the watchdog then ends it).
    print(json.dumps({"samples": samples, "next_poll_returned": oldest,
                      "camera_timecode_now": (await BMCCClient().get("/transports/0/timecode"))},
                     default=str), flush=True)
    t = time.perf_counter()
    try:
        await mgr.list_subscriptions()
        after = {"ok": True, "seconds": round(time.perf_counter() - t, 1)}
    except BaseException as e:  # noqa: BLE001
        after = {"ok": False, "seconds": round(time.perf_counter() - t, 1), "error": type(e).__name__}
    try:
        await asyncio.wait_for(mgr.unsubscribe(props), timeout=10)
        cleaned = True
    except BaseException:  # noqa: BLE001
        cleaned = False
    await mgr.close()
    return {"subscribed": props, "samples": samples,
            "next_poll_returned": oldest, "request_after_wait": after, "unsubscribe_ok": cleaned}


# --- MCP end to end (Code Mode over stdio) ----------------------------------------------------

class _Counter(BaseHTTPRequestHandler):
    """Stands in for the Mesa: counts requests, answers slowly so a loop outlives the client."""
    hits = 0

    def do_GET(self):  # noqa: N802
        type(self).hits += 1
        time.sleep(0.4)
        body = b'{"sources": [], "program": null}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _text(result) -> str:
    return " ".join(getattr(c, "text", "") for c in result.content)[:300]


async def test_mcp_end_to_end() -> dict:
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport

    counter = ThreadingHTTPServer(("127.0.0.1", 0), _Counter)
    threading.Thread(target=counter.serve_forever, daemon=True).start()
    env = {**os.environ, "BMCC_MESA_URL": f"http://127.0.0.1:{counter.server_address[1]}"}
    transport = StdioTransport(command=str(ROOT / ".venv/bin/bmcc-mcp"), args=[], env=env, cwd=str(ROOT))
    out: dict = {}

    async with Client(transport) as c:
        out["tools_visible"] = [t.name for t in await c.list_tools()]

        # 1-2. Loops of reads inside one execute, below and above the Code Mode call cap.
        for n in (45, 60):
            t = time.perf_counter()
            r = await c.call_tool("execute", {"code": (
                f"n = 0\nfor i in range({n}):\n    await call_tool('get_iso', {{}})\n    n += 1\nreturn n")},
                raise_on_error=False, timeout=120)
            out[f"loop_{n}_reads"] = {"seconds": round(time.perf_counter() - t, 1), "result": _text(r),
                                      "error": r.is_error}

        # 3. The client gives up after 5 s: does the server keep running the loop?
        _Counter.hits = 0
        t = time.perf_counter()
        try:
            await c.call_tool("execute", {"code": (
                "for i in range(45):\n    await call_tool('mesa_state', {})\nreturn 'done'")}, timeout=5)
            cancel = {"client_timed_out": False}
        except Exception as e:  # noqa: BLE001
            cancel = {"client_timed_out": True, "error": type(e).__name__}
        cancel["hits_when_client_gave_up"] = _Counter.hits
        await asyncio.sleep(10)
        cancel["hits_10s_later"] = _Counter.hits
        await asyncio.sleep(10)
        cancel["hits_20s_later"] = _Counter.hits
        cancel["seconds"] = round(time.perf_counter() - t, 1)
        out["client_timeout_orphan"] = cancel

        # 4. Parallel executes on one connection.
        t = time.perf_counter()
        code = "n = 0\nfor i in range(20):\n    await call_tool('get_white_balance', {})\n    n += 1\nreturn n"
        rs = await asyncio.gather(*(c.call_tool("execute", {"code": code}, raise_on_error=False, timeout=120)
                                    for _ in range(5)), return_exceptions=True)
        out["parallel_5x20"] = {"seconds": round(time.perf_counter() - t, 1),
                                "results": [(_text(r) if not isinstance(r, BaseException) else type(r).__name__)
                                            for r in rs]}

        # 5. Bad arguments never reach the camera; are the messages usable?
        bad = {
            "wrong_type": "return await call_tool('set_iso', {'iso': 'abc'})",
            "unknown_param": "return await call_tool('get_iso', {'bogus': 1})",
            "missing_param": "return await call_tool('set_iso', {})",
            "unknown_tool": "return await call_tool('set_isso', {'iso': 800})",
        }
        out["bad_arguments"] = {}
        for label, code in bad.items():
            r = await c.call_tool("execute", {"code": code}, raise_on_error=False, timeout=30)
            out["bad_arguments"][label] = {"error": r.is_error, "message": _text(r)}

    counter.shutdown()
    return out


async def test_mcp_ws_freeze() -> dict:
    """Through the real server: an unpolled subscription, then one WS request. Do other tools survive?"""
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport

    transport = StdioTransport(command=str(ROOT / ".venv/bin/bmcc-mcp"), args=[], cwd=str(ROOT))
    out: dict = {}

    async def probe(label: str, code: str) -> None:
        t = time.perf_counter()
        try:
            r = await c.call_tool("execute", {"code": code}, raise_on_error=False, timeout=10)
            out[label] = {"answered": True, "seconds": round(time.perf_counter() - t, 1), "result": _text(r)[:120]}
        except Exception as e:  # noqa: BLE001
            out[label] = {"answered": False, "seconds": round(time.perf_counter() - t, 1), "error": type(e).__name__}

    c = Client(transport)
    await c.__aenter__()
    await probe("get_iso_before", "return await call_tool('get_iso', {})")
    await probe("subscribe", "return (await call_tool('ws_subscribe', {'properties': "
                             "['/transports/0/timecode', '/camera/motionSensor/euler']}))['data']['success']")
    await asyncio.sleep(20)
    await probe("get_iso_after_20s", "return await call_tool('get_iso', {})")
    await probe("ws_list_subscriptions", "return await call_tool('ws_list_subscriptions', {})")
    await probe("get_iso_after_ws_request", "return await call_tool('get_iso', {})")
    await probe("get_iso_again_15s_later", "return await call_tool('get_iso', {})")
    try:  # a frozen server never answers the shutdown either
        await asyncio.wait_for(c.__aexit__(None, None, None), timeout=10)
    except BaseException:  # noqa: BLE001
        out["server_left_frozen"] = True
    return out


TESTS = {  # the two that freeze go last; ws_backpressure ends the process (watchdog)
    "rest_sequential": test_rest_sequential,
    "rest_concurrent": test_rest_concurrent,
    "rest_cold_start": test_rest_cold_start,
    "rest_unreachable": test_rest_unreachable,
    "ws_concurrent_requests": test_ws_concurrent_requests,
    "mcp_end_to_end": test_mcp_end_to_end,
    "mcp_ws_freeze": test_mcp_ws_freeze,
    "ws_backpressure": test_ws_backpressure,
}


# A test that freezes the event loop can't time itself out: a watchdog thread dumps the stack
# and ends the process, and the report (saved before each test) names the test that froze.
BUDGET_S = {"ws_backpressure": 120, "mcp_end_to_end": 420, "mcp_ws_freeze": 150}


async def main(filters: list[str]) -> None:
    import faulthandler

    out = ROOT / "docs" / "stress-report.json"
    report = {"camera": HOST, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "tests": {}}
    for name, fn in TESTS.items():
        if filters and not any(f in name for f in filters):
            continue
        print(f"== {name}", flush=True)
        report["tests"][name] = {"frozen": "the process was stopped by the watchdog during this test"}
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        faulthandler.dump_traceback_later(BUDGET_S.get(name, 60), exit=True)
        t = time.perf_counter()
        try:
            result = await fn()
        except BaseException as e:  # noqa: BLE001 — a crashing test is a result too
            result = {"crashed": f"{type(e).__name__}: {e}"}
        faulthandler.cancel_dump_traceback_later()
        result["test_seconds"] = round(time.perf_counter() - t, 1)
        report["tests"][name] = result
        print(json.dumps(result, ensure_ascii=False, default=str), flush=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    print(f"saved {out}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
