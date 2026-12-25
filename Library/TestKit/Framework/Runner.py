"""Runner.py
LadyBug test kit

Discover and run unittest methods once, with optional linked-artifact fixtures.

Ownership: Discovery, arguments, prerequisite checks and result reporting.
Dependencies: Python unittest and TestKit artifacts; no build-system imports.
"""

import argparse
import io
import json
import multiprocessing
import os
import signal
import sys
import threading
import time
import traceback
import unittest
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from copy import copy
from multiprocessing.connection import Connection
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from Library import terminalText
from Library.TestKit.Framework.ArtifactTestCase import ArtifactTestCase, EmulatorTestCase, IntegrationTestCase
from Library.TestKit.Images.Artifacts import Artifacts, writeJson


class _Cancelled(KeyboardInterrupt):
    """The CLI can publish partial results before exiting."""


def _watchOwner(stop):
    # The owner holds the only writer. EOF covers cancellation and abrupt exit.
    def watch():
        stop.poll(None)
        os.kill(os.getpid(), signal.SIGINT)

    threading.Thread(target=watch, daemon=True).start()


_workerStop = _workerStarted = _workerIndex = None


def _initWorker(stop, started):
    global _workerStop, _workerStarted
    _workerStop, _workerStarted = stop, started

    def interrupt(signum, frame):
        if _workerIndex is not None and stop.poll():
            raise KeyboardInterrupt

    if os.name == "posix":
        signal.signal(signal.SIGINT, interrupt)
        _watchOwner(stop)


class _ConsoleResult(unittest.TestResult):
    """Report once per method, including methods with multiple subtests."""

    def __init__(self, progress):
        super().__init__()
        self.progress = progress
        self.completed = []
        self.active = None

    def startTest(self, test):
        super().startTest(test)
        if _workerIndex is not None:
            _workerStarted[_workerIndex] = 1
        self.active = test.id()
        self.succeeded = False
        self.started = time.perf_counter()
        outcomes = (
            ("ERROR", self.errors),
            ("FAIL", self.failures),
            ("XPASS", self.unexpectedSuccesses),
            ("SKIP", self.skipped),
            ("XFAIL", self.expectedFailures),
        )
        self.before = [(label, entries, len(entries)) for label, entries in outcomes]

    def addSuccess(self, test):
        super().addSuccess(test)
        self.succeeded = True

    def stopTest(self, test):
        super().stopTest(test)
        status, detail = "PASS" if self.succeeded else "INTERRUPTED", ""
        for label, entries, count in self.before:
            if len(entries) > count:
                status = label
                if label == "SKIP":
                    detail = f" — {entries[count][1]}"
                break
        if isinstance(sys.exc_info()[1], _Cancelled):
            status = "INTERRUPTED"
        if status != "INTERRUPTED":
            self.completed.append(test.id())
            self.active = None
        elapsed = time.perf_counter() - self.started
        self.progress(self.testsRun, f"{status:<6} {Runner._consoleName(test.id())} ({elapsed:.2f}s){detail}")


