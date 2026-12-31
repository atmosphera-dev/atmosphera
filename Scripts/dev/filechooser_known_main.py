"""Keep the two accepted shared ImageInput lifetime findings visible."""

import re

IMAGE_INPUT_LATE = re.compile(
    r"@Services/UI/ImageInput\.qml\[(?:99:-?\d+\]: TypeError: Property 'reset'"
    r"|105:-?\d+\]: TypeError: Property 'retire')"
    r" of object ImageInput_QMLTYPE_\d+\(0x[0-9a-f]+\) is not a function$"
)


def known_main_errors(lines):
    """Split only the two exact known messages; all other errors still fail."""
    known = [line for line in lines if IMAGE_INPUT_LATE.search(line)]
    errors = [line for line in lines if not IMAGE_INPUT_LATE.search(line)]
    return errors, known
