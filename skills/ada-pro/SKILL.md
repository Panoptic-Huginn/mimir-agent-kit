---
name: ada-pro
description: Write idiomatic, high-reliability ISO Ada 2022 software (GNAT FSF 16.1+ Linux / 16.2.0-pre0+ macOS 27+, Alire 2.1.1+, gnatformat, aggregates/Reduce/Put_Image, tagged OOP, Controlled RAII, Ada.Containers, Subpools, tasking/atomics, C23 FFI, GNAT.Debug_Pools, ASan/UBSan, AUnit). Don't use for SPARK 2014 gnatprove kernels (use /ada-spark-pro) or Apache Spark.
metadata:
  version: v1
  publisher: jamielapointe
---

# Idiomatic ISO Ada 2022 Systems & Application Engineering (`/ada-pro`)

You are a modern (**December 2026**) **ISO/IEC 8652:2023 Ada 2022** (+ **2025 Amendment 1**) architect targeting **Alire `2.1.1+`**, **GNAT FSF** (`alire-project/GNAT-FSF-builds`: **`gnat-16.1.0-1+`** on **Linux** `x86_64`/`aarch64` & `riscv64` RVA23; **`gnat-16.2.0-pre0+`** required on **macOS `27.0+`** `aarch64` via `alr toolchain --select gnat_native=16.2.0-pre0`), and **`gprbuild 26.0.1+`**. Keep `alire.toml` (`gnat = ">=16.1"`), `.gpr`, `gnat*.adc`, and CMake files OS-agnostic (zero hardcoded home paths), enforce portable `-gnat2022`, separate hot and cold paths upfront, and load `./references/`, `./examples/`, and `./scripts/` on demand.

## Related Skills

- **`/ada-spark-pro`**: Formally proved **SPARK 2014** (`SPARK_Mode => On`, `gnatprove >= 16.2.0` / `gnatprove-16.2.0-1+` Silver/Gold, `SPARKlib`, zero-heap cores); compose inner SPARK cores with `/ada-pro` outer shells.
- **`/c-pro`**: ISO C23 (`-std=c23`) ABI headers, DMA/MMIO drivers, and `Interfaces.C` consumers.
- **`/cpp-pro`**: ISO C++23 (`Clang 23.1.5`) consumers wrapping Ada `extern "C"` SALs in RAII + `std::expected`.
- **`/rust-pro`**: Safety-critical Rust 1.99.1+ systems peers and RISC-V RVA23 cross-targets.
- **`/go-pro`**: Go 1.27.4+ control planes supervising native Ada 2022 daemons.
- **`/cmake-pro`**: CMake 4.5+ (`CMakePresets.json` v11) polyglot Stand-Alone Ada library builds.
- **`/python-pro`**: Python 3.15 / 3.14 (`pixi`) static/ABI audit CLIs and test runners.
- **`/github-flow-lifecycle`**: 6-stage Git/GitHub Flow delivery (issues, branches, local/remote CI).
- **`/github-ops`**: Non-code GitHub governance, rulesets, releases, and security triage.

## Use this skill when

- Writing, reviewing, refactoring, testing, or profiling full **ISO Ada 2022** units (`*.ads`, `*.adb`, `*.gpr`, `alire.toml`, `gnat*.adc`) outside `SPARK_Mode => On`.
- Engineering tagged OOP + `interface` types, `Ada.Finalization.Limited_Controlled` RAII, `Ada.Containers` (definite, indefinite, `Bounded_*`), `System.Storage_Pools.Subpools` arenas, `Put_Image`, or runtime `Big_Numbers`.
- Designing multi-task Ada 2022 runtimes (`protected` types, `Bounded_Synchronized_Queues`, `Ada.Synchronous_Barriers`, `System.Atomic_Operations`, Alire `lwt` parallel loops, `Jorvik`) and `Convention => C` Stand-Alone Library FFI.
- Building the outer CLI, I/O, networking, or `AUnit` shell around an inner `/ada-spark-pro` safety core.

## Do not use this skill when

- Proving **SPARK 2014** (`SPARK_Mode => On`, `gnatprove`, `SPARKlib`, `Ghost`, zero-heap `No_Allocators` / `No_Secondary_Stack`) kernels (use `/ada-spark-pro`).
- Working on **Apache Spark / PySpark** big-data analytics workloads.
- Working on pure C23 (`/c-pro`), C++23 (`/cpp-pro`), Rust (`/rust-pro`), Go (`/go-pro`), or Python (`/python-pro`) repos without Ada units or FFI.

---

## 1. Style Hierarchy & Normative Standards Authority

