import QtTest
import "../../../Services/Plugins/PluginCatalog.js" as Catalog

TestCase {
  name: "PluginCatalog"

  function test_row() {
    const plugin = {
      id: "p",
      key: "from the catalog",
      description: "Text"
    };
    compare(Catalog.row(plugin, "source", "snapshot", "abc123:p"), {
              id: "p",
              key: "abc123:p",
              description: "Text",
              source: "source",
              snapshot: "snapshot"
            });
    compare(plugin.key, "from the catalog");
  }

  function test_description_is_a_text() {
    for (const description of [undefined, null, 7, true, ["a"], ({})])
      compare(Catalog.row({
                            description: description
                          }, null, null, "p").description, "");
  }
}
