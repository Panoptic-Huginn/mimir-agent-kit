# Design by Contract, Ada 2022 Concurrency, Atomics, and C23 FFI

This reference specifies **runtime Design-by-Contract (`-gnata -gnateE -gnato13`)**, full **Ada 2022 concurrency** (`protected` objects, `Bounded_Synchronized_Queues`, `Ada.Synchronous_Barriers`, `task type` pools, `Ada.Task_Termination`, and optional `Jorvik`), **lock-free `System.Atomic_Operations`** (`LRM C.6.1`-`C.6.5`), Alire **`lwt = "^1.2.0"`** work-stealing parallelism, and canonical **`Convention => C` Stand-Alone Library FFI** (`C_bool`, `-gnatR2jms`, `C_Variadic_N`, `Unchecked_Union`, and legacy-only `Interfaces.CPP`). Return to [SKILL.md](../SKILL.md) for top-level decision trees and [telemetry_dispatch.ads](../examples/src/telemetry_dispatch.ads) for the runnable queue, atomic, and FFI crate unit.

## Runtime Design by Contract and Overflow Semantics

Enable `-gnata -gnateE -gnato13` across `development` and `validation` profiles (`-gnateE` embeds subprogram parameter values into `Ada.Assertions.Assertion_Error` messages; `-gnato13` sets `General => Strict, Assertions => Eliminated`, evaluating contract arithmetic in `System.Bignums` arbitrary precision so `Pre => Left + Right <= Max_Budget` never overflows *inside* the precondition check itself on secondary-stack hosts):

| Contract Aspect | ACAA LRM Clause | Idiomatic Ada 2022 Usage & Boundary Semantics |
| :--- | :--- | :--- |
| **`Pre` & `Post` (`'Old`, `'Result`)** | [RM-6-1-1.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-6-1-1.html) | Specify concrete caller obligations and observable state transitions (`Post => Queue.Count = Queue.Count'Old + 1`, using `declare` and `with delta` expressions). |
| **`Pre'Class` & `Post'Class` (LSP)** | [RM-6-1-1.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-6-1-1.html) | Enforces Liskov Substitution on `tagged` / `interface` primitives: overriding `Pre'Class` **weakens** (`Parent_Pre or else Child_Pre`) while `Post'Class` **strengthens** (`Parent_Post and then Child_Post`). |
| **`Type_Invariant` & `'Class`** | [RM-7-3-2.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-7-3-2.html) | Attached to **private types**; checked automatically on **public package boundary exits** (allowing multi-step private helpers to temporarily break and restore internal invariants cleanly). |
| **`Static_Predicate` & `Dynamic_Predicate`** | [RM-3-2-4.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-3-2-4.html) | Use `Static_Predicate` for non-contiguous scalar/enum sets (`case` exhaustiveness stays compile-time checked!); use `Dynamic_Predicate` + `Predicate_Failure => "even buffer size required"` for composite/cross-field rules. |
| **`Default_Initial_Condition`** | [RM-7-3-3.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-7-3-3.html) | Asserts the post-elaboration property of a default-initialized private object (`with Default_Initial_Condition => Is_Empty (Ring)`). |
| **`Global => null` & `Detect_Blocking`** | [RM-6-1-2.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-6-1-2.html), [RM-D-5.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-D-5.html) | Portable purity/blocking discipline in GNAT FSF 16: annotate pure expression/domain functions `with Global => null` and add `pragma Detect_Blocking;` to raise `Program_Error` if any protected action performs a potentially blocking call. |

---

## Protected Types Synchronized Queues and Task Pools

### Structured Synchronization (`protected`, `Bounded_Synchronized_Queues`, `Synchronous_Barriers`)

1. **`protected` Objects & Types (`LRM 9.4`)**:
   - `protected function` grants concurrent read-only access; `protected procedure` and guarded `entry ... when Barrier` enforce mutually exclusive read-write access (under `Ceiling_Locking` when `Priority` is specified).
   - Keep `when Barrier` expressions pure, O(1), and side-effect-free. **Never** execute socket/file I/O, `delay`, `accept`/entry calls, or task allocation inside a `protected` body (`LRM 9.5.1` bounded error; trapped deterministically by `pragma Detect_Blocking;`).
