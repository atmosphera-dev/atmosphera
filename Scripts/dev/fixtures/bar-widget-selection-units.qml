import QtQuick
import "../../../Helpers/BarWidgetSelection.js" as Selection

QtObject {
  function compare(label, actual, expected) {
    if (JSON.stringify(actual) !== JSON.stringify(expected))
      throw new Error(label + ": got " + JSON.stringify(actual) + ", expected " + JSON.stringify(expected));
  }

  Component.onCompleted: {
    try {
      const allowed = id => ["Clock", "Spacer", "plugin:installed"].includes(id);
      compare("absent rows", Selection.projectValidWidgets(null, allowed), []);
      const rows = [null,
                    {
                      id: "Clock",
                      hour: 24
                    },
                    {},
                    {
                      id: "plugin:missing"
                    },
                    {
                      id: "Spacer"
                    },
                    {
                      id: "plugin:installed"
                    },
                    {
                      id: "Clock"
                    }
            ];
      const projected = Selection.projectValidWidgets(rows, allowed);
      compare("source positions", projected, [
                {
                  id: "Clock",
                  sourceIndex: 1
                },
                {
                  id: "Spacer",
                  sourceIndex: 4
                },
                {
                  id: "plugin:installed",
                  sourceIndex: 5
                },
                {
                  id: "Clock",
                  sourceIndex: 6
                }
              ]);
      const key = Selection.mappingKey(projected);
      rows[1].hour = 12;
      compare("field-only key", Selection.mappingKey(Selection.projectValidWidgets(rows, allowed)), key);
      compare("same IDs, shifted source", Selection.mappingKey(Selection.projectValidWidgets(rows.slice(1), allowed)) !== key, true);
      compare("order affects key", Selection.mappingKey(projected.slice().reverse()) !== key, true);
      compare("id affects key", Selection.mappingKey([
                                                       {
                                                         id: "Spacer",
                                                         sourceIndex: 1
                                                       }
                                                     ]) !== Selection.mappingKey([
                                                                                   {
                                                                                     id: "Clock",
                                                                                     sourceIndex: 1
                                                                                   }
                                                                                 ]), true);
      compare("visual zero wins", Selection.resolveVisualIndex({
                                                                 visualWidgetIndex: 0,
                                                                 sectionWidgetIndex: 2
                                                               }), 0);
      for (const invalid of [-1, 0.5, "0", null, Number.MAX_SAFE_INTEGER + 1])
        compare("invalid visual index", Selection.resolveVisualIndex({
                                                                       visualWidgetIndex: invalid,
                                                                       sectionWidgetIndex: 2
                                                                     }), 2);
      compare("absent props", Selection.resolveVisualIndex(null), 0);
      console.log("BAR_SELECTION_UNITS_PASS");
      Qt.callLater(Qt.quit);
    } catch (error) {
      console.error("BAR_SELECTION_ASSERT: " + error);
      Qt.callLater(() => Qt.exit(2));
    }
  }
}
