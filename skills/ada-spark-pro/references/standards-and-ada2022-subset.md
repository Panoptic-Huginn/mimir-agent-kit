# Official Ada 2022 and SPARK 2014 Standards and Subset Reference

This reference provides the verified **Ada Conformity Assessment Authority (ACAA)** and **AdaCore** specification URLs, the **GNAT FSF 16 (`SPARK 25` + `SPARK 26`)** language boundary, the **Ada 2022 to SPARK 2014** inclusion/exclusion matrix, the **ISO Ada 2022 `Global` vs SPARK 2014 `Global`** contrast, and **SPARK RM 3.10** pointer ownership rules. Return to [SKILL.md](../SKILL.md) for top-level decision trees and build gates.

## Authoritative Standards URL Directory

### ACAA Official Ada 2022 Specifications (`http://` Port 80 Only)

> **Protocol & Anti-Crawler Guardrail**: `www.ada-auth.org` serves all official specifications exclusively over plain HTTP on port `80`. Port `443` TLS is closed and times out; **never** auto-upgrade `ada-auth.org` URLs to `https://`. Fetch deterministic `RM-<clause>.html` and `AA-<clause>.html` URLs directly, skip the ~900 KB monolithic master indexes (`RM-0-4.html`, `AA-0-4.html`), and never crawl arbitrary page links (`ada-auth.org` embeds hidden `class="Honey"` anti-bot trap links).

