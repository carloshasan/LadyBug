"""SymbolTable.py
LadyBug test kit

Resolve exported symbol values without parsing compiler or linker output.

Ownership: Normalized symbol lookup and missing-symbol diagnostics.
Dependencies: Python dictionaries; no build-system modules.
"""


class SymbolTable(dict):
    def resolve(self, location):
        value = self[location] if isinstance(location, str) else location
        if not isinstance(value, int):
            raise ValueError(f"Expected an address or symbol: {location!r}")
        return value

    def __missing__(self, name):
        raise KeyError(f"Unknown linked symbol: {name!r}")
