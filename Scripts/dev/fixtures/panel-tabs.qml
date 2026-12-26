import QtQuick
import QtTest
import Quickshell
import qs.Commons
import qs.Modules.MainScreen
import qs.Scripts.dev.fixtures
import qs.Services.System
import qs.Services.UI

// A tab is clicked first; then the panel changes the index itself. The tabs have
// to follow, which they didn't when a click made the bar keep its own index.
ShellRoot {
  id: root
  property string name: ""
  property var input: null

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    onLoaded: steps.start(root.plan())
    sourceComponent: AllScreens {}
  }

  FixtureSteps {
    id: steps
  }

  Component {
    id: events
    TestEvent {}
  }

  function all(object, matches, seen) {
    seen = seen ?? new Set();
    if (!object || seen.has(object))
      return [];
    seen.add(object);
    const own = matches(object) ? [object] : [];
    return Array.from(object.data ?? []).concat(object.contentItem ?? [], object.item ?? []).reduce((found, child) => found.concat(all(child, matches, seen)), own);
  }

  function panel(): var {
    return PanelService.getPanel(name, Quickshell.screens[0], false);
  }

  function bars(): var {
    return all(panel(), item => item.objectName === "NTabBar" && item.visible);
  }

  function buttons(bar: int): var {
    return all(bars()[bar], item => item.selectTab !== undefined).sort((a, b) => a.tabIndex - b.tabIndex);
  }

  function lit(bar: int): string {
    return buttons(bar ?? 0).filter(button => button.checked).map(button => button.tabIndex).join();
  }

  function holder(key: string): var {
    return all(panel(), item => key in item)[0];
  }

  function click(item: var): void {
    input = events.createObject(item);
    input.mouseClick(item, item.width / 2, item.height / 2, Qt.LeftButton, Qt.NoModifier, 0);
  }

  function key(code: int, modifiers: int): void {
    input.keyClick(code, modifiers, 0);
  }

  function step(name: string, act: var, until: var, settle: int): var {
    return {
      name: name,
      act: act,
      settle: settle,
      until: until,
      detail: () => bars().map((bar, index) => lit(index))
    };
  }

  function open(next: string, ready: var): var {
    return step(next + " opens", () => {
      name = next;
      panel().open();
    }, () => panel().isPanelVisible && !panel().isOpening && ready(), 0);
  }

  function close(open: string): var {
    return step(open + " closes", () => panel().close(), () => !panel().isPanelOpen, 0);
  }

  function historyRows(): int {
    return all(panel(), item => item.notificationId !== undefined && item.visible).length;
  }

  function plan(): var {
    const range = () => holder("currentRange").currentRange;
    const launcher = () => holder("providerCategories");
    const category = () => launcher().providerCategories.indexOf(launcher().currentProvider.selectedCategory);
    return [step("the panels are ready", null, () => Quickshell.screens.length > 1 && PanelService.getPanel("audioPanel", Quickshell.screens[0], false), 0), step("a notification from today is in the history", () => NotificationService.historyModel.append({
                                                                                                                                                                                                                                                                 id: "one",
                                                                                                                                                                                                                                                                 summary: "Hello",
                                                                                                                                                                                                                                                                 body: "",
                                                                                                                                                                                                                                                                 appName: "Test",
                                                                                                                                                                                                                                                                 urgency: 1,
                                                                                                                                                                                                                                                                 timestamp: new Date(),
                                                                                                                                                                                                                                                                 originalImage: "",
                                                                                                                                                                                                                                                                 cachedImage: "",
                                                                                                                                                                                                                                                                 actionsJson: "[]"
                                                                                                                                                                                                                                                               }), () => NotificationService.historyModel.count === 1, 0), open("notificationHistoryPanel", () => lit(
                                                                                                                                                                                                                                                                                                                                                                    0) === "1"
                                                                                                                                                                                                                                                                                                                                                                  && historyRows(
                                                                                                                                                                                                                                                                                                                                                                    ) === 1), step(
              "a click opens yesterday", () => click(buttons(0)[2]), () => range() === 2 && lit(0) === "2" && historyRows() === 0, 0), step("Tab goes on from there", () => key(Qt.Key_Tab, Qt.NoModifier), () => range() === 3 && lit(0) === "3" && historyRows() === 0, 0), step("Tab wraps to all", () => key(Qt.Key_Tab, Qt.NoModifier), () => range() === 0 && lit(
                                                                                                                                                                                                                                                                                                                                                     0) === "0"
                                                                                                                                                                                                                                                                                                                                                   && historyRows()
                                                                                                                                                                                                                                                                                                                                                   === 1, 0), step(
              "Shift+Tab goes back", () => key(Qt.Key_Backtab, Qt.ShiftModifier), () => range() === 3 && lit(0) === "3" && historyRows() === 0, 0), close("notificationHistoryPanel"), open("audioPanel", () => lit(0) === "0"), step("a click opens the devices", () => click(buttons(0)[1]), () => holder("currentTabIndex").currentTabIndex === 1 && lit(0) === "1",
              0), step("the panel's own change shows", () => holder("currentTabIndex").currentTabIndex = 0, () => lit(0) === "0", 0), close("audioPanel"), open("networkPanel", () => true), step("the mode follows a requested tab", () => modeBar().requestIndex(1), () => panel().panelViewMode === "ethernet" && lit2(modeBar()) === "1", 0), step(
              "the panel's own change shows there", () => panel().panelViewMode = "wifi", () => lit2(modeBar()) === "0", 0), close("networkPanel"), open("wallpaperPanel", () => bars().length === 2), step("a click opens the dark wallpapers", () => click(buttons(0)[1]), () => Settings.data.colorSchemes.darkMode && WallpaperService.wallpaperSelectionAppearance
                                                                                                                                                                                                                                                                                   === "dark" && lit(0) === "1", 0), step("and back to the light ones", () => click(buttons(
                                                                                                                                                                                                                                                                                                                                                                      0)[0]), ()
                                                                                                                                                                                                                                                                                   => !Settings.data.colorSchemes.darkMode
                                                                                                                                                                                                                                                                                      && WallpaperService.wallpaperSelectionAppearance === "light" && lit(0) === "0", 0),
            step("a click selects the other screen", () => click(buttons(1)[1]), () => holder("selectedScreenName").selectedScreenName === Quickshell.screens[1].name && lit(1) === "1", 0), step("the panel's own choice shows", () => holder("selectedScreenName").selectedScreenName = Quickshell.screens[0].name, () => lit(1) === "0", 0), close("wallpaperPanel"),
            open("launcherPanel", () => launcher().providerCategories.length > 2 && lit(0) === String(category())), step("a click opens a category", () => click(buttons(0)[2]), () => category() === 2 && lit(0) === "2", 0), step("the next one by key shows too", () => launcher().selectCategoryBy(-1), () => category() === 1 && lit(0) === "1", 0), step(
              "a click opens the first one", () => click(buttons(0)[0]), () => category() === 0 && lit(0) === "0", 0), step("another provider's own category shows", () => {
                // The launcher searches once its window is active, which a headless session doesn't grant.
                launcher().openReady = true;
                launcher().setSearchText(">emoji ");
              }, () => launcher().currentProvider.selectedCategory === "recent" && category() === 1 && lit(0) === "1", 0)];
  }

  // Hidden when the machine has only one kind of network
  function modeBar(): var {
    return all(panel(), item => item.objectName === "NTabBar")[0];
  }

  function lit2(bar: var): string {
    return all(bar, item => item.selectTab !== undefined && item.checked).map(button => button.tabIndex).join();
  }
}
