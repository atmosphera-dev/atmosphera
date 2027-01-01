import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.SetupWizard
import qs.Scripts.dev.fixtures
import qs.Services.Keyboard
import qs.Services.UI
import qs.Widgets

// The real setup wizard, driven through its own buttons, on a profile without any
// settings. It chooses the macOS style, the bar at the bottom and a scale of 110%.
ShellRoot {
  id: root
  readonly property var outputScreen: Quickshell.screens[0] ?? null
  readonly property var modelData: outputScreen

  SettingsBootstrap {}

  DeployProbe {
    id: probe
    scenarios: root
    ready: root.outputScreen !== null
  }

  function collect(item: var, accept: var): var {
    const found = [];
    const visit = child => {
      if (!child)
        return;
      if (accept(child))
        found.push(child);
      Array.from(child.children ?? []).forEach(visit);
    };
    visit(item);
    return found;
  }

  function panel(): var {
    return collect(wizard, item => item instanceof WizardPanel)[0];
  }

  function button(key: string): var {
    return collect(wizard, item => item instanceof NButton && item.visible && item.text.includes(I18n.tr(key)))[0];
  }

  function press(key: string): void {
    const pressed = button(key);
    if (!pressed?.enabled)
      throw new Error(key + " can't be pressed");
    pressed.activate();
  }

  // Which of Skip, Back and "Try again" can be pressed
  function ways(): var {
    return ["setup.skip-setup", "common.back", "common.try-again"].map(key => button(key)?.enabled ?? false);
  }

  function texts(item: var): var {
    return collect(item, child => child.visible && typeof child.text === "string" && child.text !== "" && child.font !== undefined).map(child => child.text);
  }

  function open(next: var): void {
    Settings.data.general.animationDisabled = true;
    wizard.open();
    probe.waitFor("the wizard opens", () => wizard.isPanelVisible && !!panel(), () => {
      wizard.selectedBindingEnvironment = "macos";
      wizard.selectedBarPosition = "bottom";
      wizard.selectedScaleRatio = 1.1;
      panel().currentStep = 5;
      next();
    });
  }

  // With a shell that has started well
  function opened(next: var): void {
    probe.beginWell(() => open(next));
  }

  function openedToFail(next: var): void {
    opened(() => probe.sh("touch fail", next));
  }

  function finishSetup(): void {
    press("setup.all-done");
  }

  function failed(): bool {
    return wizard.failed;
  }

  function closed(): bool {
    return !wizard.isPanelOpen;
  }

  // The choices on disk: bar, scale and shortcut style
  function choices(): var {
    return [probe.stored("bar").position, probe.stored("general").scaleRatio, probe.stored("bindings").environment];
  }

  function saved(style: string): bool {
    return JSON.stringify(choices()) === JSON.stringify(["bottom", 1.1, style]);
  }

  function notices(): var {
    return probe.toasts.map(toast => toast[0]);
  }

  function keptNotice(): var {
    return probe.toasts.find(toast => toast[0] === I18n.tr("toast.bindings.not-applied"));
  }

  function wellSkip(): void {
    opened(() => {
      press("setup.skip-setup");
      probe.waitFor("it closes", closed, () => probe.waitFor("everything is saved and applied", () => probe.atRest() && saved("macos"), () => {
        probe.expect("once, and without a word", [probe.deploys(), probe.toasts, BindingsService.status.applied], [["start macos", "end macos"], [], true]);
        probe.finish();
      }));
    });
  }

  function failedSkip(): void {
    openedToFail(() => {
      finishSetup();
      probe.waitFor("it fails", failed, () => {
        probe.expect("every way out is open", ways(), [true, true, true]);
        press("setup.skip-setup");
        probe.waitFor("it closes", closed, () => probe.waitFor("everything is saved", () => saved("macos"), () => {
          probe.expect("nothing is left of the request", [probe.atRest(), BindingsService.status.applied, BindingsService.requestedEnvironment], [true, false, "macos"]);
          probe.waitFor("a notification says so", () => !!keptNotice(), () => {
            probe.expect("with the reason", keptNotice()[1].includes("/etc/keyd/atmosphera"), true);
            probe.sh("rm fail", () => {
              BindingsService.tryAgain();
              probe.waitFor("Settings can still apply it", () => probe.atRest() && BindingsService.status.applied, () => {
                wizard.open();
                probe.waitFor("the next run starts free", () => wizard.isPanelVisible && !!panel(), () => {
                  probe.expect("with what is stored", [wizard.workOutstanding, wizard.selectedBindingEnvironment, wizard.selectedBarPosition], [false, "macos", "bottom"]);
                  probe.finish();
                });
              });
            });
          });
        }));
      });
    });
  }

  function failedBack(): void {
    openedToFail(() => {
      finishSetup();
      probe.waitFor("it fails", failed, () => {
        press("common.back");
        probe.expect("the steps are free again, one step back", [wizard.workOutstanding, panel().controlsLocked, panel().currentStep, probe.atRest()], [false, false, 4, true]);
        probe.expect("the choices stay", [wizard.selectedBindingEnvironment, wizard.selectedBarPosition, wizard.selectedScaleRatio], ["macos", "bottom", 1.1]);
        probe.sh("rm fail", () => {
          wizard.selectedBindingEnvironment = "none";
          panel().currentStep = 5;
          finishSetup();
          probe.waitFor("another style replaces it", closed, () => {
            probe.expect("and only that one is applied", [probe.deploys().slice(2), choices(), probe.atRest()], [["start none", "end none"], ["bottom", 1.1, "none"], true]);
            probe.finish();
          });
        });
      });
    });
  }

  function failedAgain(): void {
    openedToFail(() => {
      finishSetup();
      probe.waitFor("it fails", failed, () => {
        const id = wizard._submittedId;
        press("common.try-again");
        probe.expect("it runs again, and the controls wait", ways(), [false, false, false]);
        probe.waitFor("it fails again", failed, () => {
          probe.expect("the same request", [wizard._submittedId === id, probe.deploys().length, ways()], [true, 4, [true, true, true]]);
          probe.sh("rm fail", () => {
            press("common.try-again");
            probe.waitFor("it is applied", () => closed() && probe.atRest(), () => {
              probe.expect("and saved", choices(), ["bottom", 1.1, "macos"]);
              probe.finish();
            });
          });
        });
      });
    });
  }

  // Skip closes at once. What fails after that is only told.
  function failedLater(): void {
    openedToFail(() => {
      press("setup.skip-setup");
      probe.waitFor("it closes", closed, () => probe.waitFor("a notification says what failed", () => !!keptNotice(), () => {
        probe.expect("once", notices(), [I18n.tr("toast.bindings.not-applied")]);
        probe.expect("everything is saved, nothing is left", [choices(), probe.atRest()], [["bottom", 1.1, "macos"], true]);
        probe.finish();
      }));
    });
  }

  // The start of the shell has failed. A choice is not held up by that.
  function startFailed(): void {
    BindingsService.init(probe.failingStart);
    probe.waitFor("the start fails", () => BindingsService.state === "Stopped", () => open(() => {
      finishSetup();
      probe.waitFor("the wizard finishes all the same", closed, () => {
        probe.expect("saved and applied", [choices(), probe.deploys(), probe.atRest()], [["bottom", 1.1, "macos"], ["start macos", "end macos"], true]);
        probe.finish();
      });
    }));
  }

  // The start of the shell never ends.
  function startHangs(): void {
    BindingsService.init(() => {});
    open(() => {
      press("setup.skip-setup");
      probe.waitFor("it closes", closed, () => probe.waitFor("everything is saved", () => saved("macos"), () => {
        probe.expect("nothing was applied", probe.deploys(), []);
        probe.finish();
      }));
    });
  }

  // Somebody else's request has failed and stays first.
  function foreignFailed(): void {
    openedToFail(() => {
      probe.request("foreign", "none");
      probe.waitFor("the other request fails", () => BindingsService.state === "Stopped", () => {
        finishSetup();
        probe.expect("the wizard shows it, and can be left", [failed(), ways()], [true, [true, true, true]]);
        probe.waitFor("bar and scale are saved meanwhile", () => JSON.stringify(choices().slice(0, 2)) === '["bottom",1.1]', () => {
          press("common.back");
          probe.expect("Back takes back only its own request", [wizard.workOutstanding, BindingsService.queueCount, BindingsService.state], [false, 1, "Stopped"]);
          panel().currentStep = 5;
          finishSetup();
          press("setup.skip-setup");
          probe.waitFor("it closes", closed, () => probe.waitFor("the style is kept for the next start", () => saved("macos"), () => {
            probe.expect("the other request stays", [BindingsService.state, BindingsService.queueCount, probe.reports, probe.deploys()], ["Stopped", 1, ["foreign failed"], ["start none", "end none"]]);
            probe.finish();
          }));
        });
      });
    });
  }

  // It was still running when the wizard was left.
  function foreignFailsLater(): void {
    opened(() => probe.sh("touch hold fail", () => {
      probe.request("foreign", "none");
      probe.waitFor("the other request runs", () => probe.deploys().length === 1, () => {
        press("setup.skip-setup");
        probe.waitFor("it closes", closed, () => probe.sh("rm hold", () => {
          probe.waitFor("a notification says that the style waits", () => !!keptNotice(), () => {
            probe.expect("everything is saved, the other request stays", [choices(), BindingsService.state, BindingsService.queueCount], [["bottom", 1.1, "macos"], "Stopped", 1]);
            probe.finish();
          });
        }));
      });
    }));
  }

  // Skips a setup with this style while the queue is busy.
  function skipWith(style: string, next: var): void {
    wizard.open();
    probe.waitFor("the wizard opens for " + style, () => wizard.isPanelVisible && !!panel() && wizard.interactionActive, () => {
      wizard.selectedBindingEnvironment = style;
      press("setup.skip-setup");
      probe.waitFor("it closes for " + style, () => closed() && probe.stored("bindings").environment === style, next);
    });
  }

  function kept(): var {
    return notices().filter(title => title === I18n.tr("toast.bindings.not-applied")).length;
  }

  // Two skipped setups wait behind a request that fails. Each is given up by itself.
  function twoSkipped(): void {
    Settings.data.general.animationDisabled = true;
    probe.beginWell(() => probe.sh("touch hold fail", () => {
      const foreign = probe.request("foreign", "none");
      probe.waitFor("the other request runs", () => probe.deploys().length === 1, () => skipWith("macos", () => skipWith("none", () => probe.sh("rm hold", () => {
        probe.waitFor("the other request fails", () => BindingsService.state === "Stopped", () => probe.waitFor("both are told", () => kept() === 2, () => {
          probe.expect("nothing of them is left", [BindingsService.queueCount, BindingsService.headRequestId === foreign, Object.keys(SetupService._skipped)], [1, true, []]);
          probe.expect("the later choice is kept", probe.stored("bindings").environment, "none");
          probe.finish();
        }));
      }))));
    }));
  }

  // The first one ends well while the second one still waits, behind a request that fails.
  function firstSkippedEnds(): void {
    Settings.data.general.animationDisabled = true;
    probe.beginWell(() => probe.sh("touch hold", () => skipWith("none", () => {
      probe.waitFor("the first one runs", () => probe.deploys().length === 1, () => {
        const foreign = probe.request("foreign", "macos");
        skipWith("macos", () => {
          BindingsService.requestFinished.connect((id, attempt, environment, success) => {
            if (!success)
              probe.reports.push("stopped at " + (id === foreign ? "foreign" : id));
          });
          probe.sh("touch fail-macos; rm hold", () => probe.waitFor("the second one is told", () => kept() === 1, () => {
            probe.expect("the first one was applied, and the second one didn't run", [probe.deploys(), probe.reports], [["start none", "end none", "start macos", "end macos"], ["stopped at foreign", "foreign failed"]]);
            probe.expect("its choice is kept", [probe.stored("bindings").environment, BindingsService.queueCount], ["macos", 1]);
            probe.finish();
          }));
        });
      });
    })));
  }

  // An older one is given up after a later choice was stored.
  function laterChoiceKept(): void {
    Settings.data.general.animationDisabled = true;
    probe.beginWell(() => probe.sh("touch hold fail", () => {
      probe.request("foreign", "none");
      probe.waitFor("the other request runs", () => probe.deploys().length === 1, () => skipWith("macos", () => {
        let done = false;
        BindingsService.storeChoice("none", () => done = true);
        probe.waitFor("a later choice is stored", () => done, () => probe.sh("rm hold", () => {
          probe.waitFor("the skipped one is told", () => kept() === 1, () => {
            probe.expect("and the later choice stays", probe.stored("bindings").environment, "none");
            probe.finish();
          });
        }));
      }));
    }));
  }

  function slow(): void {
    opened(() => probe.sh("touch hold", () => {
      wizard.patience = 400;
      finishSetup();
      probe.expect("first, everything waits", ways(), [false, false, false]);
      probe.waitFor("then it can be skipped", () => ways()[0] && probe.deploys().length === 1, () => {
        probe.expect("the rest still waits", ways(), [true, false, false]);
        press("setup.skip-setup");
        probe.waitFor("it closes", closed, () => probe.waitFor("everything is saved", () => saved("macos"), () => {
          const before = probe.toasts.length;
          probe.sh("touch fail; rm hold", () => probe.waitFor("the step ends", probe.atRest, () => {
            probe.expect("and nobody is told", [probe.toasts.length, BindingsService.status.applied, notices().includes(I18n.tr("bindings.status.failed"))], [before, false, false]);
            probe.finish();
          }));
        }));
      });
    }));
  }

  // The picked wallpaper can't be read. The rest of the choices can be saved.
  function wallpaperGone(): void {
    opened(() => {
      wizard.selectedWallpaper = "/nowhere/picture.png";
      finishSetup();
      probe.waitFor("it fails", failed, () => {
        probe.expect("nothing is saved so far", [choices()[2], probe.deploys()], [null, []]);
        probe.expect("the wizard names the wallpaper", texts(wizard).includes(I18n.tr("bindings.reason.wallpaper")), true);
        press("setup.skip-setup");
        probe.waitFor("it closes", closed, () => probe.waitFor("the others are saved", () => saved("macos"), () => {
          probe.expect("nothing is left", probe.atRest(), true);
          probe.finish();
        }));
      });
    });
  }

  // The wizard's request waits behind one that fails, so its settings are saved ahead.
  // Then the other one is solved, and the preparation of the wizard's own runs.
  function heldUp(choose: var, next: var): void {
    openedToFail(() => {
      const other = probe.request("foreign", "none");
      probe.waitFor("the other request fails", () => BindingsService.state === "Stopped", () => {
        choose();
        finishSetup();
        probe.waitFor("bar and scale are saved ahead", () => SetupService._savedAhead[wizard._submittedId] === true, () => probe.sh("rm fail", () => {
          press("common.try-again");
          probe.waitFor("the other one is solved", () => probe.status(other) === "Succeeded", next);
        }));
      });
    });
  }

  // A picked wallpaper that can't be read fails then as well.
  function wallpaperGoneAhead(): void {
    heldUp(() => wizard.selectedWallpaper = "/nowhere/picture.png", () => {
      probe.waitFor("the wizard's own request ends", () => failed() || closed(), () => {
        probe.expect("with the wallpaper as the reason", [closed(), wizard.submittedStatus?.error, probe.deploys()], [false, "setup-wallpaper-unavailable", ["start none", "end none", "start none", "end none"]]);
        press("setup.skip-setup");
        probe.waitFor("it closes", closed, () => probe.waitFor("the others stay saved", () => saved("macos"), probe.finish));
      });
    });
  }

  // A suggested one doesn't.
  function suggestionGoneAhead(): void {
    ImageCacheService.init();
    WallpaperService.init();
    heldUp(() => {
      wizard.selectedWallpaper = "";
      wizard.suggestedWallpaper = "/nowhere/picture.png";
      probe.expect("it is submitted as a suggestion", [wizard.capturedWork(true).wallpaper, wizard.capturedWork(true).automaticWallpaper], ["/nowhere/picture.png", true]);
    }, () => probe.waitFor("the wizard finishes without it", () => closed() && probe.atRest(), () => {
      probe.expect("saved and applied", [choices(), BindingsService.status.applied], [["bottom", 1.1, "macos"], true]);
      probe.finish();
    }));
  }

  // The settings can't be written. The wizard closes, and says so.
  function unsaved(): void {
    opened(() => probe.lockSettings(() => {
      finishSetup();
      probe.waitFor("it fails", failed, () => {
        press("setup.skip-setup");
        probe.waitFor("it closes", closed, () => probe.waitFor("a notification says so", () => notices().filter(title => title === I18n.tr("bindings.status.setup-failed")).length === 2, () => {
          probe.unlockSettings(() => {
            Settings.data.ui.fontDefaultScale = 1.3;
            probe.waitFor("the choices are saved with the next setting", () => probe.stored("bar").position === "bottom" && probe.stored("general").scaleRatio === 1.1, probe.finish);
          });
        }));
      });
    }));
  }

  // Another panel has closed the wizard meanwhile.
  function reopened(): void {
    openedToFail(() => {
      finishSetup();
      probe.waitFor("it fails", failed, () => {
        wizard.closeImmediately();
        wizard.open();
        probe.waitFor("it opens again", () => wizard.isPanelVisible && !!panel(), () => {
          probe.expect("on its first step, with the failure", [panel().currentStep, failed(), ways()], [0, true, [true, true, true]]);
          press("common.back");
          probe.expect("Back gives the steps free", [wizard.workOutstanding, panel().currentStep, ways()], [false, 0, [true, false, false]]);
          probe.finish();
        });
      });
    });
  }

  function plainWords(): void {
    openedToFail(() => {
      finishSetup();
      const internal = /retain|queue|request|waiting: |handoff|deploy|child|exit \d|status\b.*\d|keyd layer|bindings\.|toast\./i;
      const seen = texts(wizard).filter(text => internal.test(text));
      probe.waitFor("it fails", failed, () => {
        probe.expect("the wizard says what failed and why", ["bindings.status.failed", "bindings.reason.keyd"].map(key => texts(wizard).includes(I18n.tr(key))), [true, true]);
        probe.expect("in words that people know", seen.concat(texts(wizard).filter(text => internal.test(text)), probe.toasts.filter(toast => internal.test(toast[0] + toast[1]))), []);
        probe.finish();
      });
    });
  }

  FloatingWindow {
    visible: true
    screen: root.outputScreen
    implicitWidth: 900
    implicitHeight: 800

    SetupWizard {
      id: wizard
      anchors.fill: parent
      screen: root.outputScreen
    }
  }
}
