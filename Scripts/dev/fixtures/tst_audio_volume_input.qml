import QtQuick
import QtTest
import "../../../Services/Media" as Media

Item {
  id: root
  property int device: 12
  property real backend: 0.3
  property bool busy: false
  property var writes: []

  Media.VolumeInput {
    id: control
    deviceId: root.device
    backendValue: root.backend
    backendBusy: root.busy
    onWriteRequested: value => {
      root.writes = root.writes.concat([
                                         {
                                           device: root.device,
                                           value: value
                                         }
                                       ]);
      root.backend = value;
    }
  }

  TestCase {
    name: "AudioVolumeInput"

    function init() {
      control.setPressed(false);
      control.cancel();
      root.busy = false;
      root.device = 12;
      root.backend = 0.3;
      root.writes = [];
    }

    function test_reconcile() {
      const requested = {
        deviceId: 12,
        value: 0.7
      };
      compare(control.reconcile(requested, 12, 0.3), 0.7);
      compare(control.reconcile(requested, 17, 0.3), null);
      compare(control.reconcile(requested, 12, 0.7), null);
      compare(control.reconcile(null, 12, 0.3), null);
    }

    function test_backend_updates_do_not_arm_or_write() {
      compare(control.armed, false);
      compare(control.value, 0.3);
      root.backend = 0.8;
      compare(control.value, 0.8);
      compare(control.armed, false);
      compare(root.writes, []);
    }

    function test_drag_coalesces_and_disarms() {
      control.setPressed(true);
      compare(control.armed, false);
      control.move(0.45);
      control.move(0.6);
      control.move(0.68);
      compare(control.armed, true);
      compare(control.value, 0.68);
      compare(root.writes, []);
      tryCompare(root, "writes", [
                   {
                     device: 12,
                     value: 0.68
                   }
                 ]);
      compare(control.armed, false);
      control.setPressed(false);
      compare(root.writes.length, 1);
    }

    function test_release_delivers_last_input() {
      control.setPressed(true);
      control.move(0.4);
      control.move(0.5);
      control.setPressed(false);
      compare(root.writes, [
                {
                  device: 12,
                  value: 0.5
                }
              ]);
      compare(control.armed, false);
    }

    function test_busy_backend_delivers_last_input_after_completion() {
      root.busy = true;
      control.setPressed(true);
      control.move(0.64);
      control.setPressed(false);
      compare(root.writes, []);
      compare(control.armed, false);
      control.move(0.71);
      root.busy = false;
      tryCompare(root, "writes", [
                   {
                     device: 12,
                     value: 0.71
                   }
                 ]);
      compare(control.armed, false);
    }

    function test_switch_drops_pending_and_old_drag() {
      control.setPressed(true);
      control.move(0.51);
      compare(control.armed, true);
      root.device = 17;
      root.backend = 0.75;
      compare(control.armed, false);
      compare(control.value, 0.75);
      control.move(0.52);
      root.device = 12;
      control.move(0.53);
      control.setPressed(false);
      compare(root.writes, []);
      compare(control.armed, false);
      control.move(0.85);
      tryCompare(root, "writes", [
                   {
                     device: 12,
                     value: 0.85
                   }
                 ]);
    }

    function test_switch_clears_write_waiting_on_backend() {
      root.busy = true;
      control.setPressed(true);
      control.move(0.7);
      control.setPressed(false);
      root.device = 14;
      root.busy = false;
      compare(root.writes, []);
      compare(control.value, 0.3);
      compare(control.armed, false);
    }

    function test_cancel_drops_pending() {
      control.move(0.72);
      control.cancel();
      compare(root.writes, []);
      compare(control.armed, false);
      compare(control.value, 0.3);
    }
  }
}