class Runner:
    """Discover test cases and run them with one explicit set of runner options."""

    def __init__(self, options=None):
        self.options = options
        self.console = sys.stderr

    def _progress(self, completed, line=""):
        if line and sys.stderr is not self.console:
            print(line, file=sys.stderr, flush=True)
        if getattr(self.options, "verbose", True):
            if line:
                print(line, file=self.console, flush=True)
        elif self.console.isatty():
            print(f"\rTests  {completed}/{self.total}", end="", file=self.console, flush=True)
        elif not completed:
            print(f"Running {self.total} test{'s' if self.total != 1 else ''}...", file=self.console, flush=True)

    @staticmethod
    def discover(directory, topLevel, pattern="*Tests.py", independentOnly=False, selection=None):
        suite = unittest.TestLoader().discover(str(directory), pattern=pattern, top_level_dir=str(topLevel))
        cases = list(Runner._cases(suite))
        if selection:
            failures = [case for case in cases if isinstance(case, unittest.loader._FailedTest)]
            cases = failures or Runner._select(cases, selection)
        if independentOnly:
            cases = [case for case in cases if not isinstance(case, IntegrationTestCase)]
        return unittest.TestSuite(Runner._checkedCases(cases))

    def run(self, suite):
        if sys.flags.optimize:
            raise RuntimeError("Run tests without Python -O; test assertions must remain enabled")
        cases = Runner._checkedCases(Runner._cases(suite))
        jobs = getattr(self.options, "jobs", 1)
        if jobs < 1:
            raise ValueError("jobs must be positive")
        names = Counter(Runner._consoleName(case.id()) for case in cases)
        for case in cases:
            if isinstance(case, ArtifactTestCase):
                case.options = copy(self.options)
                if case.options is not None:
                    short = Runner._consoleName(case.id())
                    case.options.case_name = getattr(self.options, "case_name", None) or (
                        short if names[short] == 1 else case.id()
                    )
        self.total = len(cases)
        self._progress(0)
        if jobs > 1 and len(cases) > 1:
            return self._runParallel(cases, jobs)
        result = _ConsoleResult(self._progress)
        report = {}
        try:
            unittest.TestSuite(cases).run(result)
        except _Cancelled:
            report["cancelled"] = True
        report.update(passed=result.wasSuccessful(), tests=len(result.completed), test_ids=result.completed)
        if report.get("cancelled"):
            self._incomplete(report, cases, {result.active})
        if result.skipped:
            report["skipped"] = [{"test": case.id(), "reason": reason} for case, reason in result.skipped]
        for name, entries in (("failures", result.failures), ("errors", result.errors)):
            if entries:
                report[name] = [{"test": case.id(), "traceback": text} for case, text in entries]
        evidence = {case.id(): case.evidence for case in cases if getattr(case, "evidence", None) is not None}
        if evidence:
            report["evidence"] = evidence
        return report

    @staticmethod
    def _incomplete(report, cases, started):
        report["passed"] = False
        completed = set(report["test_ids"])
        for case in cases:
            name = case.id()
            if name not in completed:
                key = "interrupted" if name in started else "unstarted"
                report.setdefault(key, []).append(name)

    def _runParallel(self, cases, jobs):
        # Start emulator work first; ordinary cases fill workers as they become free.
        scheduled = sorted(enumerate(cases), key=lambda item: not isinstance(item[1], EmulatorTestCase))
        reports = {}
        context = multiprocessing.get_context("spawn")
        receiver, sender = context.Pipe(duplex=False)
        # Each worker marks its own slot in startTest. A queued future can be
        # marked running by the pool before a worker actually starts the test.
        started = context.RawArray("b", len(cases))
        pool = ProcessPoolExecutor(
            max_workers=min(jobs, len(cases)), mp_context=context, initializer=_initWorker, initargs=(receiver, started)
        )
        pending = {}
        failure = None
        cancelled = False

        def collect(future):
            report, line = future.result()
            reports[pending[future]] = report
            self._progress(len(reports), line.rstrip())

        try:
            for index, case in scheduled:
                options = case.options if isinstance(case, ArtifactTestCase) else self.options
                pending[pool.submit(Runner._runCase, case.id(), options, index)] = index
            for future in as_completed(pending):
                collect(future)
        except _Cancelled:
            cancelled = True
        except Exception:
            failure = traceback.format_exc()
        finally:
            sender.close()
            pool.shutdown(wait=True, cancel_futures=True)
            receiver.close()
        # Preserve results already returned while shutdown was in progress.
        for future, index in pending.items():
            if index not in reports and not future.cancelled() and future.exception() is None:
                collect(future)
        ordered = [reports[index] for index in sorted(reports)]
        ids = [name for report in ordered for name in report["test_ids"]]
        combined = dict(passed=all(report["passed"] for report in ordered), tests=len(ids), test_ids=ids)
        for key in ("skipped", "failures", "errors"):
            entries = [entry for report in ordered for entry in report.get(key, [])]
            if entries:
                combined[key] = entries
        evidence = {name: value for report in ordered for name, value in report.get("evidence", {}).items()}
        if evidence:
            combined["evidence"] = evidence
        if failure or cancelled:
            if failure:
                combined.setdefault("errors", []).append(dict(test="TestKit worker pool", traceback=failure))
            if cancelled:
                combined["cancelled"] = True
            self._incomplete(combined, cases, {case.id() for i, case in enumerate(cases) if started[i]})
            for name in combined.get("interrupted", ()):
                self._progress(len(ids), f"INTERRUPTED  {Runner._consoleName(name)}")
        return combined

    @staticmethod
    def _runCase(name, options, index=None):
        global _workerIndex
        _workerIndex = index
        try:
            if _workerStop is not None and _workerStop.poll():
                raise KeyboardInterrupt
            # Capture the full worker transcript. The parent controls console verbosity.
            options = copy(options)
            options.jobs = 1
            options.verbose = True
            cases = list(Runner._cases(unittest.defaultTestLoader.loadTestsFromName(name)))
            with redirect_stderr(io.StringIO()) as output, redirect_stdout(output):
                report = Runner(options).run(cases)
            if report["test_ids"] != [name] and not all(
                isinstance(case, unittest.loader._FailedTest) for case in cases
            ):
                raise ValueError(f"Worker could not load the selected test: {name}")
            return report, output.getvalue()
        finally:
            _workerIndex = None

    @staticmethod
    def reportDirectory(artifacts, arguments=()):
        """Resolve the run's report directory using the CLI's output-name setting."""
        options, _ = _outputArguments().parse_known_args(arguments)
        return artifacts.outputDirectory(*((options.output_name,) if options.output_name is not None else ()))

    @staticmethod
    def _cases(suite):
        for item in suite:
            if isinstance(item, unittest.TestSuite):
                yield from Runner._cases(item)
            else:
                yield item

    @staticmethod
    def _consoleName(name):
        identity, separator, context = name.partition(" (")
        return ".".join(identity.split(".")[-2:]) + separator + context

    @staticmethod
    def _select(cases, name):
        qualified = [case for case in cases if case.id() == name or case.id().startswith(name + ".")]
        if qualified:
            return qualified
        selected = [case for case in cases if name in (type(case).__name__, Runner._consoleName(case.id()))]
        if not selected:
            raise ValueError(f"No tests match {name!r} in the selected scope")
        owners = {type(case).__module__ + "." + type(case).__qualname__ for case in selected}
        if len(owners) > 1:
            raise ValueError("Ambiguous short test name; use a full path: " + ", ".join(sorted(owners)))
        return selected

    @staticmethod
    def _checkedCases(cases):
        cases = list(cases)
        counts = Counter(case.id() for case in cases)
        if not counts:
            raise ValueError("No tests found in the selected scope")
        duplicates = sorted(name for name, count in counts.items() if count > 1)
        if duplicates:
            raise ValueError("Duplicate tests: " + ", ".join(duplicates))
        return cases