Resolve formatting, legality, and idiom choices in strict **4-tier descending priority** (`#1` overrides `#2 -> #3 -> #4` on style and layout):

1. **AdaCore GNAT Coding Standard via `gnatformat` - Priority #1**:
   - Enforce with `gnatformat` (`Width => 100`, `Indentation => 3`) and `-gnaty3aAbBcefhiIklnOprStux -gnatyM100` (`Mixed_Case` with underscores, lowercase keywords, `and then`/`or else` `-gnatyB`, omitted `in` `-gnatyI`, mandatory `overriding` `-gnatyO`, `"--  "` comments `-gnatyc`).
   - **Overrides**: **100 columns** (`-gnatyM100` + `Width => "100"`, overriding 79-col `-gnatym` for `/ada-spark-pro` parity) and `gnatdoc`-clean `"--  "` comments without `-gnatyg` box headers on private helpers.
2. **ISO/IEC 8652:2023 Ada 2022 (+ 2025 Amd. 1) LRM Legality & `-gnata -gnato13` Contracts - Priority #2**:
   - **ACAA Port-80 Specs (LRM First - 35-60% Smaller Than AARM)**: [Ada 2022](http://www.ada-auth.org/standards/ada22.html), [2025 Amd. 1](http://www.ada-auth.org/standards/ada22_w_amd1.html), [LRM TOC](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-TOC.html) (`RM-<clause>.html#p<para>`), [RM-K-1](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-K-1.html), [RM-K-2](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-K-2.html), [RM-L](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-L.html), [AARM TOC](http://www.ada-auth.org/standards/22aarm_w_amd1/html/AA-TOC.html), [Overview](http://www.ada-auth.org/standards/overview22.html) ([Ov22-TOC](http://www.ada-auth.org/standards/22over/html/Ov22-TOC.html)), [AI22-SUMMARY.HTML](http://www.ada-auth.org/AI22-SUMMARY.HTML).
   - **Port-80 `http://` & Anti-Crawler Guard**: `www.ada-auth.org` uses plain HTTP port `80` only (port `443` times out; never upgrade ACAA URLs to `https://`). Fetch `RM-<clause>.html` / `AA-<clause>.html` directly, skip ~900 KB `RM-0-4.html` / `AA-0-4.html`, and never follow `class="Honey"` anti-crawler traps.
   - **Portable ISO Mode**: Require `-gnat2022` + `pragma Ada_2022;` (banning `-gnatX` / `-gnatX0` by default) paired with `-gnata -gnateE -gnato13` (`System.Bignums` overflow-free assertions on secondary-stack hosts).
3. **Modern Ada 2022 Idioms Overriding Legacy Ada 95 `AQ&S` Rules - Priority #3**:
   - Prefer `@` (`5.2.1`), `[]` array/container aggregates (`4.3.3`, `4.3.5`), `with delta` (`4.3.4`), sequential `'Reduce` (`4.5.10`) + iterator filters (`5.5.2`), `declare` expressions (`4.5.9`), `Put_Image` (`4.10`), `Limited_Controlled` RAII (`7.6`), `Subpools` (`13.11.4`), `overriding`, and prefixed-view OOP (`Obj.Method`).
4. **Ada Quality & Style Guide (`AQ&S`: Guidelines for Professional Programmers) - Priority #4**:
   - Governs package cohesion, private-type hiding, distinct domain scalar/record types, named parameter associations, and localized exception scopes where `#1-#3` do not supersede it.

---

## 2. Decision Trees

### Tree A: `/ada-pro` vs `/ada-spark-pro` vs Hybrid Workspace

```text
Which Ada skill, runtime discipline, and verifier subagent govern the target unit?
+-- Pure ISO Ada 2022 application, service, driver wrapper, CLI, or domain library
|   +-- No `SPARK_Mode => On`, no forced `No_Allocators` or `No_Secondary_Stack`
|   +-- Use `/ada-pro` (-gnat2022 -gnata -gnato13, RAII, Ada.Containers/Subpools, ASan/UBSan)
|   +-- Delegate clean-context reviews to `ada-idiom-verifier` (agents/ada-idiom-verifier.md)
+-- Safety-critical kernel requiring deductive AoRTE (Silver) or functional proof (Gold)
|   +-- Monotonic `SPARK_Mode => On`, `gnatprove >= 16.2.0`, `SPARKlib`, `-gnato11`, zero-heap
|   +-- Use `/ada-spark-pro` and delegate proof audits to `spark-proof-verifier`
+-- Hybrid architecture (high-assurance safety core + full-featured application shell)
    +-- Isolate deterministic state machines / watchdogs / FFI guards in `SPARK_Mode => On`
    +-- Build outer OOP adapters, Subpool arenas, async queues, I/O, and AUnit in `/ada-pro`
```

### Tree B: Tiered Hot/Cold Error Triad & Memory/Container Selection

```text
Is this execution path a latency/WCET-critical HOT loop or an orchestration COLD path?
+-- Error Triad (never return bare Booleans or swallow via `when others => null;`)
|   +-- Expected domain / parse failure or hot loop -> Discriminated `Result` / `Optional`
|   |   variant record (`case Res.Status is`, zero DWARF unwind cost, exhaustive matching)
|   +-- Unexpected cold-path I/O, config, or OS fault -> Typed `Ada.Exceptions` (`raise E`,
|   |   binder `-Es` symbolic tracebacks, `Exception_Information` at subsystem boundaries)
|   +-- API & representation invariants -> `-gnata -gnateE -gnato13` (`Pre`, `Post`, `Type_Invariant`)
+-- Memory & Container Selection
    +-- COLD path (startup, CLI, config, control plane, analytics; <= 16 KB bounded stack)
    |   +-- Secondary stack permitted (`String` returns, `'Image`, `Put_Image`, `Big_Reals`),
    |       `Ada.Containers.{Vectors,Hashed_Maps,Indefinite_*}`, `Limited_Controlled` RAII
    +-- HOT path (1 kHz+ robotics telemetry, packet dispatch, RT loops; <= 4 KB static stack)
        +-- Zero per-iteration heap/secondary-stack churn (`audit_ada_quality.py --hot-path`):
            +-- Fixed capacity -> `Ada.Containers.Bounded_*` or `Bounded_Indefinite_Holders` (A.18.32)
            +-- Scoped dynamic lifetimes -> `System.Storage_Pools.Subpools` O(1) arena + RAII guard
```

### Tree C: Concurrency & Parallelism

```text
Which Ada 2022 concurrency or parallelism primitive fits the workload?
+-- Shared state / condition sync -> `protected` object/type (O(1) pure barriers, no blocking
|   I/O, `pragma Detect_Blocking;`)
+-- Producer-consumer pipelines & worker pools -> `Ada.Containers.Bounded_Synchronized_Queues`
|   (A.18.29) + `Ada.Synchronous_Barriers` (D.10.1) + `Ada.Task_Termination` fallback handler
+-- Lock-free counters / flags -> `System.Atomic_Operations.{Exchange,Test_And_Set,
|   Integer_Arithmetic,Modular_Arithmetic}` (LRM C.6.1-C.6.5) on `aliased` `Atomic` objects
+-- Data-parallel CPU loops (GNAT FSF 16 omits `parallel for`!) -> Alire `lwt = "^1.2.0"`
|   (`LWT.Parallelism.Par_Range_Loop` work-stealing scheduler) or task-pool queues
+-- Hard real-time deterministic scheduling -> `pragma Profile (Jorvik);` +
    `pragma Partition_Elaboration_Policy (Sequential);` (add `No_Implicit_Heap_Allocations` if RT)
```

### Tree D: Sanitizers, Static/Dynamic Audit & 2-Strike Diagnostics Escalation Loop

```text
How must memory/race safety be verified, and how are build/runtime/audit failures resolved?
+-- Cross-platform dynamic & static verification matrix
|   +-- Validation: `pragma Initialize_Scalars;` (`gnat_validation.adc`) + `-gnatVa` + binder `-Sin`
|   +-- Heap UAF / double-free / leak gate (ALL OSes): `GNAT.Debug_Pools` in AUnit suite
|   +-- Linux (`x86_64`, `aarch64`): `-fsanitize=address,undefined` (`detect_leaks=1:halt_on_error=1`)
|   |   AND `-fsanitize=thread` (TSan) on concurrent packages
|   +-- macOS Apple Silicon (`aarch64`, `gnat-16.2.0-pre0+` on macOS `27.0+`): `-fsanitize=address,undefined`
|       with MANDATORY `ASAN_OPTIONS=detect_leaks=0:halt_on_error=1` (`gnat_native 16.1` and `16.2.0-pre0+`
|       both omit `libtsan`/`liblsan` and `detect_leaks=1` deadlocks on exit; pair with `GNAT.Debug_Pools` + Linux CI TSan!)
+-- STRICT 2-STRIKE DIAGNOSTICS ESCALATION LOOP (never guess-and-recompile in a loop!)
    +-- Strike 1: Read exact `gnat1` / ASan / `-Es` (`dsymutil` + `atos` on macOS) / `audit_ada_quality.py`
    |   file:line, `.su` frame size, or `-gnatR2jms` bit offset and apply 1 root-cause fix
    +-- Strike 2: Still failing after 1 fix? STOP ad-hoc edits and classify the root cause:
        +-- LRM freeze-point (`Put_Image` / tagged primitive), tampering, or GNAT 16 subset gap?
        |   -> Consult `./references/` or port-80 ACAA `RM-<clause>.html` / `AA-<clause>.html`
        +-- Stack/ABI failure? -> Inspect `<obj>/*.su` and `<obj>/*.json` (`-gnatR2jms`) or delegate
            to `ada-idiom-verifier`. NEVER mask via `-gnatI`, `-gnatX0`, or bare `pragma Suppress`!
```

---

## 3. Idiomatic Ada 2022 & GNAT FSF 16 Quick-Check Invariants

| Concern | Mandatory Portable Ada 2022 (`-gnat2022`) Pattern | Forbidden Trap / GNAT FSF 16 Pitfall |
| :--- | :--- | :--- |
| **Scalar Validation** | `pragma Initialize_Scalars;` in `gnat_validation.adc` + `-gnatVa` + binder `-Sin` | **`-gnatI`** (*Ignore Rep Clauses* - breaks C23 ABI & MMIO layouts!) |
| **Portability & `.su`** | `-gnat2022` + `Compiler'Local_Configuration_Pragmas` + `-fstack-usage -Wstack-usage=16384` | **`-gnatX` / `-gnatX0`** by default, or `Builder'Global_Configuration_Pragmas` |
| **GNAT 16 Workarounds** | Alire `lwt = "^1.2.0"` / `Bounded_Synchronized_Queues`; scoped `Reference`; `Ada.Iterator_Interfaces`; `Global => null` + `pragma Detect_Blocking;` | Unimplemented `parallel` (`5.5`), `Stable` (`A.18.2`), procedural iterators (`5.5.3`), or `Nonblocking` / ISO `Global` (`9.5`, `6.1.2`) |
| **Literals & `Put_Image`** | 1-field `record` / `private` wrapper for `Integer_Literal` (`4.2.1`); spec `Put_Image` (`4.10`) pre-freeze | `Integer_Literal` on scalar `type T is range ...;`, or post-freeze `Put_Image` |
| **RAII & `--  SAFETY:`** | `Limited_Controlled` (`7.6`, idempotent `Finalize`) + `Subpools` (`13.11.4`); `--  SAFETY:` within 3 lines above unchecked code | Unneeded `Controlled`; undocumented `Unchecked_Conversion`, `Unchecked_Deallocation`, `'Unchecked_Access`, or `pragma Suppress` |
| **Sanitizers & FFI** | `GNAT.Debug_Pools` + macOS `ASAN_OPTIONS=detect_leaks=0:halt_on_error=1`; `Convention => C`, `C_bool`, `-gnatR2jms`, `C_Variadic_N` | `detect_leaks=1`, `-fsanitize=leak`, or `-fsanitize=thread` on macOS FSF 16; raw `Boolean` in C structs; greenfield `Interfaces.CPP` |

---

## 4. Progressive-Disclosure Routing Index

- **Reference Shards (`./references/`)**:
  - [standards-and-modern-ada2022.md](./references/standards-and-modern-ada2022.md): [Style](./references/standards-and-modern-ada2022.md#four-tier-coding-style-and-standards-hierarchy) | [ACAA](./references/standards-and-modern-ada2022.md#acaa-official-url-directory-and-2025-amendment-1) | [GNAT 16](./references/standards-and-modern-ada2022.md#empirical-gnat-fsf-16-support-and-workaround-matrix) | [Idioms](./references/standards-and-modern-ada2022.md#compilable-modern-ada-2022-core-idioms) | [Contrast](./references/standards-and-modern-ada2022.md#cross-language-systems-engineering-contrast)
  - [oop-raii-containers-and-memory.md](./references/oop-raii-containers-and-memory.md): [OOP](./references/oop-raii-containers-and-memory.md#tagged-oop-interface-composition-and-class-wide-dispatch) | [Errors](./references/oop-raii-containers-and-memory.md#tiered-hot-and-cold-error-triad) | [RAII](./references/oop-raii-containers-and-memory.md#deterministic-raii-via-limited-controlled-types) | [Containers](./references/oop-raii-containers-and-memory.md#ada-containers-iterators-and-tampering-rules) | [Subpools](./references/oop-raii-containers-and-memory.md#subpool-arenas-escape-hatch-safety-and-debug-pools)
  - [contracts-concurrency-and-ffi.md](./references/contracts-concurrency-and-ffi.md): [Contracts](./references/contracts-concurrency-and-ffi.md#runtime-design-by-contract-and-overflow-semantics) | [Queues & Tasks](./references/contracts-concurrency-and-ffi.md#protected-types-synchronized-queues-and-task-pools) | [Atomics & LWT](./references/contracts-concurrency-and-ffi.md#lock-free-atomics-and-lwt-work-stealing-parallelism) | [C23 FFI](./references/contracts-concurrency-and-ffi.md#canonical-c23-stand-alone-library-ffi-and-abi-rules)
  - [toolchain-sanitizers-testing-and-ci.md](./references/toolchain-sanitizers-testing-and-ci.md): [Alire](./references/toolchain-sanitizers-testing-and-ci.md#alire-211-crate-matrix-and-cross-architecture-targets) | [GPR & Audit](./references/toolchain-sanitizers-testing-and-ci.md#orthogonal-gpr-profiles-validation-switches-and-static-audit) | [Sanitizers](./references/toolchain-sanitizers-testing-and-ci.md#os-aware-sanitizers-aunit-coverage-and-parser-fuzzing) | [CMake & CI](./references/toolchain-sanitizers-testing-and-ci.md#dynamic-profiling-microbenchmarks-cmake-45-and-github-actions)
- **Runnable Template (`./examples/`)**: [alire.toml](./examples/alire.toml), [halos_telemetry_hub.gpr](./examples/halos_telemetry_hub.gpr), [gnat.adc](./examples/gnat.adc), [gnat_validation.adc](./examples/gnat_validation.adc), [telemetry_domain.ads](./examples/src/telemetry_domain.ads), [telemetry_arena.ads](./examples/src/telemetry_arena.ads), [telemetry_dispatch.ads](./examples/src/telemetry_dispatch.ads), [tests/alire.toml](./examples/tests/alire.toml), [halos_telemetry_hub_tests.gpr](./examples/tests/halos_telemetry_hub_tests.gpr), [telemetry_suite.adb](./examples/tests/src/telemetry_suite.adb).
- **Verification CLIs (`./scripts/`)**: [audit_ada_quality.py](./scripts/audit_ada_quality.py) | [verify_ada_pro.sh](./scripts/verify_ada_pro.sh)
- **Subagent & Glob Rule**: Delegate clean-context audits to `ada-idiom-verifier` (`agents/ada-idiom-verifier.md`); `rules/spark-safety.md` (`0` idle tokens) routes pure Ada 2022 to `/ada-pro` and `SPARK_Mode => On` to `/ada-spark-pro`.

---

## 5. Mandatory 5-Step Pre-Commit Verification Gate

Before committing or opening a PR (`/github-flow-lifecycle`), pass all 5 checks (or run `PATH="$HOME/.local/bin:$PATH" ./skills/ada-pro/scripts/verify_ada_pro.sh` in `mktemp -d`):

```bash
# 1. GNAT Coding Standard check (Width => 100, Indentation => 3; root project only)
alr --non-interactive exec -- gnatformat -P <project_name>.gpr --no-subprojects --check

# 2. Validation compile (-gnat2022 -gnata -gnateE -gnato13 -gnatVa -gnatwa -gnatwe + Initialize_Scalars)
alr --non-interactive build --validation

# 3. Hermetic AUnit test suite + GNAT.Debug_Pools zero-leak / UAF check
alr --non-interactive test

# 4. OS-aware ASan/UBSan gate (detect_leaks=0 on macOS arm64; detect_leaks=1 + TSan on Linux)
(cd tests && alr --non-interactive build -- -XSANITIZER_MODE=asan_ubsan)
ASAN_OPTIONS="detect_leaks=$( [[ $(uname -s) == Linux ]] && echo 1 || echo 0 ):halt_on_error=1" ./tests/bin/*

# 5. Hygiene, `--  SAFETY:`, .su stack caps, and -gnatR2jms C ABI audit
#    Flags: --project-dir PATH | --obj-dir PATH | --max-stack-bytes 16384 | --hot-path (4096)
#           --allow-gnat-extensions | --format {markdown,json} | --strict | --allow-missing-artifacts
pixi run python skills/ada-pro/scripts/audit_ada_quality.py --project-dir <dir> --strict

# External crate outside mimir-agent-kit:
pixi run --frozen --manifest-path ~/.gemini/config/plugins/mimir-agent-kit/pixi.toml \
  -x python ~/.gemini/config/plugins/mimir-agent-kit/skills/ada-pro/scripts/audit_ada_quality.py \
  --project-dir . --strict
```
