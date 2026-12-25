import QtTest
import "../../../Services/Plugins/PluginRequirement.js" as Requirement

TestCase {
  name: "PluginRequirement"

  function parts(version) {
    return /^\d/.test(version) ? version.split(".").map(Number) : [];
  }

  function compareVersions(a, b) {
    return parts(a)[1] - parts(b)[1];
  }

  function missing(metadata, version = "0.16.0") {
    const needed = Requirement.missing(metadata, version, 4, compareVersions, parts);
    return needed ? [needed.track, needed.requiredVersion] : null;
  }

  function test_missing() {
    compare(missing({}), null);
    compare(missing({
                      minAtmospheraVersion: "0.16.0",
                      minNoctaliaVersion: "4.9.0"
                    }), null);
    compare(missing({
                      minAtmospheraVersion: "0.17.0",
                      minNoctaliaVersion: "5.0.0"
                    }), ["atmosphera", "0.17.0"]);
    compare(missing({
                      minAtmospheraVersion: "0.1.0",
                      minNoctaliaVersion: "5.0.0"
                    }), ["noctalia", "5.0.0"]);
  }

  function test_missing_does_not_judge_what_it_does_not_know() {
    compare(missing({
                      minAtmospheraVersion: "0.17.0"
                    }, ""), null);
    compare(missing({
                      minAtmospheraVersion: "0.17.0",
                      minNoctaliaVersion: "5.0.0"
                    }, ""), ["noctalia", "5.0.0"]);
    compare(missing({
                      minNoctaliaVersion: "latest"
                    }), null);
  }

  function test_newerShell() {
    const needs = track => ({
      track: track
    });
    compare(Requirement.newerShell([needs("atmosphera"), needs("atmosphera")]), "Atmosphera");
    compare(Requirement.newerShell([needs("noctalia")]), "Noctalia");
    compare(Requirement.newerShell([needs("noctalia"), needs("atmosphera")]), "Atmosphera or Noctalia");
  }
}
