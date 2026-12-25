# Engineering conventions

Use these ordered tenets for small, measured changes that preserve behavior and ownership.

## Tenets

1. **One home for rules.** Core defines gameplay. Presentation and the Kernel
   consume its decisions.
2. **Design for the 6502.** Use static storage, explicit 8/16-bit widths and
   bounded work. Prefer tables, shifts and adds. Avoid dynamic allocation
   and hidden costs.
3. **Components own state.** Give each mutable decision one owner, including
   values patched into instruction operands. Only the owner writes it and
   enforces required sequences. Derive offsets and capacities with the layout.
   Use scalar calls and fixed storage in the game runtime. Avoid inheritance,
   callbacks and dynamic object graphs.
4. **Preserve determinism.** Identical seeds and inputs must preserve declared
   Core records. Explain and prove intentional changes. Never silently replace
   a golden baseline.
5. **Measure performance.** Report code, RAM and XEX sizes, cycles and cadence.
   Distinguish simulation ticks, preparation, acceptance and visible frames.
   Measure callers, rebuild and reuse paths, typical and worst cases. After
   relocation, check page crossings across the full data set and verify display
   deadlines. Keep setup work bounded too.
6. **Keep contracts current.** Document accepted designs before implementation.
   Reconcile them with the final source and measured behavior.
7. **Read clearly at both levels.** Show intent in Swift8 and make control flow,
   arithmetic widths, storage and cost apparent in both languages. Declare
   scratch before use. Document shared pointers and register lifetimes across
   calls. Check emitted addressing modes after moving assembly.
8. **Verify, not just inspect.** Compare state, pixels, lifecycle and timing
   with a known baseline. Exercise the claimed workload and use independent
   expected results. Visual review complements these checks.
9. **Avoid duplication.** Keep one definition, name and owner. Avoid extra
   buffers, aliases, wrappers and generated sources that hide dependencies.
   Extract shared mechanics when they simplify callers. Keep generic test
   support in TestKit and domain policy with the tests that need it.
