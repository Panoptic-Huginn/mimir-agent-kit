# Alire Toolchain, GNATprove >= 16.2.0 Switches, and CMake 4.5 Integration

This reference specifies the verified **December 2026 Alire (`alr 2.1.1+`)** crate matrix, `.gpr` compiler/overflow/prover switches, automatic **SARIF** output and the bundled `../scripts/audit_spark_proofs.py` verification CLI, and incremental **CMake 4.5+** Stand-Alone Library integration. Return to [SKILL.md](../SKILL.md) for top-level decision trees and [alire.toml](../examples/alire.toml) / `../examples/halos_spark_safety.gpr` for copy-ready project templates.

## Alire 2.1.1 and GNAT FSF 16 Crate Matrix

Always invoke `gprbuild`, `gnatprove`, and `gnatformat` through `alr` (`PATH="$HOME/.local/bin:$PATH"`) so Alire injects reproducible, OS-agnostic toolchain environments across **Apple Silicon macOS (`aarch64-apple-darwin`)** and **Linux (`x86_64`, `aarch64`, `riscv64`)**:

| Role | Alire Crate & Verified Version (`stable-1.4.0`) | Architecture & Platform Notes |
| :--- | :--- | :--- |
| **Package & Toolchain CLI** | `alr 2.1.1+` ([alire.ada.dev/docs](https://alire.ada.dev/docs/)) | Never hardcode machine-local toolchain directories in `.gpr` or CMake files. |
| **Native Ada 2022 Compiler** | `gnat = ">=16.1"` (`gnat_native >= 16.1.0` Linux; `gnat_native = "16.2.0-pre0"`+ macOS `27.0+`) | [alire-project/GNAT-FSF-builds](https://github.com/alire-project/GNAT-FSF-builds/releases) GCC 16 FSF Ada 2022 (`SPARK 25` + `SPARK 26`): **Linux** (`x86_64`, `aarch64`) uses **`gnat-16.1.0-1+`**; **macOS `27.0+`** (e.g., macOS `27.3` Apple Silicon) **requires `gnat-16.2.0-pre0+`** to fix macOS 27 SDK/build issues (macOS 15/26 used `gnat-16.1.0-1+`; select via `alr toolchain --select gnat_native=16.2.0-pre0`). Both macOS `gnat_native 16.1` and `16.2.0-pre0+` omit `libtsan`/`liblsan` (`ASAN_OPTIONS=detect_leaks=0:halt_on_error=1` + `GNAT.Debug_Pools`). |
| **64-Bit Arm Bare-Metal** | `gnat_aarch64_elf >= 16.1.0` (`gnat-16.1.0-1+`) | 64-bit Armv8-A / Armv8-R / Armv9 safety islands (`light-cortex-a*` / `light-tasking-*`). |
| **32-Bit Arm Bare-Metal** | `gnat_arm_elf >= 16.1.0` (`gnat-16.1.0-1+`) | 32-bit Arm Cortex-R52 / Cortex-M real-time safety microcontrollers. |
| **64-Bit RISC-V Bare-Metal** | `gnat_riscv64_elf >= 16.1.0` (`gnat-16.1.0-1+`) | 64-bit RISC-V (including RVA23 & Functional Safety Island MCUs). |
| **Formal Verification Engine** | `gnatprove = ">=16.2.0"` (`gnatprove-16.2.0-1+` Nov 2026) | Ships **Why3 + `cvc5 1.4.2`, `Z3 5.4.1`, `Alt-Ergo v2.6.5`**. **No `colibri` binary is shipped in FSF builds** (never pass `colibri` in `--prover=`). Linux `16.2.0` `z3` links `glibc >= 2.38` (`x86_64`) / `2.39` (`aarch64`, Ubuntu 24.04+); `16.1.0` is retained strictly as a legacy-host fallback only for external Linux hosts with `glibc < 2.38`. |
| **Formal Companion Library** | `sparklib = "^16.1.0"` (`16.1.0`) | Set `SPARKLIB_MODE = "light"` and `SPARKLIB_BUILD = "Production"` in `[gpr-set-externals]` whenever `No_Allocators` / `No_Secondary_Stack` apply (`"full"` compiles heap/`Controlled` containers; project assertions stay active via `gnat.adc`). |
| **Multilanguage Builder** | `gprbuild = "26.0.1"` ([gprbuild_ug.html](https://docs.adacore.com/gprbuild-docs/html/gprbuild_ug.html)) | Coordinates Ada 2022, C23, and ASM builds plus Stand-Alone Library encapsulation. |
| **Formatter & Unit Tests** | `gnatformat = "26.0.0"` / `gnatformat_bin = "26.0.0"`, `aunit = "26.0.0"` | Prefer prebuilt `gnatformat_bin` in CI to avoid compiling Libadalang from source; run `alr --non-interactive exec -- gnatformat -P <crate>.gpr --no-subprojects --check` so external Alire deps (`sparklib`, `aunit`) are not traversed. |

---

## GPR Compiler Overflow Modes and Prove Switches

### Mandatory `.gpr` Hygiene & `Local_Configuration_Pragmas`

Compare your `.gpr` directly against `../examples/halos_spark_safety.gpr` and [gnat.adc](../examples/gnat.adc):

1. **`Compiler'Local_Configuration_Pragmas` (Not `Builder'Global_Configuration_Pragmas`)**: Attaching `gnat.adc` (`No_Allocators`, `No_Secondary_Stack`) to `Builder'Global_Configuration_Pragmas` forces restrictions onto external `with`-ed crates and fails compilation when external units declare secondary-stack helpers. Bind `for Local_Configuration_Pragmas use "gnat.adc";` inside `package Compiler` so restrictions govern your crate's own units cleanly.
2. **Zero Hardcoded Host Linker Paths**: Never hardcode `-B/Library/Developer/CommandLineTools/usr/bin` or Linux distro paths inside `package Linker`.
3. **Overflow Mode vs `No_Secondary_Stack` Trap (`-gnato11` vs `-gnato13`)**:

| Switch / `Overflow_Mode` ([en/source/overflow_modes.html](https://docs.adacore.com/spark2014-docs/html/ug/en/source/overflow_modes.html)) | Intermediate Arithmetic Behavior | `No_Secondary_Stack` Compatible Under `-gnata`? | Policy |
| :--- | :--- | :--- | :--- |
| **`-gnato11`** + `General => Strict, Assertions => Strict` | Base-type hardware width (`64`-bit on `Long_Long_Integer`) everywhere | **Yes** | Safe default when contracts stay within 64-bit bounds. |
| **`-gnato11`** + `General => Strict, Assertions => Minimized` | `64`-bit `Long_Long_Integer` promotion inside assertions when needed; **no `System.Bignums`** | **Yes** (used in [gnat.adc](../examples/gnat.adc)) | **Recommended zero-heap setting**; use `SPARK.Big_Integers` under `Ghost => Static` for unbounded math! |
| **`-gnato13`** or `Assertions => Eliminated` | Arbitrary-precision runtime bignums via `System.Bignums` inside executable `-gnata` assertions | **NO - violates `No_Secondary_Stack`!** | Only usable on host targets that permit secondary-stack allocation. |

### Required `Compiler`, `Prove`, and `Format` GPR Packages

```ada
project Halos_Spark_Safety is
   package Compiler is
      for Local_Configuration_Pragmas use "gnat.adc";
      for Default_Switches ("Ada") use
        ("-gnat2022",       --  ISO/IEC 8652:2023 Ada 2022 mode
         "-gnatW8",         --  UTF-8 source encoding
         "-gnatwa",         --  Enable standard warnings
         "-gnatwe",         --  Treat warnings as errors
         "-gnatw.X",        --  Silence local-exception notes under No_Exception_Propagation
         "-gnatVa",         --  All runtime validity checks in validation builds
         "-gnato11",        --  Strict hardware overflow checks (No_Secondary_Stack safe)
         "-gnata",          --  Enable runtime contracts in validation profile
         "-ffunction-sections", "-fdata-sections",
         "-fcallgraph-info=su,da", "-Wframe-larger-than=4096",
         "-gnaty3aAbBcefhiIklnOprStux", "-gnatyM100");
   end Compiler;

   package Prove is
      for Proof_Switches ("Ada") use
        ("--mode=all",                  --  Stone + Bronze + Silver + Gold
         "--prover=cvc5,z3,altergo",    --  gnatprove >= 16.2.0 SMT portfolio (never add colibri)
         "--checks-as-errors=on",       --  Exit non-zero on any unproved VC!
         "--proof-warnings=on",         --  Detect vacuous preconditions & dead branches
         "--warnings=error",            --  Fail on flow/proof warnings
         "--report=all");               --  Write full VC + prover table to gnatprove.out
   end Prove;

   package Format is
      for Width use "100";
   end Format;
end Halos_Spark_Safety;
```

### `gnatprove` `--level=0..4` Expansion & Diagnostic Switches

Understanding `--level` ([en/source/how_to_run_gnatprove.html](https://docs.adacore.com/spark2014-docs/html/ug/en/source/how_to_run_gnatprove.html)) prevents premature waivers when `--level=2` hits a step limit:

| `--level` | Prover Sequence (`gnatprove >= 16.2.0`) | Per-VC Timeout / Step Budget | Recommended Usage |
| :---: | :--- | :--- | :--- |
| **`0`** | `cvc5` only | ~1 s (fast 1-prover smoke pass) | Rapid syntax + trivial AoRTE check on large crates (`-u <file.adb>`). |
| **`1`** | `cvc5`, `z3` (`per_check`) | ~1-2 s, counterexamples off by default | Tight edit-compile-prove inner loop. |
| **`2`** | `cvc5`, `z3`, `altergo` (`progressive`) | ~5 s multi-solver split | **Standard interactive development gate** (`alr gnatprove --level=2 -j0`). |
| **`3`** | `cvc5`, `z3`, `altergo` (`progressive`) | ~20 s + deeper quantifier instantiation | Complex array frame invariants and modular bit-vector proofs. |
| **`4`** | `cvc5`, `z3`, `altergo` (`progressive`) | ~60 s maximum automatic step budget | **Mandatory CI / pre-commit sign-off gate** before considering lemmas. |

Targeted debugging switches: `-u <unit.adb>` (single unit), `--limit-line=<file>:<line>` or `--limit-subp=<file>:<line>` (re-prove one VC in <2 s), `--proof=progressive` (splits conjunctions on failure) or `--proof=per_path` (isolates path-specific VC failures), and `--check-counterexamples=on` (validates SMT counterexamples via giant-step execution).

---

## SARIF Output and Audit SPARK Proofs CLI

`gnatprove >= 16.2.0` (`gnatprove-16.2.0-1+`, `SPARK 26`) automatically writes `<obj_dir>/gnatprove/gnatprove.sarif` (SARIF v2.1.0 with rule IDs, physical locations, and counterexample paths) alongside `<obj_dir>/gnatprove/gnatprove.out`. Instead of dumping raw thousand-line proof logs into context, execute the stdlib-only Python `>= 3.14` / `3.15` black-box CLI `../scripts/audit_spark_proofs.py`:

```bash
# Supported CLI flags:
#   --project-dir PATH            Crate root (default ".")
#   --obj-dir PATH                Explicit object dir (auto-discovers obj/gnatprove otherwise)
#   --format {markdown,json}      Compact <60-line Markdown digest (default) or structured JSON
#   --strict                      Exit 1 on unproved VCs, warnings, undocumented waivers, or ghost leaks
#   --allow-missing-artifacts     Permit source-only waiver audit before gnatprove has run
#   --check-ghost-stripping PATH  Scan .o / .a / ELF symbols via nm for residual ___ghost_ symbols

# 1. Inside mimir-agent-kit (uses Pixi Python 3.15):
pixi run python skills/ada-spark-pro/scripts/audit_spark_proofs.py \
  --project-dir skills/ada-spark-pro/examples --strict

# 2. From an external Alire crate workspace (bypasses macOS /usr/bin/python3 3.9.6):
pixi run --frozen --manifest-path ~/.gemini/config/plugins/mimir-agent-kit/pixi.toml \
  -x python ~/.gemini/config/plugins/mimir-agent-kit/skills/ada-spark-pro/scripts/audit_spark_proofs.py \
  --project-dir . --format json --strict
```

When `--format json` is passed, `audit_spark_proofs.py` emits deterministic top-level keys (`project_dir`, `artifacts_found`, `sarif_path`, `out_path`, `unproved_checks`, `unproved_count`, `warnings_count`, `prover_stats`, `waivers`, `undocumented_waivers_count`, `ghost_symbols`, `ghost_symbols_found`, `passed`). Every `SPARK_Mode_Off`, `Pragma_Assume`, `Potentially_Invalid` (checked for `'Valid` / `'Valid_Scalars`), and 4-arg `Pragma_Annotate` (`False_Positive` / `Intentional`) is inventoried with `file:line` and `justified` status. Run `../scripts/verify_spark_ada.sh` to stage `examples/` in an isolated `mktemp -d` directory and execute `alr build --validation`, `alr gnatprove`, and `audit_spark_proofs.py --strict` without dirtying the Git working tree.

---

## Hybrid Alire and CMake 4.5 Integration

When embedding an encapsulated Stand-Alone SPARK static library (`Library_Kind => "static"`, `Library_Standalone => "encapsulated"`, `Library_Auto_Init => "True"`) into a C23/C++23 CMake 4.5+ (`/cmake-pro`) build, **always** pass all Ada sources and manifests to `add_custom_command(DEPENDS ...)` via `CONFIGURE_DEPENDS` so editing any `.ads`, `.adb`, `.gpr`, `alire.toml`, or `gnat.adc` triggers incremental re-proof and archive rebuild:

```cmake
# cmake/SparkTargets.cmake (CMake 4.5+)
find_program(ALR_EXECUTABLE NAMES alr PATHS "$ENV{HOME}/.local/bin" REQUIRED)

set(SPARK_CRATE_DIR "${CMAKE_SOURCE_DIR}/halos_spark_safety")
set(SPARK_STATIC_LIB "${SPARK_CRATE_DIR}/lib/libhalos_spark_safety.a")

file(
    GLOB_RECURSE SPARK_SOURCE_INPUTS
    CONFIGURE_DEPENDS
    "${SPARK_CRATE_DIR}/alire.toml"
    "${SPARK_CRATE_DIR}/*.gpr"
    "${SPARK_CRATE_DIR}/gnat.adc"
    "${SPARK_CRATE_DIR}/src/*.ads"
    "${SPARK_CRATE_DIR}/src/*.adb"
)

add_custom_command(
    OUTPUT "${SPARK_STATIC_LIB}"
    COMMAND
        "${ALR_EXECUTABLE}" --non-interactive gnatprove
        --level=4 --prover=cvc5,z3,altergo
        --checks-as-errors=on --proof-warnings=on --warnings=error -j0
    COMMAND "${ALR_EXECUTABLE}" --non-interactive build --release
    DEPENDS ${SPARK_SOURCE_INPUTS}
    WORKING_DIRECTORY "${SPARK_CRATE_DIR}"
    COMMENT "Proving (gnatprove --level=4) and building encapsulated SPARK static library"
    VERBATIM
)

add_custom_target(spark_safety_build DEPENDS "${SPARK_STATIC_LIB}")

add_library(Halos::SparkSafety STATIC IMPORTED GLOBAL)
add_dependencies(Halos::SparkSafety spark_safety_build)
set_target_properties(
    Halos::SparkSafety
    PROPERTIES
        IMPORTED_LOCATION "${SPARK_STATIC_LIB}"
        INTERFACE_INCLUDE_DIRECTORIES "${SPARK_CRATE_DIR}/include"
)
```
