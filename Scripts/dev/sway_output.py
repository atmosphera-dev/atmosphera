"""A headless sway of its own, with one output that a test can resize.

Guest-only. It lives in the test tree's runtime directory, so the guest's session
keeps its outputs.
"""
import os
from pathlib import Path
import subprocess
import time

NAME = "HEADLESS-1"


class SwayOutput:
    def __init__(self, tree, width, height):
        self.runtime = tree.root / "r"
        self.log = tree.root / "sway.log"
        config = tree.write("sway.conf", f"xwayland disable\noutput * resolution {width}x{height}\n")
        env = {name: value for name, value in tree.environment().items() if name not in ("DISPLAY", "SWAYSOCK", "WAYLAND_DISPLAY")}
        env.update(WLR_BACKENDS="headless", WLR_LIBINPUT_NO_DEVICES="1", WLR_HEADLESS_OUTPUTS="1", WLR_RENDERER="pixman")
        with self.log.open("w") as log:
            self.process = subprocess.Popen(["sway", "-c", str(config)], env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            self.display = self._socket("wayland-*")
            self.control = self._socket("sway-ipc.*.sock")
        except BaseException:
            self.stop()
            raise

    def _socket(self, pattern):
        # The limit only ends a start that will never succeed.
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            found = [path for path in self.runtime.glob(pattern) if path.is_socket()]
            if found:
                return found[0]
            if self.process.poll() is not None:
                break
            time.sleep(.05)
        raise AssertionError(f"sway did not start: {self.log.read_text(errors='replace')[-3000:]}")

    def resize(self, width, height):
        subprocess.run(["swaymsg", "-s", str(self.control), "output", NAME, "resolution", f"{width}x{height}"],
                       check=True, capture_output=True, timeout=20)

    def environment(self):
        return dict(WAYLAND_DISPLAY=str(self.display), QT_QPA_PLATFORM="wayland", QT_QUICK_BACKEND="software")

    def stop(self):
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=10)
