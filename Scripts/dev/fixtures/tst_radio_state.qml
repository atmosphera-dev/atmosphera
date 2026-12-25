import QtQuick
import QtTest
import "../../../Helpers/RadioState.js" as RadioState

TestCase {
  name: "RadioState"

  function bluetooth(fields) {
    return Object.assign({
                           adapter: "/org/bluez/hci0",
                           enabled: false,
                           blocked: false,
                           changing: false
                         }, fields);
  }

  function look(wifi, fields) {
    return RadioState.observe(wifi !== null, wifi === true, bluetooth(fields));
  }

  // The notices for a row of looks, after the first known states.
  function notices(...looks) {
    let seen = RadioState.unknown();
    return looks.map(now => {
      const result = RadioState.compare(seen, now);
      seen = result.seen;
      return result.notices.map(notice => notice.radio + (notice.on ? " on" : " off")).join();
    });
  }

  function test_airplane_mode_data() {
    return [
          {
            tag: "Wi-Fi off, Bluetooth blocked",
            wifi: false,
            bluetooth: {
              blocked: true
            },
            airplane: true
          },
          {
            tag: "Wi-Fi on",
            wifi: true,
            bluetooth: {
              blocked: true
            },
            airplane: false
          },
          {
            tag: "Bluetooth only off",
            wifi: false,
            bluetooth: {},
            airplane: false
          },
          {
            tag: "Wi-Fi not known",
            wifi: null,
            bluetooth: {
              blocked: true
            },
            airplane: null
          },
          {
            tag: "no adapter",
            wifi: false,
            bluetooth: {
              adapter: ""
            },
            airplane: null
          },
          {
            tag: "no adapter, Wi-Fi on",
            wifi: true,
            bluetooth: {
              adapter: ""
            },
            airplane: false
          },
          {
            tag: "adapter changing",
            wifi: false,
            bluetooth: {
              changing: true
            },
            airplane: false
          },
          {
            tag: "Wi-Fi not known, Bluetooth not blocked",
            wifi: null,
            bluetooth: {},
            airplane: false
          }
        ];
  }

  function test_airplane_mode(row) {
    compare(look(row.wifi, row.bluetooth).airplane, row.airplane);
  }

  function test_unknown_is_not_off() {
    compare(look(null, {}).wifi, null);
    compare(look(true, {
                   adapter: ""
                 }).bluetooth, null);
    compare(look(true, {
                   changing: true
                 }).bluetooth, null);
    compare(look(false, {}).wifi, false);
    compare(look(true, {
                   enabled: true
                 }).bluetooth, true);
  }

  function test_the_first_states_are_not_news() {
    compare(notices(look(true, {
                           adapter: ""
                         }), look(true, {
                                    enabled: true
                                  })), ["", ""]);
  }

  function test_one_radio() {
    compare(notices(look(true, {}), look(false, {}), look(false, {
                                                            enabled: true
                                                          })), ["", "wifi off", "bluetooth on"]);
  }

  function test_airplane_mode_speaks_for_both() {
    const on = look(true, {
                      enabled: true
                    });
    const airplane = look(false, {
                            blocked: true
                          });
    compare(notices(on, airplane, on), ["", "airplane on", "airplane off"]);
  }

  function test_the_late_radio_completes_airplane_mode() {
    const on = look(true, {
                      enabled: true
                    });
    const airplane = look(false, {
                            blocked: true
                          });
    compare(notices(on, look(true, {
                               blocked: true
                             }), airplane), ["", "bluetooth off", "airplane on"]);
    compare(notices(on, look(false, {
                               enabled: true
                             }), airplane), ["", "wifi off", "airplane on"]);
  }

  function test_a_gap_is_not_a_change() {
    const airplane = look(false, {
                            blocked: true
                          });
    const gone = look(null, {
                        adapter: ""
                      });
    compare(notices(airplane, gone, airplane), ["", "", ""]);
    compare(notices(airplane, gone, look(true, {})), ["", "", "airplane off"]);
  }

  function test_another_adapter_is_not_a_change() {
    compare(notices(look(true, {
                           enabled: true
                         }), look(true, {
                                    adapter: "/org/bluez/hci1"
                                  })), ["", ""]);
  }
}
