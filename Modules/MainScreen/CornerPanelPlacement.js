.pragma library

const loggedPlugins = new Set();

function placementForAnchors(anchors, attachmentEnabled, frameVisible, barPosition) {
  if (anchors.horizontalCenter || anchors.verticalCenter || !!anchors.left === !!anchors.right || !!anchors.top === !!anchors.bottom)
    return null;
  const horizontal = anchors.left ? "left" : "right";
  const vertical = anchors.top ? "top" : "bottom";
  const embedded = attachmentEnabled && frameVisible;
  const barSide = embedded && (barPosition === horizontal || barPosition === vertical) ? barPosition : "";
  return {horizontal, vertical, embedded, barSide};
}

function usableBounds(placement, inset, width, height, frameJoin, barEdges) {
  if (!placement?.embedded)
    return inset;

  // Only the chosen corner's sides take part in the join. The remaining
  // edges retain their insets, including clearance from a bar on that side.
  const left = placement.horizontal === "left" ? (placement.barSide === "left" ? barEdges.left : frameJoin) : inset.x;
  const right = placement.horizontal === "right" ? (placement.barSide === "right" ? barEdges.right : width - frameJoin) : inset.x + inset.width;
  const top = placement.vertical === "top" ? (placement.barSide === "top" ? barEdges.top : frameJoin) : inset.y;
  const bottom = placement.vertical === "bottom" ? (placement.barSide === "bottom" ? barEdges.bottom : height - frameJoin) : inset.y + inset.height;
  return Qt.rect(left, top, Math.max(0, right - left), Math.max(0, bottom - top));
}

function takeDeprecatedFlags(pluginId, item) {
  if (!pluginId || !item || loggedPlugins.has(pluginId))
    return [];
  const flags = ["allowAttach", "respectPanelWorkArea", "flattenScreenCorners"].filter(name => item[name] !== undefined);
  if (flags.length > 0)
    loggedPlugins.add(pluginId);
  return flags;
}

function revealBounds(settled, placement, progress) {
  const width = settled.width * progress;
  const height = settled.height * progress;
  return Qt.rect(placement.horizontal === "right" ? settled.x + settled.width - width : settled.x,
                 placement.vertical === "bottom" ? settled.y + settled.height - height : settled.y, width, height);
}

function revealCompletion(managed, visible, closing, progress, ownsOpening = false) {
  if (!visible)
    return "";
  if (closing)
    return managed && progress === 0 ? "closed" : "";
  return (managed ? progress === 1 : ownsOpening) ? "opened" : "";
}