2. **Standard Thread-Safe Queues & Phase Barriers (`LRM A.18.28`-`A.18.29`, `D.10.1`)**:
   - Instantiate `Ada.Containers.Synchronized_Queue_Interfaces` + **`Ada.Containers.Bounded_Synchronized_Queues`** (zero-heap `Default_Capacity` ring protected by entries `Enqueue` / `Dequeue` and non-blocking timed `select Queue.Enqueue (Msg); or delay 0.001; end select;`) instead of hand-rolling mutex-and-condvar queues.
   - Coordinate multi-worker startup or lockstep batch epochs with `Ada.Synchronous_Barriers.Synchronous_Barrier` (`Wait_For_Release (Barrier, Notified)`).
3. **`task type` Lifecycle, `select`/`requeue`, and Non-Silent Termination (`LRM 9.7`, `C.7.3`)**:
   - Terminate worker tasks deterministically via an explicit `Shutdown` poison-pill variant or `select accept Work (...); or terminate; end select;` (never `abort` tasks in production code!).
   - **Critical Task-Exception Trap (`Ada.Task_Termination`, `LRM C.7.3`)**: By default in Ada, an unhandled exception inside a background `task body` **terminates that task silently** while `main` keeps running! Always wrap `task body` in a top-level `exception when Err : others => ...` logging handler **and/or** register an `Ada.Task_Termination.Set_Dependents_Fallback_Handler` protected callback to record fatal task faults and trigger orderly shutdown.
4. **Optional `Jorvik` Hard Real-Time Profile (`LRM D.13`)**:
   - For deterministic RT-Linux (`PREEMPT_RT`) subsystems without full SPARK proof, add `pragma Profile (Jorvik);` + `pragma Partition_Elaboration_Policy (Sequential);` (`LRM H.6`). Remember `Jorvik` (`D.13(6.2/5)`) permits multi-entry protected objects, `Pure_Barriers`, relative `delay`, and `Ada.Synchronous_Barriers`, and omits `Ravenscar`'s `No_Implicit_Heap_Allocations` unless explicitly added to `gnat.adc`.

```ada
pragma Ada_2022;
pragma Detect_Blocking;
with Ada.Containers.Bounded_Synchronized_Queues;
with Ada.Containers.Synchronized_Queue_Interfaces;
with Ada.Exceptions;
with Ada.Synchronous_Barriers;

procedure Bounded_Worker_Pool_Demo is
   type Job_Kind is (Process_Sample, Poison_Pill);
   type Job_Item is record
      Kind       : Job_Kind := Process_Sample;
      Reading_Mv : Integer  := 0;
   end record;

   package Job_Qi is new Ada.Containers.Synchronized_Queue_Interfaces (Job_Item);
   package Job_Queues is new Ada.Containers.Bounded_Synchronized_Queues
     (Queue_Interfaces => Job_Qi, Default_Capacity => 64);

   Queue      : Job_Queues.Queue;
   Ready_Gate : Ada.Synchronous_Barriers.Synchronous_Barrier (Release_Threshold => 2);

   protected Fault_Latch is
      procedure Record_Failure (Msg : String);
      function Failed return Boolean;
   private
      Has_Fault : Boolean := False;
   end Fault_Latch;

   protected body Fault_Latch is
      procedure Record_Failure (Msg : String) is
         pragma Unreferenced (Msg);
      begin
         Has_Fault := True;
      end Record_Failure;
      function Failed return Boolean is (Has_Fault);
   end Fault_Latch;

   task Worker;
   task body Worker is
      Notified : Boolean := False;
      Item     : Job_Item;
   begin
      Ada.Synchronous_Barriers.Wait_For_Release (Ready_Gate, Notified);
      loop
         Queue.Dequeue (Item);
         exit when Item.Kind = Poison_Pill;
      end loop;
   exception
      when Err : others =>
         Fault_Latch.Record_Failure (Ada.Exceptions.Exception_Information (Err));
   end Worker;

   Leader : Boolean := False;
begin
   Ada.Synchronous_Barriers.Wait_For_Release (Ready_Gate, Leader);
   Queue.Enqueue ((Kind => Process_Sample, Reading_Mv => 3_300));
   Queue.Enqueue ((Kind => Poison_Pill, Reading_Mv => 0));
end Bounded_Worker_Pool_Demo;
```

---

