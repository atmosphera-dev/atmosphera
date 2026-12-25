pragma Singleton
import PipewireSpectrum

import QtQuick
import Quickshell
import "../../Helpers/DemandRegistry.js" as DemandRegistry
import qs.Commons
import qs.Services.UI

Singleton {
  id: root

  // TODO Remove in may 2026
  Component.onCompleted: {
    _setBandsCount();
  }

  // Demand of one view, given back with the receipt this returns. Views use
  // SpectrumDemand, which does both.
  function acquireDemand(label) {
    const receipt = root._demand.acquire(label);
    Logger.d("Spectrum", "Component registered:", label, "- total:", root._registeredCount);
    return receipt;
  }

  function releaseDemand(receipt): bool {
    const released = root._demand.release(receipt);
    if (released)
      Logger.d("Spectrum", "Component unregistered:", receipt.label, "- total:", root._registeredCount);
    return released;
  }

  // For plugins: register a component by a name that no other instance uses
  // (e.g., "plugin:fancy-audiovisualizer"). Everyone using a name shares it.
  function registerComponent(componentId) {
    root._demand.registerName(componentId);
    Logger.d("Spectrum", "Component registered:", componentId, "- total:", root._registeredCount);
  }

  // Unregister a component when it no longer needs audio data.
  function unregisterComponent(componentId) {
    root._demand.unregisterName(componentId);
    Logger.d("Spectrum", "Component unregistered:", componentId, "- total:", root._registeredCount);
  }

  // Check if a component is registered
  function isRegistered(componentId) {
    return root._demand.hasName(componentId);
  }

  readonly property var _demand: DemandRegistry.create(count => root._registeredCount = count)
  property int _registeredCount: 0
  // Set by the shell while a lock hides its views. The locker is a process of its
  // own and never sets it.
  property bool paused: false
  property bool _shouldRun: _registeredCount > 0 && !paused

  property var values: []
  property bool isIdle: true

  PipewireSpectrum {
    id: spectrum
    enabled: root._shouldRun
    // TODO Uncomment this in may 2026
    // bandCount: Settings.data.audio.spectrumMirrored ? 32 : 64
    frameRate: Settings.data.audio.spectrumFrameRate
    lowerCutoff: 50
    upperCutoff: 12000
    noiseReduction: 0.77
    smoothing: true

    onValuesChanged: {
      root.values = spectrum.values;
    }

    onIdleChanged: {
      root.isIdle = spectrum.idle;
    }
  }

  // Spectrum mirrored band count — set via bandCount or legacy barCount
  Connections {
    target: Settings.data.audio
    function onSpectrumMirroredChanged() {
      _setBandsCount();
    }
  }
  function _setBandsCount() {
    const bandCount = Settings.data.audio.spectrumMirrored ? 32 : 64;
    if (spectrum.bandCount !== undefined) {
      spectrum.bandCount = bandCount;
    } else if (spectrum.barCount !== undefined) {
      spectrum.barCount = bandCount;
    }
  }
}
