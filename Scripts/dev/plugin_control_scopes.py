"""What a control must show that reads the shared settings instead of its widget's own.

The native plugin runners edit a setting in one scope and look at a selected
widget, a sibling with a value of its own, and one that inherits. A control
breaks how the plugin finds the selected widget's context, so it reads the
shared settings. After an edit of the widget's own settings it shows the old
value. After an edit of the shared ones it is right: the widget inherits them.
"""
SELECTED, SIBLING = 1, 2  # row 0 is the plugin itself


def control_outcome(scope, rejected):
    """REJECTED or EQUIVALENT for a control judged by its selected widget; raises if it is not what scope calls for."""
    if rejected != (scope == 'instance'):
        raise RuntimeError(f'{scope} control was {"rejected" if rejected else "not rejected"}')
    return 'REJECTED' if rejected else 'EQUIVALENT'


def shared_reader_witness(scope):
    """The one row where a plugin that reads only shared settings shows a wrong value for the edited setting."""
    return SELECTED if scope == 'instance' else SIBLING


def mismatched_rows(observed, expected):
    """The rows whose observed value is not the expected one."""
    return [index for index, (seen, wanted) in enumerate(zip(observed, expected, strict=True)) if seen != wanted]
