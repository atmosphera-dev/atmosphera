#!/usr/bin/env python3
"""Compare decoded RGBA from placed core theme consumers on two exact trees."""

import argparse
import csv
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
import unittest

from PIL import Image

from plugin_core_probe import ROOT, parse_guest_args, put_json, require
from guest_profile import activate_profile, profile_argument


def pixel_error(before, after):
    if before.size != after.size:
        raise AssertionError(f"Image sizes differ: {before.size} vs {after.size}")
    return sum(a != b for a, b in zip(before.convert("RGBA").getdata(), after.convert("RGBA").getdata()))


class ComparatorTest(unittest.TestCase):
    def test_decoded_pixels(self):
        original = Image.new("RGBA", (2, 2), (0, 0, 0, 255))
        altered = original.copy()
        self.assertEqual(pixel_error(original, altered), 0)
        altered.putpixel((1, 1), (0, 0, 0, 254))
        self.assertEqual(pixel_error(original, altered), 1)
        with self.assertRaisesRegex(AssertionError, "Image sizes differ"):
            pixel_error(original, Image.new("RGBA", (1, 2)))


def compare_paths(before, after):
    with Image.open(before) as a, Image.open(after) as b:
        return pixel_error(a, b)


def stable_capture(probe, item):
    last = None
    for frame in range(12):
        path, state = probe.capture(item, f"frame-{frame:02}")
        if last is not None and compare_paths(last, path) == 0:
            with Image.open(path) as image:
                require(image.convert("RGBA").getchannel("A").getbbox() is not None, "Empty capture")
                return path, state, image.size
        last = path
        time.sleep(0.1)
    raise AssertionError(f"No two identical frames for {item}")


def capture_side(driver, source, folder, session, sample):
    folder.mkdir()
    taken = None

    def capture(probe, _has_theme):
        nonlocal taken
        driver["ready_core"](probe)
        probe.apply("first", driver["FIRST"])
        probe.wait(lambda row: row["core"]["vertical"] == (sample["edge"] == "left"), "orientation")
        path, state, size = stable_capture(probe, sample["item"])
        receipt = dict(sample, frame=path.name, size=size, display=state["core"]["output"],
                       crop="real placed item grabToImage", color=state["palette"],
                       font=subprocess.check_output(["fc-match", "-f", "%{family}", "sans-serif"], text=True, timeout=5),
                       commit=subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True, timeout=5).strip())
        put_json(folder / "capture.json", receipt)
        taken = path
        return True

    with tempfile.TemporaryDirectory(prefix="m6bpx-", dir=os.environ["TMPDIR"]) as scratch:
        require(driver["run"](source, folder, Path(scratch), "pixels", session, action=capture,
                              edge=sample["edge"], dark=sample["variant"] == "dark", ratio=float(sample["scale"])) == 0,
                "Capture did not join")
    return taken


def main():
    selector = argparse.ArgumentParser(add_help=False)
    selector.add_argument("--self-test", action="store_true")
    selector.add_argument("--before-shell", type=Path)
    selector.add_argument("--after-shell", type=Path)
    selector.add_argument("--samples", type=Path)
    profile_argument(selector, required=False)
    args, sys.argv[1:] = selector.parse_known_args()
    if args.self_test:
        require(Path.home() == Path("/home/tester") and Path(os.environ["TMPDIR"]).is_relative_to(ROOT / "tmp"), "Guest only")
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(ComparatorTest)
        return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
    if not (args.before_shell and args.after_shell and args.samples and args.guest_profile):
        selector.error("--before-shell, --after-shell, --samples and --guest-profile are required")
    activate_profile(args.guest_profile)
    source, output, session = parse_guest_args(__doc__)
    # Keep the accelerated Qt Quick feature set (including effects), but use
    # Mesa's software OpenGL driver on both boots rather than the VM GPU.
    session.update(QSG_RHI_BACKEND="opengl", LIBGL_ALWAYS_SOFTWARE="1")
    before, after = args.before_shell.resolve(), args.after_shell.resolve()
    require(all(side.is_relative_to(ROOT) and (side / "shell.qml").is_file() for side in (before, after)), "Guest input required")
    driver = runpy.run_path(str(source / "Scripts/dev/plugin-theme-regression.py"))
    with args.samples.open(newline="") as handle, (output / "verdict.txt").open("w", buffering=1) as verdict:
        samples = list(csv.DictReader(handle, delimiter="\t"))
        require(samples, "No samples")
        for sample in samples:
            name = sample["sample"]
            require(Path(name).name == name and name not in ("", ".", ".."), "Invalid sample name")
            a = capture_side(driver, before, output / (name + "-before"), session, sample)
            b = capture_side(driver, after, output / (name + "-after"), session, sample)
            changed = compare_paths(a, b)
            print(f"PIXELS {name} AE={changed}", file=verdict)
            require(changed == 0, f"{name}: {changed} RGBA pixels changed")
        print("PIXELS_PASS", file=verdict)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
