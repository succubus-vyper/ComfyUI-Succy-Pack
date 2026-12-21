"""Succy Vid ref (D-790): the video's cuts (vid_data) -> its pieces for the Director, and the face's routes (metadata, find the
cuts). The file is read where it lives in ComfyUI's input folder, never copied, no frame in the payload."""

from __future__ import annotations

import json
import math
import os
import sys

import av
import numpy as np

_PACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _sub in ("Succy_Director", "Succy_H3", "Succy_Track"):
    _p = os.path.join(_PACK, _sub)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import director_media as M  # noqa: E402
import track_core as TC  # noqa: E402

AUDIOS = ("video", "off")
FPS = 24                    # H3's clock: the pieces are counted on it
COVER = 0.35                # a frame whose edges are under this share of the video's median is covered (her hand: 0.88 vs 3-5)
JUMP = 5.0                  # a change between two frames this many times the median change is a cut
MIN_GAP_S = 0.5
_ROUTES_DONE = False


def video_files():
    import folder_paths
    base = folder_paths.get_input_directory()
    files = [f for f in os.listdir(base) if os.path.isfile(os.path.join(base, f)) and f.lower().endswith(M.VIDEO_EXT)]
    return sorted(folder_paths.filter_files_content_types(files, ["video"]))


def video_path(name):
    """The combo's value -> the file inside ComfyUI's input folder (a workflow never names a path elsewhere)."""
    import folder_paths
    path = M.input_path(name, folder_paths.get_input_directory())
    if path is None or not path.lower().endswith(M.VIDEO_EXT):
        raise FileNotFoundError(f"Succy Vid ref: video not found in ComfyUI input: {name}")
    return path


def parse_vid_data(raw, total_s, first_s=0.0):
    """vid_data -> the Track's reading of it (In / Out / ends and the LLM block, D-793). ✨ Watch is born on, "Same for all" unless
    her pieces have notes. The Attach and the ✂ Edit / 🎞 Ref of a piece are its Scene's (D-792): the ones saved here are not read.
    In never comes before the first picture (D-798): the piece would be short of frames and ahead of its sound."""
    try:
        data = raw if isinstance(raw, dict) else json.loads(raw or "{}")
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    noted = any(isinstance(x, dict) and str(x.get("note") or "").strip() for x in data.get("slices") or [])
    in_s = max(float(data.get("in_s") or 0.0), first_s)
    return TC.parse_track_data({"enhance_on": True, "per_piece": noted, **data, "in_s": in_s}, total_s=total_s)


def build_slices(parsed, skip_scenes=""):
    """The finished pieces (the waiting one after the last end is not sent) -> the SUCCY_VID slices. No hole between two pieces.
    How long a piece may be depends on its Scene's Attach: the Director checks it (h3_plan R40)."""
    nums = TC.scene_numbers(len(parsed["ends"]), skip_scenes)
    out = []
    for i, b in enumerate(parsed["ends"]):
        a = parsed["ends"][i - 1] if i else parsed["in_s"]
        out.append({"index": i, "scene_n": nums[i], "start_s": round(float(a), 4), "end_s": round(float(b), 4),
                    "duration_s": round(float(b) - float(a), 4), **TC.piece_llm(parsed, i)})
    return out


def frame_stats(path, in_s=0.0, out_s=None):
    """Every frame inside in_s .. out_s, small and grey -> [{t, frame, bright, dev, edges, change}] (change = to the frame before)."""
    out, prev = [], None
    with av.open(path) as c:
        st = c.streams.video[0]
        st.thread_type = "AUTO"
        rate = float(st.average_rate or FPS)
        if in_s:
            c.seek(int(float(in_s) / st.time_base), stream=st)
        for fr in c.decode(st):
            if fr.time is None or fr.time < float(in_s) - 0.5 / rate:
                continue
            if out_s is not None and fr.time >= float(out_s) - 0.5 / rate:
                break
            g = fr.reformat(width=64, height=36, format="gray").to_ndarray().astype(np.float32)
            edges = float((np.abs(np.diff(g, axis=1)).mean() + np.abs(np.diff(g, axis=0)).mean()) / 2)
            out.append({"t": round(float(fr.time), 4), "frame": int(round(fr.time * rate)), "bright": round(float(g.mean()), 3),
                        "dev": round(float(g.std()), 3), "edges": round(edges, 3),
                        "change": round(float(np.abs(g - prev).mean()), 3) if prev is not None else 0.0})
            prev = g
    return out


def find_cuts(stats):
    """The cuts the video proposes: after a run of covered frames (a hand over the lens: its first frame after), or on a jump
    between two frames no covered frame explains. Levels are the video's own (medians), never fixed numbers."""
    if len(stats) < 3:
        return []
    edges = np.array([s["edges"] for s in stats])
    change = np.array([s["change"] for s in stats[1:]])
    covered = edges < COVER * float(np.median(edges))
    near_cover = np.convolve(covered.astype(np.int32), np.ones(7, np.int32), mode="same") > 0
    floor = max(1.0, float(np.median(change)))
    cuts = []
    for i in range(1, len(stats)):
        if covered[i - 1] and not covered[i]:
            cuts.append((i, "cover"))
        elif not near_cover[i] and change[i - 1] > JUMP * floor:
            cuts.append((i, "jump"))
    out = []
    for i, kind in cuts:
        if not out or stats[i]["t"] - out[-1]["t"] >= MIN_GAP_S:
            out.append({"t": stats[i]["t"], "frame": stats[i]["frame"], "kind": kind})
    return out


def meta_of(path):
    m = M.video_metadata(path)
    if not m.get("frames"):
        raise ValueError(f"Succy Vid ref: no video frames in {os.path.basename(path)}")
    first = math.floor(M.first_picture(path) * 1000 + 1e-6) / 1000        # never past the picture: the reader would skip it
    return {"duration_s": round(first + m["dur_s"], 4), "first_s": first, "fps": m["fps"], "frames": m["frames"], "w": m["w"], "h": m["h"],
            "has_sound": bool(m.get("has_sound"))}


def analyze(body):
    path = video_path(str(body.get("file") or ""))
    out = meta_of(path)
    if body.get("action") == "cuts":
        in_s = float(body.get("in_s") or 0.0)
        out_s = float(body["out_s"]) if body.get("out_s") else None
        out["cuts"] = find_cuts(frame_stats(path, in_s, out_s))
    return out


def register_routes():
    """POST /succy/vid/analyze {file, action: meta | cuts, in_s?, out_s?} (the face, D-791)."""
    global _ROUTES_DONE
    if _ROUTES_DONE:
        return
    try:
        from aiohttp import web
        from server import PromptServer
    except ImportError:
        return
    ps = getattr(PromptServer, "instance", None)
    if ps is None or getattr(ps, "routes", None) is None:
        return
    _ROUTES_DONE = True

    @ps.routes.post("/succy/vid/analyze")
    async def vid_analyze(request):
        import asyncio
        from _succy_common import refused, same_origin
        if not same_origin(request):
            return refused()
        try:
            body = await request.json()
        except ValueError:
            body = {}
        try:                                    # off the server's loop: decoding a long video must not freeze ComfyUI
            got = await asyncio.to_thread(analyze, body if isinstance(body, dict) else {})
        except (OSError, ValueError, av.error.FFmpegError) as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True, **got})
