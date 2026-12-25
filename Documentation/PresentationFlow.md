# Presentation flow

**Step → Prepare → Submit → Commit**

Presentation turns game state into graphics and sound. The simulation can
advance while the Kernel finishes drawing. During play, that lets the
ladybug move on screen while a larger board update is still pending.

![How simulation ticks, screen updates and sound requests reach the vertical blank interrupt](Images/PresentationFlow.svg)

## The presentation pipeline

[LadyBugApplication](../Sources/LadyBug/main.swift8) runs one simulation
tick for each elapsed display refresh. Several ticks can pass before the
next picture is ready, so [Presentation](../Sources/LadyBug/Presentation/Presentation.swift8)
captures changes and sound cues before the next tick can overwrite them.

| Stage | Responsibility | Owner |
|---|---|---|
| **Step** | Advance the game and capture what changed. | Core and Presentation |
| **Prepare** | Turn game state into drawing operations and select sound cues. | Presenters, views and renderers |
| **Submit** | Offer prepared work to the Kernel. | Presenters |
| **Commit** | Process due graphics and sound during vertical blank. | [Kernel](../Sources/LadyBug/Kernel/Internal/Frame/VBIService.swift8) |

**Acceptance** means the Kernel has taken ownership of submitted work.
The presenter can then clear the submitted changes.
**Publication** happens when the completed picture becomes visible.
A large transfer can take several refreshes.

Sound has its own queue. [AudioPresenter](../Sources/LadyBug/Presentation/Presenters/AudioPresenter.swift8)
retains cues while the queue is busy and combines repeats. During vertical
blank, the sound driver decides which channels can play an accepted request.

## Live gameplay

Play and Demo use two [independent graphics paths](Atari.md#graphics-pipeline).
[FrameSchedule](../Sources/LadyBug/Presentation/FrameSchedule.swift8) sets
the same intervals on NTSC and PAL.

| Path | Content | Target cadence |
|---|---|---|
| Player | Ladybug pose and color | Every refresh |
| Playfield | Maze, insects and status | Every other refresh |

Each tick, [LadybugPresenter](../Sources/LadyBug/Presentation/Presenters/LadybugPresenter.swift8)
checks for a changed pose and submits it if the Player banks are free.
After the simulation catches up, [PlayPresenter](../Sources/LadyBug/Presentation/Presenters/PlayPresenter.swift8)
prepares the board from the latest state and any changes awaiting acceptance.

When several simulation ticks are due, the ladybug can update during
catch-up. The board is drawn once using the latest game state.

## Coordinated screens

A scene change reserves both graphics paths so the first picture appears
as a whole. Waiting for publication lets a presenter time an action to
that picture. Resetting the simulation clock keeps loading time out of play.

| Entry | Wait for publication | Reset clock |
|---|---|---|
| Returning Title, Card, Play or Demo | Yes | Yes |
| Instructions | No | Yes |
| Dead, Clear, frozen fanfare board or Game Over | No | No |
| Reward scene within Fanfare | Yes | No |

Entering Play or Demo stops catch-up immediately. Once the first picture
is visible, it sets the cadence for both live paths. Card and Play entry
cues also wait for publication and take priority over ordinary sounds.

[RewardPresenter](../Sources/LadyBug/Presentation/Presenters/RewardPresenter.swift8)
allows a limited wait for the LETTERS cue, then a silent pause. Music
starts only after the reward scene appears.
Core continues the fanfare countdown and [grants the award](Game.md#pickup-and-reward-requirements)
once at expiry.

Startup shows the ordinary title. On later visits,
[TitlePresenter](../Sources/LadyBug/Presentation/Presenters/TitlePresenter.swift8)
selects the Easter egg after checking that it can draw the title.
The Easter egg music waits for the audio queue to accept the silence request.
