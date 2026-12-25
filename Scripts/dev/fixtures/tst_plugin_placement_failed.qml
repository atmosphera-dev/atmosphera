import QtTest
import "../../../Services/Plugins/PluginContract.js" as Contract

TestCase {
  name: "PluginPlacementFailed"

  function api(changes) {
    return Object.assign({
                           placement: {
                             kind: "bar"
                           },
                           settingsReady: false,
                           settingsError: "overlay-owner",
                           _retired: false,
                           _placementReplaced: false
                         }, changes);
  }

  function test_placementFailed_data() {
    return [
          {
            tag: "failed",
            api: api({}),
            failed: true
          },
          {
            tag: "opening",
            api: api({
                       settingsError: ""
                     }),
            failed: false
          },
          {
            tag: "an error of a save, still open",
            api: api({
                       settingsReady: true
                     }),
            failed: false
          },
          {
            tag: "replaced",
            api: api({
                       _placementReplaced: true
                     }),
            failed: false
          },
          {
            tag: "retired",
            api: api({
                       _retired: true
                     }),
            failed: false
          },
          {
            tag: "not a placement",
            api: api({
                       placement: null
                     }),
            failed: false
          },
          {
            tag: "none",
            api: undefined,
            failed: false
          }
        ];
  }

  function test_placementFailed(row) {
    compare(Contract.placementFailed(row.api), row.failed);
  }
}
