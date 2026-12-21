# Ada 2022 Coding Style, ACAA Standards, and Modern Core Idioms

This reference specifies the **4-tier coding style and normative specification hierarchy**, the port-80 **Ada Conformity Assessment Authority (ACAA)** specification and **2025 Amendment 1 (`AI22-*`)** directory, the **empirical GNAT FSF 16 (`gnat-16.1.0-1+` Linux / `gnat-16.2.0-pre0+` macOS `27.0+`) Ada 2022 support matrix**, compilable **ISO Ada 2022** expression and literal patterns, and a systems-language engineering contrast. Return to [SKILL.md](../SKILL.md) for top-level decision trees and [telemetry_domain.ads](../examples/src/telemetry_domain.ads) for the runnable domain implementation.

## Four-Tier Coding Style and Standards Hierarchy

Resolve formatting, legality, idiom selection, and readability rules in strict descending priority (`#1` overrides `#2 -> #3 -> #4` whenever rules intersect):

| Priority | Authority | Scope & Enforcement Mechanism |
| :---: | :--- | :--- |
| **#1** | **AdaCore GNAT Coding Standard via `gnatformat`** | Enforced automatically by `gnatformat` (`Width => "100"`, `Indentation => "3"`) and compiler switches `-gnaty3aAbBcefhiIklnOprStux -gnatyM100`. |
| **#2** | **ISO/IEC 8652:2023 Ada 2022 (+ 2025 Amd. 1) LRM & `-gnata -gnato13`** | Enforced by `-gnat2022` + `pragma Ada_2022;` (zero `-gnatX`/`-gnatX0` extensions by default), `-gnata -gnateE -gnato13`, `-gnatVa`, and ACAA LRM/AARM legality. |
| **#3** | **Modern Ada 2022 Idioms Overriding Legacy Ada 95 `AQ&S` Rules** | Governs `@`, `[]` aggregates, `with delta`, `'Reduce` + iterator filters, `declare` expressions, `Put_Image`, `Limited_Controlled` RAII, `Subpools`, `overriding`, and prefixed-view OOP. |
| **#4** | **Ada Quality & Style Guide (`AQ&S`: Guidelines for Professional Programmers)** | Baseline guidance for package cohesion, strong domain types, named associations, private-type encapsulation, and localized exception scopes. |

### Priority #1 `gnatformat` Configuration and `-gnaty` Switch Breakdown

Configure `package Format` and `package Compiler` identically across every `.gpr` project (matching [halos_telemetry_hub.gpr](../examples/halos_telemetry_hub.gpr)):