10. **Keep dependencies directed.** Use lower-layer APIs and top-level
    mediators. Check assembly references as well as calls. Preserve only the
    explicit [architecture exceptions](Architecture.md#data-and-lifecycle-contracts).
11. **Keep types with owners.** Nest single-owner types. Share vocabulary
    where several components need it. Classify values with their type.
12. **Use consistent names.** Use full words, explicit units and the shared
    lifecycle vocabulary below.
13. **Approve added complexity first.** More code, new or split APIs, parameters,
    indirection or storage require an owner-approved benefit and cost proposal,
    even when faster.
14. **Design intentionally.** Use encapsulation and composition to clarify
    ownership. Preserve measured hardware trade-offs. Avoid speculative redesign.
15. **Validate where inputs enter or change.** Document the preconditions
    a caller guarantees. Recheck when a write, interrupt or change of scene
    can invalidate them. A valid address alone cannot establish valid contents.
16. **Prove fixed limits before removing runtime checks.** Use assembly
    assertions or independent tests across the full supported range. Enforce
    fixed timing constraints at link time. Test boundaries, overflow, alignment,
    page crossings and the first rejected value. Keep checks for variable inputs.
17. **Stop dependent work on failure.** Validate before mutation, propagate
    rejection through callers and perform required cleanup. Preserve unrelated
    work. Verify both the resulting state and which operations ran.
18. **Keep staged data valid through its last reader.** Owners resolve pending
    and committed values. Coordinators order readers and retirement, including
    interrupt handlers. Prove initialization and reset on every path. Test stale
    state, interruptions, retries and reuse after rejection.
19. **Use the simplest representation the operation needs.** Consume packed
    data directly where practical. Derive dependent values once. Keep independent
    limits distinct. Prove equivalence and measure the complete operation.

## Documentation

Write for the reader's task. A design document should explain the problem,
the chosen approach, the trade-offs and what must remain true across changes.

- Give each fact one authoritative home. Link to it from other documents.
- Keep numbers that define behavior or a constraint the reader must respect.
  A hardware limit can explain a design choice. A cycle count for a particular
  instruction sequence belongs beside the code.
- Link to source for algorithms, constants, layouts and calling conventions.
  Keep implementation rationale and subtle invariants close to their owner.
- Link to maintained tests for regression scenarios and acceptance thresholds.
  Describe what each check establishes and where its coverage ends.
- Use diagrams for relationships and tables for comparisons when they make
  the explanation shorter or easier to follow.
- Update the owning guide when a design or public contract changes. Remove
  obsolete explanations and duplication. Keep experiments and history in Git.

## Naming and source shape

- Use `UpperCamelCase` for types, `lowerCamelCase` for fields and methods,
  and `UPPER_SNAKE` for constants and enum cases. Patchable initialized settings retain constant-style names.
- Assembly entry points and data shared with Swift8 use `Module__lowerCamelCase`
  or `Module__UPPER_SNAKE` for constants. Preserve names required by the compiler,
  build tools, bootstrap and shared decoder.
- Private assembly procedures, data labels and scratch aliases use `snake_case`
  with the owning module or feature prefix, such as `scene_decode_stream`
  and `tile_map`. Reuse the owner's existing prefix. Inside a procedure, macro
  or named scope, local labels and aliases can omit the prefix.
- Prefix assembly labels used only as regression test observation points with
  `probe_`, as in `probe_display_enabled`. These labels emit no bytes. Keep them
  in the symbol table even when no instruction references them.
- Assembly macros and their parameters use `lowerCamelCase`. Prefix macro names with the owning
  component, screen or data format. Name the emitted data or runtime action. Immediately above
  each macro, add a one-line comment describing its purpose. Keep register and timing contracts nearby.
- Durations end in `_FRAMES`. Counts use `COUNT`, natural plurals or `<TABLE>_SIZE`.
  Queries use `is`/`has`/`at` or a present-tense verb and do not mutate state.
- Use imperative actions and past-tense notifications. `die` means death. `vanish`
  removes an actor without death. An action may return what it did.
- Follow the [shared presentation vocabulary](PresentationFlow.md#the-presentation-pipeline)
  for graphics and sound. Reserve `publication` for the moment a finished picture becomes visible.
- Name an operation for its responsibility to its caller. A presenter may
  prepare and submit in one `submit` call. A `prepare` method leaves submission
  of that work to its caller. Views compose with `prepare`, renderers draw
  with `render`. Give each layer only the operations it owns.
- Group public fields, private fields, public methods and private helpers. Callers
  precede helpers. Do not reorder storage or frozen Core merely to satisfy style.
- Use four-space Swift8 indentation, consistent assembly columns, one statement per
  line for multi-step blocks, one blank between groups/methods, and none before a
  closing brace. Wrap prose/Swift8 near 120 columns. Preserve useful data-row layout.
- Comments explain intent, invariants, units, ownership and non-obvious cost. Keep
  interrupt/carry/clobber/SMC, memory-layout and compiler-workaround details. Remove
  narration, stale alternatives and repeated history. Include purpose, ownership
  and dependencies in file headers. Document touched Kernel entry contracts.
- Tests use plain `assert` for preconditions and invariants. Infrastructure uses
  exceptions for invalid API inputs and failures that prevent test execution.
- Use `UpperCamelCase` for Python files and types, `lowerCamelCase` for game test methods and locals.
  Preserve external API names. Format Library/Tests with Black using
  `--line-length 120 --skip-magic-trailing-comma`. Keep the root build declaration
  compact near 120 columns.

## Ownership rules

Keep `Foo`'s Swift8 in `Foo.swift8` and assembly in `Foo.s` or `Foo+Feature.s`.
Public Kernel facades may inline-forward to the owning internal component. Measure
actual output. Do not implement another component's API in an unrelated assembly file.
Use `@volatile @address` for hardware registers, for example `@volatile @address(0xD300) var PORTA: UInt8`.
Swift8 uses `@address` only for placement. Mark interrupt-updated RAM such as the VBlank
clock `@volatile` too. Linked symbols own ordinary RAM.
Preserve [prepared View data and publication contracts](Architecture.md#data-and-lifecycle-contracts).

## Cleanup checklist

Identify callers, owners, layouts and unrelated changes before editing. Check
optional consumers before deleting unused symbols. Prefer dead-code removal,
narrower scope and `let`. Verify generated code because shorter source can cost
more RAM/cycles.

Preserve Core rules, storage/memory map, artwork and published releases unless
explicitly authorized. Move ownership without copying data. Never add padding,
aliases, file splits or emission tricks solely to force parity.
Measure approved refactors against the latest native baseline.

| Change | Required checks |
|---|---|
| Documentation | Links, whitespace and protected file hashes. |
| Layout or build | Clean build, unpack, boot and exact parity. |
| Runtime | Relevant Core, pixel, retry and timing checks plus measured costs. |

Reuse passing checks when executable inputs and dependencies are unchanged.
Distinguish synthetic instruction tests, emulator runs and real hardware.
Report only checks actually performed or validly reused. See the
[build and test guide](Build.md#tests).

Review the results of one or two optimization variants before seeking approval
for more. Record compiler problems even if the trigger is reverted. Include
a stable ID, compiler identity, reproduction, expected and actual behavior,
cost, workaround and status. Distinguish confirmed bugs, optimization symptoms
and unsupported features.
