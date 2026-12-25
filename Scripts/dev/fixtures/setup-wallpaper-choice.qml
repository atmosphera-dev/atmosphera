import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.SetupWizard
import qs.Services.Keyboard
import qs.Services.Session
import qs.Services.UI
import qs.Widgets

// The real setup wizard, driven through its own buttons. The runner supplies
// folders "one" and "two", a folder with an unreadable picture, the default
// folder and the wallpaper that is in use before setup. Picks and folder edits
// apply at once; the automatic choice waits for Finish.
ShellRoot {
  id: root
  readonly property string inputs: Quickshell.env("SETUP_INPUTS")
  readonly property string before: inputs + "/before.png"
  readonly property var outputScreen: Quickshell.screens[0] ?? null
  readonly property var modelData: outputScreen
  readonly property string output: outputScreen?.name ?? ""
  readonly property string defaultPicture: Settings.defaultWallpapersDirectory + "/default.png"
  property var results: ({})
  property var waiting: null
  readonly property SetupWizard wizard: wizardLoader.item as SetupWizard

  SettingsBootstrap {}

  function record(name: string, ok: bool): void {
    results[name] = ok;
  }

  function find(item: var, accept: var): var {
    if (item && accept(item))
      return item;
    for (const child of item?.children ?? []) {
      const found = find(child, accept);
      if (found)
        return found;
    }
    return null;
  }

  function panel(): var {
    return find(wizard, item => item instanceof WizardPanel);
  }

  function step(): var {
    return find(panel(), item => item instanceof SetupWallpaperStep);
  }

  function inUse(): string {
    return WallpaperService.getWallpaper(output);
  }

  function folder(): string {
    return Settings.data.wallpaper.directory;
  }

  function submitted(): string {
    return wizard._submittedWork.wallpaper;
  }

  // The step marks this picture and its preview has loaded.
  function shows(path: string): bool {
    return step().selectedWallpaper === path && step().previewState === "ready";
  }

  function waitFor(name: string, ready: var, next: var): void {
    waiting = {
      name,
      ready,
      next
    };
  }

  function openStep(next: var): void {
    wizard.open();
    waitFor("the wizard opens", () => wizard.isPanelVisible && !!step(), () => {
      panel().currentStep = 1;
      next();
    });
  }

  function chooseFolder(folder: string): void {
    find(step(), item => item instanceof NTextInputButton).text = folder;
  }

  // The shell starts with this folder configured and its rows already listed.
  function openIn(directory: string, picture: string, next: var): void {
    wizardLoader.active = false;
    Settings.data.wallpaper.directory = directory;
    waitFor("the folder of " + picture + " is listed", () => !WallpaperLibrary.scanning && WallpaperLibrary.paths(output).includes(directory + "/" + picture), () => {
      wizardLoader.active = true;
      openStep(next);
    });
  }

  function clickReset(): void {
    Settings.data.wallpaper.fillMode = "fit";
    find(panel(), item => item instanceof NButton && item.icon === "restore").clicked();
  }

  function start(): void {
    Settings.data.general.animationDisabled = true;
    ShellRegistration.markIpcReady();
    ImageCacheService.init();
    WallpaperService.init();
    BindingsService.init((environment, done) => done(true, ""));
    waitFor("services start", () => WallpaperService.isInitialized && ImageCacheService.initialized, () => {
      WallpaperService.changeWallpaper(before, undefined);
      waitFor("the first wallpaper is in use", () => inUse() === before, () => openIn(inputs + "/one", "a.png", finishUntouched));
    });
  }

  function finishUntouched(): void {
    waitFor("the first picture is marked", () => shows(inputs + "/one/a.png"), () => {
      record("the automatic choice waits for Finish", inUse() === before);
      panel().finished();
      waitFor("Finish applies the automatic choice", () => !wizard.isPanelOpen && inUse() === inputs + "/one/a.png", () => openStep(pick));
    });
  }

  function pick(): void {
    waitFor("the wallpaper in use is marked", () => shows(inputs + "/one/a.png"), () => {
      chooseFolder(inputs + "/two");
      record("a folder applies at once", folder() === inputs + "/two");
      step().selectWallpaper(inputs + "/two/d.png");
      waitFor("a pick applies at once", () => inUse() === inputs + "/two/d.png", reset);
    });
  }

  function reset(): void {
    clickReset();
    waitFor("Reset resets the whole section", () => Settings.data.wallpaper.fillMode === "crop", () => {
      waitFor("the default folder is offered", () => shows(defaultPicture), () => {
        record("Reset forgets the old folder", folder() === Settings.defaultWallpapersDirectory && wizard.selectedWallpaperDirectory === Settings.defaultWallpapersDirectory && step().selectedDirectory === Settings.defaultWallpapersDirectory);
        record("Reset leaves the wallpaper in use", inUse() === inputs + "/two/d.png");
        panel().currentStep = panel().totalSteps - 1;
        panel().finished();
        waitFor("Finish applies what Reset offered", () => !wizard.isPanelOpen && inUse() === defaultPicture, () => {
          record("and the default folder", folder() === Settings.defaultWallpapersDirectory);
          openStep(resetAgain);
        });
      });
    });
  }

  // The folder is already the default one, so only the rest of the section changes.
  function resetAgain(): void {
    clickReset();
    waitFor("a second Reset resets the section", () => Settings.data.wallpaper.fillMode === "crop", () => {
      waitFor("the default folder stays listed", () => shows(defaultPicture) && step().filteredWallpapers.includes(defaultPicture), () => {
        panel().finished();
        record("the wallpaper in use needs no change", submitted() === "");
        waitFor("the wizard finishes", () => !wizard.isPanelOpen, () => openIn(inputs + "/one", "a.png", skip));
      });
    });
  }

  function skip(): void {
    waitFor("another picture is marked", () => shows(inputs + "/one/a.png"), () => {
      panel().skipped();
      record("Skip takes no automatic choice", submitted() === "");
      waitFor("Skip closes the wizard", () => !wizard.isPanelOpen, () => {
        record("Skip keeps the wallpaper in use", inUse() === defaultPicture);
        openIn(inputs + "/unreadable", "broken.png", unreadable);
      });
    });
  }

  function unreadable(): void {
    waitFor("the broken picture is reported", () => step().selectedWallpaper === inputs + "/unreadable/broken.png" && step().previewState === "unavailable", () => {
      panel().finished();
      record("a picture that cannot be read is not submitted", submitted() === "");
      waitFor("Finish still works", () => !wizard.isPanelOpen, () => {
        record("the readable wallpaper stays", inUse() === defaultPicture);
        report(0);
      });
    });
  }

  function report(code: int): void {
    console.log("SETUP_WALLPAPER|" + JSON.stringify(results) + "|END");
    Qt.exit(code);
  }

  FloatingWindow {
    visible: true
    screen: root.outputScreen
    implicitWidth: 900
    implicitHeight: 800

    Loader {
      id: wizardLoader
      anchors.fill: parent
      active: false
      sourceComponent: SetupWizard {
        screen: root.outputScreen
      }
    }
  }

  Timer {
    interval: 50
    running: true
    repeat: true
    onTriggered: {
      if (!root.waiting || !root.waiting.ready())
        return;
      const reached = root.waiting;
      root.waiting = null;
      root.record(reached.name, true);
      reached.next();
    }
  }

  // Every Finish saves the settings, which takes seconds on a busy machine.
  Timer {
    interval: 150000
    running: true
    onTriggered: {
      root.record(root.waiting?.name ?? "the services load", false);
      root.report(2);
    }
  }

  Timer {
    interval: 0
    running: Settings.isLoaded && root.output !== ""
    onTriggered: root.start()
  }
}
