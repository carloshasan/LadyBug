"""Artifacts.py
LadyBug test kit

Read the data-only artifacts.json contract.

Ownership: Artifact paths, binary data and normalized metadata for tests.
Dependencies: Python standard library and TestKit SymbolTable; no build-system imports.
"""

import json
from functools import cached_property
from pathlib import Path

from Library.TestKit.Images.SymbolTable import SymbolTable


def writeJson(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


class Artifacts:
    def __init__(self, manifest):
        self.manifest = manifest.resolve()
        self.directory = self.manifest.parent
        try:
            values = json.loads(self.manifest.read_text())
            if not isinstance(values, dict) or type(values.get("format")) is not int or values["format"] != 1:
                raise ValueError("Unsupported artifact format; expected a format-1 object")
            for field in ("program", "xex", "symbols"):
                if field not in values:
                    raise ValueError(f"Missing artifact path: {field}")
                self._path(values[field])
            metadata = values.get("metadata")
            if not isinstance(metadata, dict):
                raise ValueError("Artifact metadata must be an object")
            for name, path in metadata.items():
                self._reportName(name)
                self._path(path)
        except (OSError, ValueError) as error:
            raise ValueError(f"Invalid artifact manifest {self.manifest}: {error}") from error
        self._values = values

    @classmethod
    def load(cls, location):
        path = Path(location)
        if path.is_dir():
            current = path / "artifacts.json"
            path = current if current.exists() else path / "test-manifest.json"
        return cls(path)

    def _path(self, value):
        if not isinstance(value, str) or not value:
            raise ValueError(f"Artifact path must be a nonempty string: {value!r}")
        path = (self.directory / value).resolve()
        if not path.is_relative_to(self.directory):
            raise ValueError("Artifact path escapes its bundle")
        return path

    def readProgram(self):
        data = self._path(self._values["program"]).read_bytes()
        if len(data) != 65536:
            raise ValueError("Tests require an address-indexed 64 KB program image")
        return data

    def readXex(self):
        return self.xexPath().read_bytes()

    def hasReport(self, name):
        """Whether the bundle declares this report, independent of file availability."""
        return name in self._values["metadata"]

    def readReport(self, name):
        self._reportName(name)
        if not self.hasReport(name):
            raise FileNotFoundError(f"Artifact metadata not provided: {name}")
        return json.loads(self._path(self._values["metadata"][name]).read_text())

    @staticmethod
    def _reportName(name):
        if not isinstance(name, str) or not name or name in (".", "..") or "/" in name or "\\" in name:
            raise ValueError("Report name must be one path component")

    @cached_property
    def layout(self):
        return self.readReport("layout")

    @cached_property
    def _symbols(self):
        return json.loads(self._path(self._values["symbols"]).read_text())

    @cached_property
    def linkedLabels(self):
        return SymbolTable(self._symbols["labels"])

    @cached_property
    def symbols(self):
        if "values" in self._symbols:
            return SymbolTable(self._symbols["values"])
        return SymbolTable(self._symbols["labels"] | self._symbols["constants"])

    def outputDirectory(self, *parts):
        """Resolve a test output directory, validating every component and the final path."""
        if any(
            not isinstance(part, str) or not part or part in (".", "..") or Path(part).name != part for part in parts
        ):
            raise ValueError("Output names must be single path components")
        directory = (self.directory / "tests").joinpath(*parts).resolve()
        if not directory.is_relative_to(self.directory / "tests"):
            raise ValueError("Test output escapes its bundle's tests directory")
        return directory

    def xexPath(self):
        return self._path(self._values["xex"])
