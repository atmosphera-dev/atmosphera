import QtQuick
import QtTest
import "../../../Helpers/LocationRetry.js" as Retry

TestCase {
  name: "LocationRetry"

  function test_forbidden_until_settings_change() {
    const initial = Retry.initial();
    verify(Retry.allowed(initial, 100));
    const forbidden = Retry.failed(initial, 403, 100);
    verify(!Retry.allowed(forbidden, 100));
    verify(!Retry.allowed(forbidden, 200000));
    verify(Retry.allowed(Retry.initial(), 200000));
  }

  function test_exponential_backoff_and_cap() {
    let retry = Retry.failed(Retry.initial(), 503, 100);
    compare(retry.nextAt, 140);
    verify(!Retry.allowed(retry, 139));
    verify(Retry.allowed(retry, 140));
    retry = Retry.failed(retry, 0, 140);
    compare(retry.nextAt, 220);
    for (let attempt = 0; attempt < 10; attempt++)
      retry = Retry.failed(retry, 500, 300);
    compare(retry.nextAt, 2100);
  }
}
