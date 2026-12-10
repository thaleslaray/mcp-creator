"""Calls every tool against the live camera and puts every setting back. CHANGES THE CAMERA while it runs.

    .venv/bin/python scripts/full_test.py [section ...]    # sections: reads writes invalid load record stream preset

What it does:
- reads: every read tool (118 generated + hand-written), required params filled from the camera.
- writes: each setting changed to another valid value, read back, restored, read back again.
- invalid: out-of-range and wrong values: rejected, or accepted and ignored?
- load: 50 quick writes in a row, 10 different writes at once.
- record: record_clip (2 s, downloaded to a temp folder and deleted) + transport record/stop.
- stream: livestream to this Mac, one frame, stop, restore the platform.
- preset: save a test preset, read it, load it, delete it (allowed only for its own test preset).
Never: format media, phantom power, panel button presses, reset slate data of recorded clips.
Frame capture needs macOS Camera permission (Claude Desktop only): not covered here.

Before and after, the full camera state is read and compared; volatile fields are ignored.
Results: docs/full-test-report.json.
"""

import asyncio
import importlib
import inspect
import json
import os
import pkgutil
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from bmcc_mcp.client import CameraError  # noqa: E402
from bmcc_mcp.server import get_client  # noqa: E402

TOOLS = {}
for _, _mod_name, _ in pkgutil.iter_modules([str(ROOT / "src/bmcc_mcp/tools")]):
    _mod = importlib.import_module(f"bmcc_mcp.tools.{_mod_name}")
    for _n, _f in inspect.getmembers(_mod, inspect.iscoroutinefunction):
        if not _n.startswith("_") and _f.__module__ == _mod.__name__:
            TOOLS[_n] = _f
from bmcc_mcp.discovery import discover_cameras  # noqa: E402

TOOLS["discover_cameras"] = discover_cameras
from bmcc_mcp.errata import RENAMES  # noqa: E402
for _old, _new in RENAMES.items():  # the test code still uses the spec-derived names
    if _new in TOOLS:
        TOOLS.setdefault(_old, TOOLS[_new])

REPORT: dict = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "sections": {}}
VOLATILE = ("timecode", "motionSensor", "remaining", "clipCount", "clips", "power", "duration", "detectedFaces",
            "autoFocus/target", "state", "cache", "bitrate", "workingset", "lastClip", "clipIndex", "euler",
            "horizon", "livestreams/0", "event/list", "slates/nextClip")


STEP_LOG = Path("/tmp/bmcc_full_test_steps.log")  # written BEFORE each call: names the one that kills the camera


def log_step(text: str) -> None:
    with open(STEP_LOG, "a") as f:
        f.write(f"{time.strftime('%H:%M:%S')} {text}\n")
        f.flush()
        os.fsync(f.fileno())


# Hard stop, whatever calls it (a restore once matched get_devices_doformat -> set_devices_doformat by name;
# it failed on missing arguments before reaching the camera, and the guard would have blocked it).
# Buttons, slate resets and platform deletes: allowed by the user on 2026-09-28 (delete_test.py).
NEVER = {"set_devices_doformat", "set_channel_phantom_power"}
NEVER_PREFIXES = ()


class CameraDown(Exception):
    """The camera API stopped answering right after a command: stop everything."""


async def call(tool: str, /, **kw):
    """(ok, value-or-error, kind): kind is ok / rejected (camera said no, clean message) / bug."""
    write = not tool.startswith("get_")
    if tool in NEVER or tool.startswith(NEVER_PREFIXES):
        raise RuntimeError(f"full_test must never call {tool}")
    if write:
        log_step(f"{tool} {json.dumps(kw, default=str)}")
    try:
        result = True, await TOOLS[tool](**kw), "ok"
    except CameraError as e:
        result = False, str(e)[:200], "rejected"
    except Exception as e:  # noqa: BLE001 — any other exception is a tool bug
        result = False, f"{type(e).__name__}: {str(e)[:200]}", "bug"
    if write:
        try:
            await get_client().get("/system/product")
        except CameraError as e:
            log_step(f"CAMERA DOWN after {tool}: {e}")
            raise CameraDown(f"camera API down right after {tool} {kw}: {e}") from None
    return result


async def get(path: str):
    for attempt in range(5):
        try:
            return await get_client().get(path)
        except CameraError as e:
            if "404" not in str(e) or attempt == 4:
                raise
            await asyncio.sleep(1)


# --- state snapshot ---------------------------------------------------------------------------

async def snapshot(params: dict) -> dict:
    state = {}
    for name, f in sorted(TOOLS.items()):
        if not name.startswith("get_") or "description" in name or "supported" in name:
            continue
        for kw in param_sets(name, f, params):
            ok, val, _ = await call(name, **kw)
            if ok:
                state[f"{name}{json.dumps(kw, sort_keys=True) if kw else ''}"] = val
    return state


def diff_states(before: dict, after: dict) -> list:
    out = []
    for k in sorted(set(before) | set(after)):
        if any(v in k for v in ("timecode", "motion_sensor", "clips", "power", "detected_faces", "auto_focus_target",
                                "livestreams", "workingset", "list", "last_clip", "clip_index", "devices_media",
                                "slates_clips", "event", "focus_auto_focus", "doformat", "transports_playback",
                                "get_focus")):  # autofocus (TrackFace) moves focus on its own
            continue
        if before.get(k) != after.get(k):
            out.append({"what": k, "before": before.get(k), "after": after.get(k)})
    return out


