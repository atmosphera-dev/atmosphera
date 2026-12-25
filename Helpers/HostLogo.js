.pragma library

// Where a distribution installs its logo, in order of preference.
function candidates(name) {
  if (!name)
    return [];

  const exts = ["svg", "png"];
  const sizes = ["512x512", "256x256", "128x128", "64x64", "48x48", "32x32", "24x24", "22x22", "16x16"];
  const paths = exts.map(ext => `/usr/share/pixmaps/${name}.${ext}`);

  // The second one is NixOS.
  for (const icons of ["/usr/share/icons", "/run/current-system/sw/share/icons"]) {
    paths.push(`${icons}/hicolor/scalable/apps/${name}.svg`);
    for (const size of sizes)
      for (const ext of exts)
        paths.push(`${icons}/hicolor/${size}/apps/${name}.${ext}`);
  }

  // Generic icon themes under /usr/share/icons (common cases)
  for (const ext of exts)
    paths.push(`/usr/share/icons/${name}.${ext}`, `/usr/share/icons/${name}/${name}.${ext}`, `/usr/share/icons/${name}/apps/${name}.${ext}`);
  return paths;
}

// Prints the first path that is a file. Paths are arguments, never shell code.
function probeCommand(paths) {
  return ["timeout", "10", "sh", "-c", 'for path do if [ -f "$path" ]; then printf %s "$path"; exit 0; fi; done; exit 1', "sh"].concat(paths);
}

function probedPath(result, paths) {
  return result.success && paths.includes(result.stdout) ? result.stdout : "";
}

// Both lookups keep their own answer, so one that fails cannot erase the other.
function select(probed, themed) {
  return probed || themed;
}
