import "../Modules/DesktopWidgets" as Desktop

// Keep the native placement wrapper, but let a preview host position the item.
Desktop.DraggableDesktopWidget {
  id: root

  widgetData: ({})
  x: root._island ? 0 : root.displayedRect.x
  y: root._island ? 0 : root.displayedRect.y
}
