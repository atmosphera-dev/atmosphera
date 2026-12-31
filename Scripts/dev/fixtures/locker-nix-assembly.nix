# Evaluate the real package recipe without fetching/building Nixpkgs or Qt.
# Dependency values are sentinels; this proves assembly, not a Nix runtime build.
{ calendarSupport ? false, waylandPrefix ? "/usr", recipe ? ../../../nix/package.nix }:
let
  package = import recipe;
  prefix = "/usr";
  lib = rec {
    optional = condition: value: if condition then [ value ] else [ ];
    optionalString = condition: value: if condition then value else "";
    escapeShellArgs = values: builtins.concatStringsSep " "
      (map (value: "'" + builtins.replaceStrings [ "'" ] [ "'\\''" ] (toString value) + "'") values);
    getExe = tool: "${tool}/bin/${tool.meta.mainProgram}";
    path.hasPrefix = a: b:
      let text = toString a; in builtins.substring 0 (builtins.stringLength text) (toString b) == text;
    cleanSourceWith = { src, filter }: builtins.path {
      path = src;
      name = "atmosphera-assembly-source";
      filter = name: type: builtins.baseNameOf name != ".git" && filter name type;
    };
    makeSearchPath = directory: packages: builtins.concatStringsSep ":" (map (p: "${p}/${directory}") packages);
    makeBinPath = makeSearchPath "bin";
    makeLibraryPath = makeSearchPath "lib";
    licenses.gpl3Only = "GPL-3.0-only";
  };
  qt = { outPath = prefix; qtQmlPrefix = "lib/qt6/qml"; };
  dependency = name: "/dependencies/${name}";
  arguments = {
    inherit lib calendarSupport;
    stdenvNoCC.mkDerivation = attributes: attributes;
    qt6 = { qtbase = qt; wrapQtAppsHook = "qt-wrapper-hook"; qtmultimedia = prefix; };
    quickshell = dependency "quickshell";
    configqml = prefix; dbusqml = prefix; xdgiconqml = prefix; pipewirespectrum = prefix;
    niriqml = prefix; mangowcqml = prefix; mpvqml = prefix; imvqml = prefix; fioqml = prefix;
    brightnessctl = prefix; cliphist = prefix; ddcutil = prefix; wlsunset = prefix;
    wl-clipboard = prefix; wlr-randr = prefix; wget = prefix; coreutils = prefix; gnused = prefix;
    util-linux = prefix; shared-mime-info = prefix; wayland-scanner = prefix;
    # Roots of their own: the units and wrappers must name exactly these.
    systemd = dependency "systemd"; hyprland = dependency "hyprland"; niri = dependency "niri";
    xremap.niri = { outPath = dependency "xremap-niri"; meta.mainProgram = "xremap"; };
    wayland = waylandPrefix;
    python3 = {
      outPath = dependency "python";
      withPackages = select: dependency ("python-" + builtins.concatStringsSep "-" (select {
        pygobject3 = "pygobject3"; dbus-python = "dbus-python";
      }));
    };
    evolution-data-server = prefix; libical = prefix; glib = qt // { out = prefix; };
    libsoup_3 = prefix; json-glib = prefix; gobject-introspection = prefix;
  };
  # Say which arguments drifted; never pass fewer or accept more than the recipe.
  formals = builtins.functionArgs package;
  names = builtins.concatStringsSep " ";
  missing = builtins.filter (name: !formals.${name} && !(arguments ? ${name})) (builtins.attrNames formals);
  unknown = builtins.filter (name: !(formals ? ${name})) (builtins.attrNames arguments);
  derivation =
    if missing != [ ] then throw "fixture lacks package arguments: ${names missing}"
    else if unknown != [ ] then throw "fixture passes retired package arguments: ${names unknown}"
    else package arguments;
in {
  inherit (derivation) installPhase preFixup;
  src = toString derivation.src;
}
