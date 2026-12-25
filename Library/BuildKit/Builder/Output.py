"""Output.py
LadyBug build system

Managed output layout and atomic publication of target-named artifacts.

Ownership: Managed output paths, ownership marker and atomic publication.
Dependencies: Python standard library.
"""

import json
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Layout:
    directory: Path
    name: str
    artifact: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "directory", self.directory.resolve())
        if (
            not isinstance(self.name, str)
            or not self.name
            or Path(self.name).name != self.name
            or self.name in (".", "..")
        ):
            raise ValueError("Build name must be one filename component")
        artifact = self.name if self.artifact is None else self.artifact
        if (
            not isinstance(artifact, str)
            or not artifact
            or Path(artifact).name != artifact
            or artifact in (".", "..", "work", "state", "tests", "artifacts.json")
        ):
            raise ValueError("Artifact must be one filename outside managed directories")
        object.__setattr__(self, "artifact", artifact)

    @property
    def work(self):
        return self.directory / "work"

    def stage(self, name):
        return self.work / name

    @property
    def state(self):
        return self.directory / "state"

    @property
    def tests(self):
        return self.directory / "tests"

    @property
    def artifact_manifest(self):
        return self.directory / "artifacts.json"

    @property
    def staging(self):
        return self.work / f"{self.artifact}.tmp"

    @property
    def executable(self):
        return self.directory / self.artifact

    def prepare(self, *, preserve=False):
        """Remove stale managed output; leave unrelated files in the directory alone."""
        if self.directory.exists() and any(self.directory.iterdir()):
            marker = self.state / "owner.json"
            owner = load(self.directory) if marker.is_file() else None
            if owner is None or owner.name != self.name:
                raise ValueError(f"Use an empty directory or matching managed build: {self.directory}")
            if owner.artifact != self.artifact and (self.executable.exists() or self.executable.is_symlink()):
                raise ValueError(f"Artifact destination is already occupied: {self.executable}")
            if (
                preserve
                and owner.artifact == self.artifact
                and not any(directory.is_symlink() for directory in (self.work, self.state, self.tests))
            ):
                for directory in (self.work, self.state, self.tests):
                    directory.mkdir(exist_ok=True)
                return
            owner.invalidate()
        self.directory.mkdir(parents=True, exist_ok=True)
        _remove((self.work, self.state, self.tests))
        for directory in (self.work, self.state, self.tests):
            directory.mkdir()
        write_json(self.state / "owner.json", {"name": self.name, "artifact": self.artifact})

    def validate_stage_outputs(self, outputs):
        for path in outputs:
            path = path.resolve()
            if path == self.work or not (
                path.is_relative_to(self.work) or path in (self.executable, self.artifact_manifest)
            ):
                raise ValueError(f"Stage output is outside managed storage: {path}")

    def clear_stage_outputs(self, outputs):
        self.validate_stage_outputs(outputs)
        _remove(outputs)

    def invalidate(self):
        """Hide the previous artifact and manifest without discarding reusable work."""
        self.executable.unlink(missing_ok=True)
        self.artifact_manifest.unlink(missing_ok=True)

    def clean(self):
        """Remove owned output only; return whether managed files were present."""
        if not self.directory.exists():
            return False
        if not self.directory.is_dir():
            raise ValueError(f"Build output is not a directory: {self.directory}")
        managed = (self.work, self.tests, self.executable, self.artifact_manifest)
        has_files = any(path.exists() or path.is_symlink() for path in managed)
        if not has_files and not (self.state.exists() or self.state.is_symlink()):
            return False
        owner = load(self.directory)
        if owner.name != self.name:
            raise ValueError(f"Build ownership mismatch: {self.directory}")
        # A version change may rename the artifact; clean the recorded build.
        managed = (owner.work, owner.tests, owner.executable, owner.artifact_manifest)
        has_files = any(path.exists() or path.is_symlink() for path in managed)
        if (
            not has_files
            and not self.state.is_symlink()
            and tuple(self.state.iterdir()) == (self.state / "owner.json",)
        ):
            return False
        owner.invalidate()
        # Keep the ownership marker until the other managed directories are removed.
        _remove((self.work, self.tests, self.state))
        if not any(self.directory.iterdir()):
            self.directory.rmdir()
        else:
            # Preserve ownership for a later build when unrelated root files remain.
            write_json(self.state / "owner.json", {"name": owner.name, "artifact": owner.artifact})
        return True

    def publish(self, source=None):
        """Atomically publish staging, preserving independently supplied source files."""
        temporary = self.staging
        source = temporary if source is None else source
        if not source.is_file():
            raise ValueError(f"Target artifact file is missing: {source}")
        try:
            if source != temporary:
                shutil.copyfile(source, temporary)
            temporary.replace(self.executable)
        finally:
            temporary.unlink(missing_ok=True)
        return self.executable


def _remove(paths):
    """Remove already authorized paths without following symlinks."""
    for path in paths:
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif path.exists():
            shutil.rmtree(path)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def load(directory):
    """Open an existing build using its recorded name, without creating output."""
    directory = directory.resolve()
    marker = directory / "state/owner.json"
    try:
        metadata = json.loads(marker.read_text())
        if not isinstance(metadata, dict) or "name" not in metadata:
            raise ValueError("expected an object with a build name")
        return Layout(directory, metadata["name"], metadata.get("artifact"))
    except (OSError, ValueError, TypeError) as error:
        raise ValueError(f"Invalid managed build metadata at {marker}: {error}") from error
