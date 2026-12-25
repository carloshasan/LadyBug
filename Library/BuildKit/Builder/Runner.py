"""Runner.py
LadyBug build system

Run project commands and inspect or clean managed build output.

Ownership: Generic CLI parsing; no compiler, emulator or testing policy.
Dependencies: Project execution and managed output paths.
"""

import argparse
import sys
import time
from pathlib import Path

from Library import terminalText
from Library.BuildKit.Builder import Output
from Library.BuildKit.Toolchain import Commands

_BUILTINS = {"graph": "Show build dependencies", "clean": "Remove managed output"}


def run(graph):
    from Library.BuildKit.Builder import Executor

    rules = {node.name: node.rule for node in graph.builds}
    parser = argparse.ArgumentParser(usage="%(prog)s <command> [flags]", add_help=False, allow_abbrev=False)
    parser.add_argument("name", nargs="?")
    parser.add_argument(
        "--output", type=Path, metavar="DIR", default=(graph.root / graph.output_root / graph.name).resolve()
    )
    parser.add_argument("--build", dest="rebuild", action="store_true")
    parser.add_argument("-h", "--help", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args, arguments = parser.parse_known_args()
    for name, purpose in (("graph", "inspection"), ("clean", "cleanup")):
        if name in rules:
            parser.error(f"Build name {name!r} is reserved for {purpose}")
    name = args.name
    if args.verbose and (name is None or name in _BUILTINS):
        parser.error("--verbose requires a build command")
    if name is None:
        if arguments:
            parser.error("unrecognized arguments: " + " ".join(arguments))
        return _print_help(graph, name, rules)
    started = time.perf_counter()
    if name in _BUILTINS:
        if arguments or args.rebuild:
            if name == "clean":
                parser.error("clean accepts only --output and --help")
            parser.error("graph does not accept build or rule arguments")
        if args.help:
            return _print_help(graph, name, rules)
        try:
            if name == "graph":
                _show_graph(graph)
            else:
                resolved = Executor.resolve(graph)
                paths = Output.Layout(args.output, resolved.name, resolved.artifact)
                Executor.validate_output(resolved, paths)
                cleaned = paths.clean()
                print(f"Cleaned {paths.directory}" if cleaned else f"Nothing to clean in {paths.directory}")
        except (ValueError, OSError, Commands.CommandError) as error:
            parser.error(str(error))
        _print_elapsed(started)
        return

    if name not in rules:
        parser.error(f"Unknown build {name!r}; choose from: {', '.join(rules)}")
    if args.help:
        _print_help(graph, name, rules)
        arguments.insert(0, "--help")
    rule = rules[name]
    if args.verbose and not args.help and getattr(rule, "accepts_arguments", False):
        arguments.insert(0, "-v")
    delegated = getattr(rule, "reports_progress", False)
    tools = set() if args.verbose and not args.help and not delegated else None
    completed = False

    def step(stage, elapsed):
        nonlocal completed
        completed = True
        if tools is not None:
            tools.clear()
        if stage == name and delegated:
            return
        duration = terminalText(f"{elapsed:6.2f}s", 96)
        description = getattr(rules[stage], "description", "") or stage
        print(f"  {terminalText('✓', 92)} {description:<36} {duration}", flush=True)

    token = Commands.traced_tools.set(tools)
    try:
        paths = Output.Layout(args.output, graph.name, graph.artifact)
        if not args.help and graph.result and name == graph.result.name:
            print(terminalText(f"Building {paths.artifact}"), flush=True)
        result = Executor.execute(
            graph, paths, name, arguments=tuple(arguments), rebuild=args.rebuild, help_only=args.help, on_completed=step
        )
    except Commands.CommandError as error:
        parser.exit(2, f"{error}\n")
    except ValueError as error:
        parser.error(str(error))
    finally:
        Commands.traced_tools.reset(token)
    if args.help:
        return result
    if isinstance(result, Path) and result == paths.executable and result.is_file():
        path = result.relative_to(Path.cwd()) if result.is_relative_to(Path.cwd()) else result
        status = "Built" if completed else "Up to date"
        print(
            f"\n{terminalText(status, 92)}  {terminalText(path)}  ·  {result.stat().st_size:,} bytes"
            f"  ·  {time.perf_counter() - started:.2f}s"
        )
    else:
        if not completed:
            print(f"Up to date: {name}")
        if isinstance(result, Path) and not delegated:
            print(f"Output: {result}", flush=True)
        _print_elapsed(started)
    return result


def _print_elapsed(started):
    print(f"Elapsed: {time.perf_counter() - started:.2f}s", flush=True)


def _print_help(graph, name, rules):
    def section(title, lines):
        print(f"\n{terminalText(title)}")
        for line in lines:
            print(f"  {line}")

    prog = f"python3 {Path(sys.argv[0]).name}"
    descriptions = {key: getattr(rule, "description", "") for key, rule in rules.items()}
    descriptions.update(_BUILTINS)
    print("Build, test and run Atari 8-bit projects with BuildKit." if name is None else descriptions[name] or name)
    section("USAGE", [f"{prog} {name or '<command>'} [flags]"])
    if name is None:
        core = list(rules if graph.commands is None else graph.commands) + list(_BUILTINS)
        extra = [key for key in rules if key not in core]
        width = max(len("-v, --verbose"), max(map(len, descriptions)) + 1)
        for title, keys in (("CORE COMMANDS", core), ("ADDITIONAL COMMANDS", extra)):
            if keys:
                section(title, (f"{key + ':':<{width}}  {descriptions[key]}".rstrip() for key in keys))

    flags = {}
    if name != "graph":
        flags["--output DIR"] = f"Output directory (default: {graph.output_root / graph.name})"
    if name not in _BUILTINS:
        flags["--build"] = "Force rebuilding selected dependencies"
        if not getattr(rules.get(name), "accepts_arguments", False):
            flags["-v, --verbose"] = "Show each tool’s first command per stage"
    flags["-h, --help"] = "Show help for this command"
    section("FLAGS", (f"{flag:<13}  {description}" for flag, description in flags.items()))
    if name is None:
        examples = [graph.result.name] if graph.result else []
        section("EXAMPLES", (f"$ {prog} {key}" for key in (*examples, "graph", "clean --help")))
        section("LEARN MORE", [f"Use `{prog} <command> --help` for details about a command."])
    print(flush=True)


def _show_graph(graph):
    """Inspect the lowered graph without validating tools or touching output files."""
    from Library.BuildKit.Builder.Executor import Executor, resolve
    from Library.BuildKit.Builder.Nodes import input_paths

    if not graph.builds:
        print("No builds configured.")
        return
    graph = resolve(graph)
    executor = Executor(graph, graph.builds[0].name)
    files = []
    for name, value in executor.nodes.items():
        for path in input_paths(value):
            if path.is_relative_to(graph.root):
                path = path.relative_to(graph.root)
            files.append((name, path))
    if graph.target_name is not None:
        print(f"Target: {graph.target_name}")
    if graph.artifact is not None:
        print(f"Output: {graph.artifact}")
    has_metadata = graph.target_name is not None or graph.artifact is not None
    if files:
        print("\nInputs:" if has_metadata else "Inputs:")
        width = max(len(name) for name, _ in files)
        for name, path in files:
            print(f"  {name:<{width}}  {path}")
    rows = [("INPUT", "RULE", "OUTPUT")]
    for name, edge in executor.producers.items():
        refs = executor.dependencies[name]
        inputs = " + ".join(refs) or "(literal inputs)"
        rule = type(edge.rule).__name__
        rows.append((inputs, rule, name))
    input_width = max(len(row[0]) for row in rows)
    rule_width = max(len(row[1]) for row in rows)
    print("\nDependencies:" if has_metadata or files else "Dependencies:")
    for index, (inputs, rule, output) in enumerate(rows):
        arrow = " " if index == 0 else "→"
        print(f"  {inputs:<{input_width}}  {arrow}  {rule:<{rule_width}}  {arrow}  {output}")