| Specification | Canonical ACAA URL & Deep-Linking Pattern | When to Consult |
| :--- | :--- | :--- |
| **Ada 2022 Standards Hub** | [http://www.ada-auth.org/standards/ada22.html](http://www.ada-auth.org/standards/ada22.html) | Official ISO/IEC 8652:2023 edition entry point |
| **Ada 2022 + 2025 Amd. 1 Hub** | [http://www.ada-auth.org/standards/ada22_w_amd1.html](http://www.ada-auth.org/standards/ada22_w_amd1.html) | Consolidated Ada 2022 with 2025 Amendment 1 corrigenda |
| **Consolidated LRM (Primary)** | [http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-TOC.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-TOC.html) (`RM-<clause>.html#p<para>`, e.g., `RM-5-2-1.html#p1`) | First stop for syntax, legality, static/dynamic semantics (35-60% smaller than AARM; baseline 2023 TOC at [22rm/html/RM-TOC.html](http://www.ada-auth.org/standards/22rm/html/RM-TOC.html)) |
| **Annex K & L Quick Indexes** | Aspects: [RM-K-1.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-K-1.html) \| Attributes: [RM-K-2.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-K-2.html) \| Pragmas: [RM-L.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-L.html) | Fast alphabetical verification of any aspect, attribute, or pragma |
| **Consolidated AARM (Escalation)** | [http://www.ada-auth.org/standards/22aarm_w_amd1/html/AA-TOC.html](http://www.ada-auth.org/standards/22aarm_w_amd1/html/AA-TOC.html) (`AA-<clause>.html#p<para>.<letter>`, e.g., [AA-13-5-3.html](http://www.ada-auth.org/standards/22aarm_w_amd1/html/AA-13-5-3.html)) | Escalate only for compiler `Ramification`, `Reason`, `Implementation Note`, or `{AI22-...}` notes (baseline 2023 at [22aarm/html/AA-TOC.html](http://www.ada-auth.org/standards/22aarm/html/AA-TOC.html)) |
| **Ada 2022 Overview & AI22s** | [http://www.ada-auth.org/standards/overview22.html](http://www.ada-auth.org/standards/overview22.html) ([Ov22-TOC.html](http://www.ada-auth.org/standards/22over/html/Ov22-TOC.html)) \| [AI22-SUMMARY.HTML](http://www.ada-auth.org/AI22-SUMMARY.HTML) | Feature rationale and ARG post-2022 Binding Interpretations |

Clause-to-filename mapping rule for both `22rm_w_amd1/html/` and `22aarm_w_amd1/html/`: join clause numbers with hyphens (`LRM 4.3.4` -> `RM-4-3-4.html`, `LRM 13.5.3` -> `RM-13-5-3.html`, `Annex B.3` -> `RM-B-3.html`, `Annex C.6` -> `RM-C-6.html`, `Annex D.13` -> `RM-D-13.html`, `Annex H.4.1` -> `RM-H-4-1.html`).

### AdaCore Official SPARK 2014 & Toolchain Documentation (`https://`)

For lower token consumption when inspecting AdaCore Sphinx manuals, replace `<page>.html` with `_sources/<page>.rst.txt` (for example, [subprograms.rst.txt](https://docs.adacore.com/spark2014-docs/html/lrm/_sources/index.rst.txt)).

| Manual / Tool | Canonical HTTPS URL & High-Value Slugs | Scope |
| :--- | :--- | :--- |
| **SPARK 2014 Reference Manual** | [https://docs.adacore.com/spark2014-docs/html/lrm/index.html](https://docs.adacore.com/spark2014-docs/html/lrm/index.html) (`declarations-and-types.html#access-types`, `names-and-expressions.html`, `statements.html`, `subprograms.html`, `packages.html`, `tasks-and-synchronization.html`, `exceptions.html`, `representation-issues.html#data-validity`) | Normative SPARK subset legality, contracts, volatile state, ownership, and validity |
| **SPARK 2014 User's Guide** | [https://docs.adacore.com/spark2014-docs/html/ug/index.html](https://docs.adacore.com/spark2014-docs/html/ug/index.html) (`en/usage_scenarios.html`, `en/spark_mode.html`, `en/source/subprogram_contracts.html`, `en/source/specification_features.html`, `en/source/access.html`, `en/source/concurrency.html`, `en/source/spark_libraries.html`, `en/source/how_to_write_loop_invariants.html`, `en/appendix/additional_annotate_pragmas.html`) | `gnatprove` workflows, Stone..Platinum tiers, `SPARKlib`, loop invariants, and `pragma Annotate` |
| **SPARK Release Notes (25-27)** | [https://docs.adacore.com/live/wave/spark2014-release-notes/html/spark2014_release_note/index.html](https://docs.adacore.com/live/wave/spark2014-release-notes/html/spark2014_release_note/index.html) (`release_notes_25.html`, `release_notes_26.html`, `release_notes_27.html`) | Wave-by-wave language additions and FSF 16 feature cutoff verification |
| **Alire, GPRbuild & Ecosystem** | Alire: [https://alire.ada.dev/docs/](https://alire.ada.dev/docs/) \| GPRbuild: [gprbuild_ug.html](https://docs.adacore.com/gprbuild-docs/html/gprbuild_ug.html) \| SPARKlib: [AdaCore/sparklib](https://github.com/AdaCore/sparklib) \| GNATformat: [AdaCore/gnatformat](https://github.com/AdaCore/gnatformat) \| AUnit: [AdaCore/aunit](https://github.com/AdaCore/aunit) | Crate manifests, `.gpr` project attributes, formal containers, formatting, and test harnesses |

---

## FSF 16 SPARK 25 and 26 Language Boundary

Live `docs.adacore.com` URLs serve AdaCore's continuous `28.0w` wave build. Alire's FSF toolchain (`alire-project/GNAT-FSF-builds`: `gnat-16.1.0-1+` / `gnat_native >= 16.1.0` on Linux and `gnat_*_elf >= 16.1.0` on bare-metal, `gnat-16.2.0-pre0+` / `gnat_native = "16.2.0-pre0"`+ required on macOS `27.0+`, and `gnatprove >= 16.2.0` / `gnatprove-16.2.0-1+`, built from `adacore/gcc-fsf-16`; `16.1.0` legacy-host fallback only on Linux `glibc < 2.38`) supports **SPARK 25 + SPARK 26** and rejects post-FSF-16 **SPARK 27 / 28.0w** syntax:

| Capability | FSF 16 (`gnat 16.1+` / macOS 27+ `16.2.0-pre0+` & `gnatprove >= 16.2.0`) | Specification / Release Note Anchor |
| :--- | :--- | :--- |
| **`Potentially_Invalid` aspect** (`'Valid` / `'Valid_Scalars` proof) | **Supported** (`SPARK 26`) | `SPARK RM 13.9.1`, `release_notes_26.html#support-for-invalid-values` |
| **Multi-level Ghost code** (`pragma Assertion_Level`, `Ghost => L`) | **Supported** (`SPARK 26`) | `SPARK RM 6.9` / `11.4.2`, `release_notes_26.html#multiple-levels-of-ghost-code` |
| **`Program_Exit` & `Exit_Cases` aspects** | **Supported** (`SPARK 26`) | `SPARK RM 6.1.10-6.1.11`, `release_notes_26.html#new-program-exit-aspect-for-abrupt-program-termination` |
| **`Exceptional_Cases` & `Side_Effects` functions** | **Supported** (`SPARK 24/25`) | `SPARK RM 6.1.9`, `6.1.13` (`subprograms.html#functions-with-side-effects`) |
| **`Container_Aggregates` (`[]` on `SPARKlib` containers)** | **Supported** (`SPARK 25`) | `SPARK RM 4.3.5` (`names-and-expressions.html#container-aggregates`) |
| **GNAT `finally` block & automatic `gnatprove.sarif` output** | **Supported** (`SPARK 26`) | `release_notes_26.html#support-for-the-finally-construct`, `#sarif-output` |
| **Precise `Global` / parameter modes by proof** | **Unsupported in FSF 16** (`SPARK 27+`) | `release_notes_27.html#precise-global-and-parameter-modes-by-proof` |
| **`X'At_Label`, `for .. of` loop index, `Unchecked_Union` discr. proof** | **Unsupported in FSF 16** (`SPARK 27+`) | `release_notes_27.html#language-extensions` |
| **Automatic overlay aliasing proof & proof manifests** | **Unsupported in FSF 16** (`SPARK 27+`) | `release_notes_27.html#precise-support-for-overlays`, `#proof-manifests` |

---

## Ada 2022 to SPARK 2014 Subset Matrix

Always enable `-gnat2022` and `pragma Ada_2022;`. Use this normative matrix to select supported Ada 2022 constructs inside `SPARK_Mode => On` units:

| Ada 2022 Feature | ACAA LRM Clause | SPARK RM Section & Status | Mandatory Engineering Rule in `SPARK_Mode => On` |
| :--- | :--- | :--- | :--- |
| **Target name `@`** | [RM-5-2-1.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-5-2-1.html) | `5.2` - **Included** | Use `Arr (Idx).Count := @ + 1;` to eliminate duplicate LHS evaluation and index repetition. |
| **Delta aggregates (`with delta`)** | [RM-4-3-4.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-4-3-4.html) | `4.3.4` - **Included** | Express record and array frame updates cleanly in `Post => S = (S'Old with delta Armed => False)`. |
| **Square-bracket `[]` aggregates** | [RM-4-3-3.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-4-3-3.html), [RM-4-3-5.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-4-3-5.html) | `4.3.3`, `4.3.5` - **Included** | Use `[others => 0.0]`, `[]` empty array literals, and `SPARKlib` container aggregates. |
| **`declare` expressions** | [RM-4-5-9.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-4-5-9.html) | `4.4` - **Included** | Bind local `constant` definitions inside `Pre`, `Post`, `Contract_Cases`, and expression functions (no `renames` of volatile/variable objects with side effects). |
| **`Static` expression functions** | [RM-6-8.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-6-8.html), `4.9` | `6.8`, `4.9` - **Included** | Mark pure compile-time domain formulas `with Static` in package specs; `gnatprove` also inlines non-static spec expression functions into caller VCs. |
| **Iterator filters (`when`)** | [RM-5-5.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-5-5.html) (`5.5.2`) | `5.5.2` - **Included** | Supported in `for` loops, quantified expressions, and aggregates (`for X of Buf when X > 0 => ...`). |
| **`'Image` & `Put_Image`** | [RM-4-10.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-4-10.html) | `4.1.4` - **Partial (Scalar Only)** | Only scalar `T'Image` / `Obj'Image` is in SPARK; composite `'Image` and user `Put_Image` are **excluded**. Never call `'Image` in executable code when `No_Secondary_Stack` is active. |
| **`Big_Integers` & `Big_Reals`** | `A.5.6`, `A.5.7` | UG `SPARKlib` - **Via `SPARKlib`** | Standard `Ada.Numerics.Big_Numbers` uses heap/Controlled types (`No_Controlled_Parts` fails); use `SPARK.Big_Integers` and `SPARK.Big_Reals` inside `Ghost => Static` specs (`SPARKLIB_MODE = "light"`). |
| **`parallel` blocks/loops & `'Reduce`** | [RM-4-5-10.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-4-5-10.html), `5.5`, `5.6.1` | **Excluded** | Lightweight `parallel` chunks and reduction expressions (`[...]'Reduce(...)`) are rejected by `gnatprove`; use `Jorvik`/`Ravenscar` tasks and `SPARK.Higher_Order.Fold`. |
| **`Full_Access_Only`** | [RM-C-6.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-C-6.html) (`C.6(6.5/5)`) | `13.1` - **Included** | Combine with `Volatile` on MMIO records so bit-field reads/writes execute as single full-width bus accesses. |
| **`Jorvik` & `No_Controlled_Parts`** | [RM-D-13.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-D-13.html), [RM-H-4-1.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-H-4-1.html) | `9`, `13.12` - **Included** | Supported for race-free protected objects and static prevention of hidden finalization overhead. |
| **Ada 2022 `Global` & `Nonblocking`** | [RM-6-1-2.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-6-1-2.html), [RM-9-5.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-9-5.html) | **Excluded** (Replaced) | Never write ISO Ada 2022 `Global` or `Nonblocking` in SPARK; use SPARK 2014 `Global` and `Depends` below. |

### Hybrid SPARK Core + Idiomatic Ada 2022 Shell Routing (`/ada-pro`)

When a system combines formally proved safety kernels (`SPARK_Mode => On`) with rich host/service abstractions excluded from the SPARK subset (general class-wide OOP dispatching, `Ada.Finalization.Limited_Controlled` RAII, `System.Storage_Pools.Subpools` arenas, standard `Ada.Containers`, runtime `Ada.Numerics.Big_Numbers`, user `Put_Image` formatting, `Bounded_Synchronized_Queues`, or cold-path exception recovery):

- Keep the safety core inside `SPARK_Mode => On` packages proved to Silver/Gold under `/ada-spark-pro` (`audit_spark_proofs.py --strict` + `spark-proof-verifier`).
- Place the non-SPARK outer application shell (`SPARK_Mode => Off` or standalone pure Ada 2022 crates) under `/ada-pro` (`audit_ada_quality.py --strict` + `ada-idiom-verifier`), crossing into the SPARK core through typed `Pre`/`Post` package specifications.

---

## ISO Ada 2022 Global versus SPARK 2014 Global

A common LLM hallucination is mixing ISO Ada 2022 `Global` (`LRM 6.1.2` / `H.7`) with **SPARK 2014 `Global`** (`SPARK RM 6.1.4`). They share an aspect name but use incompatible syntax and modes:

| Dimension | SPARK 2014 `Global` & `Depends` (MANDATORY in SPARK) | ISO Ada 2022 `Global` (FORBIDDEN in `SPARK_Mode => On`) |
| :--- | :--- | :--- |
| **Normative Spec** | [subprograms.html#global-aspects](https://docs.adacore.com/spark2014-docs/html/lrm/subprograms.html#global-aspects) (`SPARK RM 6.1.4-6.1.5`) | [RM-6-1-2.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-6-1-2.html), [RM-H-7.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-H-7.html) |
| **Mode Keywords** | Capitalized identifiers: `Input`, `Output`, `In_Out`, `Proof_In` | Reserved-word syntax: `in`, `out`, `in out`, `overriding`, `synchronized` |
| **Pure / Stateless Form** | `with Global => null` | `with Global => null` (only syntactic overlap!) |
| **Wildcard / Package Forms** | Exact entity or `Abstract_State` names (`Refined_Global` in body) | `in out all`, `in synchronized`, `use Pkg_Name`, `Global'Class` |
| **Information-Flow Pairing** | `with Depends => (Out_A => (In_B, State_C), null => Unused_In)` | No `Depends` aspect in ISO Ada 2022 |
| **Blocking Analysis** | Checked automatically under `Ravenscar` / `Jorvik` (`Detect_Blocking`) | Uses `Nonblocking => True` (`LRM 9.5`), rejected in SPARK |

```ada
pragma Ada_2022;

--  CORRECT (SPARK 2014 Global + Proof_In + Depends):
procedure Step_Controller (Cmd : Torque_Scalar; Out_Cmd : out Torque_Scalar)
   with SPARK_Mode => On,
        Global     => (Input    => Calibration_Table,
                       In_Out   => Integrator_State,
                       Proof_In => Ghost_Safety_Epoch),
        Depends    => (Out_Cmd          => (Cmd, Calibration_Table, Integrator_State),
                       Integrator_State => (Cmd, Integrator_State));

--  WRONG (ISO Ada 2022 Global / Nonblocking - rejected by gnatprove Stone check!):
--  procedure Bad_Step (Cmd : Torque_Scalar)
--     with Global => in out Integrator_State, Nonblocking;
```

---

## Rust-Style Pointer Ownership and Borrowing

Prefer value types, constrained arrays, and `SPARK.Containers.Formal.*` (`SPARKLIB_MODE = "light"`) on zero-heap safety paths (`No_Allocators`). When zero-copy tree/graph traversal or in-place mutation requires pointers on heap-capable targets, **SPARK RM 3.10** ([declarations-and-types.html#access-types](https://docs.adacore.com/spark2014-docs/html/lrm/declarations-and-types.html#access-types)) enforces an affine single-owner discipline with **zero garbage collector** and **zero aliasing**:

| Access Category (`SPARK RM 3.10`) | Declaration Shape | Ownership / Aliasing Semantics |
| :--- | :--- | :--- |
| **1. Pool-specific owning access** | `type Node_Ptr is access Node;` | Unique owner. Assignment (`Dst := Src;`) **moves** ownership and invalidates `Src` until reassigned; `gnatprove` proves **absence of memory leaks** on scope exit or overwrite. |
| **2. General `access all` owner** | `type Buf_Acc is access all Buffer;` | Unique owner (may take `Obj'Access` of `aliased` globals according to accessibility rules or allocate); assignment moves ownership. |
| **3. Access-to-constant** | `type Cfg_Ref is access constant Config;` | Shareable read-only pointer; designated object is globally immutable once frozen into an `access constant` pool/target. |
| **4. Mutable local borrow** | `B : access Node := Root.Next;` (or `access Node` param) | Temporarily **borrows** exclusive read/write access; original owner path is frozen (unreadable and unwritable) until `B`'s scope ends. |
| **5. Shared local observe** | `Obs : access constant Node := Root.Next;` (or `in` access param) | Temporarily **observes** read-only view; original owner and observer are both readable, while mutation through any path is blocked until scope exit. |
| **6. Access-to-subprogram** | `type Hook_Fn is not null access function (X : Int) return Int;` | Permitted in SPARK when the profile has `Global => null` (no hidden state capture), `Always_Terminates`, and no `No_Access_Subprograms` restriction. |

### Proving Mutable Traversals with `At_End_Borrow` Pledge Functions

When a loop walks a linked structure via a mutable borrower `Cur : access Node := Head;`, prove properties about the **root** structure at the end of the borrow using a `Ghost` pledge expression function marked with `pragma Annotate (GNATprove, At_End_Borrow)` ([en/source/access.html](https://docs.adacore.com/spark2014-docs/html/ug/en/source/access.html)):

```ada
function Pledge
  (Borrower : access constant List_Node) return access constant List_Node
is (Borrower)
   with Ghost,
        Annotate => (GNATprove, At_End_Borrow);
--  Inside loop invariant: relate Pledge (Head) to Pledge (Cur) so gnatprove
--  reconstructs Head's post-loop invariant as soon as Cur leaves scope.
```