# --- params -----------------------------------------------------------------------------------

async def discover_params() -> dict:
    p = {}
    p["channels"] = list(range((await get("/audio/channels"))["channels"]))
    p["displays"] = (await get("/monitoring/display"))["displays"]
    active = await get("/media/active")
    p["device"] = active["deviceName"]
    clips = (await get("/clips"))["clips"]
    p["clip_path"] = clips[0]["filePath"] if clips else None
    p["clip_ids"] = [c["clipUniqueId"] for c in clips[:2]]
    p["platform"] = ((await get("/livestreams/platforms")) or [None])[0]
    p["custom_platform"] = ((await get("/livestreams/customPlatforms")) or [None])[0]
    p["panel"] = [d["name"] for d in (await get("/panel/devices") or [])]
    p["preset"] = ((await get("/presets")) or {}).get("presets", [None])[0]
    projects = await get("/cloud/projects")
    p["project"] = (projects or [{}])[0].get("id") if isinstance(projects, list) and projects else None
    return p


def param_sets(name: str, f, p: dict) -> list[dict]:
    required = [k for k, v in inspect.signature(f).parameters.items() if v.default is inspect._empty]
    if not required:
        return [{}]
    if required == ["channel_index"]:
        return [{"channel_index": c} for c in p["channels"]]
    if required == ["display_name"]:
        return [{"display_name": d} for d in p["displays"]]
    if required == ["device_name"]:
        return [{"device_name": p["device"]}]
    if required == ["device_name", "path"]:
        return [{"device_name": p["device"], "path": p["clip_path"]}] if p["clip_path"] else []
    if required == ["filename"]:
        return [{"filename": p["custom_platform"]}] if p["custom_platform"] else []
    if required == ["platform_name"]:
        return [{"platform_name": p["platform"]}] if p["platform"] else []
    if required == ["name"]:
        return [{"name": n} for n in p["panel"]]
    if required == ["preset_name"]:
        return [{"preset_name": p["preset"]}] if p["preset"] else []
    if required == ["project_i_d"]:
        return [{"project_i_d": p["project"]}] if p["project"] else []
    if required == ["target", "category", "property"]:
        return [{"target": "nextClip", "category": "clip", "property": "scene"}]
    return []


# --- sections ---------------------------------------------------------------------------------

async def section_reads(p: dict) -> dict:
    results, skipped = {}, []
    for name, f in sorted(TOOLS.items()):
        if not name.startswith("get_"):
            continue
        sets = param_sets(name, f, p)
        if not sets:
            skipped.append(name)
        for kw in sets:
            ok, val, kind = await call(name, **kw)
            results[f"{name}{kw or ''}"] = kind if ok else f"{kind}: {val}"
    for name, kw in (("camera_health_check", {}), ("discover_cameras", {}), ("ws_list_properties", {}),
                     ("ws_list_subscriptions", {}), ("ws_snapshot", {"properties": ["/video/iso", "/lens/iris"]}),
                     ("ws_subscribe", {"properties": ["/video/iso"]}), ("ws_poll", {"timeout": 1}),
                     ("ws_unsubscribe", {"properties": ["/video/iso"]}), ("stream_status", {})):
        ok, val, kind = await call(name, **kw)
        results[name] = kind if ok else f"{kind}: {val}"
    counts = {}
    for v in results.values():
        counts[v.split(":")[0]] = counts.get(v.split(":")[0], 0) + 1
    return {"counts": counts, "skipped_no_params": skipped,
            "not_ok": {k: v for k, v in results.items() if v != "ok"}}


def close(a, b) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return a is not None and b is not None and abs(float(a) - float(b)) < 0.02
    return a == b


async def roundtrip(label, setter, new_kw, getter, getter_kw, key_map, restore_kw=None, settle=0.3):
    """Change a setting, read it back, restore it, read it back. key_map: setter kwarg -> field in GET."""
    before = await TOOLS[getter](**getter_kw)
    ok, err, kind = await call(setter, **new_kw)
    if not ok:
        return {"test": label, "result": kind, "detail": err}
    deadline = time.monotonic() + max(settle, 0.3) * 4
    while True:
        await asyncio.sleep(settle)
        mid = await TOOLS[getter](**getter_kw)
        changed = all(close(new_kw[k], (mid or {}).get(f)) for k, f in key_map.items())
        if changed or time.monotonic() > deadline:
            break
    if restore_kw is None:
        restore_kw = {k: v for k, v in new_kw.items() if k not in key_map}
        restore_kw.update({k: before[f] for k, f in key_map.items()})
    ok2, err2, kind2 = await call(setter, **restore_kw)
    deadline = time.monotonic() + max(settle, 0.3) * 4
    while True:
        await asyncio.sleep(settle)
        after = await TOOLS[getter](**getter_kw)
        restored = all(close(restore_kw[k], (after or {}).get(f)) for k, f in key_map.items())
        if restored or time.monotonic() > deadline:
            break
    res = "ok" if changed and restored and ok2 else ("did_not_apply" if not changed else "not_restored")
    out = {"test": label, "result": res}
    if res != "ok":
        out.update({"before": before, "sent": new_kw, "read_back": mid, "after_restore": after,
                    "restore_error": None if ok2 else err2})
    return out


