import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/AudioStreamState.js" as AudioStreamState
import qs.Commons

ShellRoot {
  id: root
  // Same id and app name for all: only the object tells streams apart.
  function stream(volume, app) {
    return {
      id: 7,
      app: app ?? "player",
      audio: {
        volume: volume,
        muted: false
      }
    };
  }
  function update(state, nodes, shown) {
    state.update(nodes, shown ?? nodes, node => node.app);
  }
  function volumes(state, nodes) {
    return nodes.map(node => state.target(node, "volume") ?? null);
  }

  Window {
    width: 100
    height: 100
    visible: true
    SharedControlSteps {
      Component.onCompleted: run([same("equal streams keep their own volume and mute", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5), b = root.stream(0.6);
        root.update(state, [a, b]);
        state.edit(a, "volume", 0.2);
        state.edit(b, "muted", true);
        return [root.volumes(state, [a, b]), state.target(a, "muted"), state.target(b, "muted"), state.keyOf(a) !== state.keyOf(b)];
      }, [[0.2, 0.6], false, true, true]), same("one stream's edit is its app's preference", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5), next = root.stream(1), other = root.stream(0.9, "other");
        root.update(state, [a]);
        state.edit(a, "volume", 0.2);
        root.update(state, []);
        root.update(state, [next, other]);
        return root.volumes(state, [a, next, other]);
      }, [null, 0.2, 0.9]), same("a second stream gets a copy, then they part", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5), b = root.stream(1);
        root.update(state, [a]);
        state.edit(a, "volume", 0.2);
        root.update(state, [a, b]);
        const copied = root.volumes(state, [a, b]);
        state.edit(b, "volume", 0.8);
        return [copied, root.volumes(state, [a, b])];
      }, [[0.2, 0.2], [0.2, 0.8]]), same("a replacement with the same id starts from its own volume", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5), b = root.stream(0.6), next = root.stream(1);
        root.update(state, [a, b]);
        state.edit(a, "volume", 0.2);
        state.edit(b, "volume", 0.8);
        root.update(state, [b, next]);
        return [root.volumes(state, [a, b, next]), state.edit(a, "volume", 0.1), state.keyOf(a)];
      }, [[null, 0.8, 1], false, ""]), same("the survivor's volume is not the app's until edited", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5), b = root.stream(0.6), next = root.stream(1), last = root.stream(1);
        root.update(state, [a, b]);
        state.edit(a, "volume", 0.2);
        root.update(state, [a]);
        root.update(state, [next]);
        const before = root.volumes(state, [next]);
        state.edit(next, "volume", 0.4);
        root.update(state, [last]);
        return [before, root.volumes(state, [last])];
      }, [[1], [0.4]]), same("outside changes count unless the user chose a value", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5), b = root.stream(0.6);
        root.update(state, [a, b]);
        state.edit(a, "volume", 0.2);
        return [state.observe(a, "volume", 0.9), state.observe(a, "muted", true), state.observe(b, "volume", 0.7), root.volumes(state, [a, b]), state.target(a, "muted")];
      }, [false, true, true, [0.2, 0.7], true]), same("only the written field of the written stream ignores its echo", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5), b = root.stream(0.6);
        root.update(state, [a, b]);
        let seen;
        state.write(a, "volume", () => seen = [state.observe(a, "volume", 0.1), state.observe(a, "muted", true), state.observe(b, "volume", 0.3)]);
        return [seen, state.observe(a, "volume", 0.4)];
      }, [[false, true, true], true]), same("a stream moved to another output keeps the user's value only", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5), b = root.stream(0.6);
        root.update(state, [a, b]);
        state.edit(a, "volume", 0.2);
        root.update(state, [a, b], []);
        a.audio.volume = 0.7;
        b.audio.volume = 0.9;
        root.update(state, [a, b]);
        return root.volumes(state, [a, b]);
      }, [0.2, 0.9]), same("a stream that changes its app name keeps playing as it is", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5), next = root.stream(1);
        root.update(state, [a]);
        state.edit(a, "volume", 0.2);
        state.edit(a, "muted", true);
        a.audio.volume = 0.2;
        a.audio.muted = true;
        a.app = "renamed";
        root.update(state, [a]);
        const kept = [state.target(a, "volume"), state.target(a, "muted")];
        const followed = [state.observe(a, "volume", 0.6), state.target(a, "volume")];
        root.update(state, [a, next]);
        return [kept, followed, root.volumes(state, [a, next])];
      }, [[0.2, true], [true, 0.6], [0.6, 0.2]]), same("streams without an app name are still separate", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5, ""), b = root.stream(0.6, "");
        root.update(state, [a]);
        state.edit(a, "volume", 0.2);
        root.update(state, [a, b]);
        return root.volumes(state, [a, b]);
      }, [0.2, 0.6]), same("audio that is ready later is picked up", () => {
        const state = AudioStreamState.create(), a = root.stream(0.5), audio = a.audio;
        a.audio = null;
        root.update(state, [a]);
        const before = Object.keys(state.overrides()).length;
        a.audio = audio;
        root.update(state, [a]);
        return [before, root.volumes(state, [a]), Object.keys(state.overrides()).length];
      }, [0, [0.5], 1])])
    }
  }
}
