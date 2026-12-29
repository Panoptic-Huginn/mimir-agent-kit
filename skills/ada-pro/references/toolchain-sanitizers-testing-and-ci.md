# Alire 2.1.1 Toolchain, Sanitizers, AUnit, Profiling, CMake 4.5, and CI

This reference specifies the **December 2026 Alire (`alr 2.1.1+`) and GNAT FSF** (`alire-project/GNAT-FSF-builds`: **`gnat-16.1.0-1+`** on Linux; **`gnat-16.2.0-pre0+`** required on **macOS `27.0+`**) crate matrix (including **RISC-V RVA23**), the orthogonal **`Build_Profile` x `Sanitizer_Mode` `.gpr`** architecture, the bundled [audit_ada_quality.py](../scripts/audit_ada_quality.py) and [verify_ada_pro.sh](../scripts/verify_ada_pro.sh) verification CLIs, the empirically verified **Linux vs macOS Apple Silicon sanitizer matrix**, dedicated **coverage (`gnatcov`/`gcovr`) and parser fuzzing (`AFL++`/`libFuzzer`)** workflows, **dynamic profilers and `Ada.Real_Time` p99.9 microbenchmarks**, **CMake 4.5+** polyglot integration, and **GitHub Actions CI**. Return to [SKILL.md](../SKILL.md) for top-level decision trees and [alire.toml](../examples/alire.toml) / [halos_telemetry_hub.gpr](../examples/halos_telemetry_hub.gpr) for the runnable crate.

## Alire 2.1.1 Crate Matrix and Cross-Architecture Targets

Invoke `gprbuild`, `gnatformat`, and test runners through `alr` (`PATH="$HOME/.local/bin:$PATH"`) so Alire manages hermetic, OS-agnostic environments across **Linux** (`x86_64`, `aarch64`, `riscv64` RVA23) and **macOS** (`aarch64` Apple Silicon):

