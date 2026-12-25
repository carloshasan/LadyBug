# Lady Bug for Atari XL/XE

**Pelusa Soft, Chile**

A homebrew conversion of Universal's 1981 arcade classic for Atari XL/XE computers
with **64 KB RAM**. The game detects NTSC and PAL automatically.

This unofficial tribute is unaffiliated with Universal.

https://github.com/user-attachments/assets/e947a7f6-62f9-4d3c-b516-cc184b31937e


## Play

Extract the release archive and load the `.xex` file with **BASIC disabled**.

- **Joystick** — Use port 1.
- **Fire or START** — Begin a new game during the title, instructions or demo.

Collect flowers, letters and hearts to clear the maze. Rotate gates to escape
insects. Pick up yellow letters for [EXTRA](Documentation/Images/Extra.png),
red letters for [SPECIAL](Documentation/Images/Special.png) and blue hearts
to boost your score multiplier.

Patient players might discover a little surprise…

![Lady Bug navigating the maze with four insect species on Part 9](Documentation/Images/Gameplay.png)

## Source and documentation

Lady Bug is written in Swift8 and 6502 assembly. Start with
[building and testing](Documentation/Build.md).

- [Game design and requirements](Documentation/Game.md)
- [Architecture](Documentation/Architecture.md)
- [Presentation flow](Documentation/PresentationFlow.md)
- [Atari implementation](Documentation/Atari.md)
- [Resources](Documentation/Resources.md)
- [Engineering conventions](Documentation/Conventions.md)

## Credits and thanks

- **devwebcl** — real-hardware testing, technical ideas and encouragement.
- **Universal** — the original Lady Bug arcade game.
- **Daniel Serpell (dmsc)** — [ZX02 compression and decompression](https://github.com/dmsc/zx02).
- **LoveByte Software (lovebug)** — music adapted from
  [Lady Bug for the BBC Micro](https://github.com/LoveBug2084/LadyBug).
- **The Cutting Room Floor** — [arcade research and unused graphics](https://tcrf.net/Lady_Bug).
- **egofree** — arcade research through the [Godot remake](https://github.com/egofree71/LadyBug)
  and [Phaser discussion](https://phaser.discourse.group/t/lady-bug-arcade-remake-phaser-4-1-typescript-web-version/15623).
- **David Firth and the Atari800 Development Team** —
  [Atari800](https://atari800.github.io/), used for development and testing.

## License

The original source code for this Atari conversion is licensed under the
[GNU General Public License version 3](LICENSE.txt) (`GPL-3.0-only`).

Third-party components retain their respective licenses. See
[third-party notices](THIRD-PARTY-NOTICES.txt) for the full terms,
including the BBC Micro audio's `GPL-3.0-or-later` notice.
