import QtQuick
import QtTest
import "../../../Helpers/WidgetSettingValue.js" as WidgetSettingValue

TestCase {
  name: "WidgetSettingValue"

  readonly property var metadata: Object.freeze({
                                                  on: true,
                                                  off: false
                                                })

  function test_nothing_saved_is_the_registry_default() {
    for (const row of [undefined, null,
                       {},
                       {
                         on: undefined,
                         off: undefined
                       }
         ]) {
      compare(WidgetSettingValue.value(row, metadata, "on"), true);
      compare(WidgetSettingValue.value(row, metadata, "off"), false);
    }
  }

  function test_a_saved_value_wins() {
    for (const saved of [true, false, 0, "", null, "text"])
      compare(WidgetSettingValue.value(Object.freeze({
                                                       on: saved
                                                     }), metadata, "on"), saved);
  }

  function test_no_default_is_undefined() {
    compare(WidgetSettingValue.value({}, null, "on"), undefined);
    compare(WidgetSettingValue.value(null, metadata, "missing"), undefined);
  }
}