def _printHelp(parser, cases=(), selection=None):
    # The calling CLI supplies its own usage, heading and help flag.
    command = os.getenv("TESTKIT_HELP_COMMAND")
    formatter = argparse.HelpFormatter(parser.prog, max_help_position=30)
    formatter.start_section(argparse.SUPPRESS)
    formatter.add_arguments(
        action for action in parser._actions if not command or action.dest not in ("help", "artifacts")
    )
    formatter.end_section()
    if not command:
        print("Discover and run tests, optionally using linked build artifacts.\n")
        print(f"{terminalText('USAGE')}\n  python3 {sys.argv[0]} --directory DIR [flags]\n")
        print(terminalText("FLAGS"))
    print(formatter.format_help(), end="")
    if command:
        print("\n" + os.getenv("TESTKIT_EXAMPLES_HEADING", "EXAMPLES"))
        print(f"  $ {command} --preflight")
        if cases:
            case = cases[0]
            owner = type(case).__name__
            method = Runner._consoleName(case.id())
            owners = {type(other) for other in cases if type(other).__name__ == owner}
            if len(owners) > 1 or selection not in (None, owner, method):
                method = case.id()
            print(f"  $ {command} --test {method.rsplit('.', 1)[0]}")
            print(f"  $ {command} --test {method}")
        print(f"  $ {command} --jobs 1")
        print(f"  $ {command} --output-name nightly")


def _outputArguments():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--output-name", metavar="NAME", help="Save reports under tests/NAME")
    return parser


