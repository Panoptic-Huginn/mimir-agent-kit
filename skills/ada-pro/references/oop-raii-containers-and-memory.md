# Tagged OOP, Error Triad, Limited_Controlled RAII, Containers, and Subpools

This reference covers idiomatic **ISO Ada 2022** object-oriented composition (`tagged` types and `interface` contracts), the **tiered Hot/Cold error triad**, exception-safe **`Ada.Finalization.Limited_Controlled` RAII**, **`Ada.Containers`** (including Ada 2022 container aggregates, `Bounded_Indefinite_Holders`, custom iterators, and cursor tampering rules), **`System.Storage_Pools.Subpools`** O(1) arenas, `--  SAFETY:` escape-hatch rules, and **`GNAT.Debug_Pools`**. Return to [SKILL.md](../SKILL.md) for architectural routing and see [telemetry_arena.ads](../examples/src/telemetry_arena.ads) and [telemetry_dispatch.ads](../examples/src/telemetry_dispatch.ads) for runnable implementations.

## Tagged OOP Interface Composition and Class-Wide Dispatch

Prefer **shallow `tagged` composition with narrow `interface` types** (`LRM 3.9`, `3.9.4`) over deep implementation-inheritance trees:

1. **Interface Flavors (`LRM 3.9.4`)**:
   - `type Telemetry_Sink is limited interface;` allows both non-limited value types and `limited` resource-owning types (`Limited_Controlled`, `protected`, or `task` wrappers) to implement the contract.
   - `type Concurrent_Queue is synchronized interface;` (`LRM 3.9.4(7/2)`) restricts implementors strictly to thread-safe `protected` types and `task` types (used by `Ada.Containers.Synchronized_Queue_Interfaces`).
2. **Mandatory `overriding` (`-gnatyO`) & Prefixed-View Dispatch**:
   - Annotate every inherited primitive explicitly with `overriding` or `not overriding` (`LRM 8.3.1`) so signature drift fails at compile time rather than silently adding a new non-dispatching overload.
   - Invoke primitives via prefixed dot notation (`Sink.Emit (Frame)`), keeping the controlling `tagged` formal parameter first.