async def section_writes(p: dict) -> dict:
    t = []
    rt = roundtrip
    iso = (await get("/video/iso"))["iso"]
    t.append(await rt("iso", "set_iso", {"iso": 800 if iso != 800 else 1600}, "get_iso", {}, {"iso": "iso"}))
    t.append(await rt("gain", "set_gain_video", {"gain": 6}, "get_gain_video", {}, {"gain": "gain"}))
    t.append(await rt("iso after gain", "set_iso", {"iso": iso}, "get_iso", {}, {"iso": "iso"}))
    t.append(await rt("white balance", "set_white_balance", {"whiteBalance": 5600}, "get_white_balance", {},
                      {"whiteBalance": "whiteBalance"}))
    t.append(await rt("tint", "set_white_balance_tint", {"whiteBalanceTint": 10}, "get_white_balance_tint", {},
                      {"whiteBalanceTint": "whiteBalanceTint"}))
    t.append(await rt("shutter angle", "set_shutter", {"shutterAngle": 9000}, "get_shutter", {},
                      {"shutterAngle": "shutterAngle"}))
    t.append(await rt("shutter measurement", "set_shutter_measurement", {"measurement": "ShutterSpeed"},
                      "get_shutter_measurement", {}, {"measurement": "measurement"}))
    t.append(await rt("detail sharpening", "set_detail_sharpening", {"enabled": True}, "get_detail_sharpening", {},
                      {"enabled": "enabled"}))
    t.append(await rt("sharpening level", "set_detail_sharpening_level", {"level": "High"},
                      "get_detail_sharpening_level", {}, {"level": "level"}))
    # Auto exposure moves ISO/shutter/iris on its own: snapshot and put them back after.
    exp = {k: await get(k) for k in ("/video/iso", "/video/shutter", "/lens/iris", "/video/gain")}
    t.append(await rt("auto exposure", "set_auto_exposure", {"mode": "Continuous", "type_": "Iris,Shutter"},
                      "get_auto_exposure", {}, {"mode": "mode", "type_": "type"},
                      restore_kw={"mode": "Off", "type_": ""}, settle=1.0))
    wb = await get("/video/whiteBalance")
    tint = await get("/video/whiteBalanceTint")
    ok, err, kind = await call("set_white_balance_do_auto")
    await asyncio.sleep(1.5)  # the result lands ~0.5 s after the answer and would overwrite the restore
    t.append({"test": "auto white balance (action)", "result": kind, "detail": None if ok else err,
              "wb_after": await get("/video/whiteBalance")})
    await call("set_white_balance", whiteBalance=wb["whiteBalance"])
    await call("set_white_balance_tint", whiteBalanceTint=tint["whiteBalanceTint"])
    await call("set_iso", iso=exp["/video/iso"]["iso"])
    await call("set_shutter", shutterAngle=exp["/video/shutter"].get("shutterAngle"))
    await call("set_iris", apertureStop=exp["/lens/iris"]["apertureStop"])

    # Lens
    iris = (await get("/lens/iris"))["apertureStop"]
    t.append(await rt("iris", "set_iris", {"apertureStop": 4.0 if abs(iris - 4.0) > 0.1 else 5.6}, "get_iris", {},
                      {"apertureStop": "apertureStop"}, restore_kw={"apertureStop": iris}, settle=1.0))
    af = await get("/lens/focus/autoFocus")
    t.append(await rt("autofocus mode", "set_focus_auto_focus", {"mode": "OneShot"}, "get_focus_auto_focus", {},
                      {"mode": "mode"}, settle=0.5))
    t.append(await rt("autofocus off", "set_focus_auto_focus", {"enabled": False}, "get_focus_auto_focus", {},
                      {"enabled": "enabled"}, settle=0.5))
    await call("set_focus_auto_focus", enabled=False)
    focus = (await get("/lens/focus"))["normalised"]
    t.append(await rt("focus", "set_focus", {"normalised": 0.5 if abs(focus - 0.5) > 0.1 else 0.8}, "get_focus", {},
                      {"normalised": "normalised"}, restore_kw={"normalised": focus}, settle=1.5))
    await call("set_focus_auto_focus", enabled=af["enabled"], mode=af["mode"])
    target = await get("/lens/focus/autoFocus/target")
    t.append(await rt("autofocus target", "set_focus_auto_focus_target",
                      {"x": 0.4, "y": 0.4, "width": 0.2, "height": 0.2}, "get_focus_auto_focus_target", {},
                      {"x": "x", "y": "y"}, restore_kw=target, settle=0.5))
    for name, kw in (("set_focus_auto_focus_retrigger", {}), ("set_focus_auto_focus_track_face", {"faceIndex": 0}),
                     ("set_focus_do_auto_focus", {"position": {"x": 0.5, "y": 0.5}})):
        ok, err, kind = await call(name, **kw)
        t.append({"test": f"{name} (action)", "result": kind, "detail": None if ok else err})
    await call("set_focus_auto_focus", enabled=af["enabled"], mode=af["mode"])
    for name, kw in (("set_zoom", {"focalLength": 50}), ("set_optical_image_stabilization", {"enabled": True})):
        ok, err, kind = await call(name, **kw)  # this lens has no electronic zoom/OIS: expect a clean refusal
        t.append({"test": f"{name} (lens without control)", "result": kind, "detail": None if ok else err})

    # Camera
    t.append(await rt("color bars", "set_color_bars", {"enabled": True}, "get_color_bars", {}, {"enabled": "enabled"}))
    t.append(await rt("power display", "set_power_display_mode", {"mode": "Voltage"}, "get_power_display_mode", {},
                      {"mode": "mode"}))
    t.append(await rt("program feed display", "set_program_feed_display", {"enabled": True},
                      "get_program_feed_display", {}, {"enabled": "enabled"}))
    t.append(await rt("tally", "set_tally_status", {"status": "Preview"}, "get_tally_status", {},
                      {"status": "status"}, restore_kw={"status": "None"}))

    # Color correction
    for label, setter, getter, new in (
            ("color", "set_color", "get_color", {"hue": 0.1, "saturation": 1.2}),
            ("contrast", "set_contrast", "get_contrast", {"pivot": 0.4, "adjust": 1.1}),
            ("cc gain", "set_gain_color_correction", "get_gain_color_correction",
             {"red": 1.1, "green": 1.0, "blue": 0.9, "luma": 1.0}),
            ("cc gamma", "set_gamma", "get_gamma", {"red": 0.05, "green": 0.0, "blue": -0.05, "luma": 0.0}),
            ("cc lift", "set_lift", "get_lift", {"red": 0.02, "green": 0.0, "blue": -0.02, "luma": 0.0}),
            ("cc offset", "set_offset", "get_offset", {"red": 0.01, "green": 0.0, "blue": -0.01, "luma": 0.0}),
            ("luma contribution", "set_luma_contribution", "get_luma_contribution", {"lumaContribution": 0.5})):
        t.append(await rt(label, setter, new, getter, {}, {k: k for k in new}))

    # Audio (channel 0 and 1; phantom power never touched)
    for ch in p["channels"][:2]:
        cur = (await get(f"/audio/channel/{ch}/input"))["input"]
        options = [i["input"] for i in await get(f"/audio/channel/{ch}/supportedInputs") if i["available"]]
        other = next(o for o in options if o != cur and "Camera" in o)
        t.append(await rt(f"audio {ch} input", "set_channel_input", {"channel_index": ch, "input_": other},
                          "get_channel_input", {"channel_index": ch}, {"input_": "input"}))
        t.append(await rt(f"audio {ch} level", "set_channel_level", {"channel_index": ch, "normalised": 0.7},
                          "get_channel_level", {"channel_index": ch}, {"normalised": "normalised"}))
        for label, setter, getter in (("low cut", "set_channel_low_cut_filter", "get_channel_low_cut_filter"),
                                      ("padding", "set_channel_padding", "get_channel_padding")):
            cur_b = (await TOOLS[getter](channel_index=ch))["enabled"]
            t.append(await rt(f"audio {ch} {label}", setter, {"channel_index": ch, "enabled": not cur_b}, getter,
                              {"channel_index": ch}, {"enabled": "enabled"},
                              restore_kw={"channel_index": ch, "enabled": cur_b}))

    # Monitoring, per display and global
    for d in p["displays"]:
        for label, setter, getter in (("clean feed", "set_clean_feed", "get_clean_feed"),
                                      ("display LUT", "set_display_l_u_t", "get_display_l_u_t"),
                                      ("false color", "set_false_color", "get_false_color"),
                                      ("focus assist", "set_focus_assist_put", "get_focus_assist_get"),
                                      ("frame grids", "set_frame_grids_put", "get_frame_grids_get"),
                                      ("frame guide", "set_frame_guide", "get_frame_guide"),
                                      ("safe area", "set_safe_area", "get_safe_area"),
                                      ("zebra", "set_zebra_put", "get_zebra_get")):
            ok, cur, kind = await call(getter, display_name=d)
            if not ok:
                t.append({"test": f"{d} {label}", "result": kind, "detail": cur})
                continue
            t.append(await rt(f"{d} {label}", setter, {"display_name": d, "enabled": not cur["enabled"]}, getter,
                              {"display_name": d}, {"enabled": "enabled"},
                              restore_kw={"display_name": d, "enabled": cur["enabled"]}))
        ok, cur, kind = await call("get_brightness", display_name=d)
        if ok and cur.get("adjustable"):
            t.append(await rt(f"{d} brightness", "set_brightness", {"display_name": d, "brightness": 60},
                              "get_brightness", {"display_name": d}, {"brightness": "brightness"},
                              restore_kw={"display_name": d, "brightness": cur["brightness"]}))
        else:
            ok, err, kind = await call("set_brightness", display_name=d, brightness=cur.get("brightness", 50) if ok else 50)
            t.append({"test": f"{d} brightness (not adjustable)", "result": kind, "detail": None if ok else err})
    fa = await get("/monitoring/focusAssist")
    t.append(await rt("focus assist settings", "set_focus_assist", {"mode": "Peak", "color": "Green", "intensity": 60},
                      "get_focus_assist", {}, {"mode": "mode", "color": "color", "intensity": "intensity"},
                      restore_kw={"mode": fa["mode"], "color": fa["color"], "intensity": fa["intensity"]}))
    t.append(await rt("frame grids", "set_frame_grids", {"frameGrids": ["Thirds"]}, "get_frame_grids", {},
                      {"frameGrids": "frameGrids"}))
    t.append(await rt("frame guide ratio", "set_frame_guide_ratio", {"ratio": "16:9"}, "get_frame_guide_ratio", {},
                      {"ratio": "ratio"}))
    t.append(await rt("safe area percent", "set_safe_area_percent", {"percent": 80}, "get_safe_area_percent", {},
                      {"percent": "percent"}))
    z = await get("/monitoring/zebra")
    t.append(await rt("zebra settings", "set_zebra", {"highlight": {"enabled": True, "level": 90},
                                                      "skinTone": z["skinTone"]}, "get_zebra", {},
                      {"highlight": "highlight"}, restore_kw={"highlight": z["highlight"], "skinTone": z["skinTone"]}))

    # Slate (next clip only) and take auto increment
    nxt = await get("/slates/nextClip")
    new_clip = dict(nxt["clip"], scene="99T", take=nxt["clip"]["take"] + 1)
    ok, err, kind = await call("set_slates_next_clip", clip=new_clip)
    mid = await get("/slates/nextClip")
    await call("set_slates_next_clip", clip=nxt["clip"], project=nxt["project"])
    back = await get("/slates/nextClip")
    t.append({"test": "slate next clip", "result": ("ok" if ok and mid["clip"]["scene"] == "99T"
                                                     and back["clip"] == nxt["clip"] else
                                                     kind if not ok else "not_restored"),
              "detail": None if ok else err})
    ok, err, kind = await call("set_next_clip_slate", clip={"scene": "42B"})  # one field only
    mid = (await get("/slates/nextClip"))["clip"]["scene"]
    await call("set_next_clip_slate", clip={"scene": nxt["clip"]["scene"]})
    back = (await get("/slates/nextClip"))["clip"]["scene"]
    t.append({"test": "next clip slate, one field", "result": ("ok" if ok and mid == "42B" and back == nxt["clip"]["scene"]
                                                           else kind if not ok else "did_not_apply"),
              "detail": None if ok else err})
    for name in ("do_slates_next_clip_reset_lens_data", "do_slates_next_clip_reset_project_data"):
        ok, err, kind = await call(name)
        t.append({"test": f"{name} (action)", "result": kind, "detail": None if ok else err})
    await call("set_slates_next_clip", clip=nxt["clip"], project=nxt["project"])
    now = await get("/slates/nextClip")
    t.append({"test": "slate restored after resets", "result": "ok" if now["clip"] == nxt["clip"]
              and now["project"] == nxt["project"] else "not_restored"})
    tai = (await get("/slates/takeAutoIncrement"))["enabled"]
    t.append(await rt("take auto increment", "set_slates_take_auto_increment", {"enabled": not tai},
                      "get_slates_take_auto_increment", {}, {"enabled": "enabled"}, restore_kw={"enabled": tai}))

    # System
    dr = (await get("/system/dynamicRange"))["dynamicRange"]
    t.append(await rt("dynamic range", "set_dynamic_range", {"dynamicRange": "Video" if dr != "Video" else "Film"},
                      "get_dynamic_range", {}, {"dynamicRange": "dynamicRange"}, settle=1.0))
    fmt = await get("/system/format")
    whole = {k: fmt[k] for k in ("codec", "offSpeedEnabled", "offSpeedFrameRate", "recordResolution",
                                 "sensorResolution")}
    t.append(await rt("frame rate", "set_format", dict(whole, frameRate="24" if fmt["frameRate"] != "24" else "25"),
                      "get_format", {}, {"frameRate": "frameRate"}, restore_kw=dict(whole, frameRate=fmt["frameRate"]),
                      settle=2.0))
    ok, err, kind = await call("set_active", workingsetIndex=(await get("/media/active"))["workingsetIndex"])
    t.append({"test": "media set active (same)", "result": kind, "detail": None if ok else err})

    # Transport (playback mode and back; nothing recorded here)
    px = (await get("/transports/0/proxyRecording"))["enabled"]
    t.append(await rt("proxy recording", "set_transports_proxy_recording", {"enabled": not px},
                      "get_transports_proxy_recording", {}, {"enabled": "enabled"}, restore_kw={"enabled": px}))
    t.append(await rt("transport mode", "set_transports", {"mode": "Output"}, "get_transports", {}, {"mode": "mode"},
                      restore_kw={"mode": "InputPreview"}, settle=1.5))
    await call("set_transports", mode="Output")
    await asyncio.sleep(1.5)
    for name, kw in (("do_transports_play", {}), ("set_transports_playback", {"speed": 1.0}),
                     ("do_transports_stop", {})):
        ok, err, kind = await call(name, **kw)
        t.append({"test": f"{name} (playback)", "result": kind, "detail": None if ok else err})
        await asyncio.sleep(0.5)
    await call("set_transports", mode="InputPreview")
    await asyncio.sleep(1.5)

    # Timeline
    tl = await get("/timelines/0")
    for name, kw in (("set_timelines_selection", {"clipIds": p["clip_ids"]}), ("set_timelines_selection", {"clipIds": []})):
        ok, err, kind = await call(name, **kw)
        t.append({"test": f"{name}", "result": kind, "detail": None if ok else err})
    t.append({"test": "timeline unchanged", "result": "ok" if await get("/timelines/0") == tl else "changed"})

    # Livestream upload tool without a body
    if p["custom_platform"]:
        src = await TOOLS["get_livestreams_custom_platforms_get"](filename=p["custom_platform"])
        raw = src["text"] if "text" in src else Path(src["saved_to"]).read_text()
        xml = raw.replace("<name>Mac Local</name>", "<name>ZZ Teste MCP</name>")
        ok, err, kind = await call("set_livestreams_custom_platforms", filename="ZZ_teste.xml", xml=xml)
        listed = "ZZ_teste.xml" in (await get("/livestreams/customPlatforms"))
        os.environ["BMCC_ALLOW_DESTRUCTIVE"] = "1"  # only to delete the file this test created
        try:
            ok2, err2, _ = await call("delete_livestreams_custom_platforms_delete", filename="ZZ_teste.xml")
        finally:
            os.environ.pop("BMCC_ALLOW_DESTRUCTIVE", None)
        gone = "ZZ_teste.xml" not in (await get("/livestreams/customPlatforms"))
        t.append({"test": "custom platform upload + delete", "result": "ok" if ok and listed and ok2 and gone
                  else kind, "detail": err or err2})

    counts = {}
    for x in t:
        counts[x["result"]] = counts.get(x["result"], 0) + 1
    return {"counts": counts, "not_ok": [x for x in t if x["result"] != "ok"], "all": [x["test"] for x in t]}


