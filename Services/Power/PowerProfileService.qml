pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Services.UPower
import "../../Helpers/PowerProfileChoices.js" as Choices
import qs.Commons
import qs.Services.UI

Singleton {
  id: root

  // Kept for its side effect of starting the daemon. It reports neither
  // readiness nor the profiles on offer, and changes before the daemon does.
  readonly property var powerProfiles: PowerProfiles
  readonly property bool available: provider.ready
  // PowerProfile values in slowest to fastest order.
  property var supportedProfiles: []
  // What the daemon reports, or -1 while that is unknown.
  property int profile: -1

  PowerProfileProvider {
    id: provider
    onSnapshotChanged: {
      // Replaced only when the choices differ, so controls keep their state.
      if (String(snapshot.choices) !== String(root.supportedProfiles))
        root.supportedProfiles = snapshot.choices;
      root.profile = snapshot.active;
    }
    onSwitched: {
      const profileName = root.getName();
      ToastService.showNotice(I18n.tr("toast.power-profile.profile-name", {
                                        "profile": profileName
                                      }), I18n.tr("toast.power-profile.changed"), profileName.toLowerCase().replace(" ", ""));
    }
  }

  // Not a power profile but a volatile property to quickly disable shadows, animations, etc..
  property bool atmospheraPerformanceMode: false

  function getName(p) {
    if (!available)
      return "Unknown";

    const prof = (p !== undefined) ? p : profile;

    switch (prof) {
    case PowerProfile.Performance:
      return "Performance";
    case PowerProfile.Balanced:
      return "Balanced";
    case PowerProfile.PowerSaver:
      return "Power saver";
    default:
      return "Unknown";
    }
  }

  function getIcon(p) {
    if (!available)
      return "balanced";

    const prof = (p !== undefined) ? p : profile;

    switch (prof) {
    case PowerProfile.Performance:
      return "performance";
    case PowerProfile.Balanced:
      return "balanced";
    case PowerProfile.PowerSaver:
      return "powersaver";
    default:
      return "balanced";
    }
  }

  function init() {
    Logger.d("PowerProfileService", "Service started");
  }

  // True when the request was accepted; done({ok, error}) follows the daemon.
  function setProfile(p, done) {
    const accepted = provider.request(p, done);
    if (!accepted)
      Logger.w("PowerProfileService", "Profile not available:", p);
    return accepted;
  }

  function cycle(offset) {
    const next = Choices.step(supportedProfiles, provider.target(), offset);
    return next !== Choices.UNKNOWN && setProfile(next);
  }

  function cycleProfile() {
    return cycle(1);
  }

  function cycleProfileReverse() {
    return cycle(-1);
  }

  function isDefault() {
    if (!available)
      return true;
    return (profile === PowerProfile.Balanced);
  }

  // Performance Mode
  // - Turning shadow off
  // - Turning animation off
  // - Do Not Disturb
  function toggleAtmospheraPerformance() {
    atmospheraPerformanceMode = !atmospheraPerformanceMode;
  }

  function setAtmospheraPerformance(value) {
    atmospheraPerformanceMode = value;
  }

  onAtmospheraPerformanceModeChanged: {
    if (atmospheraPerformanceMode) {
      ToastService.showNotice(I18n.tr("toast.atmosphera-performance.label"), I18n.tr("toast.atmosphera-performance.enabled"), "rocket");
    } else {
      ToastService.showNotice(I18n.tr("toast.atmosphera-performance.label"), I18n.tr("toast.atmosphera-performance.disabled"), "rocket-off");
    }
  }
}
