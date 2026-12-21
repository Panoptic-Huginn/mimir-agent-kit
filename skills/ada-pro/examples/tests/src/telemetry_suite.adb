pragma Ada_2022;

with Ada.Command_Line;
with Ada.Real_Time;
with Ada.Unchecked_Deallocation;
with AUnit;
with AUnit.Assertions;
with AUnit.Reporter.Text;
with AUnit.Run;
with AUnit.Simple_Test_Cases;
with AUnit.Test_Suites;
with GNAT.Debug_Pools;
with Interfaces;
with System;
with System.Storage_Elements;
with Telemetry_Arena;
with Telemetry_Dispatch;
with Telemetry_Domain;

procedure Telemetry_Suite is

   use AUnit.Assertions;
   use type AUnit.Status;
   use type GNAT.Debug_Pools.Byte_Count;
   use type Interfaces.Integer_32;
   use type Interfaces.Unsigned_16;
   use type Interfaces.Unsigned_32;
   use type System.Storage_Elements.Storage_Count;
   use type Telemetry_Dispatch.Sequence_Mod;
   use type Telemetry_Dispatch.Telemetry_Severity_C;
   use type Telemetry_Domain.Channel_Number;
   use type Telemetry_Domain.Millivolts;
   use type Telemetry_Domain.Parse_Error_Kind;

   package Cases is

      type Domain_Test_Case is new AUnit.Simple_Test_Cases.Test_Case with null record;

      overriding
      function Name (Test : Domain_Test_Case) return AUnit.Message_String;

      overriding
      procedure Run_Test (Test : in out Domain_Test_Case);

      type Arena_Test_Case is new AUnit.Simple_Test_Cases.Test_Case with null record;

      overriding
      function Name (Test : Arena_Test_Case) return AUnit.Message_String;

      overriding
      procedure Run_Test (Test : in out Arena_Test_Case);

      type Dispatch_Test_Case is new AUnit.Simple_Test_Cases.Test_Case with null record;

      overriding
      function Name (Test : Dispatch_Test_Case) return AUnit.Message_String;

      overriding
      procedure Run_Test (Test : in out Dispatch_Test_Case);

      type Memory_And_Latency_Test_Case is new AUnit.Simple_Test_Cases.Test_Case with null record;

      overriding
      function Name (Test : Memory_And_Latency_Test_Case) return AUnit.Message_String;

      overriding
      procedure Run_Test (Test : in out Memory_And_Latency_Test_Case);

   end Cases;

   Test_Arena : Telemetry_Arena.Telemetry_Arena_Pool;

   type Arena_Packet_Access is access Telemetry_Domain.Calibrated_Packet;
   for Arena_Packet_Access'Storage_Pool use Test_Arena;

   Checked_Pool : GNAT.Debug_Pools.Debug_Pool;

   type Checked_Packet_Access is access Telemetry_Domain.Calibrated_Packet;
   for Checked_Packet_Access'Storage_Pool use Checked_Pool;

   --  SAFETY: Checked_Packet_Access is bound to GNAT.Debug_Pools.Debug_Pool,
   --  which deterministic tests audit for zero leaks and double-free traps.
   procedure Free_Checked_Packet is new
     Ada.Unchecked_Deallocation
       (Object => Telemetry_Domain.Calibrated_Packet,
        Name   => Checked_Packet_Access);

   package body Cases is

      overriding
      function Name (Test : Domain_Test_Case) return AUnit.Message_String is
         pragma Unreferenced (Test);
      begin
         return AUnit.Format ("Telemetry_Domain ISO Ada 2022 features");
      end Name;

      overriding
      procedure Run_Test (Test : in out Domain_Test_Case) is
         pragma Unreferenced (Test);
         Nominal_Mv : constant Telemetry_Domain.Millivolts := 12_500;
         Raw_Surge  : Integer := 99_000;
         Bad_Ch     : constant Telemetry_Domain.Parse_Result :=
           Telemetry_Domain.Parse_Raw_Sample (7, 12_000, 1_000);
         Good_Res   : constant Telemetry_Domain.Parse_Result :=
           Telemetry_Domain.Parse_Raw_Sample (4, 12_000, 1_050);
         Pkt        : Telemetry_Domain.Calibrated_Packet;
      begin
         Raw_Surge := @ + 1;
         Assert (Nominal_Mv.Raw = 12_500, "Integer_Literal Millivolts conversion");
         Assert (Nominal_Mv'Image = "12500 mV", "Put_Image on Millivolts");
         Assert
           (Telemetry_Domain.Clamp_Millivolts_Raw (Raw_Surge) = Telemetry_Domain.Max_Sensor_Mv,
            "Static clamp upper bound");
         Assert
           (Telemetry_Domain.Is_Nominal_Rail_Raw (Nominal_Mv.Raw), "Static nominal band check");

         Assert (not Bad_Ch.Ok, "Loopback channel 7 rejected by Static_Predicate");
         Assert
           (Bad_Ch.Error = Telemetry_Domain.Err_Invalid_Channel, "Expected Err_Invalid_Channel");

         Assert (Good_Res.Ok, "Valid frame accepted into Parse_Result");
         Pkt := Good_Res.Packet;
         Assert
           (Telemetry_Domain.Scaled_Millivolts (Pkt) = 12_600,
            "Declare expression permille scaling");

         Telemetry_Domain.Record_Sample (Pkt, 15_000, 2);
         Assert (Pkt.Sequence_No = 2, "Target-name '@' sequence increment");
         Assert (Pkt.Voltage = 15_000, "Record 'with delta' voltage update");
         Assert (Pkt.History_Mv (2) = 15_000, "Array 'with delta' slot update");
         Assert (Pkt'Image'Length > 10, "Put_Image on Sensor_Packet");

         declare
            P1      : constant Telemetry_Domain.Calibrated_Packet :=
              Telemetry_Domain.Parse_Raw_Sample (1, 12_000, 1_000).Packet;
            P2      : constant Telemetry_Domain.Calibrated_Packet :=
              Telemetry_Domain.Parse_Raw_Sample (2, 12_200, 1_000).Packet;
            Summary : constant Telemetry_Domain.Calibration_Summary :=
              Telemetry_Domain.Summarize_Calibration ([P1, P2], 12_100, 150);
         begin
            Assert (Summary.Sample_Count = 2, "Big_Real batch count");
            Assert (Summary.Rounded_Mean_Mv = 12_100, "Big_Real exact mean");
            Assert (Summary.Within_Tolerance, "Big_Real tolerance check");
         end;
      end Run_Test;

      overriding
      function Name (Test : Arena_Test_Case) return AUnit.Message_String is
         pragma Unreferenced (Test);
      begin
         return AUnit.Format ("Telemetry_Arena Subpools RAII and 'Reduce ring");
      end Name;

      overriding
      procedure Run_Test (Test : in out Arena_Test_Case) is
         pragma Unreferenced (Test);
         Ring : aliased Telemetry_Arena.Voltage_Ring := [3_300, 5_000, 12_000, 24_000];
      begin
         Assert
           (Telemetry_Arena.Active_Subpool_Count (Test_Arena) = 0,
            "Arena starts with zero active subpools");

         declare
            Guard : Telemetry_Arena.Scoped_Subpool;
            Base  : constant Telemetry_Domain.Calibrated_Packet :=
              Telemetry_Domain.Parse_Raw_Sample (3, 9_000, 1_000).Packet;
            Node  : Arena_Packet_Access := null;
         begin
            Assert (not Guard.Is_Active, "Default_Initial_Condition inactive");
            Guard.Acquire (Test_Arena);
            Assert (Guard.Is_Active, "Scoped_Subpool active after Acquire");
            Assert
              (Telemetry_Arena.Active_Subpool_Count (Test_Arena) = 1,
               "One active subpool tracked in pool");

            Node := new (Guard.Handle) Telemetry_Domain.Calibrated_Packet'(Base);
            Assert (Node.Voltage = 9_000, "Subpool-allocated packet readable");
            Assert
              (Telemetry_Arena.Subpool_Bytes_Used (Guard.Handle) > 0,
               "Bump offset advanced in subpool");
         end;

         Assert
           (Telemetry_Arena.Active_Subpool_Count (Test_Arena) = 0,
            "Limited_Controlled Finalize deterministically reclaimed subpool");

         Assert (Ring.Length = 4, "Custom Aggregate '[]' populated 4 ring items");
         Assert (Ring (2) = 5_000, "Constant_Indexing reads slot 2");
         Ring (2) := 6_000;
         Assert (Ring (2) = 6_000, "Variable_Indexing mutates slot 2 in place");

         Assert
           (Ring.Sum_Above_Threshold_Mv (5_000) = 42_000,
            "Filtered 'Reduce sum >= 5000 mV (6000 + 12000 + 24000)");
         Assert (Ring.Peak_Above_Threshold_Mv (5_000) = 24_000, "Filtered 'Reduce max >= 5000 mV");
      end Run_Test;

      overriding
      function Name (Test : Dispatch_Test_Case) return AUnit.Message_String is
         pragma Unreferenced (Test);
      begin
         return AUnit.Format ("Telemetry_Dispatch queues, atomics, and C23 FFI");
      end Name;

      overriding
      procedure Run_Test (Test : in out Dispatch_Test_Case) is
         pragma Unreferenced (Test);
         Queue     :
           Telemetry_Dispatch.Bounded_Packet_Queues.Queue
             (Capacity => 8, Ceiling => System.Default_Priority);
         Mem_Sink  : Telemetry_Dispatch.Memory_Packet_Sink;
         Prot_Sink : Telemetry_Dispatch.Protected_Collector;
         Counter   : Telemetry_Dispatch.Atomic_Sequence_Counter;
         Seq_A     : Telemetry_Dispatch.Sequence_Mod := 0;
         Seq_B     : Telemetry_Dispatch.Sequence_Mod := 0;
         Drained   : Natural := 0;
         Pkt_A     : constant Telemetry_Domain.Calibrated_Packet :=
           Telemetry_Domain.Parse_Raw_Sample (5, 12_000, 1_000).Packet;
         Pkt_B     : constant Telemetry_Domain.Calibrated_Packet :=
           Telemetry_Domain.Parse_Raw_Sample (6, 24_000, 1_000).Packet;
         Topic     : constant Telemetry_Dispatch.Topic_Holders.Holder :=
           Telemetry_Dispatch.Build_Topic_Holder (5);
         Schedule  : constant Telemetry_Dispatch.Channel_Vectors.Vector :=
           Telemetry_Dispatch.Default_Poll_Schedule;
         Frame_C   : Telemetry_Dispatch.Telemetry_Frame_C;
         Parsed_Ch : Integer := 0;
         Parsed_Mv : Integer := 0;
         Parsed_Ok : Boolean := False;
      begin
         Queue.Enqueue (Pkt_A);
         Queue.Enqueue (Pkt_B);
         Telemetry_Dispatch.Drain_Queue (Queue, Mem_Sink, Drained);
         Assert (Drained = 2, "Drained 2 packets from Bounded_Synchronized_Queue");
         Assert (Mem_Sink.Accepted_Total = 2, "Polymorphic sink accepted 2 packets");
         Assert (Mem_Sink.Is_Healthy, "Memory_Packet_Sink reports nominal health");
         Assert (Mem_Sink.Last_Scaled_Mv = 24_000, "Last scaled voltage recorded");

         Prot_Sink.Accept_Packet (Pkt_A);
         Assert (Prot_Sink.Accepted_Total = 1, "Protected_Collector count = 1");
         Assert (Prot_Sink.Is_Healthy, "Protected_Collector nominal health");
         Assert (Prot_Sink.Latest_Packet.Channel = 5, "Protected_Collector packet");

         Assert
           (Topic.Element = "halos/telemetry/ch5/mv",
            "Bounded_Indefinite_Holders zero-heap string topic");
         Assert (Natural (Schedule.Length) = 4, "Vectors '[]' aggregate length = 4");
         Assert (Schedule (4) = 8, "Vectors '[]' fourth channel = 8");

         Telemetry_Dispatch.Next_Sequence (Counter, Seq_A);
         Telemetry_Dispatch.Next_Sequence (Counter, Seq_B);
         Assert (Seq_A = 1 and then Seq_B = 2, "Atomic modular sequence monotonic");
         Assert
           (Telemetry_Dispatch.Peek_Sequence (Counter) = 2, "Atomic peek matches issued count");
         Assert
           (Telemetry_Dispatch.Is_Counter_Lock_Free (Counter),
            "64-bit modular atomic is lock-free");

         Assert
           (Telemetry_Dispatch.Telemetry_Frame_C'Size = 192,
            "C23 Telemetry_Frame_C bit-exact 24-byte layout");
         Frame_C := Telemetry_Dispatch.To_C_Frame (Pkt_A, 99_000, True);
         Assert (Frame_C.Channel_Id = 5, "Exported C frame channel_id");
         Assert (Frame_C.Scaled_Mv = 12_000, "Exported C frame scaled_mv");
         Assert (Frame_C.Sequence_No = 1, "Exported C frame sequence_no");
         Assert (Frame_C.Severity = Telemetry_Dispatch.Severity_Nominal, "C enum representation");
         Assert (Boolean (Frame_C.Healthy_Flag), "C_bool Healthy_Flag");
         Assert (Boolean (Frame_C.Valid_Flag), "C_bool Valid_Flag");

         Assert
           (Telemetry_Dispatch.Format_Wire_Line (Frame_C) = "CH=5 MV=12000",
            "C_Variadic_3 snprintf formatting");
         Telemetry_Dispatch.Parse_Wire_Line
           (Telemetry_Dispatch.Format_Wire_Line (Frame_C), Parsed_Ch, Parsed_Mv, Parsed_Ok);
         Assert (Parsed_Ok, "C_Variadic_2 sscanf matched 2 fields");
         Assert
           (Parsed_Ch = 5 and then Parsed_Mv = 12_000, "C_Variadic_2 sscanf round-trip values");
      end Run_Test;

      overriding
      function Name (Test : Memory_And_Latency_Test_Case) return AUnit.Message_String is
         pragma Unreferenced (Test);
      begin
         return AUnit.Format ("GNAT.Debug_Pools zero-leak and Real_Time latency");
      end Name;

      overriding
      procedure Run_Test (Test : in out Memory_And_Latency_Test_Case) is
         pragma Unreferenced (Test);
         use type Ada.Real_Time.Time;

         Sample : constant Telemetry_Domain.Calibrated_Packet :=
           Telemetry_Domain.Parse_Raw_Sample (2, 12_000, 1_000).Packet;
         Ptr    : Checked_Packet_Access := null;
         Start  : Ada.Real_Time.Time;
         Stop   : Ada.Real_Time.Time;
         Frame  : Telemetry_Dispatch.Telemetry_Frame_C;
      begin
         for Iter in 1 .. 16 loop
            Ptr := new Telemetry_Domain.Calibrated_Packet'(Sample);
            Telemetry_Domain.Record_Sample
              (Ptr.all, Telemetry_Domain.Millivolts'(Raw => 12_000 + Iter), 1);
            Free_Checked_Packet (Ptr);
            Assert (Ptr = null, "Pointer nulled by Free_Checked_Packet");
         end loop;

         Assert
           (GNAT.Debug_Pools.High_Water_Mark (Checked_Pool) > 0,
            "GNAT.Debug_Pools tracked allocations");
         Assert
           (GNAT.Debug_Pools.Current_Water_Mark (Checked_Pool) = 0,
            "GNAT.Debug_Pools verified zero leaked bytes");

         Start := Ada.Real_Time.Clock;
         for Iter in 1 .. 500 loop
            declare
               Res : constant Telemetry_Domain.Parse_Result :=
                 Telemetry_Domain.Parse_Raw_Sample (1, 10_000 + Iter, 1_000);
            begin
               Assert (Res.Ok, "Hot-path iteration parse succeeded");
               Frame :=
                 Telemetry_Dispatch.To_C_Frame (Res.Packet, Interfaces.Unsigned_64 (Iter), True);
               Assert (Boolean (Frame.Valid_Flag), "Exported C frame valid");
            end;
         end loop;
         Stop := Ada.Real_Time.Clock;

         declare
            Elapsed_Sec : constant Duration := Ada.Real_Time.To_Duration (Stop - Start);
         begin
            Assert
              (Elapsed_Sec >= 0.0 and then Elapsed_Sec < 5.0,
               "Monotonic Ada.Real_Time.Clock hot-path smoke bound (< 5.0 s)");
         end;
      end Run_Test;

   end Cases;

   Domain_Case   : aliased Cases.Domain_Test_Case;
   Arena_Case    : aliased Cases.Arena_Test_Case;
   Dispatch_Case : aliased Cases.Dispatch_Test_Case;
   Memory_Case   : aliased Cases.Memory_And_Latency_Test_Case;

   function Build_Suite return AUnit.Test_Suites.Access_Test_Suite is
      Result : constant AUnit.Test_Suites.Access_Test_Suite := AUnit.Test_Suites.New_Suite;
   begin
      Result.Add_Test (Domain_Case'Access);
      Result.Add_Test (Arena_Case'Access);
      Result.Add_Test (Dispatch_Case'Access);
      Result.Add_Test (Memory_Case'Access);
      return Result;
   end Build_Suite;

   function Run_All is new AUnit.Run.Test_Runner_With_Status (Build_Suite);

   Reporter : AUnit.Reporter.Text.Text_Reporter;
   Outcome  : AUnit.Status;
begin
   Reporter.Set_Use_ANSI_Colors (False);
   Outcome := Run_All (Reporter);
   if Outcome /= AUnit.Success then
      Ada.Command_Line.Set_Exit_Status (Ada.Command_Line.Failure);
   end if;
end Telemetry_Suite;
