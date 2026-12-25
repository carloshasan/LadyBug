# Building Lady Bug

## Requirements

- Python 3.10 or newer with Pillow (`python3 -m pip install Pillow`).
- Swift8 0.4.12 or later for the 6502 and its matching runtime.
- `ca65`, `ld65`, `zx02` and `dzx02` on your `PATH`.

To select a specific Swift8 installation, set `SWIFT8` to the compiler
executable and `SWIFT8_RUNTIME` to its runtime directory.

## Build and run

From the repository root, build the game with

```sh
python3 build.py build
```

Load `.build/ladybug/ladybug-<version>.xex` with **BASIC disabled**.
See [Play](../README.md#play) for controls. If you have AltirraSDL installed,
`python3 build.py run` builds and launches the game.

Use `build -v` to see which tools run and `compile -v` for Swift8 diagnostics.
After a standalone compile, run `build` again to regenerate the XEX.
Use `python3 build.py <command> --help` for more options.

## Tests

Install py65 (`python3 -m pip install py65`) and Atari800 on macOS or Linux.
The emulator runs headless without external ROM files.

Run the full game suite, a class or a single method with

```sh
python3 build.py test
python3 build.py test --test BootIntegrationTests
python3 build.py test --test AudioPresenterIntegrationTests.testTitleAudioOrdering
```

Tests rebuild outdated prerequisites automatically. Add `-v` for individual
results. Keep Python assertions enabled. The optional [Core comparison](../Tests/LadyBug/Core/CoreRegressionIntegrationTests.py)
requires `--baseline` pointing to a separate build’s `artifacts.json`.

Ctrl+C stops active tests and cancels queued work. On cancellation or worker
failure, the report counts completed tests separately from interrupted tests
and tests that never started. On macOS and Linux, TestKit also stops if its
BuildKit parent disappears.

For changes to BuildKit, TestKit or the Atari encoders, also run

```sh
python3 -m unittest Library/BuildKit/Tests/*Tests.py Library/Extensions/Atari/Tests/*Tests.py Library/TestKit/Tests/*Tests.py
```

### Cadence checks

`python3 build.py test --test CadenceIntegrationTests` checks animation,
overlays and screen transitions on NTSC and PAL in Atari800. Use the
[default scenarios](../Tests/System/CadenceIntegrationTests.py) for comparisons.
Physical hardware timing requires separate testing.

## Output and project files

[build.py](../build.py) defines the project, tools and launcher.
Under `.build/ladybug/`, see `work/resources/` for generated includes,
`work/link/layout.json` for memory placement and `tests/report.log` and
`tests/report.json` for test results.

Use a fresh directory for a clean build that preserves earlier reports.

```sh
python3 build.py build --output .build/candidate
python3 build.py test --output .build/candidate
```

`python3 build.py clean` removes managed outputs in the selected directory.
**Forcing a rebuild with `--build` clears its test reports**, including named runs.
