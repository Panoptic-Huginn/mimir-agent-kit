---
description: Mode-gated ISO Ada 2022 and SPARK 2014 safety, style, memory, concurrency, and C/MMIO boundary invariants.
trigger: glob
globs: "*.ads, **/*.ads, *.adb, **/*.adb, *.gpr, **/*.gpr, alire.toml, **/alire.toml, gnat.adc, **/gnat.adc"
---

# Ada 2022 & SPARK 2014 Safety & Idiom Invariants

When editing or verifying Ada/SPARK sources (`*.ads`, `*.adb`), `*.gpr`, `alire.toml`, or `gnat.adc`, enforce these mode-gated invariants:

1. **Universal Ada 2022 Invariants**:
   - Compile under ISO Ada 2022 (`pragma Ada_2022;` / `-gnat2022`), omit `-gnatX` / `-gnatX0` by default, and **never** pass `-gnatI` (disables representation clauses).
   - Keep `alr` and `.gpr` OS-agnostic (`Compiler'Local_Configuration_Pragmas`, never `Builder'Global_Configuration_Pragmas` or home paths) with `-gnatwa -gnatwe -gnatVa` and `gnatformat` (`Width => 100`, `Indentation => 3`).
   - Use `Convention => C` with `Interfaces.C.C_bool`, explicit rep clauses, and `'Valid` / `'Valid_Scalars` (`http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-13-9-2.html`), plus `Object_Size`, `Bit_Order`, and `Volatile` + `Full_Access_Only` on MMIO registers.
   - Preserve port-80 `http://www.ada-auth.org/standards/ada22.html` (`22rm_w_amd1/html/RM-TOC.html`; never `https://` on `www.ada-auth.org` or `class="Honey"` links) and `https://docs.adacore.com/spark2014-docs/html/lrm/index.html`.

2. **SPARK Formal Mode (`gnatprove` / `sparklib` / `SPARK_Mode => On`)**:
   - Keep `SPARK_Mode => On` monotonic (`On -> Off` isolated to private parts/bodies with `--` justification) and require 4-arg `pragma Annotate` rationales (no silent VC waivers or unjustified `pragma Assume`), verified via `alr gnatprove --checks-as-errors=on --proof-warnings=on --warnings=error --report=all` + `audit_spark_proofs.py --strict`.
   - Pair `Jorvik` / `Ravenscar` (`http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-D-13.html`), zero-heap (`No_Allocators`, `No_Secondary_Stack`, `No_Implicit_Heap_Allocations`), `-gnato11`, and `SPARKLIB_MODE = "light"` with `Potentially_Invalid` (`https://docs.adacore.com/spark2014-docs/html/lrm/representation-issues.html#data-validity`) and SPARK's 5 volatile properties (`Async_Readers`, `Async_Writers`, `Effective_Reads`, `Effective_Writes`, `No_Caching`). Route to `/ada-spark-pro` and `spark-proof-verifier`.

3. **Idiomatic Ada 2022 Mode (pure Ada 2022 crates without `SPARK_Mode`)**:
   - Never force `SPARK_Mode => On` or `No_Allocators` / `No_Secondary_Stack`; enforce `-gnata -gnato13`, Hot/Cold error triad, `Limited_Controlled` RAII, `Ada.Containers` / `Bounded_*`, `Subpools`, and `--  SAFETY:` comments on unchecked features.
   - Use `protected` / `Bounded_Synchronized_Queues` tasking, verify with `GNAT.Debug_Pools` + ASan/UBSan (`audit_ada_quality.py --strict`), and route to `/ada-pro` and `ada-idiom-verifier`.
