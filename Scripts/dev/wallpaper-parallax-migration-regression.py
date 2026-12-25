#!/usr/bin/env python3
"""Run the retired Parallax settings mapping through production QML JS (VM only)."""
import os
from pathlib import Path
import subprocess
import tempfile

from fixture_profile import without_shell_overrides
from workspace_guard import require_disk_backed_paths

QML = r'''
import QtQuick
import Quickshell
import "Services/Plugins/PluginRetirement.js" as Retirement

ShellRoot {
  Timer {
    interval: 0
    running: true
    onTriggered: run()
  }

  function run() {
    function check(condition, message) {
      if (!condition)
        throw new Error(message);
    }
    try {
      const migrate = Retirement.migrateParallaxTuning;
      const saved = {hParallaxAmount: 47.5, hParallaxDuration: 612,
                     vParallaxAmount: 19, vParallaxDuration: 372,
                     invertDirection: true, autoZoom: true,
                     zoomAmount: 1.42, parallaxEasing: "InOutQuad"};
      const cases = [["vertical", 19, 372], ["horizontal", 47.5, 612],
                     ["both", 47.5, 612], [undefined, 47.5, 612]];
      for (const [direction, amount, duration] of cases) {
        const result = migrate(Object.assign({parallaxDirection: direction}, saved), true);
        check(result.enabled && result.amount === amount && result.duration === duration,
              `${direction}: expected ${amount}px/${duration}ms: ${JSON.stringify(result)}`);
        check(result.invert && result.autoZoom && result.zoom === 1.42 && result.easing === "InOutQuad",
              `${direction}: shared settings did not migrate`);
      }
      const disabled = migrate({}, false);
      check(!disabled.enabled && disabled.amount === 20 && disabled.duration === 300 &&
            !disabled.invert && !disabled.autoZoom && disabled.zoom === 1.2 && disabled.easing === "OutCubic",
            "disabled or omitted settings did not use legacy defaults");
      const verticalDefaults = migrate({parallaxDirection: "vertical"}, true);
      check(verticalDefaults.enabled && verticalDefaults.amount === 11 && verticalDefaults.duration === 300,
            "a vertical-only profile still inherits the vertical defaults");
      const zero = migrate({hParallaxAmount: 0, hParallaxDuration: 0}, true);
      check(zero.amount === 0 && zero.duration === 0, "zero tuning is a valid explicit value");
      console.log("PARALLAX_TUNING: PASS");
      Qt.exit(0);
    } catch (error) {
      console.error("PARALLAX_TUNING: FAIL", error);
      Qt.exit(1);
    }
  }
}
'''

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[2]
    require_disk_backed_paths(root, os.environ['TMPDIR'])
    with tempfile.NamedTemporaryFile(mode='w', suffix='.qml', prefix='parallax-migration-', dir=root) as fixture:
        fixture.write(QML)
        fixture.flush()
        result = subprocess.run(['qs', '-p', fixture.name, '--no-color'], capture_output=True,
                                text=True, timeout=60, env=dict(without_shell_overrides(), QT_QPA_PLATFORM='offscreen'))
    text = result.stdout + result.stderr
    print(text)
    assert result.returncode == 0 and 'PARALLAX_TUNING: PASS' in text
