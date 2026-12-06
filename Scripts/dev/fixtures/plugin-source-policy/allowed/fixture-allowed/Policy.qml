import QtQuick
import qs.Commons as Shell

QtObject {
  id: root
  property string saved: ""
  function readDensity() {
    return Shell.Settings.data?.bar?.density ?? "default";
  }
  function applyDensity(target) {
    root.saved = root.readDensity();
    const bar = Shell.Settings.data.bar;
    if (bar.density !== target)
      bar.density = target;
  }
  function restoreDensity() {
    Shell.Settings.data.bar.density = root.saved;
  }
}
