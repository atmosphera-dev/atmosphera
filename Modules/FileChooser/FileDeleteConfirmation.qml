import QtQuick
import "FileQuestionState.js" as QuestionState
import qs.Commons

FileQuestion {
  id: root
  required property var operations
  visible: operations.pendingDelete.length > 0
  title: QuestionState.deleteTitle(items, I18n.tr, I18n.trp)
  description: I18n.tr("widgets.file-picker.delete-description")
  items: operations.pendingDeleteItems
  confirmLabel: I18n.tr("widgets.file-picker.delete-permanently")
  onSafeAnswer: operations.declineDelete()
  onConfirmed: operations.confirmDelete()
}
