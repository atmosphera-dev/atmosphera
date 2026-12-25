import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings.DesktopWidgets.WidgetSettings
import qs.Services.UI

// The real shortcut editor, open while terminals are installed and removed.
// The runner supplies the definitions and the desktop files.
ShellRoot {
  id: root
  readonly property string apps: Quickshell.env("TERMINAL_APPS")
  readonly property string spare: Quickshell.env("TERMINAL_SPARE")
  property var results: ({})
  property var saves: []
  property var waiting: null

  SettingsBootstrap {}

  function record(name: string, ok: bool): void {
    results[name] = ok;
  }

  function find(item: var, accept: var): var {
    if (accept(item))
      return item;
    for (const child of item.children ?? []) {
      const found = find(child, accept);
      if (found)
        return found;
    }
    return null;
  }

  function picker(): var {
    const placeholder = I18n.tr("panels.desktop-widgets.app-shortcut-terminal-placeholder");
    return find(editor, item => "currentKey" in item && item.placeholder === placeholder);
  }

  // The guest may have terminals of its own.
  function offered(): string {
    const model = picker().model;
    return Array.from({
                        length: model.count
                      }, (_, i) => model.get(i).name).filter(name => name.startsWith("Fixture ")).join();
  }

  function unchanged(): bool {
    return saves.length === 0 && picker().currentKey === "fixture.two" && editor.valueAppId === "fixture.two" && JSON.stringify(editor.valueParams) === JSON.stringify(["-e", "htop"]);
  }

  function waitFor(names: string, next: var): void {
    waiting = {
      names,
      next
    };
  }

  function start(): void {
    waitFor("Fixture One", install);
  }

  function install(): void {
    record("definitions that arrive later are offered", unchanged());
    Quickshell.execDetached(["cp", spare + "/fixture.two.desktop", apps + "/"]);
    waitFor("Fixture One,Fixture Two", remove);
  }

  function remove(): void {
    record("an installed terminal is offered", unchanged());
    Quickshell.execDetached(["rm", apps + "/fixture.two.desktop"]);
    waitFor("Fixture One", choose);
  }

  function choose(): void {
    record("a removed terminal is no longer offered, but stays chosen", unchanged());
    picker().selected("fixture.one");
    record("choosing one fills in its command", JSON.stringify(saves) === JSON.stringify([
                                                                                           {
                                                                                             appId: "fixture.one",
                                                                                             params: ["--dir", "~", "-e"]
                                                                                           }
                                                                                         ]));
    report(0);
  }

  function report(code: int): void {
    console.log("TERMINAL_EDITOR|" + JSON.stringify(results) + "|END");
    Qt.exit(code);
  }

  FloatingWindow {
    visible: true
    implicitWidth: 600
    implicitHeight: 700

    AppShortcutSettings {
      id: editor
      anchors.fill: parent
      widgetData: ({
                     appId: "fixture.two",
                     params: ["-e", "htop"]
                   })
      onSettingsChanged: settings => root.saves.push(settings)
    }
  }

  Timer {
    interval: 50
    running: true
    repeat: true
    onTriggered: {
      if (!root.waiting || root.offered() !== root.waiting.names)
        return;
      const next = root.waiting.next;
      root.waiting = null;
      next();
    }
  }

  Timer {
    interval: 20000
    running: true
    onTriggered: {
      root.record("reached the end", false);
      root.report(2);
    }
  }

  Timer {
    interval: 0
    running: Settings.isLoaded
    onTriggered: root.start()
  }
}
