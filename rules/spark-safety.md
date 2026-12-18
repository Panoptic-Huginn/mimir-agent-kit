---
description: Deterministic SPARK 2014 and Ada 2022 formal verification, zero-allocation, and C/MMIO boundary invariants.
trigger: glob
globs: "*.ads, **/*.ads, *.adb, **/*.adb, *.gpr, **/*.gpr, alire.toml, **/alire.toml, gnat.adc, **/gnat.adc"
---

# SPARK 2014 & Ada 2022 Safety Invariants

When authoring, reviewing, or proving Ada/SPARK sources (`*.ads`, `*.adb`), GPRbuild projects (`*.gpr`), `alire.toml`, or `gnat.adc`, enforce these invariants:

1. **Ada 2022 & Monotonic `SPARK_Mode => On` Default**:
   - Compile under Ada 2022 (`pragma Ada_2022;` / `-gnat2022`) with `pragma SPARK_Mode (On);` across package specs and bodies.
   - Keep `SPARK_Mode => Off` monotonic (`On -> Off`), confined to minimal private parts or bodies with complete `SPARK_Mode => On` public contracts and a `--` safety justification.

2. **Zero Silent VC or Warning Suppression**:
   - Never silence unproved verification conditions (VCs) with undocumented `pragma Annotate (GNATprove, False_Positive | Intentional, ...)` or unjustified `pragma Assume`.
   - Require the 4-argument `pragma Annotate` rationale string (or adjacent `--` proof comment) and verify via `alr gnatprove --checks-as-errors=on --proof-warnings=on --warnings=error --report=all` plus `audit_spark_proofs.py --strict`.

3. **Zero-Allocation & High-Integrity Runtime Profile**:
   - Pair `Jorvik` or `Ravenscar` (`http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-D-13.html`) and zero-heap restrictions (`No_Allocators`, `No_Local_Allocators`, `No_Anonymous_Allocators`, `No_Implicit_Heap_Allocations`, `No_Secondary_Stack`, `No_Exception_Propagation`) with `SPARKLIB_MODE = "light"` + `SPARKLIB_BUILD = "Production"`, `Compiler'Local_Configuration_Pragmas`, and `pragma Overflow_Mode (General => Strict, Assertions => Minimized);` (`-gnato11`).

4. **C23/C++23 ABI, DMA & MMIO Hardware Boundaries**:
   - Guard untrusted C/DMA inputs (`Convention => C`, `Interfaces.C.C_bool`, unconstrained C scalar fields) with `Potentially_Invalid` (`https://docs.adacore.com/spark2014-docs/html/lrm/representation-issues.html#data-validity`) and explicit `'Valid` / `'Valid_Scalars` checks (`http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-13-9-2.html`).
   - Annotate MMIO registers with `Object_Size`, `Bit_Order`, `Volatile`, `Full_Access_Only`, and legal SPARK volatile properties (`Async_Readers`, `Async_Writers`, `Effective_Reads`, `Effective_Writes`, `No_Caching`).

5. **Authoritative Standards & `/ada-spark-pro` Routing**:
   - Preserve `http://www.ada-auth.org/standards/ada22.html` (`22rm_w_amd1/html/RM-TOC.html` on port 80; never upgrade `www.ada-auth.org` to `https://` and never crawl hidden honeypot links) alongside `https://docs.adacore.com/spark2014-docs/html/lrm/index.html`.
   - Load `/ada-spark-pro` for decision trees, progressive-disclosure `references/`, `examples/`, and `audit_spark_proofs.py`, and delegate clean-context audits to `spark-proof-verifier`.
