# Real-Time Concurrency, MMIO Registers, and Zero-Copy C23 ABI

This reference specifies **ISO/IEC 8652:2023 Ada 2022** Annex D / Annex H high-integrity concurrency (`Ravenscar` vs `Jorvik`), bit-exact **Memory-Mapped I/O (MMIO)** representation clauses paired with all **five** SPARK volatile properties, zero-copy **C23 / C++23** ABI rules (`Interfaces.C`), and Gold-provable canonical patterns. Return to [SKILL.md](../SKILL.md) for top-level decision trees and [contracts-ghost-and-proofs.md](./contracts-ghost-and-proofs.md) for `Potentially_Invalid` rules.

## Ravenscar versus Jorvik Concurrency Profiles

In `SPARK_Mode => On` (`SPARK RM 9`, [tasks-and-synchronization.html](https://docs.adacore.com/spark2014-docs/html/lrm/tasks-and-synchronization.html)), `gnatprove` proves **zero data races**, **zero deadlocks**, and **zero priority-ceiling violations** when concurrent tasks synchronize exclusively through library-level `protected` objects and `Ada.Synchronous_Task_Control` / `Ada.Synchronous_Barriers` under `Ravenscar` (`LRM D.13(6/4)`) or `Jorvik` (`LRM D.13(6.2/5)`, [RM-D-13.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-D-13.html)).

### The Seven Normative Differences (`LRM D.13(6/4)` vs `D.13(6.2/5)`)

Both profiles enforce `FIFO_Within_Priorities`, `Ceiling_Locking`, `Detect_Blocking`, library-level non-terminating tasks (`No_Task_Hierarchy`, `No_Task_Termination`, `No_Abort_Statements`, `Max_Task_Entries => 0`), and static priorities/interrupts. `Jorvik` relaxes **exactly seven** `Ravenscar` restrictions:

| # | Concurrency Dimension | `pragma Profile (Ravenscar)` (`D.13(6/4)`) | `pragma Profile (Jorvik)` (`D.13(6.2/5)`) | Mandatory Zero-Allocation Action |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **Implicit heap allocation** | Enforces `No_Implicit_Heap_Allocations` | **Restriction omitted** | **CRITICAL**: Explicitly add `pragma Restrictions (No_Implicit_Heap_Allocations);` in `gnat.adc`! |
| **2** | **Relative delays** | Enforces `No_Relative_Delay` (`delay until` only) | **Permitted** (`delay D;` and `delay until T;`) | Prefer `delay until` (`Ada.Real_Time.Time`) for drift-free periodic control loops. |
| **3** | **Protected entry barriers** | `Simple_Barriers` (single Boolean variable) | **`Pure_Barriers`** (`D.7(10.11/5)`: side-effect-free relational/arithmetic expressions over protected state & `'Count`) | Keep barrier expressions O(1) and overflow-free (proved at Silver level). |
| **4** | **Entries per protected unit** | `Max_Protected_Entries => 1` | **Unbounded** (multiple entries allowed) | Bound WCET of barrier re-evaluation across entries. |
| **5** | **Waiters per entry queue** | `Max_Entry_Queue_Length => 1` | **Unbounded by profile** | Bound queues statically via aspect `with Max_Entry_Queue_Length => N` ([RM-D-4.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-D-4.html)). |
| **6** | **`Ada.Calendar` dependence** | `No_Dependence => Ada.Calendar` | **Permitted** | Still use monotonic `Ada.Real_Time.Clock` (never wall-clock `Ada.Calendar`) for safety watchdogs! |
| **7** | **Synchronous barriers** | `No_Dependence => Ada.Synchronous_Barriers` | **Permitted** | Safe for multi-task phase lockstep on SMP/RT-Linux targets. |

### ISO LRM versus GNAT-Specific High-Integrity Restrictions

Always pair `Ravenscar` or `Jorvik` with `pragma Partition_Elaboration_Policy (Sequential);` ([RM-H-6.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-H-6.html)) so tasks activate only after all library packages finish elaboration, and layer ISO Annex H ([RM-H-4.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-H-4.html), [RM-H-4-1.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-H-4-1.html)) + GNAT restrictions in [gnat.adc](../examples/gnat.adc):

- **ISO Ada 2022 Standard Restrictions**: `No_Allocators` (`H.4(7)`), `No_Local_Allocators` (`H.4(8)`), `No_Anonymous_Allocators` (`H.4(8.1/3)`), `No_Implicit_Heap_Allocations` (`D.7(8)`), `No_Controlled_Parts` (`H.4.1`, Ada 2022 static guarantee against hidden `Finalization`), `No_Recursion` (`H.4(22)`), `No_Unchecked_Deallocation`.
- **GNAT-Specific Companion Restrictions**: `No_Secondary_Stack` (rejects variable-sized stack returns), `No_Exception_Propagation` (eliminates DWARF unwind tables; pair with `-gnatw.X`), `No_Access_Subprograms`.

---

## MMIO Representation Clauses and Five Volatile Properties

### Bit-Exact Register Representation & Ada 2022 `Full_Access_Only`

On ARM64 and RISC-V RVA23 peripheral buses, byte-narrow loads or read-modify-write bit masking synthesized on non-atomic fields can corrupt adjacent hardware flags or trigger bus faults:

1. **`Size`, `Object_Size` & `Bit_Order`**: Specify explicit `Size => 32`, `Object_Size => 32` (`LRM 13.3(58.2/5)`, [RM-13-3.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-13-3.html)), `Bit_Order => System.Low_Order_First` ([RM-13-5-3.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-13-5-3.html)), and a complete `for Reg_Type use record ... end record;` clause covering all bits `0 .. 31`. (If GNAT's byte-endianness aspect `Scalar_Storage_Order` is also specified per [AA-13-5-3.html](http://www.ada-auth.org/standards/22aarm_w_amd1/html/AA-13-5-3.html), it **must** match `Bit_Order`.)
2. **`Volatile, Full_Access_Only` (`LRM C.6(6.5/5)`)**: Adding Ada 2022 `Full_Access_Only` ([RM-C-6.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-C-6.html)) guarantees every read or update of the volatile register (or any bit-field component) executes as a single indivisible full-width (`32`-bit / `64`-bit) machine load/store instruction.

### All Five SPARK Volatile Properties (Nine Legal Combinations)

Never leave bare `with Volatile` without SPARK properties (which defaults all four external properties to `True`, prohibiting direct reads inside expressions!). **SPARK RM 7.1.2-7.1.3** ([packages.html#external-state-variables-and-types](https://docs.adacore.com/spark2014-docs/html/lrm/packages.html#external-state-variables-and-types)) defines **five** Boolean properties with **exactly nine** legal combinations (any unspecified property defaults to `False` once at least one property is named):

| # | `Async_Readers` | `Async_Writers` | `Effective_Writes` | `Effective_Reads` | `No_Caching` | Typical Hardware / Security Register Role |
| :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **1** | `False` | `True` | `False` | `False` | `False` | Read-only hardware status, monotonic timer, or ADC sample latch (reading has no side effect). |
| **2** | `False` | `True` | `False` | `True` | `False` | Read-sensitive RX FIFO pop or clear-on-read interrupt status register (must copy into local variable). |
| **3** | `True` | `False` | `False` | `False` | `False` | Output GPIO / LED / PWM duty register where overwriting intermediate values is harmless. |
| **4** | `True` | `False` | `True` | `False` | `False` | Write-only command/watchdog strobe or TX FIFO push where every write triggers hardware action. |
| **5** | `True` | `True` | `False` | `False` | `False` | Shared DMA mailbox/configuration word read and updated by both software and device without stream effects. |
| **6** | `True` | `True` | `True` | `False` | `False` | Shared control/status register where every software write triggers hardware and hardware updates status bits. |
| **7** | `True` | `True` | `False` | `True` | `False` | Bi-directional register where reads acknowledge/consume hardware events and hardware observes writes. |
| **8** | `True` | `True` | `True` | `True` | `False` | Full-duplex FIFO data port (default if `Volatile` is written with zero explicit properties). |
| **9** | `False` | `False` | `False` | `False` | `True` | **Glitch / fault-injection hardening**: non-volatile in SPARK proof (usable in normal contracts!), while forcing GNAT not to cache values in CPU registers across double-check reads. |

> **Bronze Flow Rule for Conditional MMIO Writes**: In SPARK flow analysis, `Global => (Output => Command_Reg)` requires `Command_Reg` to be written on **every** execution path. When a watchdog pet procedure skips writing `Command_Reg` on fault detection (see `../examples/src/fsi_watchdog_mmio.ads` and `../examples/src/fsi_watchdog_mmio.adb`), declare `Global => (In_Out => (Status_Reg, Command_Reg))` and `Depends => (Fault_Detected => Status_Reg, Status_Reg => Status_Reg, Command_Reg => (Command_Reg, Status_Reg))`!

---

## Zero-Copy C23 and Cpp23 ABI Boundaries

Conform strictly to **Ada 2022 Annex B.1 & B.3** ([RM-B-1.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-B-1.html), [RM-B-3.html](http://www.ada-auth.org/standards/22rm_w_amd1/html/RM-B-3.html)) when linking SPARK safety kernels with `/c-pro` or `/cpp-pro` code:

1. **Zero-Copy Record Parameter Passing (`Convention => C` vs `C_Pass_By_Copy`)**:
   - Under `LRM B.3(69/5)`, an Ada `record` marked `with Convention => C` passed to an `Export => True, Convention => C` subprogram is passed **by pointer** (`const T*` for `in` parameters; `T*` for `out` and `in out` parameters). This gives **zero-copy ABI transfer** directly into C23 `const halos_raw_cmd_t *cmd_in`!
   - Add `with Convention => C_Pass_By_Copy` (`LRM B.3(60.6/3)`) **only** when the C header passes a small struct by value on registers/stack.
   - Ada array parameters with `Convention => C` pass as a pointer to the first element (`const float *` / `float *`, `LRM B.3(70/3)`).
2. **Booleans, Enums & Fixed-Width Integers**:
   - **Never** place raw Ada `Boolean` inside `Convention => C` structs or FFI profiles; always use `Interfaces.C.C_bool` (`LRM B.3(43/5)`, matching C23 `bool` / `_Bool`) and validate `Flag'Valid` under `Potentially_Invalid` (catching corrupted bytes `>= 2`).
   - Give exported enums explicit `Convention => C, Size => 32` (matching default C `int`/`uint32_t` enum width, or `Size => 8` paired with C23 `enum halos_state : uint8_t` and `static_assert(sizeof(...))`) plus an explicit enumeration representation clause.
3. **Encapsulated Stand-Alone Library Elaboration**:
   - In `.gpr` library builds linked into a C23/C++23 `main()`, set `Library_Standalone => "encapsulated"` and `Library_Auto_Init => "True"` (or invoke `<libname>init()` explicitly during single-threaded startup before real-time threads enter cyclic execution).

---

## Canonical Jorvik Mailbox and Halos Safety Patterns

### Complete Gold-Proved Jorvik Protected Sensor Mailbox (`holoscan_sensor_mailbox.ads` / `.adb`)

```ada
--  holoscan_sensor_mailbox.ads
pragma Ada_2022;
pragma Profile (Jorvik);
pragma Partition_Elaboration_Policy (Sequential);

with Interfaces; use Interfaces;
with System;

package Holoscan_Sensor_Mailbox with SPARK_Mode => On is
   Payload_Capacity : constant := 48;
   type Payload_Index is range 0 .. Payload_Capacity - 1;
   type Payload_Bytes is array (Payload_Index) of Unsigned_8;
   subtype Valid_Payload_Len is Natural range 0 .. Payload_Capacity;

   type Sensor_Frame is record
      Timestamp_Ns : Unsigned_64       := 0;
      Sequence_Id  : Unsigned_32       := 0;
      Payload_Len  : Valid_Payload_Len := 0;
      Payload      : Payload_Bytes     := [others => 0];
   end record;

   protected type Frame_Mailbox
     (Ceiling : System.Priority := System.Priority'Last)
      with Priority => Ceiling
   is
      procedure Publish (Frame : Sensor_Frame)
         with Global => null,
              Always_Terminates;

      procedure Consume_Latest
        (Frame    : out Sensor_Frame;
         Is_Fresh : out Boolean)
         with Global => null,
              Always_Terminates,
              Post   => (if not Is_Fresh then Frame.Payload_Len = 0);
   private
      Latest_Frame : Sensor_Frame := (others => <>);
      Fresh_Flag   : Boolean      := False;
   end Frame_Mailbox;
end Holoscan_Sensor_Mailbox;
```

```ada
--  holoscan_sensor_mailbox.adb
pragma Ada_2022;

package body Holoscan_Sensor_Mailbox with SPARK_Mode => On is
   protected body Frame_Mailbox is
      procedure Publish (Frame : Sensor_Frame) is
      begin
         Latest_Frame := Frame;
         Fresh_Flag   := True;
      end Publish;

      procedure Consume_Latest
        (Frame    : out Sensor_Frame;
         Is_Fresh : out Boolean)
      is
      begin
         if Fresh_Flag then
            Frame      := Latest_Frame;
            Is_Fresh   := True;
            Fresh_Flag := False;
         else
            Frame    := (others => <>);
            Is_Fresh := False;
         end if;
      end Consume_Latest;
   end Frame_Mailbox;
end Holoscan_Sensor_Mailbox;
```

### Matching C23 Header for the Bundled `Halos_Safety_Gate` Crate

The complete, runnable Gold-proved Ada 2022 safety gate (`Potentially_Invalid` + `'Valid`, `@`, `with delta`, `[]`, `declare` expressions, and disjoint `Contract_Cases`) lives in `../examples/src/halos_safety_gate.ads` and `../examples/src/halos_safety_gate.adb`. Pair it on the C23 (`/c-pro`) side with exact `static_assert` ABI checks:

```c
// halos_safety_gate.h (ISO C23 -std=c23)
#pragma once
#include <stddef.h>
#include <stdint.h>

enum { HALOS_DOF_COUNT = 6 };

typedef enum : uint32_t {
    HALOS_OK                        = 0,
    HALOS_ERR_NOT_ACTIVE            = 1,
    HALOS_ERR_STALE_HEARTBEAT       = 2,
    HALOS_ERR_NON_FINITE_INPUT      = 3,
    HALOS_ERR_TORQUE_LIMIT_EXCEEDED = 4,
} halos_status_t;

typedef struct {
    uint64_t timestamp_ns;
    float    desired_torque_nm[HALOS_DOF_COUNT];
    bool     arm_enable;
} halos_raw_joint_cmd_t;

static_assert(sizeof(halos_status_t) == 4, "ABI mismatch with Halos_Status Size => 32");
static_assert(offsetof(halos_raw_joint_cmd_t, desired_torque_nm) == 8, "ABI alignment mismatch");
```
