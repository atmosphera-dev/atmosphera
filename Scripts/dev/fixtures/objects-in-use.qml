import QtQuick
import Quickshell
import qs.Helpers
import qs.Scripts.dev.fixtures
import qs.Services.Media
import qs.Services.Plugins
import qs.Widgets

// Creates and destroys each held type many times, and looks at what stays held.
ShellRoot {
  id: root

  readonly property int perRound: 20
  property int before: 0
  property var made: []

  FloatingWindow {
    implicitWidth: 200
    implicitHeight: 100
    Item {
      id: holder
      anchors.fill: parent
      TextInput {
        id: textInput
      }
      // A page that is replaced while it completes: its session never hears of its destruction.
      Loader {
        id: page
        active: false
      }
    }
  }

  PluginSurfaceRegistry {
    id: surfaces
  }

  readonly property var types: ({
                                  NInputGuard: inputGuard,
                                  NKeyOwner: keyOwner,
                                  NPresentationAnchor: presentationAnchor,
                                  HostTooltip: hostTooltip,
                                  NSettingsEditSession: editSession,
                                  NLiveSettingsEditSession: liveSession,
                                  NSettingsInputGuard: settingsInput,
                                  NSettingsBaseline: baseline,
                                  PluginSettingsSession: pluginSession,
                                  PluginViewFeedback: viewFeedback,
                                  PluginSurfaceObservation: observation,
                                  SeekInput: seekInput,
                                  VolumeInput: volumeInput,
                                  DemandLease: demandLease,
                                  ViewDemand: viewDemand
                                })

  Component {
    id: inputGuard
    NInputGuard {
      target: holder
    }
  }
  Component {
    id: keyOwner
    NKeyOwner {
      scope: holder
      input: textInput
      keyTable: []
      keyString: () => ""
    }
  }
  Component {
    id: presentationAnchor
    NPresentationAnchor {}
  }
  Component {
    id: hostTooltip
    HostTooltip {}
  }
  Component {
    id: editSession
    NSettingsEditSession {}
  }
  Component {
    id: liveSession
    NLiveSettingsEditSession {}
  }
  Component {
    id: settingsInput
    NSettingsInputGuard {
      target: holder
    }
  }
  Component {
    id: baseline
    NSettingsBaseline {}
  }
  Component {
    id: pluginSession
    PluginSettingsSession {
      commitInputs: () => {}
      captureInputs: () => 0
      acknowledgeInputs: () => {}
      resetInputs: () => {}
    }
  }
  Component {
    id: viewFeedback
    PluginViewFeedback {
      view: holder
      api: root
      screen: Quickshell.screens[0]
    }
  }
  Component {
    id: observation
    PluginSurfaceObservation {
      registry: surfaces
      pluginKey: "test"
      entryPoint: "main"
      hostId: "test"
      placement: null
      hostKind: "panel"
    }
  }
  Component {
    id: seekInput
    SeekInput {
      playbackRatio: 0
      activeSeek: null
      available: true
      begin: () => null
      send: () => {}
      end: () => {}
      cancel: () => {}
      seekOnce: () => {}
    }
  }
  Component {
    id: volumeInput
    VolumeInput {
      deviceId: 1
      backendValue: 0
      backendBusy: false
    }
  }
  Component {
    id: demandLease
    DemandLease {
      wanted: true
      acquire: () => ({})
      release: () => {}
    }
  }
  Component {
    id: viewDemand
    ViewDemand {
      needed: true
      acquire: () => ({})
      release: () => {}
    }
  }
  Component {
    id: plain
    Item {}
  }
  Component {
    id: replaced
    Item {
      NSettingsEditSession {}
      Component.onCompleted: page.sourceComponent = plain
    }
  }

  HeldObjects {
    id: held
  }
  FixtureSteps {
    id: steps
  }
  Component.onCompleted: steps.start(plan())

  function create(component: Component): void {
    before = held.count();
    made = Array.from({
                        length: perRound
                      }, () => component.createObject(holder));
  }

  function destroyMade(): void {
    for (const object of made)
      object.destroy();
    made = [];
  }

  function plan(): var {
    const planned = [
            {
              name: "the window is up",
              until: () => holder.Window.active
            }
          ];
    for (const name in types) {
      for (let round = 1; round <= 5; round++) {
        planned.push({
                       name: name + " is held, round " + round,
                       act: () => create(types[name]),
                       until: () => made.every(object => object) && held.count() === before + perRound,
                       detail: () => [before, held.count()]
      }, {
                       name: name + " is let go, round " + round,
                       act: destroyMade,
                       until: () => held.count() === before,
                       detail: () => [before, held.count()]
      });
      }
    }
    planned.push({
                   name: "an object that goes before it completes is not held",
                   act: () => {
                     before = held.count();
                     page.sourceComponent = replaced;
                     page.active = true;
                   },
                   until: () => page.sourceComponent === plain && page.item !== null && held.count() === before,
                   settle: 2,
                   detail: () => [before, held.count()]
  });
    return planned;
  }
}
