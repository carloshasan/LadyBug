"""ExecutorTests.py
LadyBug build tests

Verify a generic reference DAG independently of Atari tools.

Ownership: Binding, dependency order, cycles and typed stage boundaries.
Dependencies: Small dataclass transformations and temporary managed output.
"""

from dataclasses import dataclass, field
from pathlib import Path

from Library.BuildKit.Builder import Output
from Library.BuildKit.Builder.Builds import Build, Graph
from Library.BuildKit.Builder.Executor import BuildContext, Executor
from Library.BuildKit.Builder.Nodes import Ref
from Library.TestKit import TestCase


@dataclass(frozen=True)
class Increment:

    @dataclass(frozen=True)
    class Inputs:
        value: int

    input_type = Inputs
    output_type = int

    def validate(self, inputs, context):
        pass

    def transform(self, inputs, context):
        return inputs.value + 1


@dataclass(frozen=True)
class Combine:

    @dataclass(frozen=True)
    class Inputs:
        left: int
        right: int

    input_type = Inputs
    label: str = "literal"
    output_type = str

    def validate(self, inputs, context):
        pass

    def transform(self, inputs, context):
        return f"{self.label}:{inputs.left + inputs.right}"


@dataclass(frozen=True)
class Write:

    @dataclass(frozen=True)
    class Inputs:
        text: str

    input_type = Inputs
    output_type = Path

    def validate(self, inputs, context):
        pass

    def transform(self, inputs, context):
        name = context.name
        destination = context.paths.work / name
        destination.write_text(inputs.text)
        return destination


