"""ZX02.py
LadyBug build system

Invoke native ZX02 tools and expose conservative in-place compression margins.

Ownership: Tool lookup, codec invocation, round-trip checks and margin conversion.
Dependencies: zx02/dzx02 executables and the shared command runner.
"""

import os
import re

from Library.BuildKit.Toolchain import Commands


def dependencies():
    return Commands.metadata(os.environ.get("ZX02", "zx02"), environment=("ZX02",)) + Commands.metadata(
        os.environ.get("DZX02", "dzx02"), environment=("DZX02",)
    )


def resolve_tools():
    """Resolve both native tools before a build clears its output."""
    return find_executable("zx02"), find_executable("dzx02")


def find_executable(name):
    return Commands.require_executable(os.environ.get(name.upper(), name))


def compress(source, destination):
    """Return compressed bytes and the maximum output lead over consumed input."""
    if source.resolve() == destination.resolve():
        raise ValueError("ZX02 source and destination must differ")
    raw = source.read_bytes()
    # Upstream compression does not support empty/single-byte inputs safely.
    if len(raw) < 2:
        raise ValueError(f"ZX02 requires at least two input bytes: {source}")
    encoder, decoder = resolve_tools()
    destination.unlink(missing_ok=True)
    result = Commands.run([encoder, "-f", str(source), str(destination)])
    margin = re.search(r"\(delta (\d+)\)", result.stdout)
    if margin is None:
        raise ValueError("ZX02 did not report its in-place delta")
    packed = destination.read_bytes()
    if decompress(destination, decoder) != raw:
        raise ValueError(("ZX02 round trip", source))
    # Upstream delta is relative to the ends of the packed and expanded regions.
    lead = max(0, len(raw) - len(packed) + int(margin[1]))
    return packed, lead


def decompress(source, decoder=None):
    """Decode a file to native stdout without creating a second output file."""
    return Commands.run([decoder or find_executable("dzx02"), str(source)], binary=True).stdout