## Lock-Free Atomics and LWT Work-Stealing Parallelism

### Standard Ada 2022 `System.Atomic_Operations` (`LRM C.6.1`-`C.6.5`)

Never import non-portable GCC `__sync_*` / `__atomic_*` intrinsics in Ada 2022. Standard Annex `C.6` ([RM-C-6-1.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-C-6-1.html) through [RM-C-6-5.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-C-6-5.html)) provides portable, hardware lock-free RMW operations on `aliased` `with Atomic` variables:

- `System.Atomic_Operations.Test_And_Set` (`Atomic_Flag`, `Atomic_Test_And_Set`, `Atomic_Clear`)
- `System.Atomic_Operations.Exchange` (generic `Atomic_Exchange`, `Atomic_Compare_And_Exchange`, `Is_Lock_Free`)
- `System.Atomic_Operations.Integer_Arithmetic` & **`System.Atomic_Operations.Modular_Arithmetic`** (`Atomic_Add`, `Atomic_Subtract`, `Atomic_Fetch_And_Add`, `Atomic_Fetch_And_Subtract`)

### Multicore Data Parallelism via Alire `lwt = "^1.2.0"`

Because GNAT FSF 16 (`16.1.0-1+` / `16.2.0-pre0+`) does not yet lower ISO `parallel for` (`LRM 5.5`), use AdaCore's open-source **Light-Weight Threading (`lwt = "^1.2.0"`)** Alire crate (`LWT.Work_Stealing` scheduler + `LWT.Parallelism.Par_Range_Loop`) for work-stealing data-parallel loops across disjoint array slices:

```ada
pragma Ada_2022;
with Interfaces;
with LWT.Parallelism;
with LWT.Work_Stealing;
with System.Atomic_Operations.Modular_Arithmetic;

procedure Parallel_Checksum_Demo is
   type Counter_64 is new Interfaces.Unsigned_64 with Atomic;
   package Atomic_U64 is new System.Atomic_Operations.Modular_Arithmetic (Counter_64);
   pragma Assert (Atomic_U64.Is_Lock_Free (Counter_64'(0)));

   Pool  : LWT.Work_Stealing.WS_Parallel (Num_Servers => 4);
   pragma Unreferenced (Pool);
   Total : aliased Counter_64 := 0;

   procedure Chunk_Body
     (First, Last : Positive;
      Chunk_Index : Positive)
   is
      pragma Unreferenced (Chunk_Index);
      Local_Sum : Counter_64 := 0;
   begin
      for I in First .. Last loop
         Local_Sum := @ + Counter_64 (I);
      end loop;
      Atomic_U64.Atomic_Add (Total, Local_Sum);
   end Chunk_Body;
begin
   LWT.Parallelism.Par_Range_Loop
     (Low        => 1,
      High       => 10_000,
      Num_Chunks => 8,
      Loop_Body  => Chunk_Body'Access);
end Parallel_Checksum_Demo;
```

---

## Canonical C23 Stand-Alone Library FFI and ABI Rules

Conform strictly to **Ada 2022 Annex B.1 & B.3** ([RM-B-1.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-B-1.html), [RM-B-3.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-B-3.html)) when exposing Ada 2022 libraries to `/c-pro` or `/cpp-pro` or importing POSIX/C23 APIs:

1. **Encapsulated Stand-Alone Library (`.gpr` SAL Attributes) & Exception Firewall**:
   - Declare `for Library_Name use "halos_telemetry";`, `for Library_Kind use "static";` (or `"relocatable"`), `for Library_Interface use ("Telemetry_Dispatch", ...);`, `for Library_Standalone use "encapsulated";`, and `for Library_Auto_Init use "true";` (or set `"false"` and call `<libname>init()` / `<libname>final()` explicitly from single-threaded C23 startup/shutdown).
   - **Never** allow an Ada exception to propagate across an `Export => True, Convention => C` boundary into C23/C++23 (`LRM B.1` undefined behavior); catch all unexpected exceptions at the exported Ada entry point and translate them to a C error status enum!