async def section_invalid(p: dict) -> dict:
    t = []
    for label, setter, kw, path, field in (
            ("iso 123456", "set_iso", {"iso": 123456}, "/video/iso", "iso"),
            ("iso 777 (not in list)", "set_iso", {"iso": 777}, "/video/iso", "iso"),
            ("white balance 99999", "set_white_balance", {"whiteBalance": 99999}, "/video/whiteBalance", "whiteBalance"),
            ("tint 999", "set_white_balance_tint", {"whiteBalanceTint": 999}, "/video/whiteBalanceTint",
             "whiteBalanceTint"),
            ("shutter angle 1", "set_shutter", {"shutterAngle": 1}, "/video/shutter", "shutterAngle"),
            ("iris f/99", "set_iris", {"apertureStop": 99.0}, "/lens/iris", "apertureStop"),
            ("gain 99 dB", "set_gain_video", {"gain": 99}, "/video/gain", "gain"),
            ("frame guide ratio banana", "set_frame_guide_ratio", {"ratio": "banana"}, "/monitoring/frameGuideRatio",
             "ratio"),
            ("audio input banana", "set_channel_input", {"channel_index": 0, "input_": "Banana"},
             "/audio/channel/0/input", "input"),
            ("audio channel 9", "set_channel_low_cut_filter", {"channel_index": 9, "enabled": True},
             "/audio/channel/0/lowCutFilter", "enabled"),
            ("dynamic range banana", "set_dynamic_range", {"dynamicRange": "Banana"}, "/system/dynamicRange",
             "dynamicRange"),
            ("frame rate 1000", "set_format", {"frameRate": "1000"}, "/system/format", "frameRate"),
            ("tally banana", "set_tally_status", {"status": "Banana"}, "/camera/tallyStatus", "status")):
        before = (await get(path))[field]
        ok, err, kind = await call(setter, **kw)
        await asyncio.sleep(0.3)
        after = (await get(path))[field]
        if after != before:  # put it back
            restore = {k: v for k, v in kw.items() if k == "channel_index"}
            key = [k for k in kw if k != "channel_index"][0]
            await call(setter, **restore, **{key: before})
        verdict = ("rejected_with_message" if not ok and kind == "rejected" else
                   "accepted_and_ignored" if ok and after == before else
                   "ACCEPTED_AND_APPLIED" if ok else kind)
        t.append({"test": label, "result": verdict, "camera_said": None if ok else err,
                  "value_before": before, "value_after": after})
    return {"results": t}


