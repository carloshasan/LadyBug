"""__init__.py
LadyBug build and test libraries

Ownership: Format terminal output shared by BuildKit and TestKit.
Dependencies: Standard output and terminal environment variables.
"""

import os
import sys


def terminalText(text, color=97):
    """Use ANSI colors only on interactive terminals. Headings default to bright white."""
    if sys.stdout.isatty() and not os.getenv("NO_COLOR") and os.getenv("TERM") != "dumb":
        return f"\033[{color}m{text}\033[0m"
    return text
