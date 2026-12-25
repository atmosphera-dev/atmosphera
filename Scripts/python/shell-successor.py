#!/usr/bin/env python3
"""Print how a session switch starts the named shell or directory; fail if it can't."""

import sys

from src.devmode.successor import main


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