3. **Package Freeze Discipline & Non-Dispatching Helpers**:
   - Every subprogram declared in the same `package` specification as `type T is tagged ...` that takes `T` (or `access T`) becomes a **dispatching primitive** frozen into `T`'s vtable (`LRM 3.9.2`, `13.14`). Put orchestration helpers that should **not** enter the vtable either on `T'Class` (`procedure Emit_Batch (S : in out Telemetry_Sink'Class; ...)`) or in a child package (`Telemetry.Formatting`).
4. **Owning Polymorphic `T'Class` Values Without Raw Heap Pointers**:
   - Never expose raw `type Sink_Ptr is access all Telemetry_Sink'Class;` in public APIs with unclear deallocation ownership. Store polymorphic values in `Ada.Containers.Indefinite_Holders` (cold paths), Ada 2022 **zero-heap `Ada.Containers.Bounded_Indefinite_Holders`** (`LRM A.18.32`, hot/bounded paths), or `Indefinite_Vectors`.

```ada
pragma Ada_2022;
with Ada.Containers.Bounded_Indefinite_Holders;
with System.Storage_Elements;

package Sink_Polymorphism is
   type Telemetry_Sink is interface;
   procedure Emit (Self : in out Telemetry_Sink; Millivolts : Integer) is abstract;
   function Dropped_Count (Self : Telemetry_Sink) return Natural is abstract;

   Max_Sink_Bytes : constant System.Storage_Elements.Storage_Count := 128;
   package Bounded_Sink_Holders is new Ada.Containers.Bounded_Indefinite_Holders
     (Element_Type => Telemetry_Sink'Class,
      Max_Size     => Max_Sink_Bytes);

   type Ring_Sink is new Telemetry_Sink with record
      Last_Mv : Integer := 0;
      Dropped : Natural := 0;
   end record;

   overriding procedure Emit (Self : in out Ring_Sink; Millivolts : Integer);
   overriding function Dropped_Count (Self : Ring_Sink) return Natural is (Self.Dropped);
end Sink_Polymorphism;
```

---

## Tiered Hot and Cold Error Triad

Match `/cpp-pro` (`std::expected`) and `/rust-pro` (`Result`) by separating expected domain failures from unexpected environmental faults and programming invariant bugs:

| Failure Category | Mandatory Ada 2022 Mechanism | Rationale & Compiler/Binder Flags |
| :--- | :--- | :--- |
| **1. Expected Domain & Hot-Path Failures** (wire parse errors, full queues, sensor range dropouts, timeouts) | **Discriminated `Result` / `Optional` variant record** (`type Parse_Result (Ok : Boolean := False) is record case Ok is ...`) | Zero DWARF stack-unwinding cost, O(1) deterministic WCET, compile-time exhaustive `case` handling, and runtime discriminant check (`Constraint_Error`) against reading inactive fields. |
| **2. Unexpected Cold-Path Environmental Faults** (corrupt startup config file, missing OS device, broken socket, fatal DB disconnect) | **Typed `Ada.Exceptions`** (`Config_Error : exception;`, `raise Config_Error with "bad URI: " & Uri;`) | Preserves clean call chains on cold I/O paths; bind with **`-Es`** for symbolic tracebacks and log `Ada.Exceptions.Exception_Information (Err)` at subsystem boundaries. **Never** write `when others => null;`. |
| **3. API Preconditions & Internal Invariants** (out-of-contract caller inputs, broken private representation) | **Runtime Design-by-Contract** (`Pre`, `Post`, `Type_Invariant`, `Dynamic_Predicate`) | Enabled by `-gnata -gnateE -gnato13` in `development` and `validation` profiles; documents exact interface obligations in `.ads` specs. |

```ada
pragma Ada_2022;
package Frame_Decoder is
   type Decode_Status is (Valid_Frame, Bad_Magic, Crc_Mismatch, Payload_Truncated);

   type Decoded_Header is record
      Channel_Id : Natural := 0;
      Reading_Mv : Integer := 0;
   end record;

   type Decode_Result (Status : Decode_Status := Bad_Magic) is record
      case Status is
         when Valid_Frame =>
            Header : Decoded_Header;
         when Bad_Magic | Crc_Mismatch | Payload_Truncated =>
            Offending_Byte_Offset : Natural := 0;
      end case;
   end record;
end Frame_Decoder;
```

---

## Deterministic RAII via Limited Controlled Types

Default to **`Ada.Finalization.Limited_Controlled`** (`LRM 7.6`) rather than copyable `Ada.Finalization.Controlled` whenever wrapping OS file descriptors, `Interfaces.C.Strings.chars_ptr`, mutexes, transactions, or `Subpool_Handle` arenas:

1. **Why `Limited_Controlled` First**: `limited` types forbid assignment (`A := B;`) at compile time, eliminating `Adjust` reference-count bugs, accidental deep copies, and double-free hazards (`Rule of Zero / Non-Copyable Guard`). Use non-limited `Controlled` only when genuine value-semantic copy-on-assign (`Adjust`) is part of the domain abstraction.
2. **Mandatory Idempotent `Finalize` Invariant (`LRM 7.6.1`)**:
   - The Ada runtime may invoke `Finalize` more than once (for example, during abnormality/abort cleanup or after partial `Initialize` failure), and **any exception propagated out of `Finalize` raises `Program_Error`** (`LRM 7.6.1(14/3)`).
   - Always zero/nullify the underlying handle inside `Finalize`, guard `if Self.Is_Open then ...`, and suppress/log low-level close errors inside `Finalize` so `Finalize` never propagates an exception.
   - Pair private `Limited_Controlled` types with `Default_Initial_Condition` (`LRM 7.3.3`) and `Type_Invariant` (`LRM 7.3.2`) to validate lifecycle transitions under `-gnata`.

---

## Ada Containers Iterators and Tampering Rules

### Selecting the Right `Ada.Containers` Family (`LRM A.18`)

| Workload / Constraint | Standard Container Package (`Ada.Containers.*`) | Allocation & Ada 2022 Notes |
| :--- | :--- | :--- |
| **Cold-path contiguous dynamic sequence** | `Vectors` (definite) / `Indefinite_Vectors` (`String`, `T'Class`) | Heap-backed growth; supports Ada 2022 `[A, B, C]` aggregates (`LRM 4.3.5`); call `Reserve_Capacity` upfront. |
| **Cold-path O(1) key-value lookup** | `Hashed_Maps` / `Indefinite_Hashed_Maps` (`Ada.Strings.Hash`) | Heap-backed buckets; supports `["k1" => V1, "k2" => V2]` map aggregates; prefer `Ordered_Maps` when deterministic key-range iteration is needed. |
| **Single-value `T'Class` / `String` box** | `Indefinite_Holders` (heap) / **`Bounded_Indefinite_Holders`** (`A.18.32`) | **Ada 2022 `Bounded_Indefinite_Holders`** stores indefinite/class-wide objects up to `Max_Size` in-place with **zero heap allocation**! |
| **Hot-path / zero-heap RT sequence or map** | `Bounded_Vectors`, `Bounded_Hashed_Maps`, `Bounded_Doubly_Linked_Lists` | Zero heap allocation (`Capacity` discriminated in-place storage). Watch stack frame caps (`-Wstack-usage=16384` / `4096`): declare large bounded containers at library/task/arena scope, not as multi-kilobyte local stack temporaries! |

### Custom Indexing, `Ada.Iterator_Interfaces`, and Tampering Traps

- **Custom Zero-Allocation Containers (`LRM 4.1.6`, `4.3.5`, `5.5.1`)**: Equip fixed-buffer rings or arenas (see [telemetry_arena.ads](../examples/src/telemetry_arena.ads)) with `Constant_Indexing`, `Variable_Indexing` (returning a discriminant-locked `access` reference type marked `with Implicit_Dereference`), `Default_Iterator`, `Iterator_Element` via `Ada.Iterator_Interfaces`, and `Aggregate => (Empty => ..., Add_Unnamed => ...)` so callers write `for X of Ring when X > 0 loop` and `R : Ring := [10, 20, 30];` with zero heap overhead.
- **Tampering Checks & GNAT FSF 16 `Stable` Omission**: Standard `Ada.Containers` increment an internal busy/lock counter during `for E of Vec loop` and while any `Reference` / `Constant_Reference` object exists; calling `Append`, `Delete`, `Include`, or `Clear` before that scope ends raises `Program_Error` (tampering with cursors/elements). Because GNAT FSF 16 (`16.1.0-1+` / `16.2.0-pre0+`) omits the optional ISO `Stable` nested packages (`LRM A.18.2`), keep `Reference` bindings inside tight `declare` blocks or collect indices/keys first before mutating structure.

---

## Subpool Arenas Escape-Hatch Safety and Debug Pools

### `System.Storage_Pools.Subpools` (`LRM 13.11.4`) O(1) Scoped Arenas

When a request handler, parser stage, or robotics frame cycle needs dynamic graph/message nodes without per-object `free()` fragmentation or GC pauses, implement a `Root_Storage_Pool_With_Subpools` bump-pointer arena paired with a `Limited_Controlled` `Scoped_Subpool` guard:

1. Allocate nodes directly into the subpool via Ada's subpool allocator syntax `Node_Ptr := new (Guard.Handle) Node'(Payload => ...);` (`LRM 4.8`).
2. When `Guard` leaves scope, `Finalize` invokes `Ada.Unchecked_Deallocate_Subpool (Self.Sub)` (`LRM 13.11.5`), reclaiming the entire frame arena in O(1) pointer reset!

### Mandatory `--  SAFETY:` Escape-Hatch Rule (`audit_ada_quality.py --strict`)

Prefer safe `'Access` (statically checked against `LRM 3.10.2` accessibility levels), `Subpools`, and value containers over unchecked features. Whenever a low-level boundary legitimately requires any of the nine escape hatches audited by [audit_ada_quality.py](../scripts/audit_ada_quality.py) (`Ada.Unchecked_Conversion`, `Ada.Unchecked_Deallocation`, `Ada.Unchecked_Deallocate_Subpool`, `System.Address_To_Access_Conversions`, `'Unchecked_Access`, `'Unrestricted_Access`, `for ...'Address use`, `pragma Suppress`, or `pragma Warnings (Off`), place an explicit **`--  SAFETY: <invariant proving lifetime/size/alignment/validity>`** comment within the 3 preceding comment lines:

```ada
pragma Ada_2022;
with Ada.Finalization;
with Ada.Unchecked_Deallocate_Subpool;
with System.Storage_Pools.Subpools;

package Scoped_Arena_Demo is
   use System.Storage_Pools.Subpools;

   type Scoped_Subpool (Pool : not null access Root_Storage_Pool_With_Subpools'Class) is
     new Ada.Finalization.Limited_Controlled with private
     with Default_Initial_Condition => not Is_Active (Scoped_Subpool);

   function Is_Active (Self : Scoped_Subpool) return Boolean;
   procedure Acquire (Self : in out Scoped_Subpool)
     with Pre => not Self.Is_Active, Post => Self.Is_Active;
   function Handle (Self : Scoped_Subpool) return not null Subpool_Handle
     with Pre => Self.Is_Active;
private
   type Scoped_Subpool (Pool : not null access Root_Storage_Pool_With_Subpools'Class) is
     new Ada.Finalization.Limited_Controlled with record
      Sub : Subpool_Handle := null;
   end record;

   overriding procedure Finalize (Self : in out Scoped_Subpool);
end Scoped_Arena_Demo;
```

```ada
pragma Ada_2022;
package body Scoped_Arena_Demo is
   function Is_Active (Self : Scoped_Subpool) return Boolean is (Self.Sub /= null);

   procedure Acquire (Self : in out Scoped_Subpool) is
   begin
      Self.Sub := Create_Subpool (Self.Pool.all);
   end Acquire;

   function Handle (Self : Scoped_Subpool) return not null Subpool_Handle is (Self.Sub);

   overriding procedure Finalize (Self : in out Scoped_Subpool) is
   begin
      if Self.Sub /= null then
         --  SAFETY: Scoped_Subpool uniquely owns Self.Sub for this lexical scope;
         --  no references designated within Self.Sub outlive Finalize, and Self.Sub
         --  becomes null immediately so repeated Finalize calls are idempotent.
         Ada.Unchecked_Deallocate_Subpool (Self.Sub);
      end if;
   end Finalize;
end Scoped_Arena_Demo;
```

### Cross-Platform Heap Auditing with `GNAT.Debug_Pools`

Attach `Pool : GNAT.Debug_Pools.Debug_Pool;` (`for Ptr_Type'Storage_Pool use Pool;`) in AUnit memory-hygiene tests (see [telemetry_suite.adb](../examples/tests/src/telemetry_suite.adb)). `GNAT.Debug_Pools` deterministically traps **memory leaks** (`Current_Water_Mark` / live byte balance), **use-after-free** (`GNAT.Debug_Pools.Accessing_Deallocated_Storage`), and **double-free** (`GNAT.Debug_Pools.Freeing_Not_Allocated_Storage`) on **both Linux and macOS Apple Silicon**:

```ada
pragma Ada_2022;
with Ada.Unchecked_Deallocation;
with GNAT.Debug_Pools;
with System.Storage_Elements; use System.Storage_Elements;

procedure Verify_Zero_Heap_Leak is
   Pool : GNAT.Debug_Pools.Debug_Pool;
   type Payload_Acc is access Integer;
   for Payload_Acc'Storage_Pool use Pool;

   --  SAFETY: Free_Payload is invoked strictly once per local test owner below.
   procedure Free_Payload is new Ada.Unchecked_Deallocation (Integer, Payload_Acc);
   Item : Payload_Acc := new Integer'(42);
begin
   Free_Payload (Item);
   pragma Assert (GNAT.Debug_Pools.Byte_Count (Pool) = 0);
end Verify_Zero_Heap_Leak;
```
