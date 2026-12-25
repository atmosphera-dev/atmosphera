import QtTest
import "../../../Helpers/BatteryVisibility.js" as Battery

TestCase {
  name: "BatteryVisibility"

  function test_should_show_data() {
    // ready, charged, hideMissing, hideIdle, shown
    return [[true, false, false, false, true], [true, true, false, false, true], [false, false, false, false, true], [true, false, true, false, true], [true, true, true, false, true], [false, false, true, false, false], [true, false, false, true, true], [true, true, false, true, false], [false, false, false, true, true], [true, false, true, true, true],
            [true, true, true, true, false], [false, false, true, true, false]].map(row => ({
              tag: row.join(),
              row: row
            }));
  }

    function test_should_show(data) {
    const [ready, charged, hideMissing, hideIdle, shown] = data.row;
    compare(Battery.shouldShow(ready, charged, hideMissing, hideIdle), shown);
  }
  }
