"""Succy Vid ref (D-790): a long video cut in pieces, one per Scene (its Attach and ✂ Edit / 🎞 Ref are the Scene's, D-792). One
wire to the Director."""

from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import vid_core as VC  # noqa: E402

VC.register_routes()


class Succy_Vid_Ref:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "file": (VC.video_files(), {"tooltip": "The video, from ComfyUI's input folder."}),
                "audio": (list(VC.AUDIOS), {"default": "video",
                          "tooltip": "The sound of the Scenes that never picked one (each Scene picks its own: ♪ Sound under its "
                                     "Resources recap). video = the video's, off = the Track's or the Scene's."}),
                "skip_scenes": ("STRING", {"default": "",
                                "tooltip": "Scene numbers the video jumps (e.g. '4,5'): those Scenes keep their own sources."}),
                "vid_data": ("STRING", {"default": "{}",
                             "tooltip": "Packed JSON from the editor: In / Out, the end of each cut, ✨ Watch, Focus and Note."}),
            },
            "hidden": {"unique_id": "UNIQUE_ID"},
        }

    RETURN_TYPES = ("SUCCY_VID",)
    RETURN_NAMES = ("vid",)
    OUTPUT_TOOLTIPS = ("The video and its finished cuts (scene, times, note) for Succy_Director.",)
    FUNCTION = "build"
    CATEGORY = "Succy Pack"
    SUCCY_CACHE = "none"

    @classmethod
    def IS_CHANGED(cls, file="", **_kw):
        """The same name with a new video inside = run again."""
        try:
            st = os.stat(VC.video_path(file))
        except (OSError, ValueError):
            return str(file or "")
        return f"{file}|{st.st_mtime_ns}|{st.st_size}"

    def build(self, file, audio="video", skip_scenes="", vid_data="{}", unique_id=None):
        path = VC.video_path(file)
        meta = VC.meta_of(path)
        parsed = VC.parse_vid_data(vid_data, meta["duration_s"], meta.pop("first_s"))
        slices = VC.build_slices(parsed, skip_scenes)
        if audio == "video" and not meta["has_sound"]:
            print(f"[Succy] ⚠ Vid ref: {file} has no sound: its Scenes play the Track, or their own.")
        payload = {
            "node_id": str(unique_id or ""),
            "file": path,
            "source_hash": VC.M._hash_big(path),
            **meta,
            "in_s": parsed["in_s"],
            "out_s": parsed["out_s"],
            "audio": "video" if audio == "video" and meta["has_sound"] else "off",      # D-795: what a Scene that never picked its sound follows
            "skip_scenes": VC.TC.parse_skip(skip_scenes),
            "slices": slices,
        }
        if meta["has_sound"]:       # the master for the Collect, as the Track's (no frame is ever in the payload)
            payload["waveform"], payload["sample_rate"] = VC.TC.decode_audio_file(path)
        return (payload,)
