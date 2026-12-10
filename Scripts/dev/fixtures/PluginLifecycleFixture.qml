pragma Singleton

import QtQml
import qs.Services.Plugins

// Synthetic runtimes are an input to the production publisher, not a second
// store. Fixtures still own the native setup and disposal they exercise.
QtObject {
  function remove(key) {
    const record = Service.lifecycleFor(key);
    if (record.phase === "absent")
      return;
    if (!Service._transitionLifecycle(key, {
                                        type: "retire",
                                        generation: record.generation
                                      }) || !Service._transitionLifecycle(key, {
                                                                            type: "release",
                                                                            generation: record.generation
                                                                          }))
      throw new Error("Could not retire fixture runtime: " + key);
  }

  function publish(key, runtime) {
    if (Service.loadedPlugins[key] === runtime)
      return;
    remove(key);
    const loading = Service._beginRuntime(key);
    const directory = runtime.api?.pluginDir || "fixture:" + key;
    const selections = {};
    for (const entry of ["barWidget", "desktopWidget", "controlCenterWidget", "launcherProvider", "lockScreen"]) {
      if (runtime[entry])
        selections[entry] = {
          component: runtime[entry],
          revisionId: directory
        };
    }
    if (runtime.wallpaperSelection)
      selections.wallpapers = runtime.wallpaperSelection;
    if (!loading || !Service._transitionLifecycle(key, {
                                                    type: "ready",
                                                    generation: loading.generation,
                                                    runtime,
                                                    directory,
                                                    selections
                                                  }))
      throw new Error("Could not publish fixture runtime: " + key);
  }

  function replace(runtimes) {
    for (const key of Object.keys(Service.loadedPlugins)) {
      if (!Object.prototype.hasOwnProperty.call(runtimes, key))
        remove(key);
    }
    for (const [key, runtime] of Object.entries(runtimes))
      publish(key, runtime);
  }
}