| Role | Verified Alire Crate (`stable-1.4.0+`) | Platform & Dependency Topology Notes |
| :--- | :--- | :--- |
| **Package & Toolchain CLI** | `alr 2.1.1+` ([alire.ada.dev/docs](https://alire.ada.dev/docs/)) | Zero hardcoded compiler or SDK paths in `.gpr` or `CMakeLists.txt`. |
| **Native Ada 2022 Compiler** | `gnat = ">=16.1"` (`gnat_native >= 16.1.0` Linux; `gnat_native = "16.2.0-pre0"`+ macOS `27.0+`) | [alire-project/GNAT-FSF-builds](https://github.com/alire-project/GNAT-FSF-builds/releases): **Linux** (`x86_64`, `aarch64`) uses **`gnat-16.1.0-1+`**; **macOS `27.0+`** (e.g., macOS `27.3` Apple Silicon) **requires `gnat-16.2.0-pre0+`** to resolve macOS 27 SDK/build issues (macOS 15/26 used `gnat-16.1.0-1+`; select via `alr toolchain --select gnat_native=16.2.0-pre0`). |
| **Multilanguage Builder** | `gprbuild = "26.0.1"` ([gprbuild_ug.html](https://docs.adacore.com/gprbuild-docs/html/gprbuild_ug.html)) | Orchestrates Ada 2022 + C23 compilation, binder flags, and Stand-Alone Library archives. |
| **GNAT Formatter (Priority #1)** | `gnatformat_bin = "^26.0.0"` (`gnatformat = "^26.0.0"`) | Include `gnatformat_bin = "^26.0.0"` in `[[depends-on]]` so `alr --non-interactive exec -- gnatformat -P <crate>.gpr --no-subprojects --check` formats only root project sources without traversing external Alire deps (`aunit`, `lwt`) or compiling Libadalang from source. |
| **Unit Testing Harness** | `aunit = "^26.0.0"` ([tests/alire.toml](../examples/tests/alire.toml)) | Pin inside an isolated **`tests/alire.toml`** sub-crate (`[[actions]] type = "test"` in root `alire.toml`) so library consumers stay stdlib-only! |
| **Work-Stealing Parallelism** | `lwt = "^1.2.0"` | Portable multicore work-stealing loops replacing unimplemented GNAT 16 `parallel for`. |
| **Coverage, Docs & AST Tools** | `gnatcov_bin = "^26.2.1"`, `gnatdoc_bin = "^26.0.0"`, `libadalang_tools = "^26.0.0"` | Dedicated CI structural coverage (`stmt+decision`), API documentation, and `gnatcheck`/`gnatmetric` AST audits. |
| **Linux RISC-V RVA23 Target** | System/Pixi `riscv64-linux-gnu-gnat-16` (`-march=rva23u64 -mabi=lp64d`) | Cross-build via `gprbuild --target=riscv64-linux-gnu` and execute `AUnit` binaries under `qemu-riscv64 -L /usr/riscv64-linux-gnu`. |

---

## Orthogonal GPR Profiles Validation Switches and Static Audit

### Orthogonal `Build_Profile` x `Sanitizer_Mode` `.gpr` Template

Compare directly against [halos_telemetry_hub.gpr](../examples/halos_telemetry_hub.gpr), [gnat.adc](../examples/gnat.adc) (`pragma Ada_2022;`), [gnat_validation.adc](../examples/gnat_validation.adc) (`pragma Ada_2022; pragma Initialize_Scalars;`), and [halos_telemetry_hub_tests.gpr](../examples/tests/halos_telemetry_hub_tests.gpr):

- **NEVER use `-gnatI`**: In GNAT, `-gnatI` means **Ignore All Representation Clauses** (silently discarding `Size`, `Convention => C` record bit offsets, and MMIO addresses!). Detect uninitialized scalars via **`pragma Initialize_Scalars;`** in `gnat_validation.adc` bound to `Compiler'Local_Configuration_Pragmas` + `-gnatVa` + binder `-Sin` (or `-Sev`).
- **Pair `-fstack-usage` with `-Wstack-usage=16384`**: In GNAT FSF 16, `-Wstack-usage=16384` warns on oversized frames during compilation but emits **zero `.su` files** unless `-fstack-usage` is also passed! Always include both switches so `audit_ada_quality.py --strict` can audit `<obj>/*.su`.
- **NEVER use `Builder'Global_Configuration_Pragmas`**: Binding configuration pragmas globally forces restrictions onto external `with`-ed Alire dependencies (`aunit`, `lwt`); always use `Compiler'Local_Configuration_Pragmas`.
- **MacOS `dsymutil` + `atos` Symbolication**: Pass `-Es` in `package Binder` everywhere for symbolic exception tracebacks; on macOS Mach-O binaries where `-Es` prints raw hex frames, run `dsymutil tests/bin/<runner>` and symbolicate via `atos -o tests/bin/<runner>.dSYM/Contents/Resources/DWARF/<runner> -l <load_addr> <addrs...>`.

```ada
project Halos_Telemetry_Hub is
   type Build_Profile_Kind is ("development", "validation", "release");
   Build_Profile : Build_Profile_Kind := external ("HALOS_TELEMETRY_HUB_BUILD_PROFILE",
                                                   external ("BUILD_PROFILE", "development"));
   type Sanitizer_Kind is ("none", "asan_ubsan", "tsan", "coverage");
   Sanitizer_Mode : Sanitizer_Kind := external ("SANITIZER_MODE", "none");

   Common_Switches :=
     ("-gnat2022", "-gnatW8", "-gnatwa", "-gnatwe",
      "-gnaty3aAbBcefhiIklnOprStux", "-gnatyM100",
      "-fstack-usage", "-Wstack-usage=16384", "-gnatR2jms", "-g");

   Sanitizer_Switches := ();
   case Sanitizer_Mode is
      when "none"       => Sanitizer_Switches := ();
      when "asan_ubsan" => Sanitizer_Switches := ("-fsanitize=address,undefined", "-fno-omit-frame-pointer");
      when "tsan"       => Sanitizer_Switches := ("-fsanitize=thread", "-fno-omit-frame-pointer");
      when "coverage"   => Sanitizer_Switches := ("--coverage");
   end case;

   package Compiler is
      case Build_Profile is
         when "validation" =>
            for Local_Configuration_Pragmas use "gnat_validation.adc";
            for Default_Switches ("Ada") use Common_Switches
              & ("-O1", "-gnata", "-gnateE", "-gnato13", "-gnatVa") & Sanitizer_Switches;
         when "development" =>
            for Local_Configuration_Pragmas use "gnat.adc";
            for Default_Switches ("Ada") use Common_Switches
              & ("-O0", "-gnata", "-gnateE", "-gnato13", "-gnatVa") & Sanitizer_Switches;
         when "release" =>
            for Local_Configuration_Pragmas use "gnat.adc";
            for Default_Switches ("Ada") use Common_Switches
              & ("-O3", "-gnatn", "-ffunction-sections", "-fdata-sections") & Sanitizer_Switches;
      end case;
   end Compiler;

   package Binder is
      case Build_Profile is
         when "validation" => for Default_Switches ("Ada") use ("-Es", "-Sin");
         when others       => for Default_Switches ("Ada") use ("-Es");
      end case;
   end Binder;

   package Linker is
      for Default_Switches ("Ada") use Sanitizer_Switches;
   end Linker;

   package Format is
      for Width use "100";
      for Indentation use "3";
   end Format;
end Halos_Telemetry_Hub;
```

### FSF vs GNAT Pro Static-Analysis Parity & `audit_ada_quality.py` CLI

Commercial AdaCore GNAT Pro ships proprietary **GNAT SAS / CodePeer** (`gnatsas`), which is **not** distributed in open-source Alire FSF toolchains. On GNAT FSF 16 (`gnat-16.1.0-1+` on Linux, `gnat-16.2.0-pre0+` on macOS `27.0+`), combine `-gnatwa -gnatwe -gnatVa`, `-fstack-usage -Wstack-usage=16384`, `-gnatR2jms`, `libadalang_tools` (`gnatcheck`), `/ada-spark-pro` (`gnatprove >= 16.2.0` / `gnatprove-16.2.0-1+` for safety cores), and the bundled Python 3.15 black-box CLI [audit_ada_quality.py](../scripts/audit_ada_quality.py):

- **Supported CLI Flags**: `--project-dir PATH` (default `.`), `--obj-dir PATH` (auto-discovers `<dir>/obj` and `<dir>/tests/obj`, skipping `alire/`), `--max-stack-bytes INT` (`16384` host default permitting bounded secondary-stack cold frames), `--hot-path` (`4096` B max stack **and** `static`-only `.su` frames, rejecting `dynamic` / `dynamic,bounded`), `--allow-gnat-extensions`, `--format {markdown,json}`, `--strict`, `--allow-missing-artifacts`.
- **4 Automated Audits**: (1) `.gpr` / `.adc` hygiene (rejects `-gnatI`, `-gnatX*`, `Builder'Global_Configuration_Pragmas`, leaked home paths, missing `-gnat2022` / `pragma Ada_2022`); (2) `--  SAFETY:` escape-hatch justifications across all 9 unchecked constructs; (3) `.su` stack frame bounds; (4) `-gnatR2jms` JSON representation audit correlating `Convention => C` record declarations in `*.ads` with `Object_Size` / `Value_Size` / `record` field bit spans (`Position`, `First_Bit`, `Size`) to reject unintended padding holes and un-waived `Convention => CPP`.

---

## OS-Aware Sanitizers AUnit Coverage and Parser Fuzzing

### Empirically Verified GNAT FSF 16 (`16.1.0-1+` Linux / `16.2.0-pre0+` macOS `27.0+`) Sanitizer Matrix

| Sanitizer / Heap Gate | Linux (`x86_64`, `aarch64` - `gnat-16.1.0-1+`) | macOS Apple Silicon (`aarch64-apple-darwin` - `gnat-16.1` & `gnat-16.2.0-pre0+`) | Mandatory Cross-Platform Rule |
| :--- | :--- | :--- | :--- |
| **ASan + UBSan** (`-fsanitize=address,undefined`) | **Supported** (`ASAN_OPTIONS=detect_leaks=1:fast_unwind_on_malloc=0:halt_on_error=1`) | **Supported ONLY with `ASAN_OPTIONS=detect_leaks=0:halt_on_error=1`** | Darwin `detect_leaks=1` aborts/deadlocks on exit across `gnat_native 16.1` and `16.2.0-pre0+`! `verify_ada_pro.sh` toggles `detect_leaks` via `uname -s`, pairing Linux LSan with scoped `LSAN_OPTIONS` suppressions for `GNAT.Debug_Pools` quarantine and AUnit 26 harness bookkeeping so first-party leaks still fail. |
| **Standalone LSan** (`-fsanitize=leak`) | Supported (`liblsan` shipped) | **Not shipped in `gnat_native 16.1` or `16.2.0-pre0+`** (`liblsan` absent; link failure) | Never rely on `-fsanitize=leak` on macOS. |
| **TSan** (`-fsanitize=thread`) | **Supported** (`-XSANITIZER_MODE=tsan`; wrap with `setarch "$(uname -m)" -R` on Linux >= 6.6 high-entropy ASLR kernels) | **Not shipped in `gnat_native 16.1` or `16.2.0-pre0+`** (`ld: library 'tsan' not found`) | `verify_ada_pro.sh` guards Linux TSan with `setarch "$(uname -m)" -R` when permitted to avoid high-entropy PIE mapping aborts; enforce `GNAT.Debug_Pools` locally on macOS + mandatory Linux `tsan` job in GitHub Actions CI. |
| **`GNAT.Debug_Pools`** (AUnit heap pool) | **Supported** (deterministic UAF, double-free, byte-exact leak count) | **Supported** (primary deterministic Darwin leak/UAF detector!) | Always include a `GNAT.Debug_Pools` test case inside [telemetry_suite.adb](../examples/tests/src/telemetry_suite.adb). |

### Dedicated CI Structural Coverage (`gnatcov` & `gcovr`) and Parser Fuzzing

Keep instrumentation-heavy coverage and fuzzing in dedicated CI workflows so local pre-commit ([verify_ada_pro.sh](../scripts/verify_ada_pro.sh)) finishes in seconds:

- **`gnatcov` (`gnatcov_bin = "^26.2.1"`, Statement + Decision)**: Run `alr exec -- gnatcov instrument -P tests/halos_telemetry_hub_tests.gpr --level=stmt+decision --dump-trigger=atexit`, build with `--src-subdirs=gnatcov-instr --implicit-with=gnatcov_rts`, execute the AUnit runner to emit `*.srctrace`, and enforce thresholds via `alr exec -- gnatcov coverage -P tests/halos_telemetry_hub_tests.gpr --level=stmt+decision --annotate=xcov+ *.srctrace`. (Alternatively build `-XSANITIZER_MODE=coverage` and run `gcovr --fail-under-line 90`.)
- **Wire-Parser Fuzzing (`AFL++` & `libFuzzer` Single-ASan-Runtime Rule)**: Export a stateless `Convention => C` byte-slice entry point (`int halos_fuzz_parse(const uint8_t *data, size_t len)`) from an encapsulated Stand-Alone Library. When driving Ada with Clang **`libFuzzer`** (`clang -fsanitize=fuzzer`), **never** compile the Ada archive with GCC `-fsanitize=address` (linking GCC `libasan` and Clang `libclang_rt.asan` into one process corrupts shadow memory immediately!). Either link an un-instrumented `-gnata -gnatVa -gnato13` Ada SAL into `clang -fsanitize=fuzzer`, or fuzz pure GCC-ASan binaries under **`AFL++`** (`afl-fuzz`).

---

## Dynamic Profiling Microbenchmarks CMake 4.5 and GitHub Actions

### Dynamic CPU, Allocation, and `Ada.Real_Time` p99.9 Profiling

- **Linux**: `perf record -F 999 -g --call-graph dwarf -- ./tests/bin/telemetry_suite` -> `perf script | stackcollapse-perf.pl | flamegraph.pl > profile.svg`, plus Valgrind (`valgrind --tool=memcheck --leak-check=full`, `--tool=helgrind`, `--tool=callgrind`, `--tool=massif`) on un-sanitized `-g -O2` builds.
- **macOS Apple Silicon**: `xcrun xctrace record --template 'Time Profiler' --launch -- ./tests/bin/telemetry_suite` (or `'Allocations'`), `sample <pid> 5`, and `MallocStackLogging=1 leaks --atExit -- ./tests/bin/telemetry_suite`.
- **Monotonic `Ada.Real_Time.Clock` Latency Microbenchmarks**: Always benchmark hot subprograms with `Ada.Real_Time.Clock` (never wall-clock `Ada.Calendar.Clock`), discarding warm-up runs and writing results to a `Volatile` sink so `-O3` cannot elide the call:

```ada
pragma Ada_2022;
with Ada.Containers.Generic_Array_Sort;
with Ada.Real_Time; use Ada.Real_Time;

procedure Latency_Bench_Template is
   Samples : constant := 1_000;
   type Span_Array is array (1 .. Samples) of Duration;
   procedure Sort_Spans is new Ada.Containers.Generic_Array_Sort (Positive, Duration, Span_Array);
   Timings : Span_Array := [others => 0.0];
   Sink    : Integer    := 0 with Volatile;
   T0      : Time;
begin
   for Warmup in 1 .. 250 loop
      Sink := @ + Warmup;
   end loop;
   for I in Timings'Range loop
      T0          := Clock;
      Sink        := @ + I;
      Timings (I) := To_Duration (Clock - T0);
   end loop;
   Sort_Spans (Timings);
   pragma Assert (Timings (999) < 0.001); --  p99.9 < 1 ms smoke budget
end Latency_Bench_Template;
```

### Polyglot CMake 4.5+ Integration (`cmake/AdaTargets.cmake`) & GitHub Actions Matrix

Embed encapsulated Ada 2022 Stand-Alone Libraries into `/cmake-pro` (`CMake 4.5+`, `CMakePresets.json` v11) with `CONFIGURE_DEPENDS` over all Ada manifests and sources:

```cmake
# cmake/AdaTargets.cmake (CMake 4.5+)
find_program(ALR_EXECUTABLE NAMES alr PATHS "$ENV{HOME}/.local/bin" REQUIRED)
set(ADA_CRATE_DIR "${CMAKE_SOURCE_DIR}/halos_telemetry_hub")
set(ADA_STATIC_LIB "${ADA_CRATE_DIR}/lib/libhalos_telemetry_hub.a")

file(GLOB_RECURSE ADA_INPUTS CONFIGURE_DEPENDS
    "${ADA_CRATE_DIR}/alire.toml" "${ADA_CRATE_DIR}/*.gpr"
    "${ADA_CRATE_DIR}/gnat*.adc" "${ADA_CRATE_DIR}/src/*.ads" "${ADA_CRATE_DIR}/src/*.adb")

add_custom_command(
    OUTPUT "${ADA_STATIC_LIB}"
    COMMAND "${ALR_EXECUTABLE}" --non-interactive build --release
    DEPENDS ${ADA_INPUTS}
    WORKING_DIRECTORY "${ADA_CRATE_DIR}"
    COMMENT "Building encapsulated Ada 2022 Stand-Alone Library via Alire"
    VERBATIM
)
add_custom_target(ada_telemetry_build DEPENDS "${ADA_STATIC_LIB}")
add_library(Halos::TelemetryHub STATIC IMPORTED GLOBAL)
add_dependencies(Halos::TelemetryHub ada_telemetry_build)
set_target_properties(Halos::TelemetryHub PROPERTIES
    IMPORTED_LOCATION "${ADA_STATIC_LIB}"
    INTERFACE_INCLUDE_DIRECTORIES "${ADA_CRATE_DIR}/include")
```

Gate every PR across **`ubuntu-26.04`** (`x86_64`), **`ubuntu-26.04-arm`** (`aarch64`), and **`macos-latest`** (`aarch64` Apple Silicon) in GitHub Actions (`alire-project/setup-alire@v4`) by running [verify_ada_pro.sh](../scripts/verify_ada_pro.sh) (`gnatformat --no-subprojects --check`, `--validation`, `AUnit` + `GNAT.Debug_Pools`, OS-aware `ASan/UBSan`, Linux `TSan`, and `audit_ada_quality.py --strict`).
