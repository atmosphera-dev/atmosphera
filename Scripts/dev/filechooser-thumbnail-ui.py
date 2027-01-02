#!/usr/bin/env python3
"""Video thumbnails in the real chooser: only what is visible, never in the way of keys, and once.

The decoder is watched from outside (image_decoding_observer.py). One clip's
decode is held while keys move the cursor, so that shows input doesn't wait for
it, on a machine of any speed. How long the keys took is only recorded.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from filechooser_regression import guest
from filechooser_profile import current_profile, exact_source, profile_argument
from filechooser_isolation import enter, input_command
from image_decoding_observer import DecoderObserver
from filechooser_snapshot import decode_snapshot


def main():
    enter()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--label", required=True)
    profile_argument(p)
    a = p.parse_args()
    guest()
    source = a.source.resolve()
    assert exact_source(source)
    assert re.fullmatch(r"[a-z0-9][a-z0-9.-]*", a.label)
    runtime, evidence = current_profile().runtime / a.label, current_profile().evidence / a.label
    assert not runtime.exists() and not evidence.exists()
    # The regular harness owns its runtime and qs lifetime. An adjacent private
    # fixture directory keeps existing keyboard fixtures/counts unchanged.
    fixtures = current_profile().runtime / (a.label + "-videos")
    fixtures.mkdir()
    videos = fixtures / "Coast surveys"
    videos.mkdir()
    for index in range(60):
        subprocess.run(["timeout", "12", "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        f"testsrc2=size=320x180:rate=8:duration=1,hue=h={index * 11}",
                        "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", str(videos / f"Coast {index + 1:02}.mp4")], check=True, timeout=15)
    (videos / "00 Corrupt.mp4").write_bytes(b"corrupt video")
    for path in videos.iterdir():
        os.utime(path, (1792260000, 1792260000))
    observer = DecoderObserver(fixtures / "decoder")
    clips = sorted(videos.glob("Coast *.mp4"))
    # One of the first row keeps the view half filled until that was seen. The last
    # one is decoded while keys move. ImvQml gives up on a decode after 8 seconds.
    first, last = clips[1], clips[-1]
    gates = [observer.hold(first), observer.hold(last)]
    env = dict(os.environ, **observer.environment())
    harness = subprocess.Popen(["timeout", "620", "python3", "-B", str(source / "Scripts/dev/filechooser-harness.py"),
                               "--source", str(source), "--label", a.label], env=env)
    probe = runtime / "shell/filechooser-harness.qml"
    cases, latencies = [], []
    complete, failure = False, ""
    def command(argv):
        if argv[0] == "ydotool":
            argv = input_command(argv)
        return subprocess.run(["timeout", "10", *map(str, argv)], env=env, capture_output=True, text=True, check=True, timeout=15).stdout.strip()
    def ipc(member, *args):
        return command(["qs", "-p", probe, "ipc", "call", "filechooserHarness", member, *args])
    def state():
        return decode_snapshot(ipc("state"))
    def wait(predicate, seconds=20):
        deadline = time.monotonic() + seconds
        last = None
        while time.monotonic() < deadline:
            try:
                last = state()
                if predicate(last):
                    return last
            except (subprocess.CalledProcessError, json.JSONDecodeError):
                pass
            time.sleep(.025)
        raise AssertionError("Timed out: " + json.dumps(last))
    def check(name, condition, detail=None):
        cases.append({"case": name, "pass": bool(condition), "detail": detail})
        print(name, "PASS" if condition else "FAIL", flush=True)
        assert condition, name
    def key(code):
        command(["ydotool", "key", f"{code}:1", f"{code}:0"])
    def open_videos():
        ipc("openRequest", "open", "dev.filechooser.video", json.dumps({"current_folder": list(os.fsencode(videos) + b"\0"), "multiple": True, "title": "Choose a coast survey"}))
        # Model readiness precedes the async presentation Loader. Observe its
        # concrete thumbnail state before asserting about decoding or pixels.
        return wait(lambda s: s["ready"] and s["nativeActive"] and s["focus"] == "listing"
                    and bool(s["thumbnails"]["tiles"]) and all("ready" in t for t in s["thumbnails"]["tiles"]))
    def visible_tiles(s):
        return [tile for tile in s["thumbnails"]["tiles"] if tile["visibleInViewport"]]
    def thumbnails_ready(tiles):
        return bool(tiles) and all(tile["ready"] and tile["opacity"] == 1 if not tile["path"].endswith("00 Corrupt.mp4") else not tile["ready"] for tile in tiles)
    def visible_ready(s):
        return thumbnails_ready(visible_tiles(s))
    def buffered_ready(s):
        return thumbnails_ready(s["thumbnails"]["tiles"])
    def capture(name):
        command(["grim", evidence / (name + ".png")])
        (evidence / (name + ".json")).write_text(json.dumps(state(), indent=2))
    def decoded(event="reply"):
        """How often the decoder replied for each clip, or was asked for it."""
        return {clip.name: observer.count(event, clip) for clip in clips}
    try:
        wait(lambda s: s["ready"], 60)
        s = open_videos()
        check("61-files-listed-before-decoding-finishes", s["count"] == 61 and any(not t["ready"] for t in visible_tiles(s)))
        capture("F7-icons")
        key(102)
        wait(lambda s: any(t["ready"] for t in s["thumbnails"]["tiles"]) and any(not t["ready"] and not t["path"].endswith("00 Corrupt.mp4") for t in s["thumbnails"]["tiles"]))
        gates[0].unlink()
        capture("F7-filling")
        # Finish the buffered row too before jumping away, so this test does
        # not cancel unfinished work and mistake its later retry for a redo.
        wait(buffered_ready)
        key(107)
        wait(lambda s: observer.count("held", last))
        # Its reply can only come once the gate is gone, so keys that move the
        # cursor before that didn't wait for the decoder.
        moved = []
        for code in (105, 105, 106):
            before = state()
            started = time.monotonic()
            key(code)
            wait(lambda s: s["cursor"] != before["cursor"])
            latencies.append(time.monotonic() - started)
            moved.append(observer.count("reply", last) == 0)
        busy = [t["state"] for t in state()["thumbnails"]["tiles"] if t["path"] == str(last)]
        check("keys-move-while-a-visible-clip-is-decoded", all(moved) and busy == ["loading"], {"moved": moved, "clip": busy})
        gates[1].unlink()
        wait(buffered_ready)
        # Walk every viewport and wait for consumer Image.Ready, including the
        # last row. Offscreen files are not generated eagerly.
        key(102)
        wait(buffered_ready)
        capture("F7-filled")
        first_visible = state()
        check("play-badges-inside-painted-frames", all(abs(t["playGeometry"]["right"] - t["playGeometry"]["frameWidth"]) < .5
              and abs(t["playGeometry"]["bottom"] - t["playGeometry"]["frameHeight"]) < .5 for t in first_visible["thumbnails"]["tiles"] if t["ready"]))
        check("corrupt-file-keeps-icon", any(t["path"].endswith("00 Corrupt.mp4") and t["unavailable"] and t["reveal"] == 0 and t["fallbackOpacity"] == 1 for t in first_visible["thumbnails"]["tiles"]))
        entries = first_visible["thumbnails"]["entries"]
        outside = [t for t in entries if t["index"] < t["firstShown"] or t["index"] > t["lastShown"]]
        check("only-buffered-range-work", bool(outside) and all(not t["source"] for t in outside),
              {"outsideRangeCount": len(outside), "entries": entries})
        requests = decoded("request")
        requested = sum(bool(count) for count in requests.values())
        check("decoder-work-before-walk-is-bounded", 0 < requested < 60,
              {"requestedClips": requested, "requests": requests})
        for _ in range(12):
            key(108)
            wait(buffered_ready)
        key(107)
        wait(buffered_ready)
        # A clip that left the view early may be asked for again, but its frame is only made once.
        check("all-60-video-frames-decoded-once", all(count == 1 for count in decoded().values()), decoded())
        key(1)
        wait(lambda s: s["settled"])
        before_reopen = decoded("request")
        open_videos()
        key(102)
        wait(buffered_ready)
        for _ in range(12):
            key(108)
            wait(buffered_ready)
        key(107)
        wait(buffered_ready)
        check("second-open-shows-every-clip-without-the-decoder", decoded("request") == before_reopen, decoded("request"))
        # All presentations now support thumbnails. The no-interest contract
        # remains: explicitly switching them off must retire every subscription.
        ipc("thumbnails", "false")
        ipc("list")
        wait(lambda s: s["view"] == "list")
        check("list-view-no-thumbnail-interests", not state()["thumbnails"]["tiles"])
        ipc("thumbnails", "true")
        ipc("reducedMotion", "true")
        ipc("grid")
        key(102)
        s = wait(visible_ready)
        check("reduced-motion-instant", all(t["duration"] == 0 for t in s["thumbnails"]["tiles"]))
        capture("F7-reduced-motion")
        ipc("quit")
        harness.wait(timeout=15)
        log = (evidence / "harness.log").read_text()
        errors = [line for line in log.splitlines() if re.search(r"TypeError|ReferenceError|Cannot assign|Binding loop|Failed to load configuration|Unable to assign", line)]
        check("UI-runtime-errors", harness.returncode == 0 and not errors, errors)
        complete = True
    except Exception as error:
        failure = repr(error)
        raise
    finally:
        for gate in gates:
            gate.unlink(missing_ok=True)
        if harness.poll() is None:
            try:
                ipc("quit"); harness.wait(timeout=15)
            except Exception as error:
                failure += " graceful quit: " + repr(error)
        if evidence.exists():
            (evidence / "result.json").write_text(json.dumps({"passed": complete and all(c["pass"] for c in cases), "complete": complete,
                "cases": cases, "failure": failure, "latencies": latencies, "decoder": decoded("request")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