async def section_load(p: dict) -> dict:
    iso = (await get("/video/iso"))["iso"]
    values = [800, 1600] * 25
    t0 = time.perf_counter()
    errors = []
    for v in values:
        ok, err, kind = await call("set_iso", iso=v)
        if not ok:
            errors.append(err)
    seq_s = time.perf_counter() - t0
    last = (await get("/video/iso"))["iso"]
    await call("set_iso", iso=iso)
    # Ten different settings at once, then all put back at once.
    targets = [("set_white_balance", {"whiteBalance": 5000}, "/video/whiteBalance", "whiteBalance"),
               ("set_white_balance_tint", {"whiteBalanceTint": 5}, "/video/whiteBalanceTint", "whiteBalanceTint"),
               ("set_shutter", {"shutterAngle": 17280}, "/video/shutter", "shutterAngle"),
               ("set_color_bars", {"enabled": True}, "/camera/colorBars", "enabled"),
               ("set_safe_area_percent", {"percent": 85}, "/monitoring/safeAreaPercent", "percent"),
               ("set_frame_guide_ratio", {"ratio": "1.85:1"}, "/monitoring/frameGuideRatio", "ratio"),
               ("set_luma_contribution", {"lumaContribution": 0.8}, "/colorCorrection/lumaContribution",
                "lumaContribution"),
               ("set_detail_sharpening", {"enabled": True}, "/video/detailSharpening", "enabled"),
               ("set_program_feed_display", {"enabled": True}, "/camera/programFeedDisplay", "enabled"),
               ("set_slates_take_auto_increment", {"enabled": False}, "/slates/takeAutoIncrement", "enabled")]
    before = {path: (await get(path))[field] for _, _, path, field in targets}
    res = await asyncio.gather(*(call(s, **kw) for s, kw, _, _ in targets))
    await asyncio.sleep(0.5)
    applied = sum([close(kw[list(kw)[0]], (await get(path))[field]) for _, kw, path, field in targets])
    await asyncio.gather(*(call(s, **{list(kw)[0]: before[path]}) for s, kw, path, _ in targets))
    await asyncio.sleep(0.5)
    restored = sum([close(before[path], (await get(path))[field]) for _, _, path, field in targets])
    return {"sequential_50_iso_writes": {"seconds": round(seq_s, 2), "errors": len(errors),
                                         "last_value_correct": last == values[-1]},
            "parallel_10_different_writes": {"call_errors": sum(not r[0] for r in res), "applied": applied,
                                             "restored": restored, "of": len(targets)}}