def main():
    parser = _outputArguments()
    parser.add_argument("--directory", type=Path, metavar="DIR", help="Discover tests in this directory")
    parser.add_argument("--test", metavar="TEST", help="Select a class, Class.method or full dotted path")
    parser.add_argument(
        "--top-level",
        type=Path,
        metavar="DIR",
        default=Path(__file__).resolve().parents[3],
        help="Set the import root for test discovery",
    )
    parser.add_argument("--pattern", default="*Tests.py", help="Match test files (default: %(default)s)")
    parser.add_argument("--jobs", type=int, default=1, metavar="N", help="Run up to N test workers")
    parser.add_argument(
        "--emulator-backend",
        choices=("atari800", "altirra"),
        metavar="NAME",
        default="atari800",
        help="Choose atari800 or altirra",
    )
    parser.add_argument("--emulator", metavar="PATH", help="Override the emulator executable")
    parser.add_argument("--artifacts", type=Path, metavar="PATH", help="Use artifacts.json or its directory")
    parser.add_argument("--unit-only", action="store_true", help="Run only tests that need no linked artifacts")
    parser.add_argument("--preflight", action="store_true", help="Check prerequisites without running tests")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show each test result and duration")
    parser.add_argument("-h", "--help", action="store_true", help="Show help for this command")
    initial, _ = parser.parse_known_args()
    if initial.directory is None:
        if initial.help:
            return _printHelp(parser)
        parser.error("the following arguments are required: --directory")
    if sys.flags.optimize and not initial.help:
        parser.error("Run tests without Python -O; test assertions must remain enabled")
    destination = None
    if initial.artifacts is not None and not initial.preflight and not initial.help:
        artifacts = Artifacts.load(initial.artifacts)
        run = (initial.output_name,) if initial.output_name is not None else ()
        destination = artifacts.outputDirectory(*run) / "report.json"
        destination.unlink(missing_ok=True)
    sys.path.insert(0, str(initial.top_level.resolve()))
    if not initial.directory.is_dir():
        parser.error(f"Test directory not found: {initial.directory}")
    try:
        suite = Runner.discover(
            initial.directory,
            initial.top_level,
            initial.pattern,
            independentOnly=initial.unit_only,
            selection=initial.test,
        )
    except (ValueError, ImportError) as error:
        parser.error(str(error))
    cases = list(Runner._cases(suite))
    discoveryFailed = any(isinstance(case, unittest.loader._FailedTest) for case in cases)
    registered = set()
    for owner in sorted(
        {type(case) for case in cases if isinstance(case, ArtifactTestCase)},
        key=lambda owner: owner.__module__ + owner.__name__,
    ):
        hook = owner.configureArguments
        implementation = getattr(hook, "__func__", hook)
        if implementation not in registered:
            hook(parser)
            registered.add(implementation)
    if initial.help:
        return _printHelp(parser, () if discoveryFailed else cases, initial.test)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.preflight:
        if not discoveryFailed:
            if any(getattr(case, "requiresCpu", False) for case in cases):
                from Library.TestKit.Emulation.Machine import Machine

                try:
                    Machine.validateEnvironment()
                except ValueError as error:
                    parser.error(str(error))
            if any(isinstance(case, EmulatorTestCase) for case in cases):
                from Library.TestKit.Emulation.Emulator import Emulator

                try:
                    Emulator.backend(args.emulator_backend).validateEnvironment(args.emulator)
                except (ValueError, OSError) as error:
                    parser.error(str(error))
            print(f"Ready: {len(cases)} test{'s' if len(cases) != 1 else ''} discovered")
            return
        # Report import errors without executing any successfully discovered tests.
        cases = [case for case in cases if isinstance(case, unittest.loader._FailedTest)]
    if any(isinstance(case, ArtifactTestCase) for case in cases) and args.artifacts is None:
        parser.error("Linked tests require --artifacts; use --unit-only for independent tests")
    runner = Runner(args)
    if destination is not None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.with_suffix(".log").unlink(missing_ok=True)
    with destination.with_suffix(".log").open("x") if destination else nullcontext() as log:
        with redirect_stderr(log or sys.stderr), redirect_stdout(log or sys.stderr):
            report = runner.run(cases)
        if not args.verbose and sys.stderr.isatty():
            print(file=sys.stderr)
        for key in ("failures", "errors"):
            for entry in report.get(key, ()):
                text = f"{entry['test']}\n{entry['traceback']}"
                print(text, file=sys.stderr)
                if log:
                    print(text, file=log)
        if destination is not None:
            writeJson(destination, report)
            count = report["tests"]
            status = "Passed" if report["passed"] else "Failed"
            if report.get("cancelled"):
                status = "Interrupted"
            details = [f"{count} test{'s' if count != 1 else ''} run"]
            for key in ("failures", "errors", "skipped", "interrupted", "unstarted"):
                total = len(report.get(key, ()))
                if total:
                    label = key.removesuffix("s") if total == 1 else key
                    details.append(f"{total} {label}")
            summary = ", ".join(details)
            print(f"{status}  {summary}", file=log)
            color = 92 if report["passed"] else 91
            path = destination.relative_to(Path.cwd()) if destination.is_relative_to(Path.cwd()) else destination
            print(f"{terminalText(status, color)}  {summary}\nReport  {path}", flush=True)
        else:
            print(json.dumps({key: value for key, value in report.items() if key != "evidence"}, indent=2))
    if report.get("cancelled"):
        raise SystemExit(130)
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":

    def cancel(signum, frame):
        # A second signal must not interrupt the first signal's cleanup.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        raise _Cancelled

    signal.signal(signal.SIGINT, cancel)
    signal.signal(signal.SIGTERM, cancel)
    try:
        if owner := os.environ.pop("TESTKIT_OWNER_FD", None):
            connection = Connection(int(owner), writable=False)
            if connection.poll():
                raise _Cancelled
            _watchOwner(connection)
        main()
    except KeyboardInterrupt:
        raise SystemExit(130)
