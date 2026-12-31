#!/usr/bin/env python3
"""Small checks of the preview walk's public-state predicate."""
from copy import deepcopy
from pathlib import Path
import runpy
import unittest
from tempfile import TemporaryDirectory
from PIL import Image

driver = runpy.run_path(str(Path(__file__).with_name("filechooser-harness-drive.py")))
stable = driver["stable_image_presentation"]


class PresentationTest(unittest.TestCase):
    def snapshot(self):
        return {"imagePresentationSamples": [
            dict(state="loading", paintedWidth=0, paintedHeight=0, sourceWidth=0, sourceHeight=0,
                 frameWidth=300, frameHeight=300, sheetWidth=300, growing=True),
            dict(state="ready", paintedWidth=300, paintedHeight=200, sourceWidth=720, sourceHeight=480,
                 frameWidth=300, frameHeight=300, sheetWidth=300, growing=True),
            dict(state="ready", paintedWidth=600, paintedHeight=400, sourceWidth=720, sourceHeight=480,
                 frameWidth=600, frameHeight=500, sheetWidth=600, growing=False)]}

    def test_ready_picture_fits_after_growth(self):
        self.assertTrue(stable(self.snapshot()))

    def test_never_reenters_loading_or_empty(self):
        for state in ("loading", "empty", "unavailable"):
            value = self.snapshot()
            bad = deepcopy(value["imagePresentationSamples"][1])
            bad["state"] = state
            value["imagePresentationSamples"].insert(2, bad)
            self.assertFalse(stable(value))

    def test_proportions_hold_in_every_ready_sample(self):
        value = self.snapshot()
        value["imagePresentationSamples"][1]["paintedWidth"] = 290
        self.assertFalse(stable(value))

    def test_final_picture_fills_its_fit_rectangle(self):
        value = self.snapshot()
        value["imagePresentationSamples"][-1].update(paintedWidth=300, paintedHeight=200)
        self.assertFalse(stable(value))

    def test_readiness_is_not_required_before_growth_finishes(self):
        value = self.snapshot()
        del value["imagePresentationSamples"][1]
        self.assertTrue(stable(value))

    def test_requires_samples_during_and_after_growth(self):
        value = self.snapshot()
        value["imagePresentationSamples"] = value["imagePresentationSamples"][2:]
        self.assertFalse(stable(value))
        value = self.snapshot()
        del value["imagePresentationSamples"][-1]
        self.assertFalse(stable(value))

    def test_pixel_sample_reads_presented_rectangle_and_pixels(self):
        snapshot = {"previewPixelFrame": dict(x=70, y=77, width=696, height=447)}
        commands = []
        def capture(command):
            commands.append(command[:3])
            Image.new("RGBA", (696, 447), "blue").save(command[3])
        with TemporaryDirectory() as folder:
            first = driver["preview_pixel_sample"](capture, snapshot, Path(folder) / "first.png")
            second = driver["preview_pixel_sample"](capture, snapshot, Path(folder) / "second.png")
        self.assertEqual(commands, [["grim", "-g", "70,77 696x447"]] * 2)
        self.assertEqual(first, second)

    def test_reduced_motion_finishes_at_the_content_frame(self):
        value = {"motion": dict(duration=0, running=False, geometry=dict(x=0, y=0, width=908, height=544)),
                 "previewFrame": {"frame": dict(x=191, y=62, width=908, height=544)}}
        self.assertTrue(driver["reduced_motion_at_final_frame"](value))
        for key, wrong in (("x", 18), ("width", 800), ("height", 500)):
            changed = deepcopy(value)
            changed["motion"]["geometry"][key] = wrong
            self.assertFalse(driver["reduced_motion_at_final_frame"](changed))
        for key, wrong in (("duration", 300), ("running", True)):
            changed = deepcopy(value)
            changed["motion"][key] = wrong
            self.assertFalse(driver["reduced_motion_at_final_frame"](changed))

    def test_tab_cycle_reaches_controls_after_many_places_and_ancestors(self):
        names = [f"Place {index}" for index in range(40)] + ["View", "File type", "Upload", "Place 0"]
        observed = iter(names)
        controls = driver["tab_cycle"](lambda key: self.assertEqual(key, "Tab"),
                                       lambda: dict(focus="control", focusedControl=next(observed)))
        self.assertEqual([c["name"] for c in controls], names[:-1])

    def test_tab_cycle_terminates_if_tab_does_not_move(self):
        controls = driver["tab_cycle"](lambda key: None,
                                       lambda: dict(focus="control", focusedControl="Cancel"))
        self.assertEqual(controls, [dict(focus="control", name="Cancel")])


if __name__ == "__main__":
    unittest.main()
