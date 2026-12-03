.pragma library
.import QtQuick 2.15 as Quick
.import ImvQml 1.0 as Imv

function rendererFill(fill) {
  switch (fill) {
  case Quick.Image.PreserveAspectCrop:
    return Imv.ImvImage.Cover;
  case Quick.Image.PreserveAspectFit:
    return Imv.ImvImage.Contain;
  case Quick.Image.Tile:
    return Imv.ImvImage.Tile;
  default:
    return Imv.ImvImage.Stretch;
  }
}

function paintedExtent(fill, decoded, viewport, fitScale) {
  if (!decoded)
    return 0;
  if (fill === Quick.Image.Pad)
    return decoded;
  return fill === Quick.Image.PreserveAspectFit ? decoded * fitScale : viewport;
}

function presentationScale(fill, mirrored, extent, painted) {
  return (mirrored ? -1 : 1) * (fill === Quick.Image.Pad && extent && painted ? painted / extent : 1);
}
