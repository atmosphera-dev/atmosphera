import QtQuick
import QtTest
import "../../../Helpers/EnterpriseWifi.js" as EnterpriseWifi

TestCase {
  name: "EnterpriseWifi"

  function config(changes) {
    return Object.assign({
                           eap: "ttls",
                           phase2: "pap",
                           anonIdentity: "anonymous@example.org",
                           caCert: "/etc/ssl/campus.pem",
                           domainMatch: "radius.example.org"
                         }, changes || {});
  }
  function code(changes) {
    return EnterpriseWifi.validate("user", "secret", config(changes)).code;
  }

  function test_accepted_values_are_an_owned_copy() {
    const input = config({
                           extra: "ignored"
                         });
    const before = JSON.stringify(input);
    const result = EnterpriseWifi.validate(" user ", " p\u00e4ss ", input);
    compare(result.ok, true);
    compare(result.code, "");
    compare(result.value, {
              identity: " user ",
              password: " p\u00e4ss ",
              eap: "ttls",
              phase2: "pap",
              anonIdentity: "anonymous@example.org",
              caCert: "/etc/ssl/campus.pem",
              domainMatch: "radius.example.org"
            });
    result.value.caCert = "changed";
    compare(JSON.stringify(input), before);
  }

  function test_defaults() {
    const value = EnterpriseWifi.validate("user", "secret", {
                                            caCert: "/ca.pem",
                                            domainMatch: "radius"
                                          }).value;
    compare([value.eap, value.phase2, value.anonIdentity], ["peap", "mschapv2", ""]);
  }

  function test_certificate_source_data() {
    return [["/ca.pem", ""], ["/path with space/\u00fcn\"i'code.pem ", ""], ["file:///ca.pem", ""], ["pkcs11:object=ca", ""], ["", "enterprise-ca-required"], [undefined, "enterprise-ca-required"], [null, "enterprise-ca-required"], ["ca.pem", "enterprise-ca-invalid"], ["./ca.pem", "enterprise-ca-invalid"], [" /ca.pem", "enterprise-ca-invalid"], ["/",
                                                                                                                                                                                                                                                                                                                                                           "enterprise-ca-invalid"],
            ["/certs/", "enterprise-ca-invalid"], ["file://", "enterprise-ca-invalid"], ["file://ca.pem", "enterprise-ca-invalid"], ["file://host/ca.pem", "enterprise-ca-invalid"], ["https://host/ca.pem", "enterprise-ca-invalid"], ["pkcs11:", "enterprise-ca-invalid"], ["/ca\u0000.pem", "enterprise-ca-invalid"]].map(row => ({
              tag: JSON.stringify(row[0]) || "undefined",
              source: row[0],
              expected: row[1]
            }));
  }
    function test_certificate_source(data) {
    const result = EnterpriseWifi.validate("user", "secret", config({
    caCert: data.source
  }));
    compare(result.code, data.expected);
    if (result.ok)
    compare(result.value.caCert, data.source);
  }

    function test_server_name_data() {
    const label = "a".repeat(63);
    return [["radius.example.org", "radius.example.org"], [" Radius.EXAMPLE.org ", "radius.example.org"], ["a.example.org; B.example.org", "a.example.org;b.example.org"], ["xn--bcher-kva.example", "xn--bcher-kva.example"], ["radius", "radius"], [label + ".org", label + ".org"]].map(row => ({
    tag: row[0].slice(0, 30),
    text: row[0],
    expected: row[1]
  }));
  }
    function test_server_name(data) {
    compare(EnterpriseWifi.validate("user", "secret", config({
    domainMatch: data.text
  })).value.domainMatch, data.expected);
  }

    function test_refused_server_name_data() {
    return ["*.example.org", "https://radius.example.org", "radius.example.org/path", "radius.example.org:1812", ";", "a.example.org;", "a.example.org;;b.example.org", "a..org", ".example.org", "example.org.", "-a.org", "a-.org", "a_b.org", "a b.org", "b\u00fccher.example", "\u212aelvin.example", "a\u0000.org", "a".repeat(64) + ".org", Array(64).fill(
    "abc").join(".")].map(text => ({
    tag: JSON.stringify(text).slice(0, 40),
    text: text
  }));
  }
    function test_refused_server_name(data) {
    compare(code({
    domainMatch: data.text
  }), "enterprise-server-invalid");
  }

    function test_missing_server_name() {
    for (const text of ["", "   ", undefined, null])
    compare(code({
    domainMatch: text
  }), "enterprise-server-required");
  }

    function test_credentials() {
    compare(EnterpriseWifi.validate("", "secret", config()).code, "enterprise-identity-required");
    compare(EnterpriseWifi.validate("user", "", config()).code, "enterprise-password-required");
    compare(EnterpriseWifi.validate("us\u0000er", "secret", config()).code, "enterprise-input-invalid");
    compare(EnterpriseWifi.validate("user", "sec\u0000ret", config()).code, "enterprise-input-invalid");
  }

    function test_first_problem_follows_the_form() {
    const all = {
    caCert: "",
    domainMatch: ""
  };
    compare(EnterpriseWifi.validate("", "", config(all)).code, "enterprise-ca-required");
    all.caCert = "/ca.pem";
    compare(EnterpriseWifi.validate("", "", config(all)).code, "enterprise-server-required");
    all.domainMatch = "radius";
    compare(EnterpriseWifi.validate("", "", config(all)).code, "enterprise-identity-required");
  }

    function test_malformed_input() {
    for (const value of [undefined, null, "text", 1, true, [], function () {}])
    compare(EnterpriseWifi.validate("user", "secret", value).code, "enterprise-input-invalid");
    for (const field of ["eap", "phase2", "anonIdentity", "caCert", "domainMatch"])
    for (const value of [1, true, [], ({})])
    compare(code({
    [field]: value
  }), "enterprise-input-invalid", field);
    compare(EnterpriseWifi.validate(1, "secret", config()).code, "enterprise-input-invalid");
    compare(EnterpriseWifi.validate("user", ["secret"], config()).code, "enterprise-input-invalid");
    compare(code({
    eap: "tls"
  }), "enterprise-input-invalid");
    compare(code({
    phase2: "md5"
  }), "enterprise-input-invalid");
  }

    function test_refusal_carries_no_input() {
    const result = EnterpriseWifi.validate("private-user", "private-secret", config({
    caCert: "private-ca"
  }));
    compare(result, {
    ok: false,
    code: "enterprise-ca-invalid",
    value: null
  });
  }

    function test_every_code_has_a_message() {
    for (const code of ["enterprise-ca-required", "enterprise-ca-invalid", "enterprise-server-required", "enterprise-server-invalid", "enterprise-identity-required", "enterprise-password-required", "enterprise-input-invalid"])
    compare(EnterpriseWifi.messageKey(code), "wifi.enterprise.error-" + code.slice("enterprise-".length));
    for (const text of ["", "Secrets were required", "toString", undefined])
    compare(EnterpriseWifi.messageKey(text), "");
  }
  }
