"""TextAssetsTests.py
LadyBug unit tests

Ownership: Linked card and instruction text, name offsets and shifted glyphs.
Dependencies: Swift8 asset tables, vegetable kind symbols and BitmapFont.png.
"""

from pathlib import Path

from PIL import Image

from Library.TestKit import ArtifactTestCase, MemoryImage


class TextAssetsTests(ArtifactTestCase):
    def testBitmapFontMatchesArtwork(self):
        memory = MemoryImage.fromArtifacts(self.artifacts)
        characters = " 0123456789ABCDEGHIJKLMNPRSTUWYx"
        with Image.open(Path(__file__).parents[3] / "Resources/LadyBug/Fonts/BitmapFont.png") as sheet:
            width = 5 * len(characters)
            assert sheet.size == (width, 6)
            pixels = sheet.tobytes()

        base = memory.symbol("BitmapFont__PIXELS")
        glyphBytes = 6 * 2 * 4
        shifts = memory.readBytes(base + len(characters) * glyphBytes, 4)
        assert list(shifts) == [0, 12, 24, 36]
        for code in range(ord(" "), ord("x") + 1):
            index = code - ord(" ")
            address = memory.readArrayByte("BitmapFont__LOW", index=index)
            address |= memory.readArrayByte("BitmapFont__HIGH", index=index) << 8
            character = "0" if chr(code) == "O" else chr(code)
            if character not in characters:
                assert address == 0, chr(code)
                continue
            assert address == base + characters.index(character) * glyphBytes, chr(code)
            column = characters.index(character) * 5
            for shift, offset in enumerate(shifts):
                for row in range(6):
                    start = row * width + column
                    ink = [3 * pixel for pixel in pixels[start : start + 5]]
                    packed = memory.readBytes(address + offset + row * 2, 2)
                    actual = [(byte >> bit) & 3 for byte in packed for bit in (6, 4, 2, 0)]
                    assert actual == [0] * shift + ink + [0] * (3 - shift), (character, shift, row)

    def testCardText(self):
        memory = MemoryImage.fromArtifacts(self.artifacts)
        offset = 0
        for label, text in (("PART", b"PART"), ("LUCK", b"GOOD LUCK")):
            assert memory.symbol(f"CardAssets__{label}_START") == offset
            assert memory.symbol(f"CardAssets__{label}_CHARACTERS") == len(text)
            assert memory.readBytes("CardAssets__TEXT", len(text), index=offset) == text
            offset += len(text)

        for kind in range(memory.symbol("Vegetable__KIND_COUNT")):
            start = memory.readArrayByte("CardAssets__NAME_START", index=kind)
            length = memory.readArrayByte("CardAssets__NAME_LENGTH", index=kind)
            assert start == offset, kind
            name = memory.readBytes("CardAssets__TEXT", length, index=start).decode("ascii")
            assert memory.symbol("Vegetable__Kind__" + name.replace(" ", "_")) == kind, name
            offset += length
        assert memory.readArrayByte("CardAssets__TEXT", index=offset) == 0

    def testInstructionText(self):
        memory = MemoryImage.fromArtifacts(self.artifacts)
        for label, text in (("HIGH", b"1ST "), ("POINTS", b"POINTS"), ("INSTRUCTION", b"INSTRUCTION")):
            size = memory.symbol(f"InstructionAssets__{label}_SIZE")
            assert size == len(text)
            assert memory.readBytes(f"InstructionAssets__{label}", size + 1) == text + b"\0"
