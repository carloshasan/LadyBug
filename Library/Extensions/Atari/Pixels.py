"""Pixels.py
Atari build extensions

Ownership: Validate indexed images, extract cells and pack one-bit and two-bit pixels.
Dependencies: Pillow.
"""

from PIL import Image


def indexed_sheet(source, max_index):
    with Image.open(source, formats=["PNG"]) as sheet:
        if sheet.mode != "P" or "transparency" in sheet.info or sheet.is_animated:
            raise ValueError(f"{source}: expected a single opaque indexed PNG")
        if sheet.getextrema()[1] > max_index:
            raise ValueError(f"{source}: expected palette indices 0–{max_index}")
        return sheet.copy()


def cells(source, width, height, max_index, count=None):
    yield from _cells(indexed_sheet(source, max_index), source, width, height, count)


def _cells(sheet, source, width, height, count=None):
    columns, extra_width = divmod(sheet.width, width)
    rows, extra_height = divmod(sheet.height, height)
    if extra_width or extra_height:
        raise ValueError(f"{source}: expected whole {width}x{height} cells")
    if count is not None and columns * rows != count:
        raise ValueError(f"{source}: expected {count} complete {width}x{height} cells")
    for y in range(0, sheet.height, height):
        for x in range(0, sheet.width, width):
            yield sheet.crop((x, y, x + width, y + height)).tobytes()


def pack_pixels(pixels):
    """Pack each group of four two-bit pixels into one ANTIC byte."""
    output = bytearray()
    for row in range(0, len(pixels), 4):
        a, b, c, d = pixels[row : row + 4]
        output.append(a << 6 | b << 4 | c << 2 | d)
    return bytes(output)


def pack_mask(pixels):
    """Set one bit for each nonzero pixel, leftmost pixel first."""
    return bytes(sum(128 >> x for x in range(8) if pixels[i + x]) for i in range(0, len(pixels), 8))


def pixel_metrics(name, width, height, bits, size):
    return [
        f"{name}__WIDTH = {width}",
        f"{name}__HEIGHT = {height}",
        f"{name}__BITS_PER_PIXEL = {bits}",
        f"{name}__ROW_BYTES = {width * bits // 8}",
        f"{name}__PIXEL_BYTES = {size}",
    ]


def cell_bytes(width, height, bits):
    return width * height * bits // 8


def pack_sheet(source, width, height, bits, *, mask_max_index=1):
    """Return packed cells, bytes per cell, columns and rows in sheet order."""
    if bits not in (1, 2) or width <= 0 or height <= 0 or width * bits % 8:
        raise ValueError("Expected positive dimensions and whole bytes of one-bit or two-bit pixels per row")
    sheet = indexed_sheet(source, 3 if bits == 2 else mask_max_index)
    pack = pack_pixels if bits == 2 else pack_mask
    data = b"".join(pack(cell) for cell in _cells(sheet, source, width, height))
    return data, cell_bytes(width, height, bits), sheet.width // width, sheet.height // height
