pragma Ada_2022;

with Ada.Finalization;
with System;
with System.Storage_Elements;
with System.Storage_Pools.Subpools;
with Telemetry_Domain;

package Telemetry_Arena is

   use type System.Storage_Elements.Storage_Count;

   --  O(1) deterministic arena backed by System.Storage_Pools.Subpools
   --  (LRM 13.11.4) with pre-allocated fixed subpool slots.
   Max_Subpool_Slots      : constant := 4;
   Subpool_Capacity_Bytes : constant System.Storage_Elements.Storage_Count := 512;

   type Telemetry_Arena_Pool is
     new System.Storage_Pools.Subpools.Root_Storage_Pool_With_Subpools with private;

   overriding
   function Create_Subpool
     (Pool : in out Telemetry_Arena_Pool)
      return not null System.Storage_Pools.Subpools.Subpool_Handle;

   overriding
   procedure Allocate_From_Subpool
     (Pool                     : in out Telemetry_Arena_Pool;
      Storage_Address          : out System.Address;
      Size_In_Storage_Elements : System.Storage_Elements.Storage_Count;
      Alignment                : System.Storage_Elements.Storage_Count;
      Subpool                  : not null System.Storage_Pools.Subpools.Subpool_Handle);

   overriding
   procedure Deallocate_Subpool
     (Pool    : in out Telemetry_Arena_Pool;
      Subpool : in out System.Storage_Pools.Subpools.Subpool_Handle);

   function Active_Subpool_Count (Pool : Telemetry_Arena_Pool) return Natural;

   function Subpool_Bytes_Used
     (Subpool : not null System.Storage_Pools.Subpools.Subpool_Handle)
      return System.Storage_Elements.Storage_Count;

   --  Deterministic RAII subpool lifetime guard via Limited_Controlled (LRM 7.6)
   --  verified with Default_Initial_Condition (7.3.3) and Type_Invariant (7.3.2).
   type Scoped_Subpool is tagged limited private
   with
     Default_Initial_Condition => not Is_Active (Scoped_Subpool),
     Type_Invariant            => Guard_Invariant (Scoped_Subpool);

   function Is_Active (Guard : Scoped_Subpool) return Boolean;

   function Guard_Invariant (Guard : Scoped_Subpool) return Boolean;

   procedure Acquire (Guard : in out Scoped_Subpool; Pool : in out Telemetry_Arena_Pool'Class)
   with Pre => not Guard.Is_Active, Post => Guard.Is_Active;

   function Handle
     (Guard : Scoped_Subpool) return not null System.Storage_Pools.Subpools.Subpool_Handle
   with Pre => Guard.Is_Active;

   procedure Release (Guard : in out Scoped_Subpool)
   with Post => not Guard.Is_Active;

   --  Custom bounded ring buffer with Constant_Indexing, Variable_Indexing,
   --  and Aggregate ('[]') aspects (LRM 4.1.6, 4.3.5).
   Ring_Capacity : constant := 8;

   type Const_Mv_Ref (Data : not null access constant Telemetry_Domain.Millivolts) is
   limited null record
   with Implicit_Dereference => Data;

   type Var_Mv_Ref (Data : not null access Telemetry_Domain.Millivolts) is limited null record
   with Implicit_Dereference => Data;

   type Voltage_Ring is tagged private
   with
     Constant_Indexing => Constant_Ref,
     Variable_Indexing => Variable_Ref,
     Aggregate         => (Empty => Empty_Ring, Add_Unnamed => Push_Sample);

   function Empty_Ring return Voltage_Ring;

   function Length (Ring : Voltage_Ring) return Natural
   with Post => Length'Result <= Ring_Capacity;

   procedure Push_Sample (Ring : in out Voltage_Ring; Item : Telemetry_Domain.Millivolts)
   with Post => Ring.Length in 1 .. Ring_Capacity;

   function Constant_Ref (Ring : aliased Voltage_Ring; Slot : Positive) return Const_Mv_Ref
   with Pre => Slot <= Ring.Length;

   function Variable_Ref (Ring : aliased in out Voltage_Ring; Slot : Positive) return Var_Mv_Ref
   with Pre => Slot <= Ring.Length;

   --  Ada 2022 filtered value-sequence reductions via 'Reduce (LRM 4.5.10, 5.5.2).
   function Sum_Above_Threshold_Mv
     (Ring : Voltage_Ring; Min_Mv : Telemetry_Domain.Raw_Millivolt_Range) return Integer;

   function Peak_Above_Threshold_Mv
     (Ring : Voltage_Ring; Min_Mv : Telemetry_Domain.Raw_Millivolt_Range) return Integer;

private

   subtype Slot_Index is Positive range 1 .. Max_Subpool_Slots;
   subtype Buffer_Offset is System.Storage_Elements.Storage_Count range 1 .. Subpool_Capacity_Bytes;

   type Arena_Buffer is array (Buffer_Offset) of aliased System.Storage_Elements.Storage_Element
   with Alignment => Standard'Maximum_Alignment;

   type Arena_Subpool is new System.Storage_Pools.Subpools.Root_Subpool with record
      Slot_Id : Slot_Index := 1;
      In_Use  : Boolean := False;
      Next    : System.Storage_Elements.Storage_Count := 0;
      Storage : Arena_Buffer := [others => 0];
   end record;

   type Subpool_Slot_Array is array (Slot_Index) of aliased Arena_Subpool;

   type Telemetry_Arena_Pool is new System.Storage_Pools.Subpools.Root_Storage_Pool_With_Subpools
   with record
      Active_Count : Natural := 0;
      Slots        : Subpool_Slot_Array;
   end record;

   type Scoped_Subpool is new Ada.Finalization.Limited_Controlled with record
      Current     : System.Storage_Pools.Subpools.Subpool_Handle := null;
      Owns_Handle : Boolean := False;
   end record;

   overriding
   procedure Finalize (Guard : in out Scoped_Subpool);

   subtype Ring_Index is Positive range 1 .. Ring_Capacity;
   type Ring_Storage is array (Ring_Index) of aliased Telemetry_Domain.Millivolts;

   type Voltage_Ring is tagged record
      Head  : Ring_Index := 1;
      Count : Natural := 0;
      Items : Ring_Storage := [others => (Raw => 0)];
   end record;

end Telemetry_Arena;
