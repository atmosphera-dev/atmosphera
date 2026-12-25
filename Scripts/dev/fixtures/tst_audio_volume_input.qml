import QtQuick
import QtQuick.Controls
import QtTest
import "../../../Helpers/WpctlVolume.js" as WpctlVolume
import "../../../Services/Media" as Media

Item {
  id: root
  width: 200
  height: 80
  property int device: 12
  property real backend: 0.3
  property bool busy: false
  property var writes: []

  Media.VolumeInput {
    id: control
    deviceId: root.device
    backendValue: root.backend
    backendBusy: root.busy
    onWriteRequested: (deviceId, value) => {
      root.writes = root.writes.concat([
                                         {
                                           device: deviceId,
                                           value: value
                                         }
                                       ]);
      root.backend = value;
    }
  }

  Slider {
    id: thumb
    width: parent.width
    value: control.displayValue()
    onMoved: control.move(value)
    onPressedChanged: control.setPressed(pressed)
  }

  TestCase {
    name: "AudioVolumeInput"
    when: windowShown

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

    function test_steps_name_the_device_and_end() {
      const change = WpctlVolume.accept({
                                          volume: 0.65
                                        });
      const first = WpctlVolume.nextStep("42", change);
      compare(first, {
                field: "muted",
                command: ["wpctl", "set-mute", "42", "0"]
              });
      const rest = WpctlVolume.without(change, first.field);
      compare(WpctlVolume.nextStep("42", rest), {
                field: "volume",
                command: ["wpctl", "set-volume", "42", "65%"]
              });
      compare(WpctlVolume.nextStep("42", WpctlVolume.without(rest, "volume")), null);
      compare(change, {
                volume: 0.65,
                muted: false
              });
      compare(WpctlVolume.nextStep("7", {
                                     muted: true
                                   }).command, ["wpctl", "set-mute", "7", "1"]);
    }

    function test_only_a_volume_asked_for_alone_unmutes() {
      compare(WpctlVolume.accept({
                                   volume: 0.4
                                 }), {
                volume: 0.4,
                muted: false
              });
      compare(WpctlVolume.accept({
                                   volume: 0.4,
                                   muted: true
                                 }), {
                volume: 0.4,
                muted: true
              });
      compare(WpctlVolume.accept({
                                   muted: true
                                 }), {
                muted: true
              });
    }

    function test_later_change_wins_field_by_field() {
      compare(WpctlVolume.mergeChange({
                                        volume: 0.4,
                                        muted: false
                                      }, {
                                        muted: true
                                      }), {
                volume: 0.4,
                muted: true
              });
      // What is left of a volume change says nothing about mute any more.
      compare(WpctlVolume.mergeChange(null, {
                                        volume: 0.7
                                      }), {
                volume: 0.7
              });
    }

    function test_default_device_is_parsed_or_unknown() {
      compare(WpctlVolume.parseId("id 57, type PipeWire:Interface:Node\n    node.name = \"id 3, x\"\n"), 57);
      compare(WpctlVolume.parseId("Translate ID error"), null);
      compare(WpctlVolume.parseId(undefined), null);
    }

    function test_a_mute_goes_first_and_the_rest_keeps_its_turn() {
      const restA = work("A", {
                           volume: 0.4
                         });
      const volumeB = work("B", {
                             volume: 0.5,
                             muted: false
                           });
      const muteB = work("B", {
                           muted: true
                         });
      const muteA = work("A", {
                           muted: true
                         });
      compare(WpctlVolume.nextWork([]), null);
      compare(WpctlVolume.nextWork([volumeB, restA]), volumeB);
      compare(WpctlVolume.nextWork([volumeB, muteA]), muteA);
      compare(WpctlVolume.putBack([muteB], restA), [restA, muteB]);
      compare(WpctlVolume.nextWork(WpctlVolume.putBack([muteB], restA)), muteB);
      compare(WpctlVolume.putBack([muteA], restA), [work("A", {
                                                           volume: 0.4,
                                                           muted: true
                                                         })]);
    }

    function work(node, change) {
      return {
        node: node,
        id: node,
        change: change
      };
    }

    function test_changes_wait_for_their_own_device() {
      const muteA = work("A", {
                           muted: true
                         });
      const volumeB = work("B", {
                             volume: 0.5,
                             muted: false
                           });
      const volumeA = work("A", {
                             volume: 0.7,
                             muted: false
                           });
      const queue = WpctlVolume.enqueue(WpctlVolume.enqueue([], muteA), volumeB);
      compare(queue, [muteA, volumeB]);
      // The later change of a device joins its first one and keeps that place.
      compare(WpctlVolume.enqueue(queue, volumeA), [volumeA, volumeB]);
      compare(queue, [muteA, volumeB]);
      compare(WpctlVolume.changeFor(queue, "A"), muteA.change);
      compare(WpctlVolume.changeFor(queue, "B"), volumeB.change);
      compare(WpctlVolume.changeFor(queue, "C"), null);
      compare(WpctlVolume.changeFor([volumeA, volumeB, muteA], "A"), {
                volume: 0.7,
                muted: true
              });
    }

    function test_failed_change_joins_only_its_own_device() {
      const failed = work("A", {
                            volume: 0.4,
                            muted: false
                          });
      const muteA = work("A", {
                           muted: true
                         });
      const muteB = work("B", {
                           muted: true
                         });
      compare(WpctlVolume.requeue([muteB, muteA], failed), [muteB, work("A", {
                                                                          volume: 0.4,
                                                                          muted: true
                                                                        })]);
      compare(WpctlVolume.requeue([muteB], failed), null);
    }

    function test_level_is_parsed_or_unknown() {
      compare(WpctlVolume.parseLevel("Volume: 0.40 [MUTED]\n"), {
                volume: 0.4,
                muted: true
              });
      compare(WpctlVolume.parseLevel("Volume: 1.00"), {
                volume: 1,
                muted: false
              });
      compare(WpctlVolume.parseLevel("Translate ID error"), null);
      compare(WpctlVolume.parseLevel(undefined), null);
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

    function test_busy_value_is_not_a_confirmed_noop() {
      root.busy = true;
      control.setPressed(true);
      control.move(0.6);
      control.move(0.3);
      control.setPressed(false);
      compare(root.writes, []);
      root.busy = false;
      tryCompare(root, "writes", [
                   {
                     device: 12,
                     value: 0.3
                   }
                 ]);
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

    function test_stale_drag_restores_the_actual_thumb() {
      mousePress(thumb, 60, thumb.height / 2);
      compare(thumb.pressed, true);
      root.device = 14;
      root.backend = 0.4;
      mouseMove(thumb, 160, thumb.height / 2);
      mouseRelease(thumb, 160, thumb.height / 2);
      compare(root.writes, []);
      compare(thumb.value, 0.4);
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
