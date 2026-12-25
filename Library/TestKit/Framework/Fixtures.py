"""Fixtures.py
LadyBug test kit

Minimal artifact bundles for TestKit and game-support tests.

Ownership: Synthetic test data; no real build or tool execution.
Dependencies: Python standard library and the public artifact format.
"""

from Library.TestKit.Images.Artifacts import Artifacts, writeJson


def makeArtifacts(directory, data=None, metadata=None):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "program.bin").write_bytes(bytes(65536) if data is None else data)
    (directory / "program.xex").write_bytes(b"xex")
    writeJson(directory / "symbols.json", dict(labels={"entry": 0x200}, constants={"alias": 0x201}))
    reports = {"layout": {"CODE": dict(start=0x200, size=1)}}
    reports.update(metadata or {})
    for name, value in reports.items():
        writeJson(directory / (name + ".json"), value)
    writeJson(
        directory / "artifacts.json",
        dict(
            format=1,
            program="program.bin",
            xex="program.xex",
            symbols="symbols.json",
            metadata={name: name + ".json" for name in reports},
        ),
    )
    return Artifacts.load(directory)
