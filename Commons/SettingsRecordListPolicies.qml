import ConfigQml 1.0
import QtQml

// Immutable declarations. Registry metadata is supplied to the worker separately.
QtObject {
  property list<ConfigRecordListPolicy> policies: [
    SettingsBarWidgetPolicy {
      policyId: "bar-left"
      path: ["bar", "widgets", "left"]
    },
    SettingsBarWidgetPolicy {
      policyId: "bar-center"
      path: ["bar", "widgets", "center"]
    },
    SettingsBarWidgetPolicy {
      policyId: "bar-right"
      path: ["bar", "widgets", "right"]
    },
    ConfigRecordListPolicy {
      policyId: "shortcuts-left"
      path: ["controlCenter", "shortcuts", "left"]
      keyField: "id"
      pruneUnknown: true
    },
    ConfigRecordListPolicy {
      policyId: "shortcuts-right"
      path: ["controlCenter", "shortcuts", "right"]
      keyField: "id"
      pruneUnknown: true
    },
    ConfigRecordListPolicy {
      policyId: "control-center-cards"
      path: ["controlCenter", "cards"]
      keyField: "id"
    },
    ConfigRecordListPolicy {
      policyId: "calendar-cards"
      path: ["calendar", "cards"]
      keyField: "id"
    },
    ConfigRecordListPolicy {
      policyId: "session-actions"
      path: ["sessionMenu", "powerOptions"]
      keyField: "action"
    },
    ConfigRecordListPolicy {
      policyId: "bar-screens"
      path: ["bar", "screenOverrides"]
      keyField: "name"
    },
    SettingsBarWidgetPolicy {
      policyId: "screen-left"
      path: ["bar", "screenOverrides"]
      listPath: [
        {
          each: true
        },
        {
          key: "widgets"
        },
        {
          key: "left"
        }
      ]
    },
    SettingsBarWidgetPolicy {
      policyId: "screen-center"
      path: ["bar", "screenOverrides"]
      listPath: [
        {
          each: true
        },
        {
          key: "widgets"
        },
        {
          key: "center"
        }
      ]
    },
    SettingsBarWidgetPolicy {
      policyId: "screen-right"
      path: ["bar", "screenOverrides"]
      listPath: [
        {
          each: true
        },
        {
          key: "widgets"
        },
        {
          key: "right"
        }
      ]
    },
    ConfigRecordListPolicy {
      policyId: "desktop-monitors"
      path: ["desktopWidgets", "monitorWidgets"]
      keyField: "name"
    },
    ConfigRecordListPolicy {
      policyId: "desktop-widgets"
      path: ["desktopWidgets", "monitorWidgets"]
      keyField: "id"
      listPath: [
        {
          each: true
        },
        {
          key: "widgets"
        }
      ]
      pruneUnknown: true
    }
  ]
}
