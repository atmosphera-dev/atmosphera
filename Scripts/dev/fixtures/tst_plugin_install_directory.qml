import QtQuick
import QtTest
import "../../../Helpers/PluginInstallDirectory.js" as InstallDirectory

TestCase {
  name: "PluginInstallDirectory"

  readonly property string key: "abc123:pack"

  function manifest(version, changes) {
    return JSON.stringify(Object.assign({
                                          id: "pack",
                                          name: "Pack",
                                          version: version,
                                          author: "Atmosphera",
                                          description: "fixture",
                                          entryPoints: {
                                            icons: "icons.json"
                                          }
                                        }, changes || {}));
  }

  function selection(active, previous, changes) {
    return JSON.stringify(Object.assign({
                                          active: active,
                                          previous: previous
                                        }, changes || {}));
  }

  function dir(files) {
    return InstallDirectory.inUse("/p", key, files)?.dir ?? "";
  }

  function test_activeVersion() {
    compare(InstallDirectory.activeVersion(undefined), null);
    compare(InstallDirectory.activeVersion(selection("1.0.0", null)), "1.0.0");
    compare(InstallDirectory.activeVersion(selection(null, null, {
                                                       cleanupPending: true
                                                     })), null);
    const badBundle = {
      bundled: "x"
    };
    const badCleanup = {
      cleanupPending: true
    };
    const texts = ["", "{", "[]", "null", "{}", '{"active":"1.0.0"}'];
    texts.push(selection("../x", null), selection(1, null), selection("1.0.0", "x"));
    texts.push(selection("1.0.0", null, badBundle), selection("1.0.0", null, badCleanup));
    for (const damaged of texts)
      compare(InstallDirectory.activeVersion(damaged), undefined, damaged);
  }

  function test_selected_version_wins() {
    const files = {
      "1.0.0": manifest("1.0.0"),
      "2.0.0": manifest("2.0.0"),
      flat: manifest("3.0.0"),
      moving: manifest("4.0.0")
    };
    files.selection = selection("2.0.0", "1.0.0");
    compare(dir(files), "/p/abc123:pack/2.0.0");
    // A rollback selects the older one; the newest is not special.
    files.selection = selection("1.0.0", "2.0.0");
    compare(dir(files), "/p/abc123:pack/1.0.0");
    compare(dir(files), InstallDirectory.versionDirectory("/p", key, "1.0.0"));
  }

  function test_flat_folder_until_a_version_is_selected() {
    compare(dir({
                  flat: manifest("1.0.0")
                }), "/p/abc123:pack");
    compare(dir({
                  selection: selection(null, null),
                  flat: manifest("1.0.0")
                }), "/p/abc123:pack");
    compare(dir({
                  flat: manifest("1.0.0"),
                  moving: manifest("1.0.0")
                }), "/p/.flat-abc123:pack");
  }

  function test_damaged_install_has_no_folder() {
    const flat = manifest("1.0.0");
    compare(dir({}), "");
    compare(dir({
                  "1.0.0": manifest("1.0.0")
                }), "");
    compare(dir({
                  selection: "{",
                  "1.0.0": manifest("1.0.0"),
                  flat: flat
                }), "");
    compare(dir({
                  selection: selection("2.0.0", "1.0.0"),
                  "1.0.0": manifest("1.0.0"),
                  flat: flat
                }), "");
    compare(dir({
                  selection: selection("1.0.0", null),
                  "1.0.0": manifest("2.0.0")
                }), "");
  }

  function test_incomplete_manifest_is_refused() {
    const texts = ["", "{", "[]", manifest("1.0")];
    for (const [field, value] of [["id", "other"], ["author", ""], ["entryPoints", null], ["entryPoints", []]]) {
      const changes = {};
      changes[field] = value;
      texts.push(manifest("1.0.0", changes));
    }
    for (const text of texts)
      compare(dir({
                    flat: text
                  }), "", text);
  }

  function test_listCommand_takes_only_install_keys() {
    const command = InstallDirectory.listCommand("/p", ["pack", key, "builtin:pack", "../pack", "a b", "'", ""]);
    compare(command.slice(-4), ["/p", "pack", key, "builtin:pack"]);
  }

  function test_installed_reads_the_listing() {
    const record = (name, text) => "\n@@PLUGIN_FILE@@" + name + "\n" + text;
    const listing = record(key + "/selection", selection("1.0.0", null)) + record(key + "/1.0.0", manifest("1.0.0") + "\n") + record("broken/flat", "{") + record("pack/flat", manifest("2.0.0"));
    const plugins = InstallDirectory.installed("/p", listing);
    compare(plugins.map(plugin => plugin.dir), ["/p/abc123:pack/1.0.0", "/p/pack"]);
    compare(plugins.map(plugin => plugin.manifest.entryPoints.icons), ["icons.json", "icons.json"]);
    compare(InstallDirectory.installed("/p", ""), []);
    compare(InstallDirectory.installed("/p", undefined), []);
    compare(InstallDirectory.installed("/p", "\n@@PLUGIN_FILE@@cut"), []);
  }

  function test_isInnerPath() {
    for (const file of ["icons.json", "sub/icons.json", "./icons.json", "a..b", 'a"b', "icons "])
      verify(InstallDirectory.isInnerPath(file), file);
    for (const file of ["", " ", "/etc/passwd", "..", "../x", "sub/../x", "sub/..", "a\0b", null, undefined, 7, ["x"],
                        {}
         ])
      verify(!InstallDirectory.isInnerPath(file), String(file));
  }
}
