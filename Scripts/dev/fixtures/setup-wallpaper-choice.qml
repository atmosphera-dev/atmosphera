import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.SetupWizard
import qs.Services.Keyboard
import qs.Services.Session
import qs.Services.UI
import qs.Widgets

// The real setup wizard, driven through its own buttons, one scenario per run and
// profile. The runner supplies folders "one" and "two", a folder with an unreadable
// picture, the default folder and pictures outside of all of them. Picks and folder
// edits apply at once; a suggestion waits for Finish and counts only while no output
// has a wallpaper.
ShellRoot {
  id: root
  readonly property string inputs: Quickshell.env("SETUP_INPUTS")
  readonly property string scenario: Quickshell.env("SETUP_SCENARIO")
  readonly property var outputs: Quickshell.screens.map(screen => screen.name)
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

  // Every output shows this picture, or none does.
  function allUse(path: string): bool {
    return outputs.every(name => WallpaperService.getWallpaperPathForSlot(name, "dark") === path);
  }

  function run(command: var): void {
    program.done = false;
    program.command = command;
    program.running = true;
  }

  // The wizard closed, or its request stopped and offers Retry.
  function ended(): bool {
    return !wizard.isPanelOpen || wizard.submittedStatus?.status === "Stopped";
  }

  function start(): void {
    Settings.data.general.animationDisabled = true;
    ShellRegistration.markIpcReady();
    ImageCacheService.init();
    WallpaperService.init();
    BindingsService.init((environment, done) => done(true, ""));
    waitFor("services start", () => WallpaperService.isInitialized && ImageCacheService.initialized, () => {
      record("there are two outputs without a wallpaper", outputs.length === 2 && allUse(""));
      root[scenario]();
    });
  }

  // Opens the wizard with folder "one" and its first picture marked.
  function suggest(next: var): void {
    openIn(inputs + "/one", "a.png", () => waitFor("the first picture is marked", () => shows(inputs + "/one/a.png"), next));
  }

  function fresh(): void {
    suggest(() => {
      record("the suggestion waits for Finish", allUse(""));
      panel().finished();
      waitFor("the wizard finishes", () => ended(), () => {
        record("Finish applies the suggestion to every output", allUse(inputs + "/one/a.png"));
        openStep(pick);
      });
    });
  }

  function pick(): void {
    waitFor("the wallpaper in use is marked", () => shows(inputs + "/one/a.png"), () => {
      chooseFolder(inputs + "/two");
      record("a folder applies at once", folder() === inputs + "/two");
      step().selectWallpaper(inputs + "/two/d.png");
      waitFor("a pick applies at once", () => allUse(inputs + "/two/d.png"), reset);
    });
  }

  function reset(): void {
    clickReset();
    waitFor("Reset resets the whole section", () => Settings.data.wallpaper.fillMode === "crop", () => {
      waitFor("the default folder is listed", () => shows(defaultPicture), () => {
        record("Reset forgets the old folder", folder() === Settings.defaultWallpapersDirectory && wizard.selectedWallpaperDirectory === Settings.defaultWallpapersDirectory && step().selectedDirectory === Settings.defaultWallpapersDirectory);
        panel().currentStep = panel().totalSteps - 1;
        panel().finished();
        record("Reset leaves nothing to apply", submitted() === "");
        waitFor("the wizard finishes after Reset", () => ended(), () => {
          record("the default folder stays", folder() === Settings.defaultWallpapersDirectory);
          record("the wallpaper stays", allUse(inputs + "/two/d.png"));
          report(0);
        });
      });
    });
  }

  function resetFresh(): void {
    suggest(() => {
      clickReset();
      waitFor("the default folder is offered", () => shows(defaultPicture) && Settings.data.wallpaper.fillMode === "crop", () => {
        panel().finished();
        waitFor("the wizard finishes", () => ended(), () => {
          record("Finish applies what Reset offered", allUse(defaultPicture));
          report(0);
        });
      });
    });
  }

  function skip(): void {
    suggest(() => {
      record("Skip takes no suggestion", wizard.capturedWork(false).wallpaper === "");
      panel().skipped();
      waitFor("Skip closes the wizard, and its request ends", () => !wizard.isPanelOpen && BindingsService.queueCount === 0, () => {
        record("Skip leaves the outputs alone", allUse(""));
        report(0);
      });
    });
  }

  function unreadable(): void {
    openIn(inputs + "/unreadable", "broken.png", () => {
      waitFor("the broken picture is reported", () => step().selectedWallpaper === inputs + "/unreadable/broken.png" && step().previewState === "unavailable", () => {
        panel().finished();
        record("a picture that cannot be read is not submitted", submitted() === "");
        waitFor("Finish still works", () => !wizard.isPanelOpen, () => report(0));
      });
    });
  }

  // Another folder ends the suggestion at once and then offers its own picture.
  function changedFolder(): void {
    suggest(() => {
      record("a suggestion is ready", wizard.suggestedWallpaper === inputs + "/one/a.png");
      chooseFolder(inputs + "/two");
      record("another folder ends the suggestion at once", wizard.suggestedWallpaper === "");
      waitFor("the new folder is read", () => !WallpaperLibrary.scanning && WallpaperLibrary.paths(output).includes(inputs + "/two/c.png"), () => {
        Qt.callLater(() => waitFor("a preview settles", () => step().previewState === "ready", () => {
          record("the new folder offers its own picture", shows(inputs + "/two/c.png"));
          chooseFolder(inputs + "/one");
          panel().finished();
          record("the old picture is not submitted with the new folder", submitted() === "" && wizard._submittedWork.wallpaperDirectory === inputs + "/one");
          waitFor("the wizard finishes", () => ended(), () => {
            record("no output changed", allUse(""));
            report(0);
          });
        }));
      });
    });
  }

  function setOutputs(first: string, second: string, next: var): void {
    WallpaperService.changeWallpaper(first, outputs[0]);
    WallpaperService.changeWallpaper(second, outputs[1]);
    waitFor("the outputs show " + first + " and " + second, () => keeps(first, second), next);
  }

  function keeps(first: string, second: string): bool {
    return [first, second].every((path, i) => WallpaperService.getWallpaperPathForSlot(outputs[i], "dark") === path);
  }

  // A configured system: each output has its own wallpaper, from outside the folder.
  function configured(): void {
    const first = inputs + "/first.png", second = inputs + "/second.png";
    setOutputs(first, second, () => suggest(() => {
      panel().finished();
      record("nothing is submitted", submitted() === "");
      waitFor("the wizard finishes", () => ended(), () => {
        record("an untouched step keeps both outputs", keeps(first, second));
        openStep(() => {
          step().selectWallpaper(inputs + "/one/b.png");
          waitFor("a pick replaces both", () => allUse(inputs + "/one/b.png"), () => {
            panel().finished();
            waitFor("the picked setup finishes", () => ended(), () => setOutputs(second, first, runAgain));
          });
        });
      });
    }));
  }

  // The same wizard again, after the wallpapers and the folder changed elsewhere.
  function runAgain(): void {
    const first = inputs + "/first.png", second = inputs + "/second.png";
    Settings.data.wallpaper.directory = inputs + "/two";
    openStep(() => {
      record("the new folder is shown", step().selectedDirectory === inputs + "/two" && folder() === inputs + "/two");
      panel().finished();
      record("the earlier pick is not submitted again", submitted() === "");
      waitFor("the wizard finishes again", () => ended(), () => {
        record("both outputs still keep theirs", keeps(second, first));
        record("the folder is kept", folder() === inputs + "/two");
        report(0);
      });
    });
  }

  // Only the other output has a wallpaper.
  function oneOutput(): void {
    WallpaperService.changeWallpaper(inputs + "/second.png", outputs[1]);
    waitFor("the second output has a wallpaper", () => WallpaperService.getWallpaperPathForSlot(outputs[1], "dark") === inputs + "/second.png", () => suggest(() => {
      panel().finished();
      record("nothing is submitted", submitted() === "");
      waitFor("the wizard finishes", () => ended(), () => {
        record("the second output keeps its wallpaper", WallpaperService.getWallpaperPathForSlot(outputs[1], "dark") === inputs + "/second.png");
        report(0);
      });
    }));
  }

  // The suggested picture disappears between its preview and Finish.
  function gone(): void {
    suggest(() => {
      run(["rm", inputs + "/one/a.png"]);
      waitFor("the picture is deleted", () => program.done, () => {
        panel().finished();
        record("the suggestion was submitted", submitted() === inputs + "/one/a.png");
        waitFor("the request ends", () => ended(), () => {
          record("setup completes without it", !wizard.isPanelOpen && BindingsService.state === "Idle" && allUse(""));
          let later = false;
          BindingsService.requestEnvironment("none", success => later = success);
          waitFor("a later shortcut change goes through", () => later, () => report(0));
        });
      });
    });
  }

  // The same for a picture the user picked: it stops, and Retry works.
  function pickGone(): void {
    suggest(() => {
      step().selectWallpaper(inputs + "/one/b.png");
      waitFor("the pick applies", () => allUse(inputs + "/one/b.png"), () => {
        run(["mv", inputs + "/one/b.png", inputs + "/b.png"]);
        waitFor("the picked picture is moved away", () => program.done, () => {
          panel().finished();
          waitFor("the request ends", () => ended(), () => {
            record("a failed pick stops the request", wizard.isPanelOpen && wizard.submittedStatus.error === "setup-wallpaper-unavailable");
            run(["mv", inputs + "/b.png", inputs + "/one/b.png"]);
            waitFor("the picked picture is back", () => program.done, () => {
              panel().finished();
              waitFor("Retry completes the setup", () => !wizard.isPanelOpen && allUse(inputs + "/one/b.png"), () => report(0));
            });
          });
        });
      });
    });
  }

  function report(code: int): void {
    console.log("SETUP_WALLPAPER|" + JSON.stringify(results) + "|END");
    Qt.exit(code);
  }

  Process {
    id: program
    property bool done: false
    onExited: done = true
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