async def section_record(p: dict) -> dict:
    dest = Path(tempfile.mkdtemp(prefix="bmcc_full_test_"))
    out = {}
    try:
        t0 = time.perf_counter()
        ok, val, kind = await call("record_clip", seconds=2, download=True, dest_dir=str(dest), with_proxy=True)
        out["record_clip"] = {"result": kind, "seconds": round(time.perf_counter() - t0, 1),
                              "detail": val if ok else val}
        if ok:
            for f in val["files"]:
                if "bytes" in f:
                    f["exists_locally"] = Path(f["path"]).stat().st_size == f["bytes"]
        before = {c["clipUniqueId"] for c in (await get("/clips"))["clips"]}
        ok, err, kind = await call("do_transports_record")
        await asyncio.sleep(1.5)
        rec = (await get("/transports/0/record"))
        ok2, err2, kind2 = await call("do_transports_stop")
        await asyncio.sleep(2)
        after = {c["clipUniqueId"] for c in (await get("/clips"))["clips"]}
        out["transport_record_stop"] = {"start": kind, "was_recording": rec, "stop": kind2,
                                        "new_clips": len(after - before), "detail": err or err2}
        ok, err, kind = await call("record_clip", seconds=1, download=False)
        out["record_clip_no_download"] = {"result": kind, "detail": err if not ok else None}
        out["still_recording_at_end"] = (await get("/transports/0/record"))
    finally:
        shutil.rmtree(dest, ignore_errors=True)
    return out


