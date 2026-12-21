pragma Ada_2022;

with Ada.Unchecked_Deallocate_Subpool;

package body Telemetry_Arena is

   use type System.Storage_Pools.Subpools.Subpool_Handle;

   overriding
   function Create_Subpool
     (Pool : in out Telemetry_Arena_Pool)
      return not null System.Storage_Pools.Subpools.Subpool_Handle is
   begin
      for Idx in Slot_Index loop
         if not Pool.Slots (Idx).In_Use then
            Pool.Slots (Idx).Slot_Id := Idx;
            Pool.Slots (Idx).In_Use := True;
            Pool.Slots (Idx).Next := 0;
            Pool.Active_Count := @ + 1;

            declare
               --  SAFETY: Telemetry_Arena_Pool is a limited storage pool whose
               --  lifetime encloses every subpool handle created from its fixed
               --  Slots array per LRM 13.11.4.
               New_Handle : constant not null System.Storage_Pools.Subpools.Subpool_Handle :=
                 Pool.Slots (Idx)'Unchecked_Access;
            begin
               System.Storage_Pools.Subpools.Set_Pool_Of_Subpool (New_Handle, Pool);
               return New_Handle;
            end;
         end if;
      end loop;

      raise Storage_Error with "Telemetry_Arena_Pool subpool slots exhausted";
   end Create_Subpool;

   overriding
   procedure Allocate_From_Subpool
     (Pool                     : in out Telemetry_Arena_Pool;
      Storage_Address          : out System.Address;
      Size_In_Storage_Elements : System.Storage_Elements.Storage_Count;
      Alignment                : System.Storage_Elements.Storage_Count;
      Subpool                  : not null System.Storage_Pools.Subpools.Subpool_Handle)
   is
      pragma Unreferenced (Pool);
      use System.Storage_Elements;

      Sub       : Arena_Subpool renames Arena_Subpool (Subpool.all);
      Eff_Align : constant Storage_Count := (if Alignment > 0 then Alignment else 1);
      Rem_Bytes : constant Storage_Count := Sub.Next mod Eff_Align;
      Pad_Bytes : constant Storage_Count := (if Rem_Bytes = 0 then 0 else Eff_Align - Rem_Bytes);
      Aligned   : constant Storage_Count := Sub.Next + Pad_Bytes;
      Req_Size  : constant Storage_Count :=
        (if Size_In_Storage_Elements > 0 then Size_In_Storage_Elements else 1);
   begin
      if not Sub.In_Use or else Aligned + Req_Size > Subpool_Capacity_Bytes then
         raise Storage_Error with "Arena_Subpool bump capacity exceeded";
      end if;

      Storage_Address := Sub.Storage (Aligned + 1)'Address;
      Sub.Next := Aligned + Req_Size;
   end Allocate_From_Subpool;

   overriding
   procedure Deallocate_Subpool
     (Pool    : in out Telemetry_Arena_Pool;
      Subpool : in out System.Storage_Pools.Subpools.Subpool_Handle)
   is
      Sub : Arena_Subpool renames Arena_Subpool (Subpool.all);
   begin
      if Sub.In_Use then
         Sub.In_Use := False;
         Sub.Next := 0;
         if Pool.Active_Count > 0 then
            Pool.Active_Count := @ - 1;
         end if;
      end if;
   end Deallocate_Subpool;

   function Active_Subpool_Count (Pool : Telemetry_Arena_Pool) return Natural
   is (Pool.Active_Count);

   function Subpool_Bytes_Used
     (Subpool : not null System.Storage_Pools.Subpools.Subpool_Handle)
      return System.Storage_Elements.Storage_Count
   is (Arena_Subpool (Subpool.all).Next);

   function Is_Active (Guard : Scoped_Subpool) return Boolean
   is (Guard.Owns_Handle and then Guard.Current /= null);

   function Guard_Invariant (Guard : Scoped_Subpool) return Boolean
   is (Guard.Owns_Handle = (Guard.Current /= null));

   procedure Acquire (Guard : in out Scoped_Subpool; Pool : in out Telemetry_Arena_Pool'Class) is
   begin
      Guard.Current := Pool.Create_Subpool;
      Guard.Owns_Handle := True;
   end Acquire;

   function Handle
     (Guard : Scoped_Subpool) return not null System.Storage_Pools.Subpools.Subpool_Handle
   is (Guard.Current);

   procedure Reclaim_Internal (Guard : in out Scoped_Subpool) is
   begin
      if Guard.Owns_Handle and then Guard.Current /= null then
         --  SAFETY: Scoped_Subpool is the sole limited RAII owner of Current;
         --  reclaiming at scope exit prevents dangling subpool references and
         --  nulls Current idempotently.
         Ada.Unchecked_Deallocate_Subpool (Guard.Current);
         Guard.Owns_Handle := False;
      end if;
   end Reclaim_Internal;

   procedure Release (Guard : in out Scoped_Subpool) is
   begin
      Reclaim_Internal (Guard);
   end Release;

   overriding
   procedure Finalize (Guard : in out Scoped_Subpool) is
   begin
      Reclaim_Internal (Guard);
   end Finalize;

   function Empty_Ring return Voltage_Ring
   is (Head => 1, Count => 0, Items => [others => (Raw => 0)]);

   function Length (Ring : Voltage_Ring) return Natural
   is (Ring.Count);

   function Physical_Index (Ring : Voltage_Ring; Slot : Positive) return Ring_Index
   is (Ring_Index (((Ring.Head - 1 + Slot - 1) mod Ring_Capacity) + 1));

   procedure Push_Sample (Ring : in out Voltage_Ring; Item : Telemetry_Domain.Millivolts) is
      Write_Pos : Ring_Index;
   begin
      if Ring.Count < Ring_Capacity then
         Ring.Count := @ + 1;
         Write_Pos := Physical_Index (Ring, Ring.Count);
      else
         Write_Pos := Ring.Head;
         Ring.Head := (if Ring.Head = Ring_Capacity then 1 else Ring.Head + 1);
      end if;
      Ring.Items (Write_Pos) := Item;
   end Push_Sample;

   function Constant_Ref (Ring : aliased Voltage_Ring; Slot : Positive) return Const_Mv_Ref is
      Idx : constant Ring_Index := Physical_Index (Ring, Slot);
   begin
      return (Data => Ring.Items (Idx)'Access);
   end Constant_Ref;

   function Variable_Ref (Ring : aliased in out Voltage_Ring; Slot : Positive) return Var_Mv_Ref is
      Idx : constant Ring_Index := Physical_Index (Ring, Slot);
   begin
      return (Data => Ring.Items (Idx)'Access);
   end Variable_Ref;

   function Sum_Above_Threshold_Mv
     (Ring : Voltage_Ring; Min_Mv : Telemetry_Domain.Raw_Millivolt_Range) return Integer
   is
      Ordered : Ring_Storage := [others => (Raw => 0)];
   begin
      for Slot in 1 .. Ring.Count loop
         Ordered (Slot) := Ring.Items (Physical_Index (Ring, Slot));
      end loop;
      return
        [for Sample of Ordered (1 .. Ring.Count) when Sample.Raw >= Min_Mv => Sample.Raw]'
          Reduce ("+", 0);
   end Sum_Above_Threshold_Mv;

   function Peak_Above_Threshold_Mv
     (Ring : Voltage_Ring; Min_Mv : Telemetry_Domain.Raw_Millivolt_Range) return Integer
   is
      Ordered : Ring_Storage := [others => (Raw => 0)];
   begin
      for Slot in 1 .. Ring.Count loop
         Ordered (Slot) := Ring.Items (Physical_Index (Ring, Slot));
      end loop;
      return
        [for Sample of Ordered (1 .. Ring.Count) when Sample.Raw >= Min_Mv => Sample.Raw]'
          Reduce (Integer'Max, 0);
   end Peak_Above_Threshold_Mv;

end Telemetry_Arena;