class ExecutorTests(TestCase):
    def setUp(self):
        self.paths = Output.Layout(self.temporaryDirectory(), "sample")
        self.paths.prepare()
        self.context = BuildContext(self.paths.directory, self.paths)

    def executor(self, builds, nodes=None, target="result"):
        return Executor(Graph(nodes=nodes or {}, builds=tuple(builds)), target)

    def testReferencesOrderDependenciesAndExecuteSharedWorkOnce(self):
        rule = Increment()
        builds = (
            Build("result", Combine(), {"left": Ref("left"), "right": Ref("right")}),
            Build("right", rule, {"value": Ref("shared")}),
            Build("shared", rule, {"value": Ref("seed")}),
            Build("left", rule, {"value": Ref("shared")}),
        )
        execution = self.executor(builds, {"seed": 1})
        trace = []
        assert execution.execute(self.context, on_completed=lambda name, elapsed: trace.append(name)) == "literal:6"
        assert len(trace) == 4 and set(trace) == {"shared", "left", "right", "result"}
        assert trace[0] == "shared" and trace[-1] == "result"
        assert builds[1].rule is builds[2].rule is rule

    def testLiteralValuesAreNotMistakenForReferences(self):
        execution = self.executor((Build("result", Combine("seed"), {"left": 2, "right": Ref("seed")}),), {"seed": 1})
        assert execution.execute(self.context) == "seed:3"

    def testNamesUnknownReferencesAndCyclesFailBeforeExecution(self):
        cases = (
            ((Build("result", Increment(), {"value": Ref("missing")}),), {}, "Unknown input"),
            ((Build("result", Increment(), {"value": 1}),) * 2, {}, "Duplicate node"),
            ((Build("result", Increment(), {"value": 1}),), {"result": 2}, "Duplicate node"),
            (
                (
                    Build("result", Increment(), {"value": Ref("other")}),
                    Build("other", Increment(), {"value": Ref("result")}),
                ),
                {},
                "cycle",
            ),
        )
        for builds, nodes, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.executor(builds, nodes)
        for name in ("", ".", "..", "../outside", "/outside", 1):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "one path component"):
                self.executor((Build(name, Increment(), {"value": 1}),))
        with self.assertRaisesRegex(ValueError, "Unknown build"):
            self.executor(())

    def testUnusedBranchesAreValidatedButNotExecuted(self):
        build = Build("result", Increment(), {"value": 1})
        unused = Build("unused", Increment(), {"value": 2})
        trace = []
        executor = self.executor((build, unused))
        assert executor.execute(self.context, on_completed=lambda name, elapsed: trace.append(name)) == 2
        assert trace == ["result"]
        with self.assertRaisesRegex(ValueError, "Unknown input"):
            self.executor((build, Build("unused", Increment(), {"value": Ref("missing")})))
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.executor(
                (build, Build("a", Increment(), {"value": Ref("b")}), Build("b", Increment(), {"value": Ref("a")}))
            )

    def testInputSchemaAndConnectionTypesAreChecked(self):
        for inputs, nodes, message in (
            ({}, {}, "Invalid inputs"),
            ({"typo": 1}, {}, "Invalid inputs"),
            ({"value": "wrong"}, {}, "expects"),
            ({"value": Ref("source")}, {"source": "wrong"}, "expects"),
        ):
            with self.subTest(inputs=inputs), self.assertRaisesRegex(ValueError, message):
                self.executor((Build("result", Increment(), inputs),), nodes)
        for rule in (Increment, Ref("rule"), 1):
            with self.subTest(rule=rule), self.assertRaisesRegex(ValueError, "Invalid rule"):
                self.executor((Build("result", rule, {"value": 1}),))

    def testOnlyDirectBuildInputsCanContainReferences(self):
        @dataclass(frozen=True)
        class Settings:
            hidden: object = field(init=False, default=Ref("source"))

        for value in ([Ref("source")], {"key": Ref("source")}, {Ref("source"): 1}, Settings()):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "direct build inputs"):
                self.executor((Build("result", Increment(), {"value": value}),), {"source": 1})
        with self.assertRaisesRegex(ValueError, "Rule settings must be literal"):
            self.executor(
                (Build("result", Combine(label=Ref("source")), {"left": 1, "right": 2}),), {"source": "label"}
            )
        with self.assertRaisesRegex(ValueError, "must contain literal values"):
            self.executor((Build("result", Increment(), {"value": 1}),), {"settings": Settings()})

    def testInputRecordsAreConstructedOnlyAfterDependenciesResolve(self):
        counts = []

        @dataclass(frozen=True)
        class Check:
            @dataclass(frozen=True)
            class Inputs:
                value: int
                derived: int = field(init=False)

                def __post_init__(self):
                    assert type(self.value) is int
                    counts.append(self.value)
                    object.__setattr__(self, "derived", self.value + 7)

            input_type = Inputs
            output_type = int

            def validate(self, inputs, context):
                pass

            def transform(self, inputs, context):
                return inputs.derived

        execution = self.executor(
            (Build("source", Increment(), {"value": 1}), Build("result", Check(), {"value": Ref("source")}))
        )
        assert counts == []
        assert execution.execute(self.context) == 9
        assert counts == [2]

    def testRulesOwnContentAndSettingsValidation(self):
        calls = []

        @dataclass(frozen=True)
        class Check:
            @dataclass(frozen=True)
            class Inputs:
                values: tuple[int, ...]

            input_type = Inputs
            output_type = int
            limit: int = 4

            def validate(self, inputs, context):
                if type(self.limit) is not int:
                    raise ValueError("Limit must be an integer")
                if not all(type(value) is int for value in inputs.values):
                    raise ValueError("Values must be integers")

            def transform(self, inputs, context):
                calls.append("transform")
                return 1

        with self.assertRaisesRegex(ValueError, "Values must be integers"):
            self.executor((Build("result", Check(), {"values": ("wrong",)}),)).execute(self.context)
        execution = self.executor((Build("result", Check(limit="wrong"), {"values": (1,)}),))
        with self.assertRaisesRegex(ValueError, "Limit must be an integer"):
            execution.execute(self.context)
        assert calls == []

    def testInvalidResultsAreRejected(self):
        @dataclass(frozen=True)
        class Record:
            value: int
            hidden: object = field(init=False, default=None)

        @dataclass(frozen=True)
        class Produce:
            @dataclass(frozen=True)
            class Inputs:
                pass

            input_type = Inputs
            output_type = Record
            value: object
            hidden: bool = False

            def validate(self, inputs, context):
                pass

            def transform(self, inputs, context):
                result = Record(self.value)
                if self.hidden:
                    object.__setattr__(result, "hidden", Ref("result"))
                return result

        for rule in (Produce("wrong"), Produce(1, True)):
            with self.subTest(rule=rule), self.assertRaisesRegex(ValueError, "invalid output"):
                execution = self.executor((Build("result", rule),))
                execution.execute(self.context)

    def testScalarResultTypeIsChecked(self):
        @dataclass(frozen=True)
        class Broken(Increment):
            def transform(self, inputs, context):
                return "wrong"

        with self.assertRaisesRegex(ValueError, "invalid output"):
            self.executor((Build("result", Broken(), {"value": 1}),)).execute(self.context)