async def section_stream(p: dict) -> dict:
    before = {"status": (await get("/livestreams/0")).get("status"),
              "platform": await get("/livestreams/0/activePlatform")}
    out = {"before": before}
    if before["status"] not in ("Idle", None):
        ok, val, kind = await call("stream_stop")
        out["stop_existing"] = val if ok else f"{kind}: {val}"
        await asyncio.sleep(3)
    t0 = time.perf_counter()
    ok, val, kind = await call("stream_start", resolution="1080p", mbps=6, codec="H264")
    out["start"] = val if ok else f"{kind}: {val}"
    ok, val, kind = await call("stream_frame", wait_seconds=30)
    out["frame"] = val if ok else f"{kind}: {val}"
    if ok and val.get("ok"):
        out["frame_bytes"] = Path(val["path"]).stat().st_size
    out["seconds_to_frame"] = round(time.perf_counter() - t0, 1)
    ok, val, kind = await call("stream_status")
    out["status"] = {k: val.get(k) for k in ("camera", "received") if isinstance(val, dict)} if ok else val
    ok, val, kind = await call("stream_stop")
    out["stop"] = val if ok else f"{kind}: {val}"
    await asyncio.sleep(3)
    ok, val, kind = await call("stream_restore_platform")
    out["restore_platform"] = val if ok else f"{kind}: {val}"
    out["platform_after_restore"] = await get("/livestreams/0/activePlatform")
    # Leave it as found: same platform, and streaming again if it was.
    plat = before["platform"]
    await call("set_livestreams_active_platform", platform=plat.get("platform"), server=plat.get("server"),
               quality=plat.get("quality"), key=plat.get("key"))
    if before["status"] not in ("Idle", None):
        await call("set_livestreams_start")
    await asyncio.sleep(2)
    out["after"] = {"status": (await get("/livestreams/0")).get("status"),
                    "platform": await get("/livestreams/0/activePlatform")}
    return out


