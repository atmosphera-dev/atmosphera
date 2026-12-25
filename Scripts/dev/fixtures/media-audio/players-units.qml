import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/MediaSelection.js" as MediaSelection
import qs.Commons
import qs.Services.Media

ShellRoot {
  id: root
  property var log: []
  property var active: null
  property real playback: 0.25

  SeekInput {
    id: input
    playbackRatio: root.playback
    activeSeek: root.active
    available: true
    begin: () => root.active = {
      n: root.log.push("begin")
    }
    send: (seek, ratio) => root.log.push("send " + ratio)
    end: (seek, ratio) => {
      root.log.push("end " + ratio);
      root.active = null;
    }
    cancel: seek => {
      root.log.push("cancel");
      root.active = null;
    }
    seekOnce: ratio => root.log.push("once " + ratio)
  }

  function player(identity, state, track) {
    return {
      identity: identity,
      playbackState: state,
      uniqueId: track ?? 1
    };
  }
  function pair(target, source) {
    return {
      identity: target.identity,
      playbackState: source.playbackState,
      _controlTarget: target,
      _stateSource: source
    };
  }
  function gesture(actions) {
    root.log = [];
    root.active = null;
    actions();
    input.setPressed(false, 0);
    return root.log;
  }

  Window {
    width: 100
    height: 100
    visible: true
    SharedControlSteps {
      Component.onCompleted: run([same("playing, then preferred, then current, then first", () => {
        const a = root.player("Alpha", "paused"), b = root.player("Beta", "paused"), c = root.player("Gamma", "playing");
        const choose = (players, current, preferred) => MediaSelection.choose(players, current, preferred, "playing")?.identity ?? null;
        return [choose([a, b, c], a, "beta"), choose([a, b], a, "BET"), choose([a, b], b, ""), choose([a, b], c, "none"), choose([], a, "alpha")];
      }, ["Gamma", "Beta", "Beta", "Alpha", null]), same("a rebuilt pair is the same choice", () => {
        const site = root.player("Site", "paused"), browser = root.player("Browser", "paused"), other = root.player("Other", "paused");
        return [MediaSelection.indexOf([other, root.pair(site, browser)], root.pair(site, browser)), MediaSelection.indexOf([other, site], root.pair(site, browser)), MediaSelection.indexOf([other], site), MediaSelection.indexOf([other], undefined), MediaSelection.indexOf([other], null)];
      }, [1, 1, -1, -1, -1]), same("a seek ends with its player or either track", () => {
        const site = root.player("Site", "paused", 3), browser = root.player("Browser", "paused", 8);
        const seek = MediaSelection.captureTracks(root.pair(site, browser));
        const states = [MediaSelection.stillOnTracks(seek, root.pair(site, browser)), MediaSelection.stillOnTracks(seek, site), MediaSelection.stillOnTracks(seek, browser)];
        browser.uniqueId = 9;
        states.push(MediaSelection.stillOnTracks(seek, root.pair(site, browser)));
        browser.uniqueId = 8;
        site.uniqueId = 4;
        states.push(MediaSelection.stillOnTracks(seek, root.pair(site, browser)));
        return states;
      }, [true, true, false, false, false]), same("a click seeks to where it was released", () => root.gesture(() => {
        input.setPressed(true, 0.2);
        input.move(0.6);
        input.setPressed(false, 0.6);
      }), ["begin", "send 0.2", "end 0.6"]), same("input after the seek has ended moves nothing", () => root.gesture(() => {
        input.setPressed(true, 0.2);
        root.active = null;
        input.move(0.7);
        input.setPressed(false, 0.7);
      }), ["begin", "send 0.2"]), same("a newer seek elsewhere ends this one", () => root.gesture(() => {
        input.setPressed(true, 0.2);
        root.active = {};
        input.move(0.7);
      }), ["begin", "send 0.2"]), same("the slider shows the gesture, then playback", () => {
        const shown = [input.displayValue()];
        root.gesture(() => {
          input.setPressed(true, 0.2);
          input.move(1.4);
          shown.push(input.displayValue());
          root.active = null;
          shown.push(input.displayValue());
        });
        return shown;
      }, [0.25, 1, 0.25]), same("a wheel step seeks once", () => root.gesture(() => input.move(0.4)), ["once 0.4"]), same("a slider that goes away cancels its seek", () => root.gesture(() => {
        input.setPressed(true, 0.2);
        input.drop();
        input.move(0.9);
      }), ["begin", "send 0.2", "cancel"]),
                                  {
                                    name: "held still, the pointer's place is sent once",
                                    act: () => {
                                      root.log = [];
                                      input.setPressed(true, 0.2);
                                      input.move(0.5);
                                      input.move(0.8);
                                    },
                                    settle: 6,
                                    until: () => root.log.join() === "begin,send 0.2,send 0.8"
                                  }
                                 ])
    }
  }
}
