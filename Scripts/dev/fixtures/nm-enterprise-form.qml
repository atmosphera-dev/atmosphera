import QtQuick
import QtTest
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.Connections
import qs.Services.Networking

// Both production Wi-Fi forms in one window. The runner stages accessors for
// their fields; every action below is a native pointer or key event.
ShellRoot {
  id: root

  FloatingWindow {
    id: page
    property int pageHeight: 1000
    implicitWidth: 700
    implicitHeight: pageHeight
    // A fixed size floats, so the output's size doesn't matter.
    minimumSize: Qt.size(700, pageHeight)
    maximumSize: minimumSize
    color: AtmoColor.mSurface

    WifiSubTab {
      id: forms
      width: parent.width
      // Settings sizes the tab to its content, which is shorter than the popup.
      height: 600
    }
    TestEvent {
      id: input
    }
  }

  function field(form, name) {
    return forms.nmTestFields(form)[name] || null;
  }
  function click(item) {
    input.mouseClick(item, item.width / 2, item.height / 2, Qt.LeftButton, Qt.NoModifier, 0);
  }
  function buttonIn(item, text) {
    if (!item.visible)
      return null;
    if (item.text === text && typeof item.clicked === "function")
      return item;
    for (const child of item.children) {
      const found = buttonIn(child, text);
      if (found)
        return found;
    }
    return null;
  }
  function errorIn(item) {
    if (!item.visible)
      return "";
    if (item.text && item.color !== undefined && item.richTextEnabled !== undefined && Qt.colorEqual(item.color, AtmoColor.mError))
      return item.text;
    for (const child of item.children) {
      const found = errorIn(child);
      if (found)
        return found;
    }
    return "";
  }

  // Whether the whole form, down to its Connect button, can be seen.
  function fits(form) {
    const fields = forms.nmTestFields(form);
    const button = fields.open ? buttonIn(fields.content, I18n.tr("common.connect")) : null;
    if (!button)
      return false;
    const bounds = fields.bounds || page.contentItem;
    return fields.content.mapToItem(bounds, 0, 0).y >= 0 && button.mapToItem(bounds, 0, button.height).y <= bounds.height;
  }

  IpcHandler {
    target: "nmForm"
    function ready(): bool {
      return NmState.available && page.backingWindowVisible;
    }
    function resize(height: int) {
      page.pageHeight = height;
    }
    function pageHeight(): int {
      return page.height;
    }
    function wheelDown() {
      const content = forms.nmTestFields("popup").content;
      input.mouseWheel(content, content.width / 2, content.height / 2, Qt.NoButton, Qt.NoModifier, 0, -1200, 0);
    }
    function reaches(name: string): bool {
      // Whether a popup field is inside the scrolled area it lives in.
      const fields = forms.nmTestFields("popup"), item = fields[name];
      return item.mapToItem(fields.scroll, 0, 0).y >= 0 && item.mapToItem(fields.scroll, 0, item.height).y <= fields.scroll.height;
    }
    function rows(): string {
      return JSON.stringify(Object.values(NetworkService.networks));
    }
    function pressRow(): bool {
      const row = forms.nmTestFields("inline").row;
      const button = row ? root.buttonIn(row, I18n.tr("common.connect")) : null;
      if (button)
        root.click(button);
      return !!button;
    }
    function openPopup(security: string, hidden: bool) {
      root.click(forms.nmTestFields("popup").opener);
      forms.nmTestSecurity(security, hidden);
    }
    function clickField(form: string, name: string) {
      root.click(root.field(form, name));
    }
    function type(text: string) {
      for (const character of text)
        input.keyClickChar(character, Qt.NoModifier, 0);
    }
    function clear() {
      input.keyClick(Qt.Key_A, Qt.ControlModifier, 0);
      input.keyClick(Qt.Key_Delete, Qt.NoModifier, 0);
    }
    function enter() {
      input.keyClick(Qt.Key_Return, Qt.NoModifier, 0);
    }
    function tab() {
      input.keyClick(Qt.Key_Tab, Qt.NoModifier, 0);
    }
    function backtab() {
      input.keyClick(Qt.Key_Backtab, Qt.ShiftModifier, 0);
    }
    function look(name: string): string {
      // The visible frame around a row field, and the field's accessible name.
      const item = root.field("inline", name);
      let frame = item;
      while (frame.radius === undefined || frame.border === undefined)
        frame = frame.parent;
      const top = frame.mapToItem(forms, 0, 0);
      return JSON.stringify({
                              left: top.x,
                              top: top.y,
                              height: frame.height,
                              radius: frame.radius,
                              name: item.Accessible.name
                            });
    }
    function pressConnect(form: string): bool {
      const button = root.buttonIn(forms.nmTestFields(form).content, I18n.tr("common.connect"));
      // A valid submit disables the button, so read its state before the click.
      const enabled = !!button && button.enabled;
      if (enabled)
        root.click(button);
      return enabled;
    }
    function state(form: string): string {
      const fields = forms.nmTestFields(form), values = {}, focus = [];
      for (const name of ["ssid", "ca", "server", "anonymous", "identity", "password"]) {
        if (!fields[name])
          continue;
        values[name] = fields[name].text;
        if (fields[name].activeFocus)
          focus.push(name);
      }
      return JSON.stringify({
                              open: fields.open,
                              fits: root.fits(form),
                              values: values,
                              focus: focus,
                              error: fields.open ? root.errorIn(fields.content) : "",
                              connecting: NetworkService.connecting,
                              lastError: NetworkService.lastError
                            });
    }
    function stop() {
      Qt.quit();
    }
  }
}
