import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Helpers/WizardSteps.js" as WizardSteps
import qs.Commons

// Shared wizard chrome: breadcrumbs, model-driven step header, guaranteed
// scrollable step content, and Skip/Reset/Back/Continue footer.
//
// Steps are pure content components (ColumnLayout of controls) supplied via
// the steps model:
//   steps: [
//     { "icon": "device-desktop",          // breadcrumb + header icon
//       "label": "Dock",                   // breadcrumb + header title
//       "description": "...",              // optional header subtitle
//       "resetKey": "dock",                // optional — shows a reset button
//       "content": Component { ... } }     // the step's controls
//   ]
//
// Signals: finished() (primary button on the last step, and "Try again"), skipped().
//
// While controlsLocked is set, something runs that the steps have to wait for.
// retryAvailable says that it has failed: it can be tried again or skipped, and Back
// emits withdrawn() and gives the steps free. skipAvailable only allows the skip.
ColumnLayout {
  id: root
  property var tooltipApi: null

  property var steps: []
  property int currentStep: 0
  property bool showSkip: true
  property bool controlsLocked: false
  property bool retryAvailable: false
  property bool skipAvailable: false

  signal finished
  signal skipped
  signal withdrawn

  readonly property int totalSteps: steps.length
  readonly property var currentStepData: (currentStep >= 0 && currentStep < totalSteps) ? steps[currentStep] : ({})

  spacing: Style.marginL

  // -----------------------------------------------------
  // Breadcrumbs. The row takes the width it is given: where the names of all steps
  // don't fit, only the current step shows its name.
  Item {
    id: breadcrumbs
    Layout.fillWidth: true
    implicitHeight: stepRow.implicitHeight
    visible: root.totalSteps > 1

    readonly property bool allNames: {
      void stepRow.implicitWidth;
      const steps = Array.from({
                                 length: stepRepeater.count
                               }, (_, index) => stepRepeater.itemAt(index)).filter(step => step);
      return WizardSteps.namesFit(steps, steps.reduce((sum, step) => sum + step.rest, stepRow.spacing * (steps.length - 1)), width);
    }

    RowLayout {
      id: stepRow
      width: breadcrumbs.allNames ? implicitWidth : parent.width
      spacing: Style.marginS

      Repeater {
        id: stepRepeater
        model: root.steps

        delegate: RowLayout {
          id: step
          required property int index
          required property var modelData
          readonly property bool isCurrent: index === root.currentStep
          readonly property bool isLast: index === root.totalSteps - 1
          // What WizardSteps.namesFit() needs, whatever is shown now
          readonly property real regular: regularName.implicitWidth
          readonly property real bold: boldName.implicitWidth
          readonly property real rest: circle.width + spacing + (isLast ? 0 : spacing + connector.fullLength)
          spacing: Style.marginS
          // Shares the width evenly, whatever a step holds
          Layout.horizontalStretchFactor: 1

          Rectangle {
            id: circle
            width: 24
            height: 24
            radius: width / 2
            color: step.index <= root.currentStep ? AtmoColor.mPrimary : AtmoColor.mSurfaceVariant
            border.color: step.isCurrent ? AtmoColor.mPrimary : "transparent"
            border.width: step.isCurrent ? 2 : 0

            AtmoIcon {
              anchors.centerIn: parent
              icon: step.modelData.icon || ""
              pointSize: Style.fontSizeS
              color: step.index <= root.currentStep ? AtmoColor.mOnPrimary : AtmoColor.mOnSurfaceVariant
            }
          }

          NText {
            id: regularName
            visible: !step.isCurrent && breadcrumbs.allNames
            text: step.modelData.label || ""
            pointSize: Style.fontSizeS
            color: step.index <= root.currentStep ? AtmoColor.mPrimary : AtmoColor.mOnSurfaceVariant
            font.weight: Style.fontWeightRegular
          }

          NText {
            id: boldName
            visible: step.isCurrent
            text: regularName.text
            pointSize: regularName.pointSize
            color: AtmoColor.mPrimary
            font.weight: Style.fontWeightBold
            Layout.fillWidth: !breadcrumbs.allNames
            Layout.maximumWidth: Math.ceil(implicitWidth)
          }

          Rectangle {
            id: connector
            readonly property int fullLength: 40
            Layout.fillWidth: !breadcrumbs.allNames
            Layout.preferredWidth: breadcrumbs.allNames ? fullLength : 0
            implicitHeight: 2
            radius: 1
            color: step.index < root.currentStep ? AtmoColor.mPrimary : AtmoColor.mSurfaceVariant
            visible: !step.isLast
          }
        }
      }
    }
  }

  // Divider
  Rectangle {
    id: topDivider
    Layout.fillWidth: true
    implicitHeight: 1
    color: AtmoColor.mOutline
    opacity: 0.2
    visible: root.totalSteps > 1
  }

  // -----------------------------------------------------
  // Step header (icon + title + description from the model). On a very low screen the
  // step needs its room more; the name of the step is in the row above as well.
  RowLayout {
    id: header
    Layout.fillWidth: true
    spacing: Style.marginM
    visible: (root.currentStepData.label || "") !== "" && WizardSteps.headerFits(root.height, [breadcrumbs, topDivider, bottomDivider, footer].map(part => part.implicitHeight), root.spacing, implicitHeight)

    Rectangle {
      width: 40
      height: 40
      radius: Style.radiusL
      color: AtmoColor.mSurfaceVariant
      opacity: 0.6
      visible: (root.currentStepData.icon || "") !== ""

      AtmoIcon {
        icon: root.currentStepData.icon || ""
        pointSize: Style.fontSizeL
        color: AtmoColor.mPrimary
        anchors.centerIn: parent
      }
    }

    ColumnLayout {
      Layout.fillWidth: true
      spacing: Style.marginXS

      NText {
        text: root.currentStepData.label || ""
        pointSize: Style.fontSizeXL
        font.weight: Style.fontWeightBold
        color: AtmoColor.mPrimary
        Layout.fillWidth: true
      }

      NText {
        text: root.currentStepData.description || ""
        pointSize: Style.fontSizeM
        color: AtmoColor.mOnSurfaceVariant
        visible: (root.currentStepData.description || "") !== ""
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
      }
    }
  }

  // -----------------------------------------------------
  // Step content: every step can scroll, so it takes the height that is left
  Item {
    Layout.fillWidth: true
    Layout.fillHeight: true

    StackLayout {
      id: stepStack
      anchors.fill: parent
      currentIndex: root.currentStep
      enabled: !root.controlsLocked

      Repeater {
        model: root.steps

        delegate: NScrollView {
          id: stepScrollView
          contentWidth: availableWidth
          horizontalPolicy: ScrollBar.AlwaysOff
          verticalPolicy: ScrollBar.AsNeeded

          Loader {
            width: stepScrollView.availableWidth
            // At least viewport height: lets short steps center their content
            // within the visible area; tall steps scroll via implicitHeight.
            height: Math.max(implicitHeight, stepScrollView.availableHeight)
            sourceComponent: modelData.content
          }
        }
      }
    }
  }

  // Divider
  Rectangle {
    id: bottomDivider
    Layout.fillWidth: true
    implicitHeight: 1
    color: AtmoColor.mOutline
    opacity: 0.2
  }

  // -----------------------------------------------------
  // Footer controls
  RowLayout {
    id: footer
    Layout.fillWidth: true
    Layout.preferredHeight: 44

    NButton {
      text: I18n.tr("setup.skip-setup")
      outlined: true
      elideText: true
      Layout.fillWidth: true
      Layout.maximumWidth: Math.ceil(implicitWidth)
      Layout.preferredHeight: 44
      visible: root.showSkip
      enabled: !root.controlsLocked || root.retryAvailable || root.skipAvailable
      keyboardAccessible: true
      onClicked: root.skipped()
    }

    NButton {
      icon: "restore"
      tooltipText: I18n.tr("common.reset-to-default")
      tooltipApi: root.tooltipApi
      outlined: true
      Layout.preferredHeight: 44
      visible: (root.currentStepData.resetKey || "") !== ""
      enabled: !root.controlsLocked
      onClicked: {
        if (typeof root.currentStepData.reset === "function")
          root.currentStepData.reset();
        else
          Settings.resetSection(root.currentStepData.resetKey);
      }
    }

    Item {
      Layout.fillWidth: true
    }

    NButton {
      text: "← " + I18n.tr("common.back")
      outlined: true
      visible: root.currentStep > 0 || root.retryAvailable
      enabled: !root.controlsLocked || root.retryAvailable
      keyboardAccessible: true
      Layout.preferredHeight: 44
      onClicked: {
        if (root.retryAvailable)
          root.withdrawn();
        if (root.currentStep > 0) {
          root.currentStep--;
        }
      }
    }

    NButton {
      text: root.retryAvailable ? I18n.tr("common.try-again") : root.currentStep === root.totalSteps - 1 ? I18n.tr("setup.all-done") : I18n.tr("common.continue") + " →"
      enabled: !root.controlsLocked || root.retryAvailable
      keyboardAccessible: true
      Layout.preferredHeight: 44
      onClicked: {
        if (root.retryAvailable) {
          root.finished();
        } else if (root.currentStep < root.totalSteps - 1) {
          root.currentStep++;
        } else {
          root.finished();
        }
      }
    }
  }
}
