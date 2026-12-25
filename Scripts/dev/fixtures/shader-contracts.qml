import QtQuick
import Quickshell
import qs.Commons
import qs.Widgets
import qs.Widgets.AudioSpectrum

// Renders the compiled shaders through their real consumers. The first sheet uses
// half-transparent colors and inherited opacity, the second only opaque input.
ShellRoot {
  id: root
  readonly property string output: Quickshell.env("SHADER_OUTPUT")
  readonly property list<real> level: [50, 50, 50, 50, 50, 50, 50, 50]
  readonly property list<real> top: [100, 100, 100, 100, 100, 100, 100, 100]
  readonly property list<real> wave: [0.5, 0.5, 0.5, 0.5, 0.5, 0.5]
  readonly property list<real> silence: [0, 0, 0, 0, 0, 0]

  SettingsBootstrap {}

  component Picker: ShaderEffect {
    required property int mode
    property vector4d params: Qt.vector4d(1, 0.25, mode, 0)
    width: 64
    height: 64
    fragmentShader: Qt.resolvedUrl(Quickshell.shellDir + "/Shaders/qsb/color_picker.frag.qsb")
  }

  component Weather: ShaderEffect {
    id: weather
    required property string shader
    property color tint: "black"
    property var source: ShaderEffectSource {
      sourceItem: Rectangle {
        width: 64
        height: 64
        color: weather.tint
      }
    }
    property real time: 0
    property real itemWidth: 64
    property real itemHeight: 64
    property color bgColor: "black"
    property real cornerRadius: 0
    width: 64
    height: 64
    fragmentShader: Qt.resolvedUrl(Quickshell.shellDir + "/Shaders/qsb/" + shader + ".frag.qsb")
  }

  component Graph: NGraph {
    width: 64
    height: 64
    updateInterval: 1
    strokeWidth: 12
    fill: false
  }

  component Wave: NWaveSpectrum {
    width: 64
    height: 64
    values: root.wave
  }

  // Tile order is shared with TILES in shader-contracts-regression.py.
  component Sheet: Grid {
    id: sheet
    required property real alpha
    required property real dim
    readonly property color red: Qt.rgba(1, 0, 0, alpha)
    readonly property color green: Qt.rgba(0, 1, 0, alpha)
    columns: 6

    Repeater {
      model: 6
      Picker {
        required property int index
        mode: index
        opacity: sheet.dim
      }
    }
    Picker {
      mode: 0
    }
    Weather {
      shader: "weather_rain"
      tint: sheet.red
    }
    Weather {
      shader: "weather_rain"
      tint: sheet.red
      opacity: sheet.dim
    }
    Weather {
      shader: "weather_sun"
    }
    Graph {
      values: root.level
      color: sheet.red
    }
    Graph {
      values2: root.level
      color2: sheet.green
      opacity: sheet.dim
    }
    Graph {
      values: root.level
      color: sheet.red
      aaWidth: 0
    }
    Graph {
      values: root.top
      color: sheet.red
      strokeWidth: 1
      fill: true
      fillOpacity: 1
    }
    Wave {
      fillColor: sheet.green
    }
    Wave {
      fillColor: sheet.green
      opacity: sheet.dim
      mirrored: false
    }
    Wave {
      fillColor: sheet.green
      vertical: true
    }
    Wave {
      fillColor: sheet.green
      values: root.silence
    }
  }

  function save(sheet: Item, name: string, next: var): void {
    sheet.grabToImage(result => {
      if (!result.saveToFile(root.output + "/" + name + ".png"))
        Qt.exit(2);
      next();
    }, Qt.size(sheet.width, sheet.height));
  }

  FloatingWindow {
    implicitWidth: 400
    implicitHeight: 420
    color: "transparent"

    Column {
      Sheet {
        id: translucent
        alpha: 0.5
        dim: 0.5
      }
      Sheet {
        id: opaque
        alpha: 1
        dim: 1
      }
    }

    // Wait for the data textures and the graphs' first scroll to settle.
    Timer {
      interval: 500
      running: Settings.isLoaded
      onTriggered: root.save(translucent, "translucent", () => root.save(opaque, "opaque", () => {
        console.log("SHADERS|" + translucent.GraphicsInfo.api);
        Qt.exit(0);
      }))
    }
  }
}
