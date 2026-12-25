#!/usr/bin/env python3
"""build.py

Lady Bug build system.

Ownership: Project settings and build entry point.
Dependencies: Builder configuration API, asset encoding and game test declarations.
"""

from Library.BuildKit import *
from Library.Extensions import Atari

Project(
    name="ladybug",
    version="1.3",

    target=SelfExtractingXex(
        program=Program(
            # Compile Swift8 sources into assembly and runtime objects.
            compilation=Swift8Compilation(
                sources=Path("Sources"),
                # Kernel assembly uses 20 foreground bytes and 8 VBI bytes.
                zero_page_budget=228,
                assembly_includes=[Path("Sources/LadyBug/Kernel/Internal/KernelBackend.s")],
                # Bind compiler reservations to Kernel-owned storage.
                assembly_processor=BindStorage(
                    layout=Path("Sources/LadyBug/Kernel/Internal/Memory/KernelState.s"),
                    report="kernel-storage-sizes.json"
                ),
                exports=[
                    ExportFieldMetadata(sources=Path("Sources/LadyBug/Core"))
                ]
            ),

            # Convert editable resources into data for both assembly passes.
            resources=(
                # Audio
                Resource(
                    source=Path("Resources/LadyBug/Audio/SoundBank.json"),
                    encoder=Atari.PokeyTracks()
                ),

                # Colors
                Resource(
                    source=Path("Resources/LadyBug/ColorMap.json"),
                    encoder=Atari.ColorMap()
                ),

                # Font
                Resource(
                    source=Path("Resources/LadyBug/Fonts/BitmapFont.png"),
                    encoder=Atari.BitmapFont(
                        width=5, height=6,
                        characters=" 0123456789ABCDEGHIJKLMNPRSTUWYx",
                        aliases={"O": "0"}
                    )
                ),
                # Sprites
                Resource(
                    source=Path("Resources/LadyBug/Sprites/SoftSprites.png"),
                    encoder=Atari.SpriteSheet(width=8, height=8, bits=2)
                ),
                Resource(
                    source=Path("Resources/LadyBug/Sprites/SoftSpriteMasks.png"),
                    encoder=Atari.SpriteSheet(width=8, height=8, bits=1)
                ),
                Resource(
                    source=Path("Resources/LadyBug/Sprites/PlayerSprites.json"),
                    encoder=Atari.PlayerSprites()
                ),
                Resource(
                    source=Path("Resources/LadyBug/Sprites/EasterEggGreen.png"),
                    encoder=Atari.SpriteSheet(width=8, height=64, bits=1)
                ),
                Resource(
                    source=Path("Resources/LadyBug/Sprites/EasterEggWhite.png"),
                    encoder=Atari.SpriteSheet(width=32, height=32, bits=2)
                ),
                Resource(
                    source=Path("Resources/LadyBug/Sprites/Decals.png"),
                    encoder=Atari.DecalSheet()
                ),

                # Tile sets and screen maps
                Resource(
                    source=Path("Resources/LadyBug/Scenes/ExtraTileSet.png"),
                    encoder=Atari.TileSet(width=4, height=8, bits=2)
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/ExtraTileMap.json"),
                    encoder=Atari.TileMap()
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/SpecialTileSet.png"),
                    encoder=Atari.TileSet(width=4, height=8, bits=2)
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/SpecialTileMap.json"),
                    encoder=Atari.TileMap()
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/HeaderTileSet.png"),
                    encoder=Atari.TileSet(width=4, height=8, bits=2)
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/HeaderTileMap.json"),
                    encoder=Atari.TileMap()
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/TitleTileSet.png"),
                    encoder=Atari.TileSet(width=4, height=8, bits=2)
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/TitleTileMap.json"),
                    encoder=Atari.TileMap()
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/PlayfieldTileSet.png"),
                    encoder=Atari.TileSet(width=4, height=8, bits=2)
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/PlayfieldTileMap.json"),
                    encoder=Atari.TileMap()
                ),

                # Scene bitmaps
                Resource(
                    source=Path("Resources/LadyBug/Scenes/PlayfieldBorders.png"),
                    encoder=Atari.Bitmap(bits=2),
                    auto_incbin=False
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/TitleFooter.png"),
                    encoder=Atari.Bitmap(bits=2),
                    auto_incbin=False
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/TitleCredit.png"),
                    encoder=Atari.Bitmap(bits=2),
                    auto_incbin=False
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/StatusIconsGreen.png"),
                    encoder=Atari.Bitmap(bits=2),
                    auto_incbin=False
                ),
                Resource(
                    source=Path("Resources/LadyBug/Scenes/StatusIconsRed.png"),
                    encoder=Atari.SpriteSheet(width=8, height=7, bits=1)
                )
            ),

            # Compress linked assembly ranges directly with ZX02.
            assets=CompressedAssemblyAssets(
                name="scenes",
                includes=[Path("Sources"), Path("Library/BuildKit/Resources")],
                defines=["LADYBUG_SCENE_SOURCE_PASS=1"],
                segment="SCENE_RODATA",
                ranges=(
                    LabeledRanges(pattern="*SceneBlock*", start_suffix="__BLOCK_START", end_suffix="__BLOCK_END"),
                    LabeledRanges(pattern="EasterEggAssets", start_suffix="__BLOCK_START", end_suffix="__BLOCK_END")
                )
            ),

            # Assemble compiler output using the prepared assets.
            assembly=Assembly(includes=[Path("Sources"), Path("Library/BuildKit/Resources")]),

            # Link objects into the program image.
            linking=Linking(
                layout=MemoryLayout(
                    regions=(
                        MemoryRegion("ZP", start=0x0000, size=0x0100, stored=False),
                        # Assemble raster templates for their operand positions only.
                        MemoryRegion("RASTER_ASSEMBLY", start=0, size=0x0400, stored=False),
                        MemoryRegion("MAIN", start=0x0000, size=0x10000, fill=True)
                    ),
                    segments=(
                        Segment("ZEROPAGE", "ZP", SegmentKind.ZERO_PAGE, start=0x0000, limit=0x0100),
                        Segment("RASTER_LAYOUT", "RASTER_ASSEMBLY", SegmentKind.READ_ONLY),
                        Segment("CODE", "MAIN", SegmentKind.READ_WRITE, start=0x0200),
                        Segment("RODATA", "MAIN", SegmentKind.READ_ONLY),
                        Segment("DATA", "MAIN", SegmentKind.READ_WRITE),
                        Segment("BSS", "MAIN", SegmentKind.UNINITIALIZED, limit=0xD000),
                        Segment("WORKING_CHARSET", "MAIN", SegmentKind.UNINITIALIZED, start=0xD800, limit=0xDC00),
                        Segment("PMG0_RAM", "MAIN", SegmentKind.UNINITIALIZED, start=0xDC00, limit=0xE000),
                        Segment("HEADER_CHARSET", "MAIN", SegmentKind.READ_ONLY, start=0xE000, limit=0xE300),
                        Segment("RASTER_CODE0", "MAIN", SegmentKind.READ_WRITE, start=0xE300, limit=0xE540),
                        Segment("SCENE_RODATA", "MAIN", SegmentKind.READ_ONLY, start=0xE540, limit=0xF400),
                        Segment("PMG1_RAM", "MAIN", SegmentKind.UNINITIALIZED, start=0xF400, limit=0xF800),
                        Segment("SCREEN_RAM", "MAIN", SegmentKind.UNINITIALIZED, start=0xF800, limit=0xFD00),
                        Segment("RASTER_CODE1", "MAIN", SegmentKind.READ_WRITE, start=0xFD00, limit=0xFF80),
                        Segment("DISPLAY_LIST", "MAIN", SegmentKind.UNINITIALIZED, start=0xFF80, limit=0xFFFA)
                    )
                )
            )
        ),

        # Select the linked program regions to compress.
        content=SelfExtractingImage.Content(
            segments=("CODE", "DATA", "HEADER_CHARSET", "RASTER_CODE0", "RASTER_CODE1", "RODATA", "SCENE_RODATA"),
            entry_symbol="__s8_start"
        ),

        # Place the compressed payload within its safe load window.
        placement=SelfExtractingImage.Placement(
            minimum_load_address=0x5000, load_end_exclusive=0xC000
        ),

        # Build the bootstrap that expands and starts the program.
        bootstrap=Bootstrap(
            source=Path("Sources/Bootstrap/Bootstrap.s"),
            workspace=Workspace(
                start_symbol="LADYBUG_BOOTSTRAP_WORKSPACE_START", end_symbol="LADYBUG_BOOTSTRAP_WORKSPACE_END"
            )
        )
    ),

    tests=TestSuite(
        sources=Path("Tests"),
        emulator=Emulator(backend="atari800"),
        jobs=2
    ),

    launcher=Emulator(backend="altirra")
).main()
