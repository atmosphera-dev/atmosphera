pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import XdgIcon 1.0
import "../../Helpers/HostLogo.js" as HostLogo
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import "../../Helpers/PortalPaths.js" as PortalPaths
import qs.Commons

Singleton {
  id: root

  // Public properties
  property string osPretty: ""
  readonly property string osLogo: HostLogo.select(_probedLogo, String(logoIcon.path))
  property bool isNixOS: false
  property bool isReady: false

  // User info
  readonly property string username: (Quickshell.env("USER") || "")
  readonly property string envRealName: (Quickshell.env("ATMOSPHERA_REALNAME") || "")
  property string realName: ""

  // Machine info
  property string hostName: ""

  // Internal: the logo being shown, and what the file lookup found for it
  property string _logoName: ""
  property string _probedLogo: ""
  property int _logoRequest: 0

  XdgIcon {
    id: logoIcon
    name: root._logoName
  }

  readonly property string displayName: {
    // Explicit override
    if (envRealName && envRealName.length > 0) {
      return envRealName;
    }

    // Name from getent
    if (realName && realName.length > 0) {
      return realName;
    }

    // Fallback: $USER as-is (login names are case-sensitive on some systems)
    if (username && username.length > 0) {
      return username;
    }

    // Last resort: placeholder
    return "User";
  }

  function init() {
    Logger.i("HostService", "Service started");
  }

  function resolveLogo(name) {
    const request = ++_logoRequest;
    _probedLogo = "";
    _logoName = (name || "").trim();

    // Manual filesystem probe for hicolor/pixmaps paths (faster than icon theme walk)
    const paths = HostLogo.candidates(_logoName);
    if (paths.length === 0)
      return;
    OwnedProcess.run(root, HostLogo.probeCommand(paths), null, function (result) {
      if (request === root._logoRequest)
        root._finishProbe(HostLogo.probedPath(result, paths));
    });
  }

  function _finishProbe(path) {
    _probedLogo = path ? PortalPaths.pathToUri(path).uri : "";
    if (osLogo)
      Logger.d("HostService", "Found", osLogo);
    else
      Logger.w("HostService", "No distro logo found");
  }

  // Read /etc/os-release and trigger resolution
  FileView {
    id: osInfo
    path: "/etc/os-release"
    onLoaded: {
      try {
        const lines = text().split("\n");
        const val = k => {
          const l = lines.find(x => x.startsWith(k + "="));
          return l ? l.split("=")[1].replace(/"/g, "") : "";
        };
        root.osPretty = val("PRETTY_NAME") || val("NAME");
        Logger.i("HostService", "Detected", root.osPretty);

        const osId = (val("ID") || "").toLowerCase();
        root.isNixOS = osId === "nixos" || (root.osPretty || "").toLowerCase().includes("nixos");
        const logoName = val("LOGO");
        Logger.i("HostService", "Looking for logo icon:", logoName);
        if (logoName) {
          resolveLogo(logoName);
        }
        root.isReady = true;
      } catch (e) {
        Logger.w("HostService", "failed to read os-release", e);
      }
    }
  }

  // Resolve GECOS real name once on startup
  Process {
    id: realNameProcess
    command: ["sh", "-c", "getent passwd \"$USER\" | cut -d: -f5 | cut -d, -f1"]
    running: true

    stdout: StdioCollector {
      onStreamFinished: {
        const name = String(text || "").trim();
        if (name.length > 0) {
          root.realName = name;
          Logger.i("HostService", "resolved real name", name);
        }
      }
    }
    stderr: StdioCollector {}
  }

  // Resolve hostname from distro-specific locations.
  // Prefer /etc/hostname, fallback to Gentoo's /etc/conf.d/hostname.
  Process {
    id: hostNameProcess
    command: ["sh", "-c",
      "if [ -r /etc/hostname ]; then sed -n '1p' /etc/hostname; exit 0; fi; if [ -r /etc/conf.d/hostname ]; then v=$(sed -n -E 's/^[[:space:]]*[Hh][Oo][Ss][Tt][Nn][Aa][Mm][Ee][[:space:]]*=[[:space:]]*//p' /etc/conf.d/hostname | sed -n '1p'); v=$(printf '%s' \"$v\" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//; s/^\"//; s/\"$//; s/^\x27//; s/\x27$//'); printf '%s\n' \"$v\"; exit 0; fi; exit 0"]
    running: true

    stdout: StdioCollector {
      onStreamFinished: {
        const name = String(text || "").trim();
        if (name.length > 0) {
          root.hostName = name;
          Logger.i("HostService", "resolved hostname", name);
        }
      }
    }
    stderr: StdioCollector {}
  }
}
