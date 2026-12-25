# Game design and requirements

Requirements and accepted compromises for the finished port.
[Architecture](Architecture.md) assigns responsibilities.
[Atari implementation](Atari.md) covers hardware constraints.

## Goals and scope

- Recreate the arcade game on 64 KB Atari XL/XE machines, including gates, timed
  releases, color-sensitive rewards, pursuit, EXTRA and SPECIAL.
- Support NTSC/PAL automatically and prioritize steady animation over extra sprite colors.
- Keep gameplay deterministic for a fixed video standard, seed and input sequence,
  independently of display timing and optional presentation effects.

## Player use cases

| Use case | Required outcome |
|---|---|
| Leave the machine idle | Cycle through title, animated instructions and computer play. |
| Press fire or START during attract | Begin a fresh level-1 game, with five lives and reset score/words. |
| Navigate the maze | Follow lanes, cut corners and rotate gates. Gates constrain pursuing insects. |
| Collect pickups | Remove them, award points and apply color-dependent word/multiplier effects. |
| Wait for nest releases | Release insects on the timer and offer a vegetable after all four are released. |
| Hit a hazard | After death, resume the same board if lives remain. Otherwise show Game Over. |
| Clear a board or finish a word | Play the appropriate transition/reward, then start the next level. |
| End a game | Retain an eligible high score in RAM and return to attract mode. |

## Movement and board requirements

The 11 × 11 maze has 20 rotating gates. Collect all flowers, letters and hearts to
clear the board. The nest vegetable is optional.
Opposite directions cancel on each axis. Diagonal input tries horizontal movement
first. Movement follows lanes and allows short corner cuts. The ladybug rotates
gates on contact. Insects cannot.

[<img src="Images/Gameplay.png" alt="Play screen" width="392">](Images/Gameplay.png)

## Pickup and reward requirements

| Item | Effect |
|---|---|
| Flower | 10 points before the heart multiplier. |
| Letter or heart | Red earns 800, yellow 300 and blue 100 points before the multiplier. |
| Yellow EXTRA letter | Lights its position in EXTRA. |
| Red SPECIAL letter | Lights its position in SPECIAL. |
| Blue heart | Advances the multiplier through ×1, ×2, ×3 and ×5. |
| Skull | Kills the ladybug or an insect that reaches its center. The skull is consumed. |
| Nest vegetable | Awards its level-dependent value without a multiplier and freezes active insects for 300 ticks. |

Letters and hearts pause board simulation for 30 ticks. A completed word enters
its fanfare instead. Heart points use the multiplier before its increase.
Wrong-color letters score without lighting a word.

Completing a word freezes the board. The word blinks through the LETTERS
cue and a silent pause, then the celebration appears. Music begins only
after the reward is visible. The animation continues even if audio is busy.
See [reward sequencing](PresentationFlow.md#coordinated-screens).

- **EXTRA** shows Ladybug walking along the musical staff, passing between
  flowers and descending toward the lives counter as the music fades.
- **SPECIAL** opens on a church and a coin. The couple appears, six hearts
  light up in time with the melody and Ladybug climbs to collect the coin.
  The coin is decorative and grants no additional award.

| EXTRA | SPECIAL |
|---|---|
| [<img src="Images/Extra.png" alt="Ladybug crossing the flowers beneath the musical staff" width="392">](Images/Extra.png) | [<img src="Images/Special.png" alt="Six hearts above the wedding couple at the church" width="392">](Images/Special.png) |

EXTRA grants one life, capped at seven. SPECIAL grants **100,000 points** and
refills lives to seven. Both advance to the next normal level after the fanfare
and reset the completed word.

A game starts with five lives. Letter progress survives deaths and level changes.
The multiplier resets at a new level. On death, insects vanish and the
nest/timer/pursuit restart. Dying on a skull removes the remaining skulls.
Scores are multiples of ten, capped at 9,999,990. The high score survives new games
until power-off. Cheated games cannot update it.

## Insects and the nest

One insect waits in the nest. A full timer releases it upward and queues the next.
After four releases, the nest vegetable appears. A skull-killed insect is replaced,
and the vegetable is removed until releases are complete again.

The level sets the starting speed. Insects accelerate in tiers during active
play. Each eligible insect moves at most one pixel per tick. Waiting
animation and freeze countdowns continue on ticks without movement.
[InsectGroup](../Sources/LadyBug/Core/Actors/InsectGroup.swift8) defines
the speed progression.

At cell centers, insects try their preferred direction, current direction,
then left, up, right and down. A closing gate can reverse an insect between
centers. Insects ignore each other.

Insects alternate between wandering and pursuit. Individual chases grow
longer as the insects age. They follow the last complete
[route map](../Sources/LadyBug/Core/Actors/Paths.swift8), so a move or gate
rotation can briefly leave them following an older route. Pickup pauses
stop the pursuit clocks. A vegetable freezes movement while pursuit time
continues. See [LevelConfig](../Sources/LadyBug/Core/Rules/LevelConfig.swift8)
for the level curve.

## Progression and screen flow

Attract mode cycles through the title, instructions and a silent demo at a
level from 1 through 18. New games start at level 1.

| Title | Instructions |
|---|---|
| [<img src="Images/Title.png" alt="Title screen" width="392">](Images/Title.png) | [<img src="Images/Instructions.png" alt="Instructions screen" width="392">](Images/Instructions.png) |

<details>
<summary>Reveal the title screen Easter egg</summary>

[<img src="Images/EasterEgg.png" alt="A green dinosaur walks across the Lady Bug logo" width="392">](Images/EasterEgg.png)

</details>

A card introduces each level. Clearing a board or completing a word advances
the level. After a death, play resumes on the same board if lives remain.

[<img src="Images/Card.png" alt="Level card" width="392">](Images/Card.png)

The title, Easter egg, Part 9 gameplay and reward screenshots show 1.3 in Atari800 on NTSC.
The Instructions and Level card screenshots come from the published 1.1 recording.

There are eight insect species, with mixed-species levels after the first eight.
From level 19 onward the release timer, starting speed, skull count and chase
schedule use their final table entries. The follow threshold still depends
on level parity, and the species mix keeps cycling. Levels cap at 255.
After eighteen vegetable kinds, the final kind repeats.
Values run from 1,000 to 9,500 points in 500-point increments.

[Game](../Sources/LadyBug/Core/Game.swift8) measures mode durations in
simulation ticks. The same sequence lasts longer on PAL.

## Platform requirements and accepted compromises

In Instructions, Ladybug reaches each disc at the midpoint of its target
color. In Play and Demo she moves one pixel on two of every three ticks
during straight travel. Board and insect pictures update every other
refresh. Turns, walls, pauses and late publication affect visible motion.

On crowded rows, insects without a free [color overlay](Atari.md#hardware-players-and-color-overlays)
remain visible in maze colors.

[NTSC and PAL](Atari.md#timing-and-interrupts) share movement speeds
per tick. SPECIAL awards points and lives in place of a vegetable round.
Colors and sprites approximate the arcade artwork within the
[Atari hardware limits](Atari.md).
