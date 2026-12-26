"""Find shell uses of a shared control that keep the edited value in the control.

Without its callback a control assigns its own input, which ends the binding of the
page that uses it. Plugins may rely on that; the shell's own pages never do.
"""
from tree_sitter import Language, Parser
import tree_sitter_qmljs

from plugin_spin_contract import text, walk

CALLBACKS = {'NColorChoice': 'requestKey', 'NColorPicker': 'requestColor', 'NSpinBox': 'requestValue',
             'NTabBar': 'requestIndexChange'}
# 'path': 'reason' for a file whose control really has to keep its own value
EXCEPTIONS = {}


def without_callback(source):
    """Yield (line, control, callback) for each use that doesn't pass its callback."""
    tree = Parser(Language(tree_sitter_qmljs.language())).parse(source.encode())
    for node in walk(tree.root_node):
        if node.type != 'ui_object_definition':
            continue
        control = text(node.child_by_field_name('type_name')).rsplit('.', 1)[-1]
        callback = CALLBACKS.get(control)
        if callback is None:
            continue
        given = [text(member.child_by_field_name('value')) for member in node.child_by_field_name('initializer').named_children
                 if member.type == 'ui_binding' and text(member.child_by_field_name('name')) == callback]
        if not given or given[0].rstrip(';') in ('null', 'undefined'):
            yield node.start_point.row + 1, control, callback


def unowned(shell):
    """List the shell's own uses without a callback, as 'path:line: message'."""
    found = []
    for folder in ('Modules', 'Widgets'):
        for path in sorted((shell / folder).rglob('*.qml')):
            name = path.relative_to(shell).as_posix()
            if name not in EXCEPTIONS:
                found += [f'{name}:{line}: {control} without {callback}'
                          for line, control, callback in without_callback(path.read_text())]
    return found
