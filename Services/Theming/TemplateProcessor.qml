pragma Singleton
import ImvQml

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/CommandGroup.js" as CommandGroup
import "../../Helpers/ImageBytes.js" as ImageBytes
import "../../Helpers/PortalPaths.js" as PortalPaths

import qs.Commons
import qs.Services.System
import qs.Services.Theming
import qs.Services.UI

Singleton {
  id: root

  // Emitted when a generation has made its colors, also if an app could not take them over
  signal colorsGenerated
  // Emitted once for each generation: it is done, failed, or was replaced. Nothing of it runs any more.
  signal generationEnded(int generation)

  readonly property string dynamicConfigPath: Settings.cacheDir + "theming.dynamic.toml"
  readonly property string templateProcessorScript: Quickshell.shellDir + "/Scripts/python/src/theming/template-processor.py"

  // Exit code of template-processor.py: the colors were made, but a template or hook failed
  readonly property int appsFailedCode: 4
  readonly property string generatorCommand: `python3 "${templateProcessorScript}" --hook-receipts '${(Settings.cacheDir + "theming.hook-receipts.json").replace(/'/g, "'\\''")}'`
  // A failed app theme must not keep the user's own templates from running, but the
  // script still ends with that failure. Without colors there is nothing to go on with.
  readonly property string keepFailureFunction: `status=0\nkeep_failure() { [ "$1" = ${appsFailedCode} ] || exit "$1"; status=$1; }\n`

  // Debounce state for wallpaper processing
  property var pendingWallpaperRequest: null
  property var pendingPredefinedRequest: null
  // The last request, whoever made it, with wallpaperPath or schemeData as given
  property var _lastRequest: null
  property var _sampling: null
  property int _sampleTicket: 0
  property string _samplePayload: ""
  // Every request is a generation with its own number. A new one replaces the one
  // before it, at whatever stage that is. Only the current one, if any, may publish.
  property int _lastGeneration: 0
  property int _generation: 0
  // The generation in the generator process. It stays here until nothing of it is left.
  property int _running: 0
  // The current generation takes its colors from a wallpaper.
  property bool _wallpaperGeneration: false
  // Editor themes in the last built configuration, null while they are not wanted
  property var _editorThemes: null

  readonly property var schemeTypes: [
    {
      "key": "tonal-spot",
      "name": "M3-Tonal Spot" // Do not translate
    },
    {
      "key": "content",
      "name": "M3-Content" // Do not translate
    },
    {
      "key": "fruit-salad",
      "name": "M3-Fruit Salad" // Do not translate
    },
    {
      "key": "rainbow",
      "name": "M3-Rainbow" // Do not translate
    },
    {
      "key": "monochrome",
      "name": "M3-Monochrome" // Do not translate
    },
    {
      "key": "vibrant",
      "name": I18n.tr("common.vibrant")
    },
    {
      "key": "faithful",
      "name": I18n.tr("common.faithful")
    },
    {
      "key": "dysfunctional",
      "name": I18n.tr("common.dysfunctional")
    },
    {
      "key": "muted",
      "name": I18n.tr("common.color-muted")
    },
  ]

  // Check if a template is enabled in the activeTemplates array
  function isTemplateEnabled(templateId) {
    const activeTemplates = Settings.data.templates.activeTemplates;
    if (!activeTemplates)
      return false;
    for (let i = 0; i < activeTemplates.length; i++) {
      if (activeTemplates[i].id === templateId && activeTemplates[i].enabled) {
        return true;
      }
    }
    return false;
  }

  function escapeTomlString(value) {
    if (!value)
      return "";
    return value.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
  }

  /**
  * Process wallpaper colors using internal themer
  * Dual-path architecture (wallpaper generation)
  * Uses debouncing to prevent spawning multiple processes when spamming wallpaper changes
  * Returns the number of the generation
  */
  function processWallpaperColors(wallpaperPath, mode) {
    Logger.d("TemplateProcessor", `processWallpaperColors called: path=${wallpaperPath}, mode=${mode}`);
    const request = {
      wallpaperPath: wallpaperPath,
      mode: mode
    };
    if (!isSameRequest(pendingWallpaperRequest, request))
      beginGeneration(true);
    pendingWallpaperRequest = request;
    _lastRequest = request;
    debounceTimer.restart();
    refreshEditorThemes();
    return _generation;
  }

  // One change can ask for the same thing twice, for instance dark mode, which also
  // selects another wallpaper. While it has not started, that is one generation.
  function isSameRequest(waiting, request) {
    return waiting !== null && JSON.stringify(waiting) === JSON.stringify(request);
  }

  function beginGeneration(fromWallpaper) {
    retireGeneration();
    _wallpaperGeneration = fromWallpaper;
    _generation = ++_lastGeneration;
  }

  // Take the current generation's right to publish and stop its work.
  function retireGeneration() {
    const generation = _generation;
    if (generation === 0)
      return;
    _generation = 0;
    retireSample();
    pendingWallpaperRequest = null;
    pendingPredefinedRequest = null;
    debounceTimer.stop();
    if (generation === _running) {
      generateProcess.running = false;
      // A start that Quickshell had not carried out yet ends without a signal.
      if (!generateProcess.running)
        settleGenerator(-1, "");
    } else {
      // Later, so that listeners see the other settings changed along with this one.
      Qt.callLater(() => root.generationEnded(generation));
    }
  }

  // Whether something of this generation is still to come.
  function isUnderway(generation) {
    return generation > 0 && (generation === _generation || generation === _running);
  }

  // The current generation ends without a generator.
  function endGeneration() {
    const generation = _generation;
    _generation = 0;
    generationEnded(generation);
  }

  function startGenerator(script, sample) {
    _samplePayload = sample;
    _running = _generation;
    // What a hook leaves running on purpose, such as a restarted notification daemon, stays.
    generateProcess.command = CommandGroup.command(Quickshell.shellDir, sample ? "relay" : "leave", ["sh", "-c", script]);
    generateProcess.running = true;
  }

  // The generator and all it started are gone, or it could not start.
  function settleGenerator(exitCode, errors) {
    const generation = _running;
    if (generation === 0)
      return;
    _running = 0;
    _samplePayload = "";
    const current = generation === _generation;
    if (current) {
      _generation = 0;
      reportFailure(exitCode, errors);
    }
    generationEnded(generation);
    if (current && madeColors(exitCode))
      colorsGenerated();
    if (!debounceTimer.running)
      executePendingRequest();
  }

  function executeWallpaperColors(wallpaperPath, mode) {
    Logger.d("TemplateProcessor", `executeWallpaperColors: path=${wallpaperPath}, mode=${mode}`);
    const content = buildThemeConfig();
    const source = wallpaperPath.startsWith("/") ? PortalPaths.pathToUri(wallpaperPath).uri : wallpaperPath;
    if (!source) {
      Logger.w("TemplateProcessor", "Invalid wallpaper source");
      endGeneration();
      return;
    }
    _sampling = {
      source: source,
      content: content,
      wallpaper: wallpaperPath,
      mode: mode
    };
    admitSample();
  }

  function retireSample() {
    sampleBackoff.stop();
    const previous = _sampleTicket;
    _sampleTicket = 0;
    _sampling = null;
    if (previous > 0)
      sampler.cancel(previous);
  }

  // Without wallpaper colors, nothing sampled or generated from a wallpaper may
  // reach the shell.
  function retireWallpaperWork() {
    if (_wallpaperGeneration)
      retireGeneration();
  }

  Connections {
    target: Settings.data.colorSchemes
    function onUseWallpaperColorsChanged() {
      if (!Settings.data.colorSchemes.useWallpaperColors)
        root.retireWallpaperWork();
    }
  }

  // The shell's palette from one line of generator output, null for other output.
  function shellColorsFrom(line) {
    if (!line.startsWith('{"shellColors":'))
      return null;
    try {
      return JSON.parse(line).shellColors;
    } catch (error) {
      Logger.w("TemplateProcessor", "Unreadable wallpaper colors:", error);
      return null;
    }
  }

  function publishWallpaperColors(line) {
    const colors = shellColorsFrom(line);
    if (!colors || _running === 0 || _running !== _generation)
      return;
    if (!ColorSchemeService.writeWallpaperColors(colors)) {
      const error = "Could not save " + ColorSchemeService.colorsJsonFilePath;
      Logger.w("TemplateProcessor", error);
      ToastService.showWarning(I18n.tr("toast.theming-processor-failed.title"), error);
    }
    // The generator holds the app templates until this answer.
    generateProcess.write("saved\n");
  }

  function admitSample() {
    if (!_sampling)
      return;
    // Use the same sample for built-in and user templates. Video sources
    // select the same fraction as wallpaper previews; stills ignore it.
    const ticket = sampler.sample(_sampling.source, 112, 112, 0.1);
    if (ticket === -2) {
      sampleBackoff.restart();
    } else if (ticket > 0) {
      _sampleTicket = ticket;
    } else {
      retireSample();
      Logger.w("TemplateProcessor", "Wallpaper sample admission failed:", ticket);
      endGeneration();
    }
  }

  ImvImageJob {
    id: sampler
    onFinished: (ticket, result) => {
      if (ticket !== root._sampleTicket || !root._sampling)
        return;
      const request = root._sampling;
      root._sampling = null;
      root._sampleTicket = 0;
      if (result.code || !result.rgba) {
        Logger.w("TemplateProcessor", "Wallpaper sample failed:", result.stage, result.code);
        root.endGeneration();
        return;
      }
      const sample = JSON.stringify({
                                      width: result.width,
                                      height: result.height,
                                      rgba: ImageBytes.base64(result.rgba)
                                    });
      root.startGenerator(root.buildGenerationScript(request.content, request.wallpaper, request.mode), sample);
    }
  }

  Timer {
    id: sampleBackoff
    interval: 50
    onTriggered: root.admitSample()
  }

  readonly property string schemeJsonPath: Settings.cacheDir + "predefined-scheme.json"
  readonly property string predefinedConfigPath: Settings.cacheDir + "theming.predefined.toml"

  /**
  * Process predefined color scheme using Python template processor
  * Uses --scheme flag to expand 14-color scheme to full 48-color palette
  * Uses debouncing to prevent spawning multiple processes when spamming scheme changes
  * Returns the number of the generation
  */
  function processPredefinedScheme(schemeData, mode, wallpaperPath) {
    const request = {
      schemeData: schemeData,
      mode: mode,
      wallpaperPath: wallpaperPath || ""
    };
    if (!isSameRequest(pendingPredefinedRequest, request))
      beginGeneration(false);
    pendingPredefinedRequest = request;
    _lastRequest = request;
    debounceTimer.restart();
    refreshEditorThemes();
    return _generation;
  }

  // Extensions come and go while the shell runs, so look whenever a theme is applied.
  function refreshEditorThemes() {
    if (isTemplateEnabled("code"))
      TemplateRegistry.findEditorThemes();
  }

  function editorThemePaths() {
    return TemplateRegistry.codeClients.reduce((paths, client) => paths.concat(TemplateRegistry.resolvedCodeClientPaths(client.name)), []);
  }

  // A queued request will build its configuration from the new paths anyway.
  function checkEditorThemes() {
    if (!_editorThemes || pendingWallpaperRequest || pendingPredefinedRequest)
      return;
    if (editorThemePaths().some(path => !_editorThemes.includes(path)))
      repeatLastRequest();
  }

  // Theme everything again from the same source. A plugin may have chosen another
  // picture than the shell's wallpaper, so the caller's own request is repeated.
  function repeatLastRequest() {
    const request = _lastRequest;
    if (!request)
      return;
    if (request.schemeData)
      processPredefinedScheme(request.schemeData, request.mode, request.wallpaperPath);
    else if (Settings.data.colorSchemes.useWallpaperColors)
      processWallpaperColors(request.wallpaperPath, request.mode);
  }

  Connections {
    target: TemplateRegistry
    function onEditorThemesFound() {
      root.checkEditorThemes();
    }
  }

  function executePredefinedScheme(schemeData, mode, wallpaperPath) {
    // 1. Build TOML config for application templates (including terminals)
    const tomlContent = buildPredefinedTemplateConfig(mode);
    if (!tomlContent && !Settings.data.templates.enableUserTheming) {
      Logger.d("TemplateProcessor", "No application templates enabled for predefined scheme");
      endGeneration();
      return;
    }

    // 3. Build script to write files and run Python
    const schemeJsonPathEsc = schemeJsonPath.replace(/'/g, "'\\''");

    let script = keepFailureFunction;

    // Write scheme JSON (needed by both built-in and user templates)
    const schemeDelimiter = "SCHEME_JSON_EOF_" + Math.random().toString(36).substr(2, 9);
    script += `cat > '${schemeJsonPathEsc}' << '${schemeDelimiter}'\n`;
    script += JSON.stringify(schemeData, null, 2) + "\n";
    script += `${schemeDelimiter}\n`;

    // Run built-in template processor only if there are templates configured
    if (tomlContent) {
      const configPathEsc = predefinedConfigPath.replace(/'/g, "'\\''");
      const tomlDelimiter = "TOML_CONFIG_EOF_" + Math.random().toString(36).substr(2, 9);

      // Write TOML config
      script += `cat > '${configPathEsc}' << '${tomlDelimiter}'\n`;
      script += tomlContent + "\n";
      script += `${tomlDelimiter}\n`;

      // Run Python template processor with --scheme flag
      // Don't pass --mode so templates get both dark and light colors (e.g., zed.json needs both)
      // Pass --default-mode so "default" in templates resolves to the current theme mode
      // Pass wallpaper as positional arg so image_path is available in templates (no extraction occurs when --scheme is used)
      const wpArg = wallpaperPath ? `'${wallpaperPath.replace(/'/g, "'\\''")}'` : "";
      script += `${generatorCommand} ${wpArg} --scheme '${schemeJsonPathEsc}' --config '${configPathEsc}' --default-mode ${mode} || keep_failure $?\n`;
    }

    // Add user templates if enabled
    script += buildUserTemplateCommandForPredefined(schemeData, mode, wallpaperPath);
    script += "\nexit $status\n";

    startGenerator(script, "");
  }

  /**
  * Build TOML config for predefined scheme templates (excludes terminal themes)
  */
  function buildPredefinedTemplateConfig(mode) {
    var lines = [];
    const homeDir = Quickshell.env("HOME");

    // Add terminal templates
    TemplateRegistry.terminals.forEach(terminal => {
      if (isTemplateEnabled(terminal.id)) {
        lines.push(`\n[templates.${terminal.id}]`);
        lines.push(`input_path = "${Quickshell.shellDir}/Assets/Templates/${terminal.predefinedTemplatePath}"`);
        const outputPath = terminal.outputPath.replace("~", homeDir);
        lines.push(`output_path = "${outputPath}"`);
        const postHookEsc = escapeTomlString(terminal.postHook);
        lines.push(`post_hook = "${postHookEsc}"`);
      }
    });

    addApplicationTheming(lines, mode);

    if (lines.length > 0) {
      return ["[config]"].concat(lines).join("\n") + "\n";
    }
    return "";
  }

  // ================================================================================
  // WALLPAPER-BASED GENERATION
  // ================================================================================
  function buildThemeConfig() {
    var lines = [];
    var mode = Settings.data.colorSchemes.darkMode ? "dark" : "light";

    if (Settings.data.colorSchemes.useWallpaperColors) {
      addWallpaperTheming(lines, mode);
    }

    addApplicationTheming(lines, mode);

    if (lines.length > 0) {
      return ["[config]"].concat(lines).join("\n") + "\n";
    }
    return "";
  }

  function addWallpaperTheming(lines, mode) {
    const homeDir = Quickshell.env("HOME");
    // Terminal templates
    TemplateRegistry.terminals.forEach(terminal => {
      if (isTemplateEnabled(terminal.id)) {
        lines.push(`\n[templates.${terminal.id}]`);
        lines.push(`input_path = "${Quickshell.shellDir}/Assets/Templates/${terminal.templatePath}"`);
        const outputPath = terminal.outputPath.replace("~", homeDir);
        lines.push(`output_path = "${outputPath}"`);
        const postHookEsc = escapeTomlString(terminal.postHook);
        lines.push(`post_hook = "${postHookEsc}"`);
      }
    });
  }

  function addApplicationTheming(lines, mode) {
    const homeDir = Quickshell.env("HOME");
    TemplateRegistry.applications.forEach(app => {
      if (app.id === "discord") {
        // Handle Discord clients specially - multiple CSS themes
        if (isTemplateEnabled("discord")) {
          const inputs = Array.isArray(app.input) ? app.input : [app.input];
          inputs.forEach((inputFile, idx) => {
            // Derive theme suffix from input filename: discord-midnight.css → midnight
            const themeSuffix = inputFile.replace(/^discord-/, "").replace(/\.css$/, "");
            app.clients.forEach(client => {
              if (isDiscordClientEnabled(client.name)) {
                lines.push(`\n[templates.discord_${themeSuffix}_${client.name}]`);
                lines.push(`input_path = "${Quickshell.shellDir}/Assets/Templates/${inputFile}"`);
                // First input uses legacy name for backward compatibility
                const outputFile = idx === 0 ? "noctalia.theme.css" : `noctalia-${themeSuffix}.theme.css`;
                const outputPath = client.path.replace("~", homeDir) + `/themes/${outputFile}`;
                lines.push(`output_path = "${outputPath}"`);
              }
            });
          });
        }
      } else if (app.id === "code") {
        // Handle Code clients specially
        _editorThemes = isTemplateEnabled("code") ? editorThemePaths() : null;
        if (_editorThemes) {
          app.clients.forEach(client => {
            // Check if this specific client is detected
            var resolvedPaths = TemplateRegistry.resolvedCodeClientPaths(client.name);
            if (isCodeClientEnabled(client.name) && resolvedPaths.length > 0) {
              resolvedPaths.forEach((resolvedPath, pathIndex) => {
                var suffix = resolvedPaths.length > 1 ? `_${pathIndex}` : "";
                lines.push(`\n[templates.code_${client.name}${suffix}]`);
                lines.push(`input_path = "${Quickshell.shellDir}/Assets/Templates/${app.input}"`);
                lines.push(`output_path = "${resolvedPath}"`);
              });
            }
          });
        }
      } else if (app.id === "emacs") {
        if (isTemplateEnabled("emacs")) {
          ProgramCheckerService.availableEmacsClients.forEach(client => {
            lines.push(`\n[templates.emacs_${client.name}]`);
            lines.push(`input_path = "${Quickshell.shellDir}/Assets/Templates/${app.input}"`);
            const expandedPath = client.path.replace("~", homeDir) + "/themes/noctalia-theme.el";
            lines.push(`output_path = "${expandedPath}"`);
            if (app.postProcess) {
              const postHook = escapeTomlString(app.postProcess(mode));
              lines.push(`post_hook = "${postHook}"`);
            }
          });
        }
      } else {
        // Handle regular apps
        if (isTemplateEnabled(app.id)) {
          app.outputs.forEach((output, idx) => {
            lines.push(`\n[templates.${app.id}_${idx}]`);
            const inputFile = output.input || app.input;
            lines.push(`input_path = "${Quickshell.shellDir}/Assets/Templates/${inputFile}"`);
            const outputPath = expandHome(output.path, homeDir);
            lines.push(`output_path = "${outputPath}"`);
            if (app.postProcess && output.postProcess !== false) {
              const postHook = escapeTomlString(app.postProcess(mode));
              lines.push(`post_hook = "${postHook}"`);
            }
          });
        }
      }
    });
  }

  // A path that is already absolute may contain a "~" of its own.
  function expandHome(path, homeDir) {
    return path.startsWith("~/") ? homeDir + path.slice(1) : path;
  }

  function isDiscordClientEnabled(clientName) {
    // Check ProgramCheckerService to see if client is detected
    for (var i = 0; i < ProgramCheckerService.availableDiscordClients.length; i++) {
      if (ProgramCheckerService.availableDiscordClients[i].name === clientName) {
        return true;
      }
    }
    return false;
  }

  function isCodeClientEnabled(clientName) {
    // An installed theme extension implies the client, also when it came after startup
    return TemplateRegistry.resolvedCodeClientPaths(clientName).length > 0;
  }

  // Get scheme type, defaulting to tonal-spot if not a recognized value
  function getSchemeType() {
    const method = Settings.data.colorSchemes.generationMethod;
    const validKeys = root.schemeTypes.map(scheme => scheme.key);
    return validKeys.includes(method) ? method : "tonal-spot";
  }

  // What to tell the user about a generation, "" if it went well.
  function failureText(exitCode, output) {
    const lines = output.split("\n").map(line => line.trim()).filter(line => line);
    const errors = lines.filter(line => line.includes("Template error:"));
    if (errors.length > 0)
      return errors.slice(0, 3).join("\n") + (errors.length > 3 ? `\n... (+${errors.length - 3} more)` : "");
    if (exitCode === 0)
      return "";
    return lines.length > 0 ? lines[lines.length - 1] : `Theme generator ended with exit code ${exitCode}`;
  }

  function madeColors(exitCode) {
    return exitCode === 0 || exitCode === appsFailedCode;
  }

  function reportFailure(exitCode, output) {
    const failure = failureText(exitCode, output);
    if (!failure)
      return;
    Logger.w("TemplateProcessor", failure);
    ToastService.showWarningRequest({
                                      title: I18n.tr("toast.theming-processor-failed.title"),
                                      description: failure
                                    });
  }

  function buildGenerationScript(content, wallpaper, mode) {
    const pathEsc = dynamicConfigPath.replace(/'/g, "'\\''");
    const wpDelimiter = "WALLPAPER_PATH_EOF_" + Math.random().toString(36).substr(2, 9);

    // Use heredoc for wallpaper path to avoid all escaping issues
    let script = `set -e\n${keepFailureFunction}IFS= read -r ATMO_SAMPLE\nexec 3<&0\nNOCTALIA_WP_PATH=$(cat << '${wpDelimiter}'\n${wallpaper}\n${wpDelimiter}\n)\n`;

    // The shell's own colors are always generated; app templates only when configured
    let configArg = "";
    if (content) {
      const delimiter = "THEME_CONFIG_EOF_" + Math.random().toString(36).substr(2, 9);
      script += `cat > '${pathEsc}' << '${delimiter}'\n${content}\n${delimiter}\n`;
      configArg = `--config '${pathEsc}'`;
    }

    // Use template-processor.py (Python implementation)
    // Don't pass --mode so templates get both dark and light colors (e.g., zed.json needs both)
    // Pass --default-mode so "default" in templates resolves to the current theme mode
    // The shell's colors come back on stdout, because only the shell knows whether they still apply.
    // It answers on this script's stdin, kept as descriptor 3 because the sample takes the generator's own
    const schemeType = getSchemeType();
    script += `printf '%s\\n' "$ATMO_SAMPLE" | ${generatorCommand} --sample-stdin --scheme-type ${schemeType} --shell-colors "${Quickshell.shellDir}/Assets/Templates/noctalia.json" --shell-answer-fd 3 ${configArg} --default-mode ${mode} -- "$NOCTALIA_WP_PATH" || keep_failure $?\n`;

    script += buildUserTemplateCommand("$NOCTALIA_WP_PATH", mode);

    return script + "\nexit $status\n";
  }

  // ================================================================================
  // USER TEMPLATES, advanced usage
  // ================================================================================
  function buildUserTemplateCommand(input, mode) {
    if (!Settings.data.templates.enableUserTheming)
      return "";

    const userConfigPath = getUserConfigPath();
    let script = "\n# Execute user config if it exists\n";
    script += `if [ -f '${userConfigPath}' ]; then\n`;
    // If input is a shell variable (starts with $), use double quotes to allow expansion
    // Otherwise, use single quotes for safety with file paths
    const inputQuoted = input.startsWith("$") ? `"${input}"` : `'${input.replace(/'/g, "'\\''")}'`;

    const schemeType = getSchemeType();
    // Don't pass --mode so user templates get both dark and light colors
    // Pass --default-mode so "default" in templates resolves to the current theme mode
    script += `  printf '%s\\n' "$ATMO_SAMPLE" | ${generatorCommand} --sample-stdin --scheme-type ${schemeType} --config '${userConfigPath}' --default-mode ${mode} -- ${inputQuoted} || keep_failure $?\n`;
    script += "fi";

    return script;
  }

  function buildUserTemplateCommandForPredefined(schemeData, mode, wallpaperPath) {
    if (!Settings.data.templates.enableUserTheming)
      return "";

    const userConfigPath = getUserConfigPath();

    // Reuse the scheme JSON already written by processPredefinedScheme()
    const schemeJsonPathEsc = schemeJsonPath.replace(/'/g, "'\\''");
    const wpArg = wallpaperPath ? `'${wallpaperPath.replace(/'/g, "'\\''")}'` : "";

    let script = "\n# Execute user templates with predefined scheme colors\n";
    script += `if [ -f '${userConfigPath}' ]; then\n`;
    // Use --scheme flag with the already-written scheme JSON
    // Don't pass --mode so user templates get both dark and light colors
    // Pass --default-mode so "default" in templates resolves to the current theme mode
    // Pass wallpaper as positional arg so image_path is available in templates
    script += `  ${generatorCommand} ${wpArg} --scheme '${schemeJsonPathEsc}' --config '${userConfigPath}' --default-mode ${mode} || keep_failure $?\n`;
    script += "fi";

    return script;
  }

  function getUserConfigPath() {
    return (Settings.configDir + "user-templates.toml").replace(/'/g, "'\\''");
  }

  // ================================================================================
  // DEBOUNCE TIMER
  // ================================================================================
  function executePendingRequest() {
    Logger.d("TemplateProcessor", `executePendingRequest: hasWallpaper=${!!pendingWallpaperRequest}, hasPredefined=${!!pendingPredefinedRequest}`);
    if (pendingWallpaperRequest) {
      const req = pendingWallpaperRequest;
      pendingWallpaperRequest = null;
      executeWallpaperColors(req.wallpaperPath, req.mode);
    } else if (pendingPredefinedRequest) {
      const req = pendingPredefinedRequest;
      pendingPredefinedRequest = null;
      executePredefinedScheme(req.schemeData, req.mode, req.wallpaperPath);
    } else {
      Logger.d("TemplateProcessor", "executePendingRequest: no pending request");
    }
  }

  Timer {
    id: debounceTimer
    interval: 150
    repeat: false
    onTriggered: {
      Logger.d("TemplateProcessor", `debounceTimer fired: running=${root._running}`);
      // A replaced generation that is still ending starts the next one when it is gone.
      if (root._running === 0)
        root.executePendingRequest();
    }
  }

  // ================================================================================
  // PROCESSES
  // ================================================================================
  // Its open stdin is the generation's permission to go on; see command-group.py.
  Process {
    id: generateProcess
    workingDirectory: Quickshell.shellDir
    running: false
    stdinEnabled: true
    onStarted: {
      if (root._samplePayload) {
        write(root._samplePayload + "\n");
        root._samplePayload = "";
      }
    }

    onExited: exitCode => root.settleGenerator(exitCode, generatorErrors.text)
    // Quickshell reports a failed start only here, without exited.
    onRunningChanged: {
      if (!running)
        root.settleGenerator(-1, "Could not start the theme generator");
    }

    stdout: SplitParser {
      onRead: line => root.publishWallpaperColors(line)
    }

    stderr: StdioCollector {
      id: generatorErrors
    }
  }
}
