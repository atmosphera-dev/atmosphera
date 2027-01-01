import QtQuick
import Quickshell
import qs.Commons
import qs.Scripts.dev.fixtures
import qs.Services.Keyboard

// One scenario per run and profile: others have asked for a style before and behind
// the request that is taken back.
ShellRoot {
  id: root

  SettingsBootstrap {}

  DeployProbe {
    id: probe
    scenarios: root
  }

  // With the first one on its way and two more behind it
  function threeRequests(next: var): void {
    probe.beginWell(() => probe.sh("touch hold", () => {
      const first = probe.request("first", "macos"), second = probe.request("second", "none"), third = probe.request("third", "macos");
      probe.waitFor("the first one is deployed", () => probe.deploys().length === 1, () => next(first, second, third));
    }));
  }

  function waiting(): void {
    threeRequests((first, second, third) => {
      probe.expect("a waiting request is taken back", BindingsService.withdraw(second), true);
      probe.expect("the others stay", [probe.status(first), probe.status(second), probe.status(third), BindingsService.queueCount], ["Running", "Withdrawn", "Waiting", 2]);
      probe.expect("the newest choice is still the third one", BindingsService.requestedEnvironment, "macos");
      probe.expect("taking back the last one brings back the choice before it", [BindingsService.withdraw(third), BindingsService.requestedEnvironment], [true, "macos"]);
      const fourth = probe.request("fourth", "none");
      probe.sh("rm hold", () => probe.waitFor("the queue ends", probe.atRest, () => {
        probe.expect("the others ran in their order", probe.deploys(), ["start macos", "end macos", "start none", "end none"]);
        probe.expect("only they report", [probe.reports, probe.status(fourth)], [["first done", "fourth done"], "Succeeded"]);
        probe.finish();
      }));
    });
  }

  function stopped(): void {
    probe.beginWell(() => probe.sh("touch fail", () => {
      const first = probe.request("first", "macos"), second = probe.request("second", "none");
      probe.waitFor("the first one fails", () => BindingsService.state === "Stopped", () => probe.sh("rm fail", () => {
        probe.expect("the second one waits", [probe.status(second), probe.deploys().length], ["Waiting", 2]);
        probe.expect("a stopped request is taken back", BindingsService.withdraw(first), true);
        probe.waitFor("the second one runs without a Retry", probe.atRest, () => {
          probe.expect("nothing is left of the first one", [probe.deploys().slice(2), probe.reports, BindingsService.lastError], [["start none", "end none"], ["first failed", "second done"], ""]);
          probe.expect("the style of the second one is stored", probe.stored("bindings").environment, "none");
          probe.finish();
        });
      }));
    }));
  }

  // Somebody else's request has failed before this one.
  function behindForeign(): void {
    probe.beginWell(() => probe.sh("touch fail", () => {
      const foreign = probe.request("foreign", "macos");
      const mine = probe.request("mine", "none"), other = probe.request("other", "none");
      probe.waitFor("the foreign one fails", () => BindingsService.state === "Stopped", () => {
        const error = BindingsService.lastError;
        probe.expect("mine is taken back", BindingsService.withdraw(mine), true);
        probe.expect("the foreign one stays stopped, with its reason", [BindingsService.state, BindingsService.headRequestId === foreign, BindingsService.lastError === error && error !== "", BindingsService.queueCount], ["Stopped", true, true, 2]);
        probe.sh("rm fail", () => {
          BindingsService.retryHead(success => probe.reports.push("foreign again " + success));
          probe.waitFor("the others run after a Retry", probe.atRest, () => {
            probe.expect("in their order, and mine never", [probe.reports, probe.deploys().slice(2)], [["foreign failed", "foreign again true", "other done"], ["start macos", "end macos", "start none", "end none"]]);
            probe.finish();
          });
        });
      });
    }));
  }

  function takeBackRunning(fails: bool): void {
    threeRequests((first, second, third) => {
      const finished = [];
      BindingsService.requestFinished.connect(id => finished.push(id));
      probe.expect("a running request is taken back", [BindingsService.withdraw(first), probe.status(first), Settings._bindingsUnresolved], [true, "Withdrawn", true]);
      probe.expect("once", BindingsService.withdraw(first), false);
      probe.expect("the second one doesn't start beside it", [BindingsService.state, probe.status(second), probe.deploys().length], ["Running", "Waiting", 1]);
      const toastsBefore = probe.toasts.length;
      probe.sh(fails ? "touch fail; rm hold" : "rm hold", () => probe.waitFor("the second one starts after it has ended", () => probe.deploys().length >= 3, () => {
        probe.expect("then it goes on", probe.deploys().slice(0, 3), ["start macos", "end macos", "start none"]);
        probe.sh("rm -f fail", () => probe.waitFor("the others end", () => BindingsService.state !== "Running", () => {
          probe.expect("the late end is not reported", [finished.includes(first), probe.reports.some(report => report.startsWith("first")), probe.status(first)], [false, false, "Withdrawn"]);
          probe.expect("nor shown", probe.toasts.length - toastsBefore, fails && BindingsService.state === "Stopped" ? 1 : 0);
          probe.finish();
        }));
      }));
    });
  }

  function running(): void {
    takeBackRunning(false);
  }

  function runningFails(): void {
    takeBackRunning(true);
  }

  // Taken back while the caller's own preparation is on its way
  function preparing(): void {
    probe.beginWell(() => {
      let complete = null;
      const id = probe.request("mine", "macos", {
                                 prepare: (work, done) => complete = done
                               });
      probe.expect("it is prepared", [probe.status(id), BindingsService.withdraw(id), BindingsService.state], ["Running", true, "Running"]);
      const other = probe.request("other", "none");
      probe.expect("the next one waits", probe.status(other), "Waiting");
      complete({
                 status: "saved"
               });
      probe.waitFor("the next one runs", probe.atRest, () => {
        probe.expect("nothing of the first one is saved, deployed or reported", [probe.deploys(), probe.reports, probe.stored("bindings").environment], [["start none", "end none"], ["other done"], "none"]);
        complete({
                   status: "saved"
                 });
        probe.expect("a second answer changes nothing", [BindingsService.state, probe.deploys().length], ["Idle", 2]);
        probe.finish();
      });
    });
  }

  // Taken back by those who are told about its failure
  function inCallback(): void {
    probe.beginWell(() => probe.sh("touch fail", () => {
      const first = BindingsService.requestEnvironment("macos", (success, error, id) => {
        probe.reports.push("first failed");
        probe.expect("its callback can take it back", BindingsService.withdraw(id), true);
        BindingsService.requestFinished.connect(other => {
          if (other === second)
            BindingsService.withdraw(other);
        });
      });
      const second = probe.request("second", "none");
      probe.waitFor("both are gone", probe.atRest, () => {
        probe.expect("the one taken back before its callback doesn't get it", [probe.reports, probe.status(first), probe.status(second)], [["first failed"], "Withdrawn", "Withdrawn"]);
        probe.finish();
      });
    }));
  }

  function ended(): void {
    probe.beginWell(() => {
      const id = probe.request("first", "macos");
      probe.waitFor("it is done", probe.atRest, () => {
        probe.expect("nothing to take back", [BindingsService.withdraw(id), BindingsService.withdraw("unknown"), BindingsService.withdraw(""), probe.status(id)], [false, false, false, "Succeeded"]);
        probe.finish();
      });
    });
  }

  // Its style could not be saved. The next one can, and a full save too.
  function unsaved(): void {
    probe.beginWell(() => probe.lockSettings(() => {
      const first = probe.request("first", "macos");
      probe.waitFor("it can't be saved", () => BindingsService.state === "Stopped", () => {
        probe.expect("it is taken back", [BindingsService.withdraw(first), probe.atRest()], [true, true]);
        probe.unlockSettings(() => {
          Settings.data.ui.fontDefaultScale = 1.3;
          probe.waitFor("other settings are saved", () => probe.stored("ui").fontDefaultScale === 1.3, () => {
            probe.expect("the style that was taken back is not", probe.stored("bindings").environment, "none");
            probe.request("second", "none");
            probe.waitFor("the next choice is applied", probe.atRest, () => {
              probe.expect("and stored", [probe.stored("bindings").environment, probe.deploys()], ["none", ["start none", "end none"]]);
              Settings.saveResult(result => {
                probe.expect("nothing blocks a full save", ["saved", "nothing_to_save"].includes(result.status), true);
                probe.finish();
              });
            });
          });
        });
      });
    }));
  }

  // The next one can't be saved either, and is taken back as well.
  function unsavedTwice(): void {
    probe.beginWell(() => probe.lockSettings(() => {
      const first = probe.request("first", "macos");
      probe.waitFor("it can't be saved", () => BindingsService.state === "Stopped", () => {
        BindingsService.withdraw(first);
        const second = probe.request("second", "none");
        probe.waitFor("nor can the second one", () => BindingsService.state === "Stopped", () => {
          probe.expect("with the real reason", BindingsService.lastError.includes("group"), false);
          BindingsService.withdraw(second);
          probe.unlockSettings(() => {
            probe.request("third", "macos");
            probe.waitFor("the third one is applied", probe.atRest, () => {
              probe.expect("and stored", [probe.stored("bindings").environment, probe.deploys(), probe.reports], ["macos", ["start macos", "end macos"], ["first failed", "second failed", "third done"]]);
              probe.finish();
            });
          });
        });
      });
    }));
  }

  // What the setup wizard has collected is not lost with the request.
  function unsavedSetup(): void {
    probe.beginWell(() => probe.lockSettings(() => {
      const id = probe.request("setup", "none", {
                                 work: {
                                   scaleRatio: 1.1,
                                   barPosition: "bottom",
                                   wallpaperDirectory: "/pictures"
                                 },
                                 prepare: (work, complete, identity) => Settings.saveSetupWork(work, complete, identity)
                               });
      probe.waitFor("it can't be saved", () => BindingsService.state === "Stopped", () => {
        probe.expect("it is taken back", BindingsService.withdraw(id), true);
        probe.unlockSettings(() => {
          Settings.data.dock.enabled = !Settings.data.dock.enabled;
          const dock = Settings.data.dock.enabled;
          probe.waitFor("the next edit is saved", () => probe.stored("dock").enabled === dock, () => {
            probe.waitFor("and so is the setup", () => probe.stored("bar").position === "bottom" && probe.stored("general").scaleRatio === 1.1 && probe.stored("wallpaper").directory === "/pictures", () => {
              probe.expect("nothing was deployed", probe.deploys(), []);
              probe.finish();
            });
          });
        });
      });
    }));
  }

  // The start has failed before somebody makes a choice.
  function startFailed(): void {
    BindingsService.init(probe.failingStart);
    probe.waitFor("the start fails", () => BindingsService.state === "Stopped", () => {
      const first = probe.request("first", "macos"), second = probe.request("second", "none");
      probe.waitFor("both choices are applied", probe.atRest, () => {
        probe.expect("in their order", [probe.deploys(), probe.reports, probe.stored("bindings").environment], [["start macos", "end macos", "start none", "end none"], ["first done", "second done"], "none"]);
        probe.expect("the start is not repeated", probe.starts, 1);
        BindingsService.observeStartup(success => probe.expect("nothing is left to do for it", success, true));
        probe.finish();
      });
    });
  }

  // The start fails while a choice waits for it.
  function startFails(): void {
    let end = null;
    BindingsService.init((environment, done) => end = done);
    const first = probe.request("first", "macos");
    probe.expect("the choice waits for the start", probe.status(first), "Waiting");
    end(false, "the start failed");
    probe.waitFor("it is applied all the same", probe.atRest, () => {
      probe.expect("and the failure was shown", [probe.deploys(), probe.toasts.length], [["start macos", "end macos"], 1]);
      probe.finish();
    });
  }

  function bothFail(): void {
    BindingsService.init(probe.failingStart);
    probe.waitFor("the start fails", () => BindingsService.state === "Stopped", () => probe.sh("touch fail", () => {
      const id = probe.request("mine", "macos");
      probe.waitFor("the choice fails too", () => probe.reports.length === 1 && BindingsService.state === "Stopped", () => {
        probe.expect("the choice comes first", [BindingsService.headRequestId === id, BindingsService.queueCount], [true, 2]);
        probe.expect("taken back, the start is what has failed", [BindingsService.withdraw(id), BindingsService.state, BindingsService.lastError, probe.starts], [true, "Stopped", "the start failed", 1]);
        BindingsService.retryHead();
        probe.waitFor("it runs again", () => probe.starts === 2, () => {
          probe.expect("with the style that is stored now", probe.startedWith, "macos");
          probe.finish();
        });
      });
    }));
  }

  // A style is stored for the next start, and nothing is applied.
  function stored(): void {
    BindingsService.init(probe.failingStart);
    probe.waitFor("the start fails", () => BindingsService.state === "Stopped", () => {
      let answer = null;
      BindingsService.storeChoice("macos", (success, error) => answer = [success, error]);
      probe.waitFor("it is stored", () => answer && probe.stored("bindings").environment === "macos", () => {
        probe.expect("and that is all", [answer, probe.deploys(), probe.starts, BindingsService.state, BindingsService.requestedEnvironment], [[true, ""], [], 1, "Stopped", "macos"]);
        probe.finish();
      });
    });
  }

  // Another style is stored while somebody else's request is being deployed.
  function storedMeanwhile(next: var): void {
    probe.beginWell(() => probe.sh("touch hold", () => {
      probe.request("foreign", "macos");
      probe.waitFor("the foreign one is deployed", () => probe.deploys().length === 1, () => {
        let done = false;
        BindingsService.storeChoice("none", () => done = true);
        probe.waitFor("the other style is stored", () => done && probe.stored("bindings").environment === "none", next);
      });
    }));
  }

  // The deployment fails. Trying it again is a choice for its style.
  function storedThenFailed(): void {
    storedMeanwhile(() => probe.sh("touch fail; rm hold", () => {
      probe.waitFor("the foreign one fails", () => BindingsService.state === "Stopped", () => probe.sh("rm fail", () => {
        BindingsService.tryAgain();
        probe.waitFor("it is applied after all", probe.atRest, () => {
          probe.expect("what is applied is stored, chosen and shown", [probe.deploys().slice(2), probe.stored("bindings").environment, BindingsService.requestedEnvironment, BindingsService.status.applied], [["start macos", "end macos"], "macos", "macos", true]);
          probe.finish();
        });
      }));
    }));
  }

  // It succeeds. The later choice stays, and is said not to be in use.
  function storedThenApplied(): void {
    storedMeanwhile(() => probe.sh("rm hold", () => {
      probe.waitFor("the foreign one is applied", probe.atRest, () => {
        probe.expect("the stored style is the choice, and isn't in use", [probe.stored("bindings").environment, BindingsService.requestedEnvironment, BindingsService.status.applied], ["none", "none", false]);
        BindingsService.tryAgain();
        probe.waitFor("it can be applied", () => probe.atRest() && BindingsService.status.applied, () => {
          probe.expect("and it is that one", [probe.deploys().slice(2), probe.stored("bindings").environment, BindingsService.requestedEnvironment], [["start none", "end none"], "none", "none"]);
          probe.finish();
        });
      });
    }));
  }

  // A request is given up while a style that was chosen later is still being written.
  function keepWhileStoring(next: var): void {
    probe.beginWell(() => probe.sh("touch hold", () => {
      probe.request("foreign", "none");
      const older = probe.request("older", "none");
      probe.waitFor("the foreign one is deployed", () => probe.deploys().length === 1, () => next(() => {
        const answers = [];
        BindingsService.storeChoice("macos", stored => answers.push(["later", stored, probe.stored("bindings").environment]));
        BindingsService.withdraw(older);
        BindingsService.keepChoice(older, stored => answers.push(["older", stored, probe.stored("bindings").environment]));
        return answers;
      }));
    }));
  }

  // It is only said to be saved once that is so.
  function keptWhileStoring(): void {
    keepWhileStoring(giveUp => {
      const answers = giveUp();
      probe.expect("no answer yet", answers, []);
      probe.waitFor("both are answered", () => answers.length === 2, () => {
        probe.expect("when the later style is on the disk", answers.slice().sort(), [["later", true, "macos"], ["older", true, "macos"]]);
        probe.finish();
      });
    });
  }

  // If the later one can't be saved, neither can this one, and it says so.
  function keptWhileStoringFails(): void {
    keepWhileStoring(giveUp => probe.lockSettings(() => {
      const answers = giveUp();
      probe.waitFor("both are answered", () => answers.length === 2, () => {
        probe.expect("that nothing was saved", answers.slice().sort(), [["later", false, "none"], ["older", false, "none"]]);
        probe.unlockSettings(probe.finish);
      });
    }));
  }

  // Two are stored at once, while other settings are still being written.
  function storedTwice(): void {
    probe.beginWell(() => {
      const answers = [];
      Settings.saveSetupWork({
                               scaleRatio: 1.1,
                               barPosition: "bottom",
                               wallpaperDirectory: "/pictures"
                             }, () => {}, "other");
      BindingsService.storeChoice("macos", success => answers.push("macos " + success));
      BindingsService.storeChoice("none", success => answers.push("none " + success));
      BindingsService.storeChoice("macos", success => answers.push("macos " + success));
      probe.waitFor("all are stored", () => answers.length === 3, () => {
        probe.expect("in their order", [answers, probe.stored("bindings").environment], [["macos true", "none true", "macos true"], "macos"]);
        probe.finish();
      });
    });
  }

  // Somebody else's request had saved its style before. If it runs again, its style is stored again.
  function storedOverForeign(): void {
    probe.beginWell(() => probe.sh("touch fail", () => {
      probe.request("foreign", "macos");
      probe.waitFor("it fails", () => BindingsService.state === "Stopped", () => {
        let done = false;
        BindingsService.storeChoice("none", () => done = true);
        probe.waitFor("the other style is stored", () => done && probe.stored("bindings").environment === "none", () => probe.sh("rm fail", () => {
          BindingsService.retryHead();
          probe.waitFor("the foreign one runs", probe.atRest, () => {
            probe.expect("what is applied is stored", [probe.stored("bindings").environment, probe.deploys().slice(2)], ["macos", ["start macos", "end macos"]]);
            probe.finish();
          });
        }));
      });
    }));
  }
}
