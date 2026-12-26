# Evaluate the real package recipe and both service modules without Nixpkgs.
# Every dependency is a path under `dependencies`; nothing is fetched or built.
# `entries` is a JSON file of source paths to put through the source filter.
{ source, dependencies, package, entries }:
let
  recipe = import (/. + source + "/nix/package.nix");
  dependency = name: {
    outPath = "${dependencies}/${name}";
    qtQmlPrefix = "lib/qt-6/qml";
    withPackages = _: dependency name;
    niri = dependency name;
    out = dependency name;
    qtbase = dependency name;
    qtmultimedia = dependency name;
    wrapQtAppsHook = dependency name;
  };
  concat = builtins.concatStringsSep;
  lib = rec {
    mkIf = condition: value: if condition then value else { };
    mkForce = value: value;
    unique = values: values;
    getExe = drv: "${drv}/bin/${drv.mainProgram or "program"}";
    optional = condition: value: if condition then [ value ] else [ ];
    optionalString = condition: value: if condition then value else "";
    escapeShellArgs = concat " ";
    makeSearchPath = directory: packages: concat ":" (map (p: "${p}/${directory}") packages);
    makeBinPath = makeSearchPath "bin";
    makeLibraryPath = makeSearchPath "lib";
    licenses.gpl3Only = "GPL-3.0-only";
    cleanSourceWith = attributes: attributes;
    path.hasPrefix =
      prefix: path:
      let
        text = toString prefix;
        length = builtins.stringLength text;
      in
      toString path == text || builtins.substring 0 (length + 1) (toString path) == text + "/";
  };
  required = builtins.filter (name: !(builtins.functionArgs recipe).${name}) (builtins.attrNames (builtins.functionArgs recipe));
  derivation = recipe (
    builtins.listToAttrs (map (name: { inherit name; value = dependency name; }) required)
    // {
      inherit lib;
      stdenvNoCC.mkDerivation = attributes: attributes;
    }
  );
  installed = { outPath = package; mainProgram = "atmosphera"; };
  module = path: config: (import (/. + source + path) { inherit config lib; pkgs = { }; }).config.systemd.user.services.atmosphera;
in
{
  inherit (derivation) installPhase preFixup postFixup;
  excluded = builtins.filter (path: !(derivation.src.filter "${source}/${path}" "regular")) (
    builtins.fromJSON (builtins.readFile (/. + entries))
  );
  home = (module "/nix/home-module.nix" {
    programs.atmosphera = { enable = true; systemd.enable = true; package = installed; };
  }).Service;
  nixos = (module "/nix/nixos-module.nix" {
    services.atmosphera = { enable = true; package = installed; };
  }).serviceConfig;
}
