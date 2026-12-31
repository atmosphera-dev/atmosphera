{
  version ? "dirty",
  extraPackages ? [ ],
  # Optional QtPdf renderer for PDF preview in the file chooser.
  pdfPreviewSupport ? false,
  runtimeDeps ? [
    quickshell
    brightnessctl
    cliphist
    ddcutil
    wlsunset
    wl-clipboard
    wlr-randr
    wget
    glib # gsettings, for the light and dark preference of GTK apps
    # The real logind delay-inhibitor fd needs both bindings, independently of
    # optional calendar integration.
    (python3.withPackages (pp: [ pp.dbus-python pp.pygobject3 ]))
  ],

  lib,
  stdenvNoCC,
  # build
  qt6,
  quickshell,
  configqml,
  dbusqml,
  xdgiconqml,
  pipewirespectrum,
  niriqml,
  mangowcqml,
  mpvqml,
  imvqml,
  fioqml,
  # runtime deps
  brightnessctl,
  cliphist,
  ddcutil,
  wlsunset,
  wl-clipboard,
  wlr-randr,
  coreutils,
  gnused,
  util-linux,
  systemd,
  hyprland,
  niri,
  xremap,
  wget,
  python3,
  wayland,
  wayland-scanner,
  shared-mime-info,
  # calendar support
  calendarSupport ? false,
  evolution-data-server,
  libical,
  glib,
  libsoup_3,
  json-glib,
  gobject-introspection,
}:
let
  src = lib.cleanSourceWith {
    src = ../.;
    filter =
      path: type:
      !(builtins.any (prefix: lib.path.hasPrefix (../. + prefix) (/. + path)) [
        /.github
        /.gitignore
        /Assets/Screenshots
        /Scripts/dev
        /nix
        /README.md
        /flake.nix
        /flake.lock
        /shell.nix
        /lefthook.yml
        /CLAUDE.md
      ]);
  };

  # Source acquisition, originals and shell-owner discovery are required even
  # when the caller replaces runtimeDeps. ImvQml owns decoding and its helper.
  requiredTools = [
    quickshell
    python3
    coreutils # dispatcher path resolution and bounded shell-owner calls
    gnused # the listing of installed plugins, for the shell and the locker
    systemd # busctl used by shell-owner discovery
  ];
  sessionHelper = "$out/share/atmosphera/Scripts/python/src/session/session-helpers.py";
  sessionHelperCommand = "${python3}/bin/python3 -B ${sessionHelper}";
  sessionHelperPath = lib.makeBinPath [ systemd ];
  # Only the two workload units resolve the direct Hyprland instance. Give
  # those units the packaged CLI, not the desktop's ambient PATH.
  directHelperPath = lib.makeBinPath [ systemd hyprland ];
  # The macOS maps focus columns and workspaces through `niri msg`.
  xremapPath = lib.makeBinPath [ systemd hyprland niri ];

  giTypelibPath = lib.makeSearchPath "lib/girepository-1.0" [
    evolution-data-server
    libical
    glib.out
    libsoup_3
    json-glib
    gobject-introspection
  ];
