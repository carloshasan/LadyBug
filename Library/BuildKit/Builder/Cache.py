"""Cache.py
LadyBug BuildKit

Reuse typed DAG results when declared inputs, settings and outputs are unchanged.

Ownership: One persistent freshness manifest; no tool execution or output discovery.
Dependencies: Rule I/O metadata and managed output ownership.
"""

import hashlib
import json
import time
from dataclasses import fields, is_dataclass, replace
from enum import Enum
from pathlib import Path

from Library.BuildKit.Builder import Output
from Library.BuildKit.Builder.Metadata import Metadata
from Library.BuildKit.Builder.Nodes import implementation_files, input_paths, walk_values


class Cache:
    MISSING = object()

    def __init__(self, paths, final=None):
        self.paths, self.final = paths, final
        self.path = paths.state / "cache.json"
        self.records = {}
        try:
            owner = Output.load(paths.directory)
            data = json.loads(self.path.read_text())
            if (
                owner == paths
                and data["format"] == 2
                and not any(p.is_symlink() for p in (paths.work, paths.state, paths.tests))
                and isinstance(data["stages"], dict)
            ):
                for record in data["stages"].values():
                    if not isinstance(record["roots"], list):
                        return
                    paths.validate_stage_outputs(map(Path, record["roots"]))
                self.records = data["stages"]
        except (OSError, ValueError, KeyError, TypeError):
            pass

    @staticmethod
    def encode(value):
        if isinstance(value, Path):
            return {"path": str(value)}
        if isinstance(value, Enum):
            return {"enum": Cache.identity(type(value)), "name": value.name}
        if is_dataclass(value) and not isinstance(value, type):
            return {
                "record": Cache.identity(type(value)),
                "fields": {item.name: Cache.encode(getattr(value, item.name)) for item in fields(value) if item.init},
            }
        if isinstance(value, tuple):
            return {"tuple": [Cache.encode(item) for item in value]}
        if isinstance(value, list):
            return [Cache.encode(item) for item in value]
        if isinstance(value, dict):
            return {"dict": [[Cache.encode(key), Cache.encode(item)] for key, item in value.items()]}
        if value is None or type(value) in (str, int, float, bool):
            return value
        raise TypeError(f"Unsupported cache value: {type(value).__name__}")

    @staticmethod
    def identity(kind):
        return kind.__module__ + "." + kind.__qualname__

    @staticmethod
    def decode(value, result_type):
        # Result records use the rule's loaded type, never a class imported from cache data.
        def read(item):
            if isinstance(item, list):
                return [read(part) for part in item]
            if not isinstance(item, dict):
                return item
            if set(item) == {"path"}:
                return Path(item["path"])
            if set(item) == {"tuple"}:
                return tuple(read(part) for part in item["tuple"])
            if set(item) == {"dict"}:
                return {read(key): read(part) for key, part in item["dict"]}
            raise ValueError("Unsupported cached result structure")

        if is_dataclass(result_type):
            if value["record"] != Cache.identity(result_type) or not isinstance(value["fields"], dict):
                raise ValueError("Cached result type mismatch")
            return result_type(**{name: read(item) for name, item in value["fields"].items()})
        return read(value)

    @staticmethod
    def snapshot(paths):
        result = {}
        for path in sorted(set(Path(path).absolute() for path in paths)):
            files = [path]
            if path.is_dir():
                files = sorted(p for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
                result[str(path)] = [str(p) for p in files]
            for item in files:
                try:
                    result[str(item)] = [hashlib.sha256(item.read_bytes()).hexdigest(), str(item.resolve())]
                except FileNotFoundError:
                    result[str(item)] = None
        return result

    def metadata(self, rule, inputs, context):
        description = rule.metadata(inputs, context)
        if description is None:
            return None
        if not isinstance(description, Metadata):
            raise ValueError("Rule.metadata must return Metadata")
        self.paths.validate_stage_outputs(description.outputs)
        outputs = tuple(Path(p).absolute() for p in description.outputs)
        if context.name == self.final:
            outputs += (self.paths.executable,)
        declared = set(input_paths((rule, inputs), implementation=True, include_derived=False))
        # Rules can narrow a source tree while output protection still covers the whole root.
        declared.difference_update(root for root in description.source_trees if root.is_dir())
        declared.update(description.inputs)
        declared.update(implementation_files(Path(__file__).parent))
        # Generated intermediates inside this stage are outputs, not external inputs.
        inputs = tuple(
            p
            for p in declared
            if not any(p.absolute() == output or p.absolute().is_relative_to(output) for output in outputs)
        )
        return replace(description, inputs=inputs, outputs=outputs)

    @staticmethod
    def digest(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()

    def signature(self, rule, inputs, metadata):
        return self.digest(self.encode((rule, inputs, metadata.environment, metadata.inventory)))

    def is_current(self, name, rule, inputs, context):
        """Compare stage inputs and outputs without reconstructing its result."""
        record = self.records[name]
        metadata = self.metadata(rule, inputs, context)
        return (
            metadata is not None
            and record["settings"] == self.signature(rule, inputs, metadata)
            and record["inputs"] == self.snapshot(metadata.inputs)
            and record["outputs"] == self.snapshot(metadata.outputs)
        )

    def restore(self, name, rule, inputs, context):
        if not callable(getattr(rule, "metadata", None)):
            return self.MISSING
        try:
            record = self.records[name]
            if (
                record["value_digest"] != self.digest(record["value"])
                or not self.is_current(name, rule, inputs, context)
                or not record["outputs"]
                or any(v is None for v in record["outputs"].values())
            ):
                return self.MISSING
            result = self.decode(record["value"], rule.output_type)
            if isinstance(result, Path) and str(result) not in record["outputs"]:
                return self.MISSING
            return result
        except (OSError, ValueError, KeyError, TypeError):
            return self.MISSING

    def begin(self, name, rule, inputs, context):
        previous = self.records.pop(name, {})
        if not callable(getattr(rule, "metadata", None)):
            return None
        metadata = self.metadata(rule, inputs, context)
        if metadata is None:
            return None
        self.save()
        old_outputs = tuple(Path(path) for path in previous.get("roots", ()))
        self.paths.clear_stage_outputs((*old_outputs, *metadata.outputs))
        # A depfile can first name an include after the tool has read it. Keep
        # candidate hashes only for this check, never as permanent dependencies.
        previous = self.snapshot(metadata.inputs)
        candidates = self.snapshot(path for path in metadata.inventory if str(path) not in previous)
        return previous, metadata, candidates, time.time_ns()

    def verify(self, rule, inputs, before, context):
        """Reject unstable work before downstream use or publication."""
        if before is None:
            return None
        previous, initial, candidates, started = before
        metadata = self.metadata(rule, inputs, context)
        if metadata is None or initial.environment != metadata.environment or initial.inventory != metadata.inventory:
            raise ValueError(f"Build environment or source inventory changed during {context.name}")
        current = self.snapshot(metadata.inputs)
        for path in current.keys() - previous.keys():
            if path in candidates:
                changed = candidates[path] != current[path]
            else:
                # System includes and source-relative files may have no declared
                # search root. POSIX ctime also detects edits with restored mtime.
                file = Path(path)
                changed = (
                    current[path] is None or file.stat().st_ctime_ns >= started or file.lstat().st_ctime_ns >= started
                )
            if changed:
                raise ValueError(f"Input changed during {context.name}: {path}")
        # A new depfile can replace old includes. Check the retired inputs too.
        retired = self.snapshot(previous.keys() - current.keys())
        for path, stamp in previous.items():
            if current.get(path, retired.get(path)) != stamp:
                raise ValueError(f"Input changed during {context.name}: {path}")
        return metadata, current

    def store(self, name, rule, inputs, result, verified):
        if verified is None:
            return
        metadata, current = verified
        try:
            # Only the outer record has a trusted constructor. Enums and nested records
            # can describe settings but cannot be reconstructed from a cached result.
            if any(
                isinstance(item, Enum) or (item is not result and is_dataclass(item)) for item in walk_values(result)
            ):
                return
            record = dict(
                settings=self.signature(rule, inputs, metadata),
                roots=list(map(str, metadata.outputs)),
                inputs=current,
                outputs=self.snapshot(metadata.outputs),
                value=self.encode(result),
            )
        except (TypeError, ValueError):
            return  # Custom result types without a data-only representation always run.
        record["value_digest"] = self.digest(record["value"])
        self.records[name] = record
        self.save()

    def save(self):
        temporary = self.path.with_suffix(".tmp")
        Output.write_json(temporary, dict(format=2, stages=self.records))
        temporary.replace(self.path)