2. **Exact Layout, `C_bool`, Pass-by-Pointer vs `C_Pass_By_Copy`, and `-gnatR2jms`**:
   - **Never** place raw Ada `Boolean` inside `Convention => C` structs or FFI profiles; always use `Interfaces.C.C_bool` (`LRM B.3(43/5)`, matching C23 `bool`) and check `Raw_Flag'Valid` & `Raw_Struct'Valid_Scalars` before domain conversion.
   - Give every `Convention => C` enum explicit `Size => 32` (or `Size => 8` matching C23 `enum E : uint8_t`) + enum representation clause, and give every `Convention => C` record explicit `Size` and a **bit-complete `for T use record ... end record;`** representation clause (reserve explicit `Pad_*` fields if aligning 32/64-bit words so [audit_ada_quality.py](../scripts/audit_ada_quality.py) verifies **zero unintended bit-padding gaps** in `-gnatR2jms` JSON!).
   - Under `LRM B.3(69/5)`, a `Convention => C` record parameter passes **by pointer** (`const T*` for `in`, `T*` for `out` / `in out`). Add `Convention => C_Pass_By_Copy` (`B.3(60.6/3)`) **only** when the C header passes a small struct by value.
3. **Ada 2022 `C_Variadic_N`, `Limited_Controlled` C Strings, `Unchecked_Union`, and `Interfaces.CPP`**:
   - **`Convention => C_Variadic_N` (`LRM B.3(60.11/5)`)**: When importing C variadic functions, **never** bind them as plain `Convention => C`! On **Apple Silicon `arm64` Darwin**, variadic arguments pass on the stack while fixed arguments pass in registers (`x0..x7`). Set `N` to the exact count of fixed parameters before `...` (`C_Variadic_1` for `printf`, `C_Variadic_2` for `sprintf`/`dprintf`, `C_Variadic_3` for `snprintf(buf, size, fmt, ...)`).
   - **RAII `chars_ptr` Guard**: Wrap `Interfaces.C.Strings.chars_ptr` (`New_String` / `Free`) in a `Limited_Controlled` guard so NUL-terminated heap strings never leak across exceptions.
   - **`Unchecked_Union` (`LRM B.3.3` + `AI22-0028-1`)**: Permitted exclusively for C union interop (`with Unchecked_Union, Convention => C`); never rely on predefined `=` (raises `Program_Error` per `AI22-0028-1` when inferable discriminants are absent).
   - **Strict `Interfaces.CPP` Prohibition on Greenfield Code**: Never build new C++23 <-> Ada 2022 boundaries with `Convention => CPP` (brittle compiler-version vtable/ABI coupling). Expose `Convention => C` SAL APIs consumed by `/cpp-pro` `std::expected` RAII wrappers; reserve `Interfaces.CPP` strictly for unmodifiable third-party legacy C++ vtables documented with `--  SAFETY:` (enforced by `audit_ada_quality.py --strict`).

```ada
pragma Ada_2022;
with Interfaces;   use Interfaces;
with Interfaces.C; use Interfaces.C;

package Telemetry_C_Abi is
   type Abi_Status is (Abi_Ok, Abi_Invalid_Input, Abi_Internal_Fault)
     with Convention => C, Size => 32;
   for Abi_Status use (Abi_Ok => 0, Abi_Invalid_Input => 1, Abi_Internal_Fault => 2);

   type Wire_Packet is record
      Timestamp_Ns : Unsigned_64 := 0;
      Reading_Mv   : int         := 0;
      Is_Valid     : C_bool      := C_bool (False);
      Pad_0        : Unsigned_8  := 0;
      Pad_1        : Unsigned_16 := 0;
   end record
     with Convention => C, Size => 128;

   for Wire_Packet use record
      Timestamp_Ns at 0  range 0 .. 63;
      Reading_Mv   at 8  range 0 .. 31;
      Is_Valid     at 12 range 0 .. 7;
      Pad_0        at 13 range 0 .. 7;
      Pad_1        at 14 range 0 .. 15;
   end record;

   --  3 fixed C args (buf, size, fmt) + 1 variadic int -> C_Variadic_3 (arm64 ABI safe!)
   function C_Snprintf_Int
     (Buf  : out char_array;
      Size : size_t;
      Fmt  : char_array;
      Arg1 : int) return int
     with Import => True, Convention => C_Variadic_3, External_Name => "snprintf";

   function Submit_Packet (Pkt : Wire_Packet) return Abi_Status
     with Export => True, Convention => C, External_Name => "halos_submit_packet";
end Telemetry_C_Abi;
```
