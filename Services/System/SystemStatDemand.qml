import "../../Helpers" as Helpers
import qs.Services.System

// One consumer's own claim on system statistics. Views need all of them and set
// `view`; `kind` is for a consumer that needs only some, see SystemStatService.
Helpers.ViewDemand {
  id: root

  property string kind: "views"

  acquire: label => SystemStatService.acquireDemand(label, root.kind)
  release: receipt => SystemStatService.releaseDemand(receipt)
}