- **`3` / `Indentation => "3"`**: 3-space structural indentation (`h` forbids horizontal `TAB`, `f` forbids form feeds/vertical tabs, `b` forbids trailing whitespace, `u` forbids redundant blank lines).
- **`M100` / `Width => "100"` (Project Override #1)**: Overrides GNAT's historical 79-column `-gnatym` limit to **100 columns**, aligning with `/ada-spark-pro` and modern contract-heavy specs (`Pre`, `Post`, `with delta`).
- **`c` (Project Override #2 - `gnatdoc` Cleanliness)**: Enforces `"--  "` (two spaces after `--`) for prose comments while omitting `-gnatyg` so private implementation helpers do not require verbose `--====` ASCII box banners; `gnatdoc_bin` extracts clean Markdown/HTML docs directly from declaration comments.
- **`a`, `k`, `n`, `p`, `r`**: Standard `Attribute_Case`, lowercase `keywords`, exact `Standard` entity casing (`Integer`, `Boolean`, `Natural`), `Pragma_Case`, and declaration-matching identifier casing (`Mixed_Case_With_Underscores`).
- **`A`, `B`, `e`, `i`, `I`, `l`, `O`, `S`, `t`, `x`**: Explicit array index number in multi-element array attributes (`Arr'Length (1)`), mandatory short-circuit `and then` / `or else` (`-gnatyB` prevents accidental eager Boolean evaluation), matching `end <Unit_Name>;` / `exit <Loop_Name>;` labels, canonical `if`/`then`/`else` alignment (`-gnatyi`, `-gnatyl`, `-gnatyS`), omitted redundant `in` keyword on non-access inputs (`-gnatyI`), mandatory `overriding` indicator (`-gnatyO`), standard token spacing (`-gnatyt`), and zero redundant outer parentheses in conditions (`-gnatyx`).

### Priority #3 Modern Ada 2022 Overrides Over Legacy Ada 95 `AQ&S` Habits

| Legacy Ada 95 / Ada 2005 Habit | Mandatory Modern Ada 2022 Replacement (`-gnat2022`) | LRM Anchor |
| :--- | :--- | :--- |
| Repeating complex LHS paths (`S.Bins (I).Hits := S.Bins (I).Hits + 1;`) | Target-name symbol `@` (`S.Bins (I).Hits := @ + 1;`) evaluated once | `LRM 5.2.1` |
| Ambiguous positional `(1 => X)` or dynamic `Append` chains for literals | Square-bracket array & container aggregates (`[X]`, `[]`, `["k" => 1]`) | `LRM 4.3.3`, `4.3.5` |
| Mutating temporary copies of records/arrays field-by-field | Non-mutating delta aggregates (`(Cfg with delta Timeout_Ms => 25)`) | `LRM 4.3.4` |
| Imperative accumulator loops for sums, min/max, or bitwise folds | Reduction expressions (`[for S of Samples when S.Valid => S.Mv]'Reduce ("+", 0)`) | `LRM 4.5.10`, `5.5.2` |
| Multi-line helper functions solely to name an intermediate constant in `Post` | `declare` expressions (`(declare D : constant Int := X - Y; begin abs D <= Tol)`) | `LRM 4.5.9` |
| Custom `To_String` functions inconsistent with `'Image` / container debug output | `with Put_Image => Put_Telemetry_Image` on `Root_Buffer_Type'Class` | `LRM 4.10` |
| Manual `Open`/`Close` or `New_Value`/`Free` cleanup across exception paths | `Ada.Finalization.Limited_Controlled` RAII guards + `Subpools` arenas | `LRM 7.6`, `13.11.4` |
| Package-qualified calls `Pkg.Publish (Hub, Msg)` on tagged objects | Prefixed-view dispatch `Hub.Publish (Msg)` + mandatory `overriding` | `LRM 4.1.3`, `8.3.1` |

### Priority #4 `AQ&S` Architectural Hygiene Preserved in Ada 2022

- **Strong Nominal Domain Types**: Define distinct numeric or record-wrapped types (`Millivolts`, `Channel_Id`, `Nanoseconds`) rather than passing interchangeable `Integer` or `Float` parameters.
- **Named Parameter Associations**: Use named associations (`Timeout_Ms => 50, Retry_On_Crc => False`) on calls with three or more arguments or any Boolean/numeric flag whose meaning is non-obvious at the call site.
- **Package Spec Minimalism**: Keep `with` clauses in `.ads` specifications limited strictly to types exposed in the public contract; move implementation-only dependencies into the `.adb` body (`private with` when needed only inside the `private` part).

---

## ACAA Official URL Directory and 2025 Amendment 1

> **Port-80 `http://` & Anti-Crawler Guardrail**: `www.ada-auth.org` serves all official Ada specifications **exclusively over plain HTTP on port `80`**. Port `443` TLS is closed and times out; **never** auto-upgrade `ada-auth.org` links to `https://`. Fetch deterministic `RM-<clause>.html` and `AA-<clause>.html` pages directly (`LRM 4.3.5` -> `RM-4-3-5.html`, `Annex B.3` -> `RM-B-3.html`), skip the ~900 KB monolithic `RM-0-4.html` / `AA-0-4.html` master indexes, and never follow arbitrary page links (`ada-auth.org` embeds hidden `class="Honey"` anti-crawler trap links).

| Specification / Manual | Canonical URL & Clause Pattern | When to Consult |
| :--- | :--- | :--- |
| **Ada 2022 Standards Hub** | [http://www.ada-auth.org/standards/ada22.html](http://www.ada-auth.org/standards/ada22.html) | Official ISO/IEC 8652:2023 edition overview |
| **Ada 2022 + 2025 Amd. 1 Hub** | [http://www.ada-auth.org/standards/ada22_w_amd1.html](http://www.ada-auth.org/standards/ada22_w_amd1.html) | Consolidated Ada 2022 with 2025 Amendment 1 corrigenda |
| **Consolidated LRM (Primary)** | [http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-TOC.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-TOC.html) (`RM-<clause>.html#p<para>`) | First stop for syntax, legality, static/dynamic semantics (35-60% fewer tokens than AARM) |
| **Annex K & L Quick Indexes** | Aspects: [RM-K-1.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-K-1.html) \| Attributes: [RM-K-2.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-K-2.html) \| Pragmas: [RM-L.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-L.html) | Fast alphabetical lookup of any standard aspect, attribute, or pragma |
| **Consolidated AARM (Escalation)** | [http://www.ada-auth.org/standards/22aarm_w_amd1/html/AA-TOC.html](http://www.ada-auth.org/standards/22aarm_w_amd1/html/AA-TOC.html) (`AA-<clause>.html#p<para>.<letter>`) | Escalate for compiler `Ramification`, `Reason`, `Implementation Note`, and `{AI22-...}` tags |
| **Ada 2022 Overview & AI22s** | [http://www.ada-auth.org/standards/overview22.html](http://www.ada-auth.org/standards/overview22.html) ([Ov22-TOC.html](http://www.ada-auth.org/standards/22over/html/Ov22-TOC.html)) \| [AI22-SUMMARY.HTML](http://www.ada-auth.org/AI22-SUMMARY.HTML) | Feature design rationale and post-2022 ARG Binding Interpretations |
| **AdaCore Toolchain Docs** | GNAT UGN: [gnat_ugn](https://docs.adacore.com/gnat_ugn-docs/html/gnat_ugn/gnat_ugn.html) \| GNAT RM: [gnat_rm](https://docs.adacore.com/gnat_rm-docs/html/gnat_rm/gnat_rm.html) \| GPRbuild: [gprbuild_ug](https://docs.adacore.com/gprbuild-docs/html/gprbuild_ug.html) \| Alire: [alire.ada.dev/docs](https://alire.ada.dev/docs/) | Compiler switches, implementation-defined pragmas/pools, `.gpr` attributes (fetch `_sources/<page>.rst.txt` on Sphinx docs to cut tokens ~70%) |

High-impact **2025 Amendment 1 (`AI22-*`)** corrigenda already active in consolidated `-gnat2022`:

- **`AI22-0110-1` (`LRM 4.10`)**: Clarifies `Ada.Strings.Text_Buffers` wide/UTF-8 encoding interactions and `Put_Image` aspect inheritance across derived and untagged types.
- **`AI22-0028-1` (`LRM B.3.3`)**: Clarifies that predefined equality (`=`) on an `Unchecked_Union` raises `Program_Error` whenever inferable discriminants are unavailable; always compare `Unchecked_Union` FFI payloads via an explicit tag-switched function.
- **`AI22-0055-1` / `AI22-0067-1` (`LRM 4.9`, `6.8`)**: Refines staticness rules for `Static` expression functions, static string literals, and `declare` expressions inside compile-time contexts.

---

## Empirical GNAT FSF 16 Support and Workaround Matrix

**Why `-gnatX` / `-gnatX0` (`pragma Extensions_Allowed`) Is Banned by Default**: Passing `-gnatX` or `-gnatX0` activates experimental, non-ISO GNAT extensions (deep delta aggregates, casing/pattern matching, implicit dereferences, `finally` blocks) whose syntax and semantics remain subject to breaking changes across GCC waves and lock crates out of portable ISO Ada 2022 toolchains. [audit_ada_quality.py](../scripts/audit_ada_quality.py) rejects `-gnatX*` and `Extensions_Allowed` under `--strict` unless `--allow-gnat-extensions` is explicitly opted into.

While GNAT FSF 16 (`adacore/gcc-fsf-16`: `gnat-16.1.0-1+` on Linux, `gnat-16.2.0-pre0+` on macOS `27.0+`) implements the vast majority of ISO/IEC 8652:2023, four ISO clauses remain unimplemented or partial in FSF 16 and require portable `-gnat2022` idioms:

| ISO Ada 2022 Clause | FSF 16 (`16.1.0-1+` / `16.2.0-pre0+`) Status | Mandatory Portable `-gnat2022` Workaround |
| :--- | :--- | :--- |
| **`parallel` blocks & `parallel for` loops** (`LRM 5.5`, `5.6.1`, parallel `'Reduce`) | **Unimplemented** (sequential `'Reduce` works) | Use Alire crate `lwt = "^1.2.0"` (`LWT.Parallelism.Par_Range_Loop`) for work-stealing loops or `Ada.Containers.Bounded_Synchronized_Queues` (`A.18.29`) worker task pools. |
| **`Stable` container subpackages** (`LRM A.18.2` `Stable.Vector`, `Stable.Map`) | **Omitted from `Ada.Containers`** | Bound `Reference` / `Constant_Reference` views inside short `declare` blocks; never insert/delete container elements while an element reference or cursor loop is active. |
| **Procedural iterators** (`LRM 5.5.3` `allows_exit` callback iteration) | **Partial / Unstable** | Implement `Ada.Iterator_Interfaces` (`LRM 5.5.1`) with `Default_Iterator`, `Iterator_Element`, and `Constant_Indexing` / `Variable_Indexing` (`4.1.6`). |
| **`Nonblocking` & full ISO `Global` / `Global'Class`** (`LRM 9.5`, `6.1.2`, `H.7`) | **Parsed partially; not statically proved by `gnat1`** | Mark pure helpers `with Global => null`, enforce runtime blocking traps via `pragma Detect_Blocking;` (or `pragma Profile (Jorvik);`), and use `/ada-spark-pro` when formal flow proof is required. |

---

## Compilable Modern Ada 2022 Core Idioms

Two high-frequency LRM legality traps in Ada 2022 must be respected in every package spec:

1. **Generalized Literals (`LRM 4.2.1`)**: `Integer_Literal`, `Real_Literal`, and `String_Literal` aspects are **illegal directly on elementary/numeric types** (`type Millivolts is range ... with Integer_Literal => ...` fails compilation!). Apply them to a **private type** or **1-field record wrapper** for zero-overhead strong units.
2. **`Put_Image` Freeze-Point Rule (`LRM 4.10`, `13.14`)**: Declare `Put_Image => Put_Mv_Image` on the type in its **package specification** before any constant initialization, expression function body, or object declaration freezes the type.

```ada
pragma Ada_2022;
with Ada.Numerics.Big_Numbers.Big_Reals;
with Ada.Strings.Text_Buffers;

package Sensor_Calibration is
   package Big_Reals renames Ada.Numerics.Big_Numbers.Big_Reals;

   --  1. Record-wrapped strong unit with generalized Integer_Literal + Put_Image
   type Millivolts is record
      Raw : Integer := 0;
   end record
     with Integer_Literal => From_Literal,
          Put_Image       => Put_Millivolts_Image;

   function From_Literal (Value : String) return Millivolts
     with Global => null;

   procedure Put_Millivolts_Image
     (Buffer : in out Ada.Strings.Text_Buffers.Root_Buffer_Type'Class;
      Value  : Millivolts);

   --  2. Ada 2022 `Static` expression function (usable in static ranges/predicates)
   Max_Rail_Mv : constant := 5_000;
   function In_Rail_Bounds (Raw_Mv : Integer) return Boolean is
     (Raw_Mv in 0 .. Max_Rail_Mv)
     with Static, Global => null;

   type Sample_Array is array (Positive range <>) of Millivolts;

   --  3. `declare` expression + filtered `'Reduce` + `[]` aggregate
   function Sum_Positive_Mv (Samples : Sample_Array) return Natural is
     (declare
        Total : constant Integer :=
          [for S of Samples when S.Raw > 0 => S.Raw]'Reduce ("+", 0);
      begin
        Total)
     with Global => null;

   --  4. Cold-path exact rational scaling via runtime Ada 2022 Big_Reals (LRM A.5.7)
   function Exact_Mean_Volts (Samples : Sample_Array) return Big_Reals.Valid_Big_Real
     with Pre => Samples'Length > 0;
end Sensor_Calibration;
```

```ada
pragma Ada_2022;
package body Sensor_Calibration is
   function From_Literal (Value : String) return Millivolts is
     ((Raw => Integer'Value (Value)));

   procedure Put_Millivolts_Image
     (Buffer : in out Ada.Strings.Text_Buffers.Root_Buffer_Type'Class;
      Value  : Millivolts) is
   begin
      Buffer.Put (Value.Raw'Image & " mV");
   end Put_Millivolts_Image;

   function Exact_Mean_Volts (Samples : Sample_Array) return Big_Reals.Valid_Big_Real is
      use Big_Reals;
      package Int_Conv is new Signed_Conversions (Int => Integer);
      Acc : Valid_Big_Real := To_Real (0);
      Tmp : Sample_Array   := Samples;
   begin
      for Item of Tmp loop
         --  Target-name `@` + record `with delta` update
         Item := (@ with delta Raw => (if @.Raw < 0 then 0 else @.Raw));
         Acc  := @ + (Int_Conv.To_Big_Integer (Item.Raw) / Int_Conv.To_Big_Integer (1_000));
      end loop;
      return Acc / To_Real (Samples'Length);
   end Exact_Mean_Volts;
end Sensor_Calibration;
```

---

## Cross-Language Systems Engineering Contrast

| Engineering Dimension | `/ada-pro` (ISO Ada 2022) | `/ada-spark-pro` (SPARK 2014) | `/c-pro` (ISO C23) | `/cpp-pro` (ISO C++23) | `/rust-pro` (Rust 1.99.1+) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Primary Assurance Mechanism** | Strong nominal types, `-gnata -gnato13` contracts, `-gnatVa`, `Debug_Pools`, ASan/UBSan | SMT deductive proof (`gnatprove >= 16.2.0` Silver AoRTE & Gold functional specs) | `-Wall -Werror`, CERT C / MISRA C, `static_assert`, sanitizers | Type system, RAII, `clang-tidy`, `ABSL_CHECK`, ASan/TSan/UBSan | Affine borrow checker, lifetimes, `// SAFETY:` contracts, Miri/Kani |
| **Expected Hot-Path Errors** | Discriminated `Result` variant record (`case Status is`) | Explicit status enum + `Contract_Cases` | Status enum + `[[nodiscard]]` out-pointer | `std::expected<T, E>` (`-fno-exceptions`) | `Result<T, E>` / `Option<T>` |
| **Deterministic Resource Cleanup** | `Ada.Finalization.Limited_Controlled` + `Subpools` (`13.11.4`) | Static lifetime (`No_Allocators`) or affine pool ownership (`3.10`) | `defer`-style goto cleanup / static arenas | Destructor RAII (`unique_ptr`, Rule of Zero) | `Drop` trait + scoped arenas |
| **Concurrency & Shared State** | `protected` ceiling-locked objects, `Bounded_Synchronized_Queues`, `Atomic_Operations`, `lwt` | `Ravenscar` / `Jorvik` `protected` objects proved race- and deadlock-free | Lock-free C11/C23 `<stdatomic.h>` rings, POSIX RT threads | `absl::Mutex` (`ABSL_GUARDED_BY`), `std::atomic`, SPSC rings | `Send`/`Sync` bounds, atomics, RTIC / Embassy / Tokio |
| **Native Interop Boundary** | `Convention => C` encapsulated Stand-Alone Library (`C_bool`, `-gnatR2jms`) | `Convention => C` + `Potentially_Invalid` + `'Valid` proofs | Canonical zero-overhead C23 ABI provider | `extern "C"` + `std::out_ptr` (Crubit for Rust) | `extern "C"` + `#[repr(C)]` (Crubit for C++23) |
