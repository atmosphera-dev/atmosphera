pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import "../../../../../Helpers/ViewportRows.js" as ViewportRows
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

ColumnLayout {
  id: root

  property var feedback: null
  // The Flickable this page scrolls in, null while it isn't known yet. Only the
  // rows near its visible part are built; left undefined, all of them are.
  property var viewport: undefined
  spacing: Style.marginL
  Layout.fillWidth: true

  property string pluginSearchText: ""
  property string selectedTag: ""

  // Pseudo tags for filtering
  readonly property var pseudoTags: ["official", "downloaded", "notDownloaded"]

  readonly property var availableTags: {
    var tags = {};
    var plugins = Service.availablePlugins || [];
    for (var i = 0; i < plugins.length; i++) {
      var pluginTags = plugins[i].tags || [];
      for (var j = 0; j < pluginTags.length; j++) {
        tags[pluginTags[j]] = true;
      }
    }
    return Object.keys(tags).sort();
  }

  readonly property var shownPlugins: {
    var all = Service.availablePlugins || [];
    var filtered = [];

    // Apply filter based on selectedTag
    for (var i = 0; i < all.length; i++) {
      var plugin = all[i];
      var downloaded = plugin.downloaded || false;
      var pluginTags = plugin.tags || [];

      if (root.selectedTag === "") {
        // "All" - no filter
        filtered.push(plugin);
      } else if (root.selectedTag === "official") {
        // Official (team-maintained) pseudo tag
        if (plugin.official === true)
          filtered.push(plugin);
      } else if (root.selectedTag === "downloaded") {
        // Downloaded pseudo tag
        if (downloaded)
          filtered.push(plugin);
      } else if (root.selectedTag === "notDownloaded") {
        // Not Downloaded pseudo tag
        if (!downloaded)
          filtered.push(plugin);
      } else {
        // Actual category tag
        if (pluginTags.indexOf(root.selectedTag) >= 0) {
          filtered.push(plugin);
        }
      }
    }

    // Then apply fuzzy search if there's search text
    var query = root.pluginSearchText.trim();
    if (query !== "") {
      var results = FuzzySort.go(query, filtered, {
                                   "keys": ["name", "description"],
                                   "limit": 50
                                 });
      filtered = [];
      for (var j = 0; j < results.length; j++) {
        filtered.push(results[j].obj);
      }
    } else {
      // Sort by lastUpdated (most recent first) when not searching
      filtered.sort(function (a, b) {
        var dateA = a.lastUpdated ? new Date(a.lastUpdated).getTime() : 0;
        var dateB = b.lastUpdated ? new Date(b.lastUpdated).getTime() : 0;
        return dateB - dateA;
      });
    }

    // Move hello-world plugin to the end
    var helloWorldIndex = -1;
    for (var h = 0; h < filtered.length; h++) {
      if (filtered[h].id === "hello-world") {
        helloWorldIndex = h;
        break;
      }
    }
    if (helloWorldIndex >= 0) {
      var helloWorld = filtered.splice(helloWorldIndex, 1)[0];
      filtered.push(helloWorld);
    }

    return filtered;
  }

  readonly property var rowHeights: {
    const heights = [plainRow.implicitHeight, shortRow.implicitHeight, longRow.implicitHeight];
    return descriptionLines.map(lines => heights[lines]);
  }

  // How many lines each description takes. Not a binding: it reads what it sets.
  property var descriptionLines: []
  onShownPluginsChanged: measureDescriptions()
  Component.onCompleted: measureDescriptions()

  function measureDescriptions() {
    descriptionLines = shownPlugins.map(function (plugin) {
      measure.text = plugin.description;
      return plugin.description === "" ? 0 : measure.lineCount;
    });
  }

  readonly property var rowsInView: {
    if (viewport === undefined)
      return {
        first: 0,
        last: shownPlugins.length - 1
      };
    if (!visible || !viewport)
      return {
        first: 0,
        last: -1
      };
    const top = viewport.contentY - ViewportRows.offsetWithin(pluginRows, viewport.contentItem);
    const spare = viewport.height / 2;
    return ViewportRows.inView(rowHeights, pluginRows.spacing, top - spare, top + viewport.height + spare);
  }
  readonly property int firstRow: rowsInView.first
  readonly property int lastRow: rowsInView.last

  // Tag filter chips in collapsible
  NTagFilter {
    tags: root.pseudoTags.concat(root.availableTags)
    selectedTag: root.selectedTag
    onSelectedTagChanged: root.selectedTag = selectedTag
    label: I18n.tr("panels.plugins.filter-tags-label")
    description: I18n.tr("panels.plugins.filter-tags-description")
    expanded: true

    formatTag: function (tag) {
      if (tag === "")
        return I18n.tr("launcher.categories.all");
      if (tag === "official")
        return I18n.tr("common.official");
      if (tag === "downloaded")
        return I18n.tr("panels.plugins.filter-downloaded");
      if (tag === "notDownloaded")
        return I18n.tr("panels.plugins.filter-not-downloaded");
      return tag;
    }
  }

  // Search input with refresh button
  RowLayout {
    Layout.fillWidth: true
    spacing: Style.marginM

    NTextInput {
      placeholderText: I18n.tr("placeholders.search")
      inputIconName: "search"
      text: root.pluginSearchText
      onTextChanged: root.pluginSearchText = text
      Layout.fillWidth: true
    }

    AtmoIconButton {
      tooltipApi: root.feedback
      icon: Icon.refresh
      tooltipText: I18n.tr("panels.plugins.refresh-tooltip")
      baseSize: Style.baseWidgetSize * 0.9
      onClicked: {
        // The service fetches the catalog and checks for updates in one batch.
        Service.checkForUpdates();
        root.feedback?.showToast(root, {
                                   kind: "notice",
                                   title: I18n.tr("panels.plugins.title"),
                                   description: I18n.tr("panels.plugins.refresh-refreshing")
                                 });
      }
    }
  }

  NText {
    Layout.fillWidth: true
    wrapMode: Text.WordWrap
    text: I18n.tr("panels.plugins.install-trust-warning")
  }

  // Available plugins list
  ColumnLayout {
    id: pluginRows
    visible: root.shownPlugins.length > 0
    spacing: Style.marginM
    Layout.fillWidth: true
    Layout.leftMargin: Style.borderS
    Layout.rightMargin: Style.borderS

    Repeater {
      model: root.shownPlugins

      delegate: Loader {
        id: slot
        required property var modelData
        required property int index

        Layout.fillWidth: true
        Layout.preferredHeight: item ? implicitHeight : root.rowHeights[index] ?? 0
        active: index >= root.firstRow && index <= root.lastRow
        sourceComponent: AvailablePluginRow {
          plugin: slot.modelData
          tooltipApi: root.feedback
          installing: Service.installingPlugins[slot.modelData.key] === true
          requirement: root.requirementText(slot.modelData)
          onInstallRequested: root.installPlugin(slot.modelData)
        }
      }
    }
  }

  NLabel {
    visible: root.shownPlugins.length === 0
    label: I18n.tr("panels.plugins.available-no-plugins-label")
    description: I18n.tr("panels.plugins.available-no-plugins-description")
    Layout.fillWidth: true
  }

  // Never shown: a row without a description, and with one and two lines of it.
  // They tell how tall the rows are that haven't been built.
  component SampleRow: AvailablePluginRow {
    property string description: ""
    plugin: ({
               name: "-",
               version: "-",
               author: "-",
               official: true,
               downloaded: false,
               description: description
             })
  }

  Item {
    visible: false

    SampleRow {
      id: plainRow
      width: pluginRows.width
    }
    SampleRow {
      id: shortRow
      width: pluginRows.width
      description: "-"
    }
    SampleRow {
      id: longRow
      width: pluginRows.width
      description: "-\n-"
    }
    AvailablePluginRow.Description {
      id: measure
      width: shortRow.descriptionWidth
      onWidthChanged: root.measureDescriptions()
      onFontChanged: root.measureDescriptions()
    }
  }

  // Advice from the catalog, before anything is downloaded. The check during
  // the install stays the one that decides.
  function requirementText(plugin) {
    const missing = plugin.downloaded ? null : Service.missingRequirement(plugin);
    if (!missing)
      return "";
    return I18n.tr(missing.track === "noctalia" ? "panels.plugins.install-incompatible-noctalia" : "panels.plugins.install-incompatible", {
                     "plugin": plugin.name,
                     "version": missing.requiredVersion
                   });
  }

  function installPlugin(pluginMetadata) {
    root.feedback?.showToast(root, {
                               kind: "notice",
                               title: I18n.tr("panels.plugins.title"),
                               description: I18n.tr("panels.plugins.installing", {
                                                      "plugin": pluginMetadata.name
                                                    })
                             });

    Service.installPlugin(pluginMetadata, false, function (success, error, registeredKey) {
      if (success) {
        root.feedback?.showToast(root, {
                                   kind: "notice",
                                   title: I18n.tr("panels.plugins.title"),
                                   description: I18n.tr("panels.plugins.install-success", {
                                                          "plugin": pluginMetadata.name
                                                        })
                                 });
        // Auto-enable the plugin after installation (use registered key which may be composite)
        Service.enablePlugin(registeredKey);
      }
    });
  }
}
