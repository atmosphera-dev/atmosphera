# Spectrum demand

`SpectrumService` samples audio only while something needs it. Each view holds a
claim of its own, so one view going away never ends another's.

In the shell, declare the claim in the view:

```qml
SpectrumDemand {
  label: "mediacard"      // for the log only
  needed: root.needsSpectrum
  view: root              // optional: counts only while this item is visible
}
```

It is given back when `needed` turns false, the view is hidden, or the view is
destroyed. `view` checks two things: the item's `visible`, which is false when a
parent is hidden too, and that its window is visible. An item that is scrolled
away, clipped, covered or fully transparent still counts. If that matters, put
the condition in `needed`. `Helpers/DemandLease.qml` and `Helpers/DemandRegistry.js` hold the
logic and know nothing about audio.

Plugins may keep using `registerComponent(name)` and `unregisterComponent(name)`.
A name is one shared slot: registering it twice counts once, and unregistering it
ends it for everyone using that name. Use a name no other instance uses, or call
`acquireDemand(label)` and pass the receipt it returns to `releaseDemand(receipt)`.
