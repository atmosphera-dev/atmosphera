import QtTest
import "../../../../../Helpers/PluginProfileMigration.js" as PluginProfileMigration
import "../../../../../Services/Plugins/PluginRetirement.js" as Retirement

TestCase {
  name: "WallpaperRetirement"

  function test_carouselTuning() {
    const current = {
      title: "default",
      speed: 10,
      items: 4,
      radius: 0
    };
    const saved = {
      title: "saved",
      speed: 0,
      items: "12",
      radius: Infinity,
      wallpaperDirectory: "/other"
    };
    compare(Retirement.migrateCarouselTuning(saved, current), {
              title: "saved",
              speed: 0
            });
  }

  function test_sourceNormalizationPreservesRetirementState() {
    const retired = {
      enabled: false,
      sourceUrl: "https://example.invalid/catalog",
      wallpaperRetirementWasEnabled: true
    };
    const states = {
      retired,
      legacy: {
        enabled: true,
        uninstalled: false
      }
    };
    const normalized = PluginProfileMigration.normalizeStateSources(states);
    compare(normalized.retired, retired);
    compare(normalized.legacy, {
              enabled: true,
              uninstalled: false,
              sourceUrl: null
            });
    compare(states.legacy.sourceUrl, undefined);
    verify(PluginProfileMigration.normalizeStateSources(normalized) === normalized);
  }

  function test_candidates() {
    const states = {
      "a:p": {
        enabled: false
      },
      "b:p": {
        enabled: true
      },
      "c:p": {
        enabled: true
      },
      "b:live": {
        enabled: true
      }
    };
    const idFor = key => key.split(":")[1];
    const retired = {
      p: {
        notice: "p-notice"
      }
    };
    compare(Retirement.isRetired(retired, "p"), true);
    compare(Retirement.isRetired(retired, "constructor"), false);
    const first = Retirement.collectCandidates(states, states, retired, idFor);
    compare(first.disabled, true);
    compare(Array.from(first.candidates.entries()), [["p",
                                                      {
                                                        key: "b:p",
                                                        wasEnabled: true
                                                      }
                                                     ]]);
    compare(states["b:live"].enabled, true);
    compare(states["c:p"].enabled, false);
    compare(states["c:p"].wallpaperRetirementWasEnabled, true);
    const retry = Retirement.collectCandidates(states, states, retired, idFor);
    compare(retry.disabled, false);
    compare(Array.from(retry.candidates.entries()), Array.from(first.candidates.entries()));
  }

  function test_plan() {
    const entries = [["seen",
                      {
                        key: "seen"
                      }
                     ], ["carousel",
                         {
                           key: "c"
                         }
                     ], ["broken",
                         {
                           key: "b"
                         }
                     ], ["notice",
                         {
                           key: "n"
                         }
                     ]];
    const retired = {
      carousel: {
        replacement: "carousel",
        notice: "c-notice"
      },
      broken: {
        replacement: "carousel",
        notice: "b-notice"
      },
      notice: {
        notice: "n-notice",
        destination: "available-plugins"
      }
    };
    const seen = ["seen"];
    const request = Retirement.readPlan(new Map(entries), seen, retired, key => "new/" + key, key => "old/" + key);
    compare(request.pending, entries.slice(1));
    compare(request.files, ["new/c", "old/c", "new/b", "old/b"]);
    const failures = [];
    const result = Retirement.migrationPlan(request.pending, seen, [null, '{"speed":0}', '[]', null], retired, {
                                              speed: 5
                                            }, key => failures.push(key));
    compare(result.changes, [["carousel.speed", 0]]);
    compare(result.notices.map(notice => notice.message), ["c-notice", "n-notice"]);
    compare(Retirement.noticeDestination(result.notices), "available-plugins");
    compare(Retirement.noticeDestination(result.notices.slice(0, 1)), "wallpaper");
    compare(seen, ["seen", "carousel", "notice"]);
    compare(failures, ["b"]);
  }

  function test_saveResult() {
    const settings = {
      stillPending: 3,
      alreadyEdited: 9
    };
    const calls = [];
    const changes = [["stillPending", 3], ["alreadyEdited", 5]];
    const read = key => settings[key];
    const write = (key, value) => {
      settings[key] = value;
      calls.push([key, value]);
    };
    compare(Retirement.finishSave("failed", changes, [1, 2], read, write), false);
    compare(calls, [["stillPending", 1]]);
    compare(settings.alreadyEdited, 9);
    compare(Retirement.finishSave("saved", changes, [1, 2], read, write), true);
    compare(calls.length, 1);
  }

  function test_availabilityAndNotice() {
    const rows = [
            {
              key: "available"
            },
            {
              key: "removed"
            },
            {
              key: "installed"
            }
          ];
    const projected = Retirement.availablePlugins(rows, key => key === "removed", key => key === "installed", key => {
      compare(key, "installed");
      return true;
    });
    compare(projected, [
              {
                key: "available",
                downloaded: false,
                enabled: false
              },
              {
                key: "installed",
                downloaded: true,
                enabled: true
              }
            ]);
    compare(rows[0].downloaded, undefined);
    compare(Retirement.noticeMessage([
                                       {
                                         message: "first"
                                       },
                                       {
                                         message: "second"
                                       }
                                     ], key => "translation:" + key), "translation:first\ntranslation:second");
  }
}
