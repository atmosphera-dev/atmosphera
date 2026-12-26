import QtQuick
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings.Bar.WidgetSettings as WidgetPages
import qs.Modules.Panels.Settings.Tabs.Audio as AudioPages
import qs.Modules.Panels.Settings.Tabs.Bar as BarPages
import qs.Modules.Panels.Settings.Tabs.Display as DisplayPages
import qs.Modules.Panels.Settings.Tabs.Idle as IdlePages
import qs.Modules.Panels.Settings.Tabs.SystemMonitor as MonitorPages
import qs.Modules.Panels.Settings.Tabs.Wallpaper as WallpaperPages
import qs.Services.System
import qs.Services.UI
import qs.Widgets

// A number field shows what its owner gives it, also after an edit, whether the
// owner accepted, changed or refused the edit. Every page that has one still saves.
ShellRoot {
  id: root
  property int number: 0
  property var decide: value => value
  property var intents: []
  property var saved: null

  function propose(value) {
    intents = intents.concat(value);
    number = decide(value);
  }

  // Page, settings object and key, what one step adds to it, and the field's label
  readonly property var settingsFields: [[volumes, Settings.data.audio, "volumeStep", 1, "panels.audio.volumes-step-size-label"], [appearance, Settings.data.bar, "marginVertical", 1, "panels.bar.appearance-margins-vertical"], [appearance, Settings.data.bar, "marginHorizontal", 1, "panels.bar.appearance-margins-horizontal"], [brightness, Settings.data.brightness,
                                                                                                                                                                                                                                                                                                                                       "brightnessStep", 1,
                                                                                                                                                                                                                                                                                                                                       "panels.display.monitors-brightness-step-label"],
    [idle, Settings.data.idle, "fadeDuration", 1, "panels.idle.fade-duration-label"], [health, Settings.data.hardwareHealth, "warnOffsetC", 1, ""], [automation, Settings.data.wallpaper, "randomIntervalSec", 60, "panels.wallpaper.automation-interval-label"]]
  // Metric, and whether its critical value lies below the warning
  readonly property var metrics: [["cpu", false], ["temp", false], ["gpu", false], ["mem", false], ["swap", false], ["disk", false], ["diskAvail", true], ["battery", true]]

  Component {
    id: volumes
    AudioPages.VolumesSubTab {}
  }
  Component {
    id: appearance
    BarPages.AppearanceSubTab {}
  }
  Component {
    id: brightness
    DisplayPages.BrightnessSubTab {}
  }
  Component {
    id: idle
    IdlePages.BehaviorSubTab {}
  }
  Component {
    id: health
    MonitorPages.HardwareHealthSubTab {}
  }
  Component {
    id: automation
    WallpaperPages.AutomationSubTab {}
  }
  Component {
    id: thresholds
    MonitorPages.ThresholdsSubTab {}
  }
  Component {
    id: customButton
    WidgetPages.CustomButtonSettings {
      widgetData: ({})
      widgetMetadata: BarWidgetRegistry.widgetMetadata["CustomButton"]
      onSettingsChanged: fields => root.saved = fields
    }
  }
  Component {
    id: workspace
    WidgetPages.WorkspaceSettings {
      widgetData: ({})
      widgetMetadata: BarWidgetRegistry.widgetMetadata["Workspace"]
      onSettingsChanged: fields => root.saved = fields
    }
  }

  Window {
    width: 1000
    height: 1000
    visible: true

    Column {
      width: 800
      spacing: 20
      NSpinBox {
        id: spin
        width: 800
        to: 1000
        value: root.number
        requestValue: value => root.propose(value)
      }
      NSpinBox {
        id: asked
        width: 800
        value: 3
        requestValue: value => root.intents = root.intents.concat("asked " + value)
        onValueModified: value => root.intents = root.intents.concat("also " + value)
      }
      Loader {
        id: host
        width: 800
      }
    }
    NColorPickerDialog {
      id: picker
    }

    SharedControlSteps {
      id: steps
      anchors.fill: parent
      z: -1

      function numbers(item) {
        return all(item, child => typeof child.submitValue === "function");
      }
      function field(control) {
        return one(control, item => item.validator !== undefined && typeof item.applyValue === "function");
      }
      // The number on screen, not the property behind it
      function shown(control) {
        return Number(field(control).text);
      }
      function plus(control) {
        return all(control, item => item.containsMouse !== undefined && item.cursorShape === Qt.PointingHandCursor)[1];
      }
      function type(control, value) {
        const input = field(control);
        input.forceActiveFocus();
        input.selectAll();
        for (const digit of String(value))
          key(Qt.Key_0 + Number(digit));
        key(Qt.Key_Return);
      }
      function each(rows, make) {
        return rows.reduce((list, row, index) => list.concat(make(row, index)), []);
      }
      function edit(name, act, until, settle) {
        return {
          name: name,
          act: () => {
            root.intents = [];
            act();
          },
          settle: settle ?? 1,
          until: until
        };
      }
      function said(values) {
        return JSON.stringify(root.intents) === JSON.stringify(values);
      }

      function pageSteps([page, group, name, unit, label]) {
        const control = () => numbers(host.item).find(item => item.label === (label ? I18n.tr(label) : ""));
        let before = 0;
        return [edit(name + " is saved", () => {
          host.sourceComponent = page;
          before = group[name];
          control().changeValue(1);
        }, () => group[name] === before + unit && shown(control()) === group[name] / unit), edit("a later " + name + " shows too", () => group[name] = before + 3 * unit, () => shown(control()) === group[name] / unit), edit("and the field continues from there", () => control().changeValue(-1), () => group[name] === before + 2 * unit && shown(control())
                                                                                                                                                                                                                                                                                                            === group[name] / unit)];
      }

      function pair(metric) {
        const monitor = Settings.data.systemMonitor;
        return [monitor[metric + "WarningThreshold"], monitor[metric + "CriticalThreshold"]];
      }
      function pairShown(index) {
        return numbers(host.item).slice(2 * index, 2 * index + 2).map(shown);
      }
      function pairSteps([metric, low], index) {
        const monitor = Settings.data.systemMonitor;
        const control = critical => numbers(host.item)[2 * index + critical];
        const both = (warning, critical) => () => JSON.stringify([pair(metric), pairShown(index)]) === JSON.stringify([[warning, critical], [warning, critical]]);
        const [warning, critical, criticalEdit, warningEdit] = low ? [50, 10, 15, 5] : [80, 90, 85, 95];
        return [edit(metric + ": both values show", () => {
          monitor[metric + "WarningThreshold"] = warning;
          monitor[metric + "CriticalThreshold"] = critical;
        }, both(warning, critical)), edit(metric + ": critical changes alone", () => type(control(1), criticalEdit), both(warning, criticalEdit)), edit(metric + ": a warning past it takes it along", () => type(control(0), warningEdit), both(warningEdit, warningEdit)), edit(metric + ": a warning before it doesn't", () => type(control(0), low ? 60 : 70), both(
          low ? 60 : 70, warningEdit))];
      }

      function channel(index) {
        const color = picker.selectedColor;
        return [color.r * 255, color.g * 255, color.b * 255, picker.displayHue * 360, color.hsvSaturation * 100, color.hsvValue * 100].map(Math.round)[index];
      }
      function pickerSteps(name, index) {
        const control = () => numbers(picker.contentItem)[index];
        let before = 0;
        return [edit(name + " takes a typed number", () => {
          picker.selectedColor = "#336699";
          type(control(), 77);
        }, () => channel(index) === 77 && shown(control()) === 77), edit(name + " steps up each time", () => {
          before = channel(index);
          for (let i = 0; i < 3; i++)
            click(plus(control()));
        }, () => channel(index) === before + 3 && shown(control()) === before + 3), edit(name + " follows the color", () => picker.selectedColor = "#c08040", () => numbers(picker.contentItem).every((each, i) => shown(each) === channel(i)))];
      }

      function ownerSteps() {
        const refused = edit("a refused step isn't shown", () => {
          root.decide = value => root.number;
          click(plus(spin));
        }, () => said([1]) && shown(spin) === 0, 3);
        const refusedText = edit("nor is a refused typed number", () => type(spin, 42), () => said([42]) && shown(spin) === 0, 3);
        const accepted = edit("an accepted step is shown", () => {
          root.decide = value => value;
          click(plus(spin));
        }, () => said([1]) && shown(spin) === 1);
        const later = edit("a later value of the owner shows, and isn't an edit", () => root.number = 30, () => said([]) && shown(spin) === 30, 3);
        const typed = edit("a typed number is shown", () => type(spin, 42), () => said([42]) && shown(spin) === 42);
        const changed = edit("the owner's version of an edit is shown", () => {
          root.decide = value => Math.round(value / 10) * 10;
          type(spin, 57);
        }, () => said([57]) && shown(spin) === 60);
        const held = edit("holding the button goes on from what the owner accepted", () => {
          root.number = 0;
          root.decide = value => Math.min(value, 3);
          press(plus(spin));
        }, () => root.intents.length > 5);
        const released = edit("and stops on release", () => release(plus(spin)), () => said([]) && shown(spin) === 3, 10);
        const once = edit("a request is made once and not signalled too", () => click(plus(asked)), () => said(["asked 4"]) && shown(asked) === 3, 3);
        return [refused, refusedText, accepted, later, typed, changed, held, released, once];
      }

      function thresholdSteps() {
        const open = edit("the graphics card has thresholds too", () => {
          SystemStatService.gpuAvailable = true;
          host.sourceComponent = thresholds;
        }, () => numbers(host.item).length === 16);
        return [open].concat(each(root.metrics, pairSteps));
      }

      function saved(fields) {
        return JSON.stringify(root.saved) === JSON.stringify(fields);
      }

      function widgetSteps() {
        const number = index => numbers(host.item)[index];
        const horizontal = edit("a button's text length is saved", () => {
          host.sourceComponent = customButton;
          host.item.valueMaxTextLengthHorizontal = 20;
          host.item.valueMaxTextLengthVertical = 30;
          number(0).changeValue(1);
        }, () => saved({
                         maxTextLength: {
                           horizontal: 21,
                           vertical: 30
                         }
                       }) && shown(number(0)) === 21);
        const vertical = edit("so is the vertical one", () => number(1).changeValue(-1), () => saved({
                                                                                                       maxTextLength: {
                                                                                                         horizontal: 21,
                                                                                                         vertical: 29
                                                                                                       }
                                                                                                     }) && shown(number(1)) === 29);
        const later = edit("a later length shows too", () => host.item.valueMaxTextLengthVertical = 50, () => shown(number(1)) === 50);
        const characters = edit("a workspace's character count is saved", () => {
          host.sourceComponent = workspace;
          host.item.valueCharacterCount = 4;
          number(0).changeValue(1);
        }, () => saved({
                         characterCount: 5
                       }) && shown(number(0)) === 5);
        return [horizontal, vertical, later, characters];
      }

      function colorSteps() {
        const open = edit("the picker opens", () => picker.open(), () => picker.opened && numbers(picker.contentItem).length === 6);
        return [open].concat(each(["red", "green", "blue", "hue", "saturation", "value"], pickerSteps));
      }

      Component.onCompleted: {
        const loaded = edit("settings are loaded", () => {}, () => Settings.isLoaded);
        run([loaded].concat(ownerSteps(), each(root.settingsFields, pageSteps), thresholdSteps(), widgetSteps(), colorSteps()));
      }
    }
  }
}
