import "../../Helpers" as Helpers
import qs.Services.Media

// One view's own claim on the audio spectrum.
Helpers.ViewDemand {
  acquire: label => SpectrumService.acquireDemand(label)
  release: receipt => SpectrumService.releaseDemand(receipt)
}
