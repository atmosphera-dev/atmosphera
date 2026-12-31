.import "../../Services/Files/FilePaths.js" as Paths

// Pure sidebar policy. It only visits places, never the folder listing.
function folderPath(path) {
  if (typeof path !== "string")
    return "";
  var location = Paths.uri(path);
  return !location.ok ? "" : location.uri === "file:///" ? location.uri : location.uri.replace(/\/+$/, "");
}

function currentPlace(current, rows) {
  var path = folderPath(current), best = -1, depth = -1;
  if (!path)
    return best;
  for (var i = 0; i < rows.length; i++) {
    var candidate = folderPath(rows[i].path);
    if (candidate && (path === candidate || path.indexOf(candidate === "file:///" ? candidate : candidate + "/") === 0)
        && candidate.length > depth) {
      best = i;
      depth = candidate.length;
    }
  }
  return best;
}

function recentPlaces(recent, listed) {
  var seen = {};
  for (var row of listed)
    if (folderPath(row.path))
      seen[folderPath(row.path)] = true;
  return recent.filter(function(row) {
    var path = folderPath(row.path);
    if (!path || seen[path])
      return false;
    seen[path] = true;
    return true;
  });
}

function standardPlaces(places) {
  var order = ["DESKTOP", "DOWNLOAD", "DOCUMENTS", "PICTURES", "MUSIC", "VIDEOS", "TEMPLATES", "PUBLICSHARE"];
  function rank(row) {
    return row.kind === "home" ? -1 : order.indexOf(row.xdg) >= 0 ? order.indexOf(row.xdg) : order.length;
  }
  return places.filter(row => row.kind !== "bookmark").sort((a, b) => rank(a) - rank(b));
}

function standardIconName(entry) {
  if (entry.kind === "home")
    return "filepickerHome";
  var icons = {
    DESKTOP: "deviceDesktop", DOWNLOAD: "download", DOCUMENTS: "filepickerFileText",
    PICTURES: "filepickerPhoto", MUSIC: "filepickerMusic", VIDEOS: "filepickerVideo",
    TEMPLATES: "copy", PUBLICSHARE: "world"
  };
  return icons[entry.xdg] || "filepickerFolder";
}

// Geometry belongs to the favorites group. The source remains in its slot;
// only an insertion line moves. The result is a path identity, never an index
// to send to a worker that may read a newer bookmarks file.
function favoriteLanding(rows, source, x, y, width, height) {
  var invalid = {valid: false, before: null, index: -1, changed: false};
  if (!rows.some(row => row.path === source) || x < 0 || x > width || y < 0 || y > height)
    return invalid;
  var before = null, index = rows.length;
  for (var i = 0; i < rows.length; i++) {
    if (rows[i].path !== source && y < rows[i].y + rows[i].height / 2) {
      before = rows[i].path;
      index = i;
      break;
    }
  }
  var original = rows.map(row => row.path), moved = original.filter(path => path !== source);
  var at = before === null ? moved.length : moved.indexOf(before);
  moved.splice(at, 0, source);
  return {valid: true, before: before, index: index, changed: moved.join("\0") !== original.join("\0")};
}

function dragThreshold(start, point, distance) {
  return Math.pow(point.x - start.x, 2) + Math.pow(point.y - start.y, 2) >= distance * distance;
}
