# Deductive Contracts, Multi-Level Ghost Code, and SPARKlib Proofs

This reference details the 5-tier **SPARK 2014** assurance model, **SPARK 25 / 26** (`GNAT FSF` `gnat-16.1.0-1+` on Linux/ELF, `gnat-16.2.0-pre0+` on macOS `27.0+`, and `GNATprove >= 16.2.0` / `gnatprove-16.2.0-1+`) boundary and initialization contracts (`Potentially_Invalid`, `Relaxed_Initialization`), multi-level **Ghost** erasure (`pragma Assertion_Level`), termination and exit contracts, **SPARKlib** (`sparklib=16.1.0`), loop invariants, and the strict `pragma Annotate (GNATprove, ...)` taxonomy. See [SKILL.md](../SKILL.md) for top-level workflow routing and [standards-and-ada2022-subset.md](./standards-and-ada2022-subset.md) for Ada 2022 subset rules.

## Five-Tier SPARK Assurance Roadmap

Follow the official 5-tier SPARK adoption model ([en/usage_scenarios.html](https://docs.adacore.com/spark2014-docs/html/ug/en/usage_scenarios.html)) and always pass `--checks-as-errors=on --proof-warnings=on --warnings=error` so unproved VCs fail CI with a non-zero exit status:

| Tier | `gnatprove` Mode | Formal Guarantee | Mandatory Scope in `/ada-spark-pro` |
| :--- | :--- | :--- | :--- |
| **1. Stone** | `--mode=check_all` | Full SPARK 2014 legality (`SPARK_Mode => On`), anti-aliasing (`SPARK RM 6.4.2`), and pointer ownership (`3.10`). (`--mode=check` runs a fast shallow syntax filter only.) | **100%** of `SPARK_Mode => On` specs and bodies. |
| **2. Bronze** | `--mode=flow` | Complete variable initialization before read, absence of ineffective dead stores, and exact `Global` / `Depends` information flow. | **100%** of `SPARK_Mode => On` units. |
| **3. Silver** | `--mode=prove` or `--mode=all` | **Absence of Run-Time Errors (AoRTE)**: mathematical proof across all reachable states that overflow, division by zero, array index, range, discriminant, tag, and IEEE-754 `NaN`/`Inf` checks never fail. | **Mandatory baseline** across **100%** of `SPARK_Mode => On` units. |
| **4. Gold** | `--mode=all` + Functional Specs | **Functional Correctness & Safety Invariants**: deductive proof of `Pre`, `Post`, disjoint/complete `Contract_Cases`, `Type_Invariant`, `Predicate`, `Always_Terminates`, and `Subprogram_Variant`. | **Mandatory** for safety monitors, FFI gates, watchdogs, parsers, kinematics, and state machines. |
| **5. Platinum** | `--mode=all` + Coq / Manual | Complete formal specification of all requirements paired with interactive proof assistants for non-linear or cryptographic theorems. | Optional (root-of-trust crypto or transcendental control proofs). |

---

## Potentially Invalid Data and Relaxed Initialization

### Sound Boundary Validation with `Potentially_Invalid` (`SPARK RM 13.9.1`)

In SPARK, every normal parameter and variable is assumed valid for its declared subtype. If an exported C boundary routine accepts a constrained parameter `Cmd : Safe_Torque_Scalar` (`-500.0 .. 500.0`) without `Potentially_Invalid`, `gnatprove` assumes `Cmd'Valid = True` at entry, emits `warning: attribute "Valid" is assumed to return True`, leaves fault-recovery branches unverified, and risks undefined behavior when C passes `NaN` or out-of-range bits.

**SPARK 26** (supported in FSF 16; [representation-issues.html#data-validity](https://docs.adacore.com/spark2014-docs/html/lrm/representation-issues.html#data-validity)) introduces `Potentially_Invalid` on standalone objects, callable parameters/results, and `Ada.Unchecked_Conversion` instances:

```ada
pragma Ada_2022;
with Ada.Unchecked_Conversion;
with Interfaces;   use Interfaces;
with Interfaces.C; use Interfaces.C;

package Boundary_Decoding with SPARK_Mode => On is
   type Mode_Enum is (Mode_Idle, Mode_Armed, Mode_Estop) with Size => 8;
   for Mode_Enum use (Mode_Idle => 0, Mode_Armed => 1, Mode_Estop => 2);

   --  1. Unchecked_Conversion whose result may not match a legal enum rep:
   function Raw_To_Mode is new Ada.Unchecked_Conversion
     (Source => Unsigned_8, Target => Mode_Enum)
      with Potentially_Invalid;

   type Raw_Packet_C is record
      Mode_Byte : Mode_Enum;
      Torque_Nm : C_float;
   end record with Convention => C;

   subtype Safe_Torque_Nm is C_float range -500.0 .. 500.0;

   --  2. Callable profile aspect marking parameter Raw as potentially invalid:
   procedure Decode_Command
     (Raw     :     Raw_Packet_C;
      Mode    : out Mode_Enum;
      Torque  : out Safe_Torque_Nm;
      Is_Good : out Boolean)
      with Global              => null,
           Potentially_Invalid => Raw,
           Always_Terminates,
           Post => (if Is_Good then abs (Torque) <= 500.0 else Torque = 0.0);
end Boundary_Decoding;
```

Implementation discipline (demonstrated in `../examples/src/halos_safety_gate.ads` and `../examples/src/halos_safety_gate.adb`):

1. Test `Raw'Valid_Scalars` (or component-by-component `Raw.Mode_Byte'Valid` and `Raw.Torque_Nm'Valid` per [RM-13-9-2.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-13-9-2.html)) **before** evaluating relational operators or converting to constrained subtypes (`gnatprove` emits a `validity check` VC at every read of a `Potentially_Invalid` object!).
2. Keep raw IEEE-754 inputs typed as base `Interfaces.C.C_float` (`C_float'Valid` checks IEEE-754 finiteness, rejecting `NaN` and `+/-Inf`), then check physical bounds (`abs (Val) <= Max_Torque`) in a separate branch so non-finite corruption and domain-limit exceedance report distinct status codes.
3. Discriminants and tags of `Potentially_Invalid` objects must still be valid (`SPARK RM 13.9.1`); never apply `Potentially_Invalid` to discriminated or tagged records.

### Progressive Construction with `Relaxed_Initialization` (`SPARK RM 6.10`)

When zero-initializing a large packet buffer upfront wastes WCET budget, apply `Relaxed_Initialization` ([subprograms.html#relaxed-initialization](https://docs.adacore.com/spark2014-docs/html/lrm/subprograms.html#relaxed-initialization)) and prove element initialization inductively with `'Initialized`:

```ada
type DMA_Slot_Array is array (0 .. 63) of Unsigned_32
   with Relaxed_Initialization;

procedure Fill_Slots (Buf : out DMA_Slot_Array; Seed : Unsigned_32)
   with Global => null,
        Post   => Buf'Initialized
is
begin
   for I in Buf'Range loop
      Buf (I) := Seed xor Unsigned_32 (I);
      pragma Loop_Invariant
        (for all K in Buf'First .. I => Buf (K)'Initialized);
   end loop;
end Fill_Slots;
```

If a subtype predicate needs to inspect ghost state or `'Initialized` properties disallowed in runtime `Dynamic_Predicate`, declare `Ghost_Predicate => ...` (`SPARK RM 3.2.4`) instead.

---

## Multi-Level Ghost Code and Binary Stripping

### Hierarchical Assertion Levels (`pragma Assertion_Level`, `SPARK 26`)

Single-tier `with Ghost` forces an all-or-nothing choice between executing expensive ghost checks under `-gnata` and ignoring all ghost code. **SPARK 26** ([exceptions.html#pragma-assertion-level](https://docs.adacore.com/spark2014-docs/html/lrm/exceptions.html#pragma-assertion-level)) defines a directed acyclic graph (DAG) of `Assertion_Level` identifiers:

- **`Runtime`** (predefined): Executable contracts and lightweight O(1) ghost monitors enabled during `alr build --validation` (`-gnata`).
- **`Static`** (predefined): Purely deductive specifications (including `SPARK.Big_Integers`, `SPARK.Containers.Functional.*`, and quantified histories) that `gnatprove` proves mathematically and GNAT **always erases before code generation**, keeping `-gnata` validation builds 100% compatible with `No_Secondary_Stack` and `No_Allocators`!
- **`SPARKlib` Predefined Levels**: `SPARKlib_Defensive`, `SPARKlib_Logic`, and `SPARKlib_Full` partition executable container precondition checks from erased mathematical sequence/map models.
- **Custom Project Levels**: Declare project-specific tiers with explicit `Depends` edges (an entity at level `L` may reference entities at `L` or any level `L` depends on):

```ada
pragma Ada_2022;
pragma Assertion_Level (Safety_Fast, Depends => [Runtime]);
pragma Assertion_Level (Safety_Model, Depends => [Static, Safety_Fast]);

--  Erased in BOTH --validation and --release builds, proved by gnatprove:
function Ghost_Energy_Bound (T : Safe_Torque_Array) return Big_Real
   with Ghost => Static;
```

### Release Stripping & Zero-`___ghost_` Binary Verification

In production release profiles, configure `pragma Assertion_Policy (Ghost => Ignore, Pre => Ignore, Post => Ignore, Contract_Cases => Ignore, Type_Invariant => Ignore, Loop_Invariant => Ignore, Assert => Ignore);`. Verify that zero ghost symbols leaked into object archives or ELF images using `../scripts/audit_spark_proofs.py`:

```bash
pixi run python skills/ada-spark-pro/scripts/audit_spark_proofs.py \
  --project-dir . --check-ghost-stripping obj/ --strict
```

---

## Termination Variants and Exceptional Exit Contracts

High-integrity safety monitors must prove **liveness** (no infinite loops or unbounded recursion) alongside safety invariants:

1. **`Always_Terminates` (`SPARK RM 6.1.12`)**: Place `Always_Terminates` on every safety procedure (or package specification to apply by default to all subprograms in the package). Conditional termination is expressed as `Always_Terminates => Cond`.
2. **`Subprogram_Variant` (`SPARK RM 6.1.8`)**: Required on mutually or directly recursive ghost/lemma or tree functions (`No_Recursion` forbids runtime recursion on real-time paths, while `Ghost => Static` recursive specification functions remain legal for proof):
   - Numeric / lexicographic: `with Subprogram_Variant => (Decreases => Depth, Increases => Step)` (`Integer` or `Big_Natural`).
   - Pointer traversal: `with Subprogram_Variant => (Structural => Cur_Node)` proves strict descent along borrowed/observed access structures.
3. **`Exceptional_Cases`, `Program_Exit`, `Exit_Cases` & `Side_Effects` (`SPARK RM 6.1.9-6.1.13`)**:
   - On `No_Exception_Propagation` targets, exceptions must never propagate; `gnatprove` proves exception-raising paths unreachable.
   - On host/Linux components allowing controlled exceptions or hard safety-halt calls:
     - `Exceptional_Cases => ( Invalid_Header => State = State'Old )` specifies post-state on raised exceptions.
     - `Program_Exit => Halted_Flag` (`SPARK 26`) contracts deliberate whole-partition shutdown procedures (`OS_Exit` / hardware reset).
     - `Exit_Cases => ( Cond_A => Normal_Return, Cond_B => (Exception_Raised => E), Cond_C => Program_Exit )` (`SPARK 26`) partitions outcome modes cleanly.
     - `with Side_Effects` (`SPARK RM 6.1.13`) marks C/MMIO functions that mutate globals or `out` params while returning a status code; calls are restricted to direct standalone assignments `Err := C_Poll_Sensor (Frame);`.

---

## SPARKlib Containers Big Numbers and Lemmas

Add `sparklib = "^16.1.0"` in `alire.toml` ([en/source/spark_libraries.html](https://docs.adacore.com/spark2014-docs/html/ug/en/source/spark_libraries.html)) and match `SPARKLIB_MODE` to your target runtime:

| `SPARKlib` Family | Representative Units | `SPARKLIB_MODE = "light"` Safe? | Primary Engineering Role |
| :--- | :--- | :--- | :--- |
| **Bounded Formal Containers** | `SPARK.Containers.Formal.{Vectors, Doubly_Linked_Lists, Hashed_Maps, Hashed_Sets, Ordered_Maps, Ordered_Sets}` | **Yes** (fixed capacity discriminant, zero heap, zero `Controlled`) | Deterministic stack/static collections on bare-metal & RTOS targets. |
| **Unbounded Formal Containers** | `SPARK.Containers.Formal.Unbounded_{Vectors, Hashed_Maps, Ordered_Maps, ...}` | **No** (requires `"full"`) | Dynamic host-side SPARK services without `No_Allocators`. |
| **Functional Model Containers** | `SPARK.Containers.Functional.{Vectors, Sequences, Sets, Maps, Multisets}` | **Yes, under `Ghost => Static`** | Immutable mathematical models (`[]` container aggregates supported) inside `Post` / `Loop_Invariant`. |
| **Exact Ghost Arithmetic** | `SPARK.Big_Integers`, `SPARK.Big_Intervals`, `SPARK.Big_Reals` | **Yes, under `Ghost => Static`** | Overflow-free sums, products, and rational bounds in Gold contracts. |
| **Arithmetic Lemma Library** | `SPARK.Lemmas.{Arithmetic, Mod_Arithmetic, Fixed_Point_Arithmetic, Float_Arithmetic, Long_Float_Arithmetic}` | **Yes** (ghost lemma calls erase to 0 instructions) | Proves non-linear `*`, `/`, `rem`, `mod`, power-of-two modular wrap, and monotonic float rounding. |
| **Declarative Proof Cuts & Folds** | `SPARK.Cut_Operations` (`By`, `So`), `SPARK.Higher_Order.Fold` | **Yes** | `By (A, B)` / `So (A, B)` isolate SMT sub-goals; `Fold` replaces excluded Ada 2022 `'Reduce`. |

---

## Loop Invariants and Pragma Annotate Taxonomy

### Complete Loop Invariants (Progress + Frame + Variant)

SMT solvers treat every modified variable at a loop head as arbitrary unless constrained by `pragma Loop_Invariant` ([en/source/how_to_write_loop_invariants.html](https://docs.adacore.com/spark2014-docs/html/ug/en/source/how_to_write_loop_invariants.html)). Group adjacent `Loop_Invariant` pragmas together (typically at the bottom of the loop body) and cover three obligations:

1. **Progress property**: What has been established for processed indices `Arr'First .. I` (`for all K in Arr'First .. I => Out_Arr (K) <= Limit (K)`).
2. **Frame condition**: What remains **unchanged** compared to `X'Loop_Entry` (`Env.Limits = Env'Loop_Entry.Limits` and `for all K in I + 1 .. Arr'Last => Arr (K) = Arr'Loop_Entry (K)`). Missing frame conditions are the #1 cause of post-loop Gold VC failures!
3. **Termination variant**: `pragma Loop_Variant (Increases => Cursor)` (or `Decreases => Remaining`) on every `while` loop (`for` loops over finite discrete ranges terminate automatically).

### Strict `pragma Annotate (GNATprove, ...)` Taxonomy

Consult [en/appendix/additional_annotate_pragmas.html](https://docs.adacore.com/spark2014-docs/html/ug/en/appendix/additional_annotate_pragmas.html) and distinguish **check justifications** from **proof-modeling directives**:

1. **4-Argument Check Justifications (Strictly Audited by `audit_spark_proofs.py --strict`)**:

   ```ada
   pragma Annotate
     (GNATprove, Intentional,
      "object is unsuitable for aliasing via address clause",
      "TRM Sec 14.2: Dedicated 32-bit WDT MMIO aperture at 0x4002_1000; unaliased by RAM");
   ```

   - Use `False_Positive` **only** when a check is mathematically true on all executions and documented solver/flow limits prevent automatic discharge.
   - Use `Intentional` **only** for deliberate hardware/FFI design choices (such as MMIO `Address` clauses).
   - **Never** omit the 4th rationale string, and **never** use `False_Positive`, `Intentional`, `Skip_Proof`, `Skip_Flow_And_Proof`, or undocumented `pragma Assume` to mask an unproved code defect.

2. **Approved Proof-Modeling Directives**:
   - Borrowing & equality: `At_End_Borrow`, `Ownership`, `Logical_Equal`, `Predefined_Equality`, `Mutable_In_Parameters`.
   - Proof context & lemmas: `Inline_For_Proof`, `Automatic_Instantiation`, `Iterable_For_Proof`, `Higher_Order_Specialization`, `Container_Aggregates`, `Hide_Info`, `Unhide_Info`.
   - Modular bit-vector tuning & handlers: `No_Bitwise_Operations`, `No_Wrap_Around`, `Handler`.
