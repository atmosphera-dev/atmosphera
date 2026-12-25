import QtQuick
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Modules.Bar
import qs.Modules.Panels.Settings.Bar.WidgetSettings
import qs.Services.Media
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root
  readonly property var screen: Quickshell.screens[0] ?? null
  property var saved: null

  // The bar and the widget's settings page over the same saved row, no player.
  Window {
    id: surface
    width: 900
    height: 700
    visible: true
    Loader {
      width: parent.width
      height: 60
      active: root.screen !== null
      sourceComponent: Bar {
        screen: root.screen
      }
    }
    Loader {
      id: page
      y: 80
      width: 600
      sourceComponent: MediaMiniSettings {
        widgetData: Settings.data.bar.widgets.right[0]
        widgetMetadata: BarWidgetRegistry.widgetMetadata["MediaMini"]
        onSettingsChanged: fields => steps.save(fields)
      }
    }
    SharedControlSteps {
      id: steps
      function widget() {
        return BarService.lookupWidget("MediaMini", root.screen.name, "right");
      }
      function choice() {
        return all(page.item, item => item.currentKey !== undefined && item.model?.length === 4)[0];
      }
      function save(fields) {
        const editor = BarService.createWidgetSettingsEditor(root.screen.name, "right", 0, "MediaMini");
        editor.submit(fields, result => {
          editor.detach();
          root.saved = result.status;
        });
      }
      function choose(mode) {
        root.saved = null;
        choice().selected(mode);
      }
      function reopen() {
        page.active = false;
        page.active = true;
      }
      function row() {
        const saved = Settings.data.bar.widgets.right[0];
        return [saved.hideMode, saved.hideWhenIdle];
      }
      Component.onCompleted: {
        Service.pluginContainer = surface.contentItem;
        Registry.init();
        run([
              {
                name: "the old flag hides the idle widget",
                until: () => widget() && !MediaService.isPlaying && !widget().visible
              },
              same("and the page shows it as idle", () => choice().currentKey, "idle"),
              {
                name: "choosing Visible shows the widget",
                act: () => choose("visible"),
                until: () => root.saved === "saved" && widget()?.visible === true && widget().opacity === 1
              },
              same("the old flag is cleared in the settings", row, ["visible", false]),
              {
                name: "the reopened page shows Visible",
                act: () => reopen(),
                until: () => choice()?.currentKey === "visible"
              },
              {
                name: "choosing Idle hides it again",
                act: () => choose("idle"),
                until: () => root.saved === "saved" && widget()?.visible === false && row()[0] === "idle"
              }
            ]);
      }
    }
  }
}
