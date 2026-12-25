"""TileMap.py
Atari build extensions

Ownership: Validate and pack ANTIC screen codes against a declared tile set.
Dependencies: JSON, BuildKit resource lookup, TileSet and ca65 resource placement.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from .Assembly import resource
from .TileSet import TileSet


def _document(source):
    document = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.keys() != {"tileSet", "columns", "rows", "tiles"}:
        raise ValueError(f"{source}: expected tileSet, columns, rows and tiles")
    path = document["tileSet"]
    if not isinstance(path, str) or not path or Path(path).is_absolute():
        raise ValueError(f"{source}: expected a relative tileSet path")
    for field in ("columns", "rows"):
        if type(document[field]) is not int or document[field] < 1:
            raise ValueError(f"{source}: {field} must be a positive integer")
    return document


@dataclass(frozen=True)
class TileMap:
    """Store one ANTIC screen code per cell. Bit 7 selects PF3."""

    def validate_references(self, source, payload, resolve):
        document = _document(source)
        target, data = resolve(source.parent / document["tileSet"])
        if not isinstance(target.encoder, TileSet):
            raise ValueError(f"{source}: {target.source} must use the TileSet encoder")
        count = target.encoder.tile_count(data)
        for offset, code in enumerate(payload):
            index = code & 0x7F
            if index >= count:
                row, column = divmod(offset, document["columns"])
                raise ValueError(
                    f"{source}: tiles[{row}][{column}] selects tile {index}, "
                    f"but {target.source} contains {count} tiles"
                )

    def __call__(self, source, name):
        document = _document(source)
        columns, rows = document["columns"], document["rows"]
        grid = document["tiles"]
        if not isinstance(grid, list) or len(grid) != rows:
            raise ValueError(f"{source}: expected {rows} tile rows")
        maximum = 0
        for index, row in enumerate(grid):
            if not isinstance(row, list) or len(row) != columns:
                raise ValueError(f"{source}: tiles[{index}] must contain {columns} cells")
            for code in row:
                if type(code) is not int or not 0 <= code <= 255:
                    raise ValueError(f"{source}: invalid screen code {code!r}")
                maximum = max(maximum, code & 0x7F)

        lines = [
            f"{name}__COLUMNS = {columns}",
            f"{name}__ROWS = {rows}",
            f"{name}__ROW_BYTES = {columns}",
            f"{name}__MAP_BYTES = {columns * rows}",
            f"{name}__MAX_TILE_INDEX = {maximum}",
        ]
        return resource(name, lines, f"{name}__MAP", b"".join(map(bytes, grid)))
