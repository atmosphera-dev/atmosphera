import QtQuick
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Modules.Cards
import qs.Modules.DesktopWidgets.Widgets
import qs.Services.Media
import qs.Services.Theming

ShellRoot {
  id: root
  // MediaCard finds its output by this name.
  readonly property var screen: Quickshell.screens[0] ?? null
  NativePluginTheme {
    id: pluginTheme
  }

  component Card: Loader {
    active: false
    width: 380
    height: 220
    sourceComponent: MediaCard {}
  }
  component DesktopPlayer: Loader {
    active: false
    sourceComponent: DesktopMediaPlayer {
      theme: pluginTheme.theme
      screen: root.screen
      widgetData: ({
                     showVisualizer: true,
                     visualizerType: "linear"
                   })
    }
  }

  Window {
    width: 900
    height: 700
    visible: true
    Card {
      id: closing
    }
    Card {
      id: opening
      x: 400
    }
    DesktopPlayer {
      id: firstWidget
      y: 240
    }
    DesktopPlayer {
      id: secondWidget
      y: 460
    }
    SharedControlSteps {
      function runs() {
        return SpectrumService._shouldRun;
      }
      Component.onCompleted: run([
                                   {
                                     name: "nobody needs the spectrum yet",
                                     act: () => Settings.data.audio.visualizerType = "linear",
                                     until: () => !runs()
                                   },
                                   {
                                     name: "an old and a new card overlap",
                                     act: () => {
                                       closing.active = true;
                                       opening.active = true;
                                     },
                                     until: () => closing.item && opening.item && runs()
                                   },
                                   {
                                     name: "the new card keeps the spectrum when the old one goes",
                                     act: () => closing.active = false,
                                     settle: 6,
                                     until: () => closing.item === null && runs()
                                   },
                                   {
                                     name: "a hidden card needs none",
                                     act: () => opening.visible = false,
                                     until: () => !runs()
                                   },
                                   {
                                     name: "shown again it does",
                                     act: () => opening.visible = true,
                                     until: runs
                                   },
                                   {
                                     name: "a plugin's name does not end the card's need",
                                     act: () => {
                                       SpectrumService.registerComponent("mediacard");
                                       SpectrumService.unregisterComponent("mediacard");
                                     },
                                     settle: 4,
                                     until: runs
                                   },
                                   {
                                     name: "it waits while a lock hides the shell",
                                     act: () => SpectrumService.paused = true,
                                     until: () => !runs()
                                   },
                                   {
                                     name: "and goes on after it",
                                     act: () => SpectrumService.paused = false,
                                     until: runs
                                   },
                                   {
                                     name: "the last card ends it",
                                     act: () => opening.active = false,
                                     until: () => !runs()
                                   },
                                   {
                                     name: "two desktop players on one output",
                                     act: () => {
                                       firstWidget.active = true;
                                       secondWidget.active = true;
                                     },
                                     until: () => firstWidget.item && secondWidget.item && runs()
                                   },
                                   {
                                     name: "removing one keeps the other's spectrum",
                                     act: () => firstWidget.active = false,
                                     settle: 6,
                                     until: () => firstWidget.item === null && runs()
                                   },
                                   {
                                     name: "removing both ends it",
                                     act: () => secondWidget.active = false,
                                     until: () => !runs()
                                   }
                                 ])
    }
  }
}
