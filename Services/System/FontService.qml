pragma Singleton

import QtQuick
import QtQuick as Quick
import QtQuick.Controls
import Quickshell
import "../../Helpers/FontEnumeration.js" as FontEnumeration
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import qs.Commons

Singleton {
  id: root

  property ListModel availableFonts: ListModel {}
  property ListModel monospaceFonts: ListModel {}
  // True once both lists were read. A later failure keeps the lists.
  property bool fontsLoaded: false
  property bool isLoading: false
  property string errorText: ""
  property int _retryDelay: 0

  // The default choice is there before, and without, any font list.
  Component.onCompleted: _publish(FontEnumeration.choices("", ""))

  function init() {
    if (fontsLoaded || isLoading)
      return;
    Logger.i("Font", "Service started");
    loadFontsViaFcList();
  }

  // Load all fonts using fc-list in background - no main thread blocking
  function loadFontsViaFcList() {
    if (isLoading)
      return;
    retryTimer.stop();
    isLoading = true;
    const settle = FontEnumeration.attempt(_finishLoading);
    OwnedProcess.run(root, FontEnumeration.command([]), null, result => settle("all", result));
    OwnedProcess.run(root, FontEnumeration.command([":mono"]), null, result => settle("mono", result));
  }

  function _finishLoading(all, mono) {
    errorText = FontEnumeration.failure(all, mono);
    if (errorText) {
      _retryDelay = FontEnumeration.nextRetry(_retryDelay);
      retryTimer.interval = _retryDelay;
      retryTimer.start();
      Logger.w("Font", "Could not list the fonts:", errorText);
    } else {
      _retryDelay = 0;
      _publish(FontEnumeration.choices(all.stdout, mono.stdout));
      fontsLoaded = true;
      Logger.i("Font", "Loaded", availableFonts.count, "fonts,", monospaceFonts.count, "monospace");
    }
    isLoading = false;
  }

  function _publish(fonts) {
    availableFonts.clear();
    monospaceFonts.clear();

    availableFonts.append({
                            "key": Quick.Application.font.family,
                            "name": I18n.tr("panels.indicator.system-default")
                          });
    monospaceFonts.append({
                            "key": "monospace",
                            "name": I18n.tr("panels.indicator.system-default")
                          });

    for (const font of fonts.all)
      availableFonts.append(font);
    for (const font of fonts.mono)
      monospaceFonts.append(font);
  }

  Timer {
    id: retryTimer
    onTriggered: root.loadFontsViaFcList()
  }
}