async def section_preset(p: dict) -> dict:
    name = "ZZ_teste_mcp.cset"
    out = {}
    presets = (await get("/presets"))["presets"]
    active = (await get("/presets/active"))["preset"]
    if name in presets:
        return {"skipped": f"{name} already exists"}
    ok, val, kind = await call("set_presets", preset_name=name)
    out["save_new"] = kind if ok else f"{kind}: {val}"
    ok, val, kind = await call("get_presets_get", preset_name=name)
    out["read_back"] = kind if ok else f"{kind}: {val}"
    ok, val, kind = await call("set_presets", preset_name=name.upper())
    out["overwrite_other_case_is_gated"] = "blocked" if not ok and "Blocked" in str(val) else f"{kind}: {val}"
    iso = (await get("/video/iso"))["iso"]
    ok, val, kind = await call("set_presets_active", preset=name)
    out["load"] = kind if ok else f"{kind}: {val}"
    out["iso_after_load"] = (await get("/video/iso"))["iso"] == iso
    await call("set_presets_active", preset=active)
    ok, val, kind = await call("get_presets_get", preset_name=name)
    up = Path(tempfile.mkdtemp()) / "ZZ_teste_upload.cset"
    shutil.copy(val["saved_to"], up)
    ok, val, kind = await call("do_presets", file_path=str(up))
    out["upload"] = {"result": kind, "answer": val}
    out["upload_listed"] = "ZZ_teste_upload.cset" in (await get("/presets"))["presets"]
    ok, val, kind = await call("delete_presets", preset_name=name)
    out["delete_without_permission_is_gated"] = "blocked" if not ok and "Blocked" in str(val) else f"{kind}: {val}"
    os.environ["BMCC_ALLOW_DESTRUCTIVE"] = "1"
    try:
        ok, val, kind = await call("delete_presets", preset_name=name)
        out["delete_own_test_preset"] = kind if ok else f"{kind}: {val}"
        if out.get("upload_listed"):
            ok, val, kind = await call("delete_presets", preset_name="ZZ_teste_upload.cset")
            out["delete_uploaded_preset"] = kind if ok else f"{kind}: {val}"
    finally:
        os.environ.pop("BMCC_ALLOW_DESTRUCTIVE", None)
    out["presets_unchanged"] = (await get("/presets"))["presets"] == presets
    out["active_preset_unchanged"] = (await get("/presets/active"))["preset"] == active
    return out


SECTIONS = {"reads": section_reads, "writes": section_writes, "invalid": section_invalid, "load": section_load,
            "record": section_record, "stream": section_stream, "preset": section_preset}


async def main(chosen: list[str]) -> None:
    out = ROOT / "docs" / "full-test-report.json"
    p = await discover_params()
    REPORT["params"] = p
    state_before = await snapshot(p)
    REPORT["state_fields"] = len(state_before)
    REPORT["state_before"] = state_before  # to restore by hand if a run dies halfway
    out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str))
    for name, fn in SECTIONS.items():
        if chosen and name not in chosen:
            continue
        print(f"== {name}", flush=True)
        t = time.perf_counter()
        try:
            res = await fn(p)
        except BaseException as e:  # noqa: BLE001
            import traceback
            res = {"crashed": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-800:]}
        res["seconds"] = round(time.perf_counter() - t, 1)
        REPORT["sections"][name] = res
        if "CameraDown" in str(res.get("crashed", "")):
            print(json.dumps(res, ensure_ascii=False, default=str)[:2000], flush=True)
            out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str))
            print("STOPPED: camera API down. Steps in", STEP_LOG)
            return
        print(json.dumps(res, ensure_ascii=False, default=str)[:3000], flush=True)
        out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str))
    await asyncio.sleep(1)
    REPORT["state_changed_after_all_tests"] = diff_states(state_before, await snapshot(p))
    print("== state diff", json.dumps(REPORT["state_changed_after_all_tests"], ensure_ascii=False, default=str)[:3000])
    out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str))
    print(f"saved {out}")




# --- restore ------------------------------------------------------------------------------------
# .venv/bin/python scripts/full_test.py --restore <report.json>   puts back every setting saved in
# its "state_before" that differs now (setter found by name: get_x -> set_x, get_x_get -> set_x_put).

SKIP_RESTORE = ("tally", "color_bars")  # transient by nature; restored by the tests themselves


async def restore_from(report_path: str) -> None:
    saved = json.loads(Path(report_path).read_text())["state_before"]
    changed, done, failed = 0, [], []
    for key, value in saved.items():
        name, _, kw_json = key.partition("{")
        kw = json.loads("{" + kw_json) if kw_json else {}
        setter = "set_" + name[4:]
        if setter.endswith("_get"):
            setter = setter[:-4] + "_put"
        if (setter not in TOOLS or not isinstance(value, dict) or any(s in name for s in SKIP_RESTORE)
                or name == "get_focus"  # autofocus moves it on its own
                or setter in NEVER or setter.startswith(NEVER_PREFIXES)
                or "confirm_destructive(" in inspect.getsource(TOOLS[setter])):
            continue
        ok, now, _ = await call(name, **kw)
        if not ok or now == value:
            continue
        changed += 1
        params = inspect.signature(TOOLS[setter]).parameters
        args = dict(kw)
        for field, v in value.items():
            arg = field if field in params else f"{field}_" if f"{field}_" in params else None
            if arg and arg not in args:
                args[arg] = v
        ok, err, kind = await call(setter, **args)
        await asyncio.sleep(0.3)
        ok2, after, _ = await call(name, **kw)
        (done if ok and after == value else failed).append({"what": key, "was": now, "saved": value,
                                                             "now": after, "error": None if ok else err})
    print(json.dumps({"differed": changed, "restored": done, "still_different": failed}, ensure_ascii=False,
                     default=str, indent=1))


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--restore":
    asyncio.run(restore_from(sys.argv[2]))
    sys.exit(0)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
