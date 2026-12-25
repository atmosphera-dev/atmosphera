import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Cards
import qs.Modules.Panels.Settings.Tabs.Region
import qs.Services.Plugins

// Plays language steps through the real I18n owner and reports what callers get.
// A step is {select?, published, calls: [{key, count?, values}]}. Without
// "select" it reports the language published from saved settings at startup.
ShellRoot {
  id: root
  readonly property var steps: JSON.parse(Quickshell.env("TRANSLATION_STEPS"))
  property int step: -1

  // A legacy plugin API whose dictionary holds the same template as the core call.
  property var plugin: null
  Component.onCompleted: plugin = Service.createPluginAPI("translation-fixture", {
                                                            id: "translation-fixture"
                                                          }, null, {
                                                            connect: "Connect to {name}",
                                                            "connect-plural": "{count}: {name}"
                                                          }, {}, {}, "en", "/nonexistent")

  SettingsBootstrap {}

  LocationSubTab {
    id: region
    visible: false
  }

  CalendarMonthCard {
    id: month
    visible: false
  }

  function selectorKeys(): var {
    for (const child of region.children) {
      if (child.objectName === "languageSelector")
        return child.model.map(row => row.key);
    }
    return [];
  }

  function translate(call: var): string {
    return call.count === undefined ? I18n.tr(call.key, call.values) : I18n.trp(call.key, call.count, call.values);
  }

  function enter(next: int): void {
    step = next;
    if (step === steps.length)
      Qt.exit(0);
    else if (steps[step].select !== undefined)
      Settings.data.general.language = steps[step].select;
  }

  function settled(published: string): bool {
    return I18n.isLoaded && I18n.publishedLanguage === published && (published === "en" || Object.keys(I18n.fallbackTranslations).length > 0);
  }

  function advance(): void {
    if (step < 0) {
      if (Settings.isLoaded)
        enter(0);
      return;
    }
    if (step >= steps.length || !settled(steps[step].published))
      return;
    console.log("TRANSLATIONS|" + JSON.stringify({
                                                   published: I18n.publishedLanguage,
                                                   locale: I18n.fullLocaleCode,
                                                   firstDay: month.firstDayOfWeek,
                                                   selector: selectorKeys(),
                                                   plugin: [plugin.tr("connect", steps[step].plugin), plugin.trp("connect", 2, steps[step].plugin)],
                                                   texts: steps[step].calls.map(translate)
                                                 }) + "|END");
    enter(step + 1);
  }

  Timer {
    interval: 50
    running: true
    repeat: true
    onTriggered: root.advance()
  }
}
