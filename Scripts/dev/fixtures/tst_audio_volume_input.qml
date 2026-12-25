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

    function work(node, value) {
      return {
        node: node,
        id: node,
        value: value
      };
    }

    function test_command_names_the_device() {
      compare(WpctlVolume.command("42", "volume", 0.65), ["wpctl", "set-volume", "42", "65%"]);
      compare(WpctlVolume.command("42", "muted", false), ["wpctl", "set-mute", "42", "0"]);
      compare(WpctlVolume.command("@DEFAULT_AUDIO_SOURCE@", "muted", true), ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "1"]);
    }

    function test_only_a_volume_asked_for_alone_unmutes() {
      const volume = {
        volume: 0.4
      };
      const unmutes = {
        volume: 0.4,
        muted: false
      };
      const mute = {
        muted: true
      };
      compare(WpctlVolume.accept(volume, [], "A"), unmutes);
      compare(WpctlVolume.accept(mute, [], "A"), mute);
      compare(WpctlVolume.accept({
                                   volume: 0.4,
                                   muted: true
                                 }, [], "A"), {
                volume: 0.4,
                muted: true
              });
      compare(WpctlVolume.accept(volume, [work("B", true), work("A", false)], "A"), unmutes);
    }

    function test_a_volume_never_unmutes_against_an_unconfirmed_mute() {
      const volume = {
        volume: 0.4
      };
      compare(WpctlVolume.accept(volume, [work("A", true)], "A"), volume);
      // Running, while an unmute asked for later waits.
      compare(WpctlVolume.accept(volume, [work("A", true), work("A", false)], "A"), volume);
      // Made before PipeWire named a device, so maybe for this one.
      compare(WpctlVolume.accept(volume, [work(null, true)], "A"), volume);
      compare(WpctlVolume.accept({
                                   muted: false
                                 }, [work("A", true)], "A"), {
                muted: false
              });
    }

    function test_values_wait_for_their_own_device() {
      const queue = WpctlVolume.enqueue(WpctlVolume.enqueue([], work("A", 0.4)), work("B", 0.5));
      compare(queue, [work("A", 0.4), work("B", 0.5)]);
      // The newest value of a device replaces the one that waits, in its place.
      compare(WpctlVolume.enqueue(queue, work("A", 0.7)), [work("A", 0.7), work("B", 0.5)]);
      compare(queue, [work("A", 0.4), work("B", 0.5)]);
      compare(WpctlVolume.valueFor(queue, "A"), 0.4);
      compare(WpctlVolume.valueFor(queue, "C"), undefined);
      // The running work comes first and the waiting one is newer.
      compare(WpctlVolume.valueFor([work("A", 0.2)].concat(queue), "A"), 0.4);
    }

    function test_the_newest_mute_goes_first() {
      compare(WpctlVolume.nextWork([]), null);
      compare(WpctlVolume.nextWork([work("A", false), work("B", false)]), work("A", false));
      compare(WpctlVolume.nextWork([work("A", false), work("B", true)]), work("B", true));
      const queue = WpctlVolume.enqueue([work("A", false), work("B", true)], work("C", true));
      compare(queue, [work("C", true), work("A", false), work("B", true)]);
      compare(WpctlVolume.enqueue(queue, work("A", true)), [work("A", true), work("C", true), work("B", true)]);
    }

    function retry(node) {
      return Object.assign(work(node, true), {
                             retry: true
                           });
    }

    function test_a_retried_mute_has_no_priority() {
      compare(WpctlVolume.nextWork([work("B", false), retry("A")]), work("B", false));
      compare(WpctlVolume.nextWork([retry("A"), work("B", false)]), retry("A"));
      compare(WpctlVolume.nextWork([retry("A"), work("B", true)]), work("B", true));
      // A new mute of the same device is not a retry.
      compare(WpctlVolume.nextWork(WpctlVolume.enqueue([work("B", false), retry("A")], work("A", true))), work("A", true));
    }

    function test_outcome_of_a_command() {
      function ended(code, status) {
        return WpctlVolume.outcome({
                                     exitCode: code,
                                     exitStatus: status
                                   });
      }
      compare(ended(0, 0), "confirmed");
      compare(ended(1, 0), "failed");
      // It never started.
      compare(ended(null, null), "failed");
      // It was killed, or stopped before it was seen to start.
      compare(ended(15, 1), "unknown");
      compare(WpctlVolume.outcome({}), "unknown");
    }

    function test_only_a_mute_of_a_known_device_is_sent_again_and_once() {
      function next(work, outcome) {
        const result = WpctlVolume.recovery(work, outcome);
        return [result.throughPipeWire, result.again];
      }
      compare(next(work("A", false), "unknown"), [false, false]);
      compare(next(work("A", true), "unknown"), [true, true]);
      compare(next(retry("A"), "unknown"), [true, false]);
      compare(next(work(null, true), "unknown")[1], false);
      compare(next(work("A", 0.4), "unknown"), [true, false]);
      for (const value of [false, true, 0.4]) {
        compare(next(work("A", value), "failed"), [true, false]);
        compare(next(work("A", value), "confirmed"), [false, false]);
      }
    }

    function test_values_on_their_way_show_over_the_last_read() {
      const read = {
        volume: 0.3,
        muted: true
      };
      const node = {
        volume: 0.9,
        muted: false
      };
      compare(WpctlVolume.shownLevel(read, node, {
                                       volume: undefined,
                                       muted: undefined
                                     }), read);
      compare(WpctlVolume.shownLevel(null, node, {}), null);
      compare(WpctlVolume.shownLevel(read, node, {
                                       volume: 0.5,
                                       muted: undefined
                                     }), {
                volume: 0.5,
                muted: true
              });
      compare(WpctlVolume.shownLevel(null, node, {
                                       muted: true
                                     }), {
                volume: 0.9,
                muted: true
              });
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