in
stdenvNoCC.mkDerivation {
  pname = "atmosphera";
  inherit version src;

  nativeBuildInputs = [
    qt6.wrapQtAppsHook
  ];

  buildInputs = [
    configqml
    dbusqml
    xdgiconqml
    pipewirespectrum
    niriqml
    mangowcqml
    mpvqml
    imvqml
    fioqml
    qt6.qtbase
    qt6.qtmultimedia
  ]
  ++ lib.optional pdfPreviewSupport qt6.qtwebengine;

  installPhase = ''
    mkdir -p $out/share/atmosphera $out/bin
    cp -r . $out/share/atmosphera

    # Named `qs -c` configs resolve XDG_CONFIG_DIRS, not QS_CONFIG_PATH.
    mkdir -p $out/etc/xdg/quickshell
    ln -s ../../../share/atmosphera $out/etc/xdg/quickshell/atmosphera
    bash Scripts/bash/install-locker-configs "$PWD" "$out/etc/xdg/quickshell"
    bash Scripts/bash/install-settings-query "$PWD" "$out/share/atmosphera"

    # atmosphera-ipc — raw IPC entry point (stays as a symlink to qs)
    ln -s ${quickshell}/bin/qs $out/bin/atmosphera-ipc

    # xdg-desktop-portal backend manifest (Settings interface served in-shell)
    install -Dm644 Portals/atmosphera.portal $out/share/xdg-desktop-portal/portals/atmosphera.portal

    # Supervised shell as a systemd user service (activated per compositor
    # via `atmosphera setup <wm>`, never force-enabled)
    install -Dm644 Scripts/systemd/atmosphera.service $out/share/systemd/user/atmosphera.service
    substituteInPlace $out/share/systemd/user/atmosphera.service \
      --replace-fail '/usr/bin/env python3 -B /etc/xdg/quickshell/atmosphera/Scripts/python/src/session/session-helpers.py publish-profile' "$out/libexec/atmosphera-publish-profile" \
      --replace-fail '/etc/xdg/quickshell/atmosphera/Scripts/bash/atmosphera-launch' "$out/bin/atmosphera"

    # NixOS systemd.packages links units (including drop-ins) from etc/systemd.
    # Keep the real files there so lndir can link them, with XDG data aliases
    # under share/systemd. Never stage units under lib/systemd: nixpkgs moves
    # that tree into share/systemd during fixup without merging directories.
    for unit in ${lib.escapeShellArgs (import ./session-helper-units.nix)}; do
      unitFile="$out/etc/systemd/user/$unit"
      install -Dm644 "Scripts/systemd/$unit" "$unitFile"
      if [ "$unit" = xremap-atmosphera.service ]; then
        substituteInPlace "$unitFile" \
          --replace-fail /usr/bin/xremap ${lib.getExe xremap.niri}
      fi
      substituteInPlace "$unitFile" \
        --replace-fail '/usr/bin/env python3 -B /etc/xdg/quickshell/atmosphera/Scripts/python/src/session/session-helpers.py' "${sessionHelperCommand}"
      case "$unit" in
        atmosphera-fcitx5.service)
          printf '\nEnvironment=PATH=${directHelperPath}\n' >> "$unitFile" ;;
        xremap-atmosphera.service)
          printf '\nEnvironment=PATH=${xremapPath}\n' >> "$unitFile" ;;
        */50-atmosphera.conf)
          substituteInPlace "$unitFile" --replace-fail ' xdg-autostart' " xdg-autostart --quickshell $out/libexec/atmosphera-settings-query"
          printf '\nEnvironment=PATH=${sessionHelperPath}\n' >> "$unitFile" ;;
        *) printf '\nEnvironment=PATH=${sessionHelperPath}\n' >> "$unitFile" ;;
      esac
      mkdir -p "$out/share/systemd/user/$(dirname "$unit")"
      ln -s "$unitFile" "$out/share/systemd/user/$unit"
    done
  '';

  # util-linux has setpriv for Night Light. It comes last in PATH, because its
  # other tools must not hide the system's setuid ones.
  preFixup = ''
    qtWrapperArgs+=(
      --prefix PATH : ${lib.makeBinPath (runtimeDeps ++ extraPackages ++ requiredTools)}
      --suffix PATH : ${lib.makeBinPath [ util-linux ]}
      --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath [ wayland ]}
      --prefix XDG_DATA_DIRS : ${wayland-scanner}/share
      --suffix XDG_DATA_DIRS : ${shared-mime-info}/share
      --set-default QS_CONFIG_PATH "$out/share/atmosphera"
      --set-default XDG_CONFIG_DIRS /etc/xdg
      --prefix XDG_CONFIG_DIRS : "$out/etc/xdg"
      --prefix QML_IMPORT_PATH : ${configqml}/${qt6.qtbase.qtQmlPrefix}
      --prefix QML_IMPORT_PATH : ${mpvqml}/${qt6.qtbase.qtQmlPrefix}
      --prefix QML_IMPORT_PATH : ${imvqml}/${qt6.qtbase.qtQmlPrefix}
      ${lib.optionalString calendarSupport "--prefix GI_TYPELIB_PATH : ${giTypelibPath}"}
    )
  '';

  # The automatic hook wraps ELF files only, not our shell dispatcher. Point
  # at its installed, unchanged basename so multi-call dispatch still works.
  postFixup = ''
    makeQtWrapper "$out/share/atmosphera/Scripts/bash/atmosphera" "$out/bin/atmosphera"
    mkdir -p "$out/libexec"
    makeQtWrapper ${quickshell}/bin/qs "$out/libexec/atmosphera-settings-query" \
      --prefix QML_IMPORT_PATH : ${configqml}/${qt6.qtbase.qtQmlPrefix}
    # The startup step of the packaged unit and of both generated ones.
    makeWrapper ${python3}/bin/python3 "$out/libexec/atmosphera-publish-profile" \
      --add-flags "-B ${sessionHelper} publish-profile --quickshell $out/libexec/atmosphera-settings-query" \
      --suffix PATH : ${sessionHelperPath}
  '';

  meta = {
    description = "Atmosphera - a customizable desktop shell for Niri and Hyprland, built with Quickshell";
    homepage = "https://github.com/atmosphera-dev/atmosphera";
    license = lib.licenses.gpl3Only;
    mainProgram = "atmosphera";
  };
}
