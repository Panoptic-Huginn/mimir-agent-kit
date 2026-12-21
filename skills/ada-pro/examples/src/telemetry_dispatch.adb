pragma Ada_2022;

with Ada.Containers;
with Ada.Strings;
with Ada.Strings.Fixed;
with System;

package body Telemetry_Dispatch is

   use type Ada.Containers.Count_Type;
   use type Interfaces.C.int;

   protected body Protected_Collector is

      procedure Accept_Packet (Packet : Telemetry_Domain.Calibrated_Packet) is
      begin
         Total_Accepted := @ + 1;
         Last_Seen := Packet;
         Healthy_State := Telemetry_Domain.Is_Nominal_Rail_Raw (Packet.Voltage.Raw);
      end Accept_Packet;

      function Accepted_Total return Natural
      is (Total_Accepted);

      function Is_Healthy return Boolean
      is (Healthy_State);

      function Latest_Packet return Telemetry_Domain.Calibrated_Packet
      is (Last_Seen);

   end Protected_Collector;

   overriding
   procedure Accept_Packet
     (Sink : in out Memory_Packet_Sink; Packet : Telemetry_Domain.Calibrated_Packet) is
   begin
      Sink.Count := @ + 1;
      Sink.Last_Scaled := Telemetry_Domain.Scaled_Millivolts (Packet);
      Sink.Nominal_Ok := Telemetry_Domain.Is_Nominal_Rail_Raw (Packet.Voltage.Raw);
   end Accept_Packet;

   overriding
   function Accepted_Total (Sink : Memory_Packet_Sink) return Natural
   is (Sink.Count);

   overriding
   function Is_Healthy (Sink : Memory_Packet_Sink) return Boolean
   is (Sink.Nominal_Ok);

   function Last_Scaled_Mv (Sink : Memory_Packet_Sink) return Integer
   is (Sink.Last_Scaled);

   procedure Dispatch_Polymorphic
     (Sink : in out Packet_Sink_Interface'Class; Packet : Telemetry_Domain.Calibrated_Packet) is
   begin
      Sink.Accept_Packet (Packet);
   end Dispatch_Polymorphic;

   procedure Drain_Queue
     (Queue   : in out Bounded_Packet_Queues.Queue;
      Sink    : in out Packet_Sink_Interface'Class;
      Drained : out Natural)
   is
      Next_Item : Telemetry_Domain.Calibrated_Packet;
   begin
      Drained := 0;
      while Queue.Current_Use > 0 loop
         Queue.Dequeue (Next_Item);
         Sink.Accept_Packet (Next_Item);
         Drained := @ + 1;
      end loop;
   end Drain_Queue;

   function Build_Topic_Holder
     (Channel : Telemetry_Domain.Active_Channel_Id) return Topic_Holders.Holder
   is
      Trimmed : constant String :=
        Ada.Strings.Fixed.Trim (Integer (Channel)'Image, Ada.Strings.Both);
   begin
      return Topic_Holders.To_Holder ("halos/telemetry/ch" & Trimmed & "/mv");
   end Build_Topic_Holder;

   function Default_Poll_Schedule return Channel_Vectors.Vector
   is ([1, 2, 4, 8]);

   procedure Next_Sequence (Counter : in out Atomic_Sequence_Counter; Issued : out Sequence_Mod) is
      Previous : constant Sequence_Mod := Sequence_Atomics.Atomic_Fetch_And_Add (Counter.Value, 1);
   begin
      Issued := Previous + 1;
   end Next_Sequence;

   function Peek_Sequence (Counter : Atomic_Sequence_Counter) return Sequence_Mod
   is (Counter.Value);

   function Is_Counter_Lock_Free (Counter : Atomic_Sequence_Counter) return Boolean
   is (Sequence_Atomics.Is_Lock_Free (Counter.Value));

   procedure Export_Frame_To_C
     (Channel_Id   : Interfaces.Unsigned_16;
      Raw_Mv       : Interfaces.Integer_32;
      Scaled_Mv    : Interfaces.Integer_32;
      Sequence_No  : Interfaces.Unsigned_32;
      Timestamp_Ns : Interfaces.Unsigned_64;
      Healthy_Flag : Interfaces.C.C_bool;
      Out_Frame    : out Telemetry_Frame_C)
   is
      use type Interfaces.Integer_32;
      Clamped : constant Telemetry_Domain.Raw_Millivolt_Range :=
        Telemetry_Domain.Clamp_Millivolts_Raw (Integer (Raw_Mv));
      Sev     : constant Telemetry_Severity_C :=
        (if Raw_Mv = Interfaces.Integer_32 (Clamped)
           and then Telemetry_Domain.Is_Nominal_Rail_Raw (Clamped)
         then Severity_Nominal
         elsif Raw_Mv >= 0
         then Severity_Warning
         else Severity_Critical);
   begin
      Out_Frame :=
        (Timestamp_Ns => Timestamp_Ns,
         Scaled_Mv    => Scaled_Mv,
         Severity     => Sev,
         Sequence_No  => Sequence_No,
         Channel_Id   => Channel_Id,
         Healthy_Flag => Healthy_Flag,
         Valid_Flag   => Interfaces.C.C_bool (True));
   end Export_Frame_To_C;

   function To_C_Frame
     (Packet       : Telemetry_Domain.Calibrated_Packet;
      Timestamp_Ns : Interfaces.Unsigned_64;
      Healthy      : Boolean) return Telemetry_Frame_C
   is
      Result : Telemetry_Frame_C;
   begin
      Export_Frame_To_C
        (Channel_Id   => Interfaces.Unsigned_16 (Packet.Channel),
         Raw_Mv       => Interfaces.Integer_32 (Packet.Voltage.Raw),
         Scaled_Mv    => Interfaces.Integer_32 (Telemetry_Domain.Scaled_Millivolts (Packet)),
         Sequence_No  => Interfaces.Unsigned_32 (Packet.Sequence_No),
         Timestamp_Ns => Timestamp_Ns,
         Healthy_Flag => Interfaces.C.C_bool (Healthy),
         Out_Frame    => Result);
      return Result;
   end To_C_Frame;

   function C_Snprintf
     (Buf        : System.Address;
      Buf_Length : Interfaces.C.size_t;
      Format     : Interfaces.C.char_array;
      Channel    : Interfaces.C.int;
      Scaled_Mv  : Interfaces.C.int) return Interfaces.C.int
   with Import => True, Convention => C_Variadic_3, External_Name => "snprintf";

   function C_Sscanf
     (Source    : Interfaces.C.char_array;
      Format    : Interfaces.C.char_array;
      Channel   : access Interfaces.C.int;
      Scaled_Mv : access Interfaces.C.int) return Interfaces.C.int
   with Import => True, Convention => C_Variadic_2, External_Name => "sscanf";

   Wire_Format_Pattern : constant Interfaces.C.char_array := Interfaces.C.To_C ("CH=%d MV=%d");

   function Format_Wire_Line (Frame : Telemetry_Frame_C) return String is
      use Interfaces.C;
      Buffer  : aliased char_array (0 .. 63) := [others => nul];
      Written : constant int :=
        C_Snprintf
          (Buf        => Buffer'Address,
           Buf_Length => Buffer'Length,
           Format     => Wire_Format_Pattern,
           Channel    => int (Frame.Channel_Id),
           Scaled_Mv  => int (Frame.Scaled_Mv));
   begin
      if Written <= 0 or else size_t (Written) >= Buffer'Length then
         return "";
      end if;
      return To_Ada (Buffer, Trim_Nul => True);
   end Format_Wire_Line;

   procedure Parse_Wire_Line
     (Wire_Text     : String;
      Channel_Out   : out Integer;
      Scaled_Mv_Out : out Integer;
      Parsed_Ok     : out Boolean)
   is
      C_Input : constant Interfaces.C.char_array := Interfaces.C.To_C (Wire_Text);
      Raw_Ch  : aliased Interfaces.C.int := 0;
      Raw_Mv  : aliased Interfaces.C.int := 0;
      Matched : constant Interfaces.C.int :=
        C_Sscanf
          (Source    => C_Input,
           Format    => Wire_Format_Pattern,
           Channel   => Raw_Ch'Access,
           Scaled_Mv => Raw_Mv'Access);
   begin
      if Matched = 2 then
         Channel_Out := Integer (Raw_Ch);
         Scaled_Mv_Out := Integer (Raw_Mv);
         Parsed_Ok := True;
      else
         Channel_Out := 0;
         Scaled_Mv_Out := 0;
         Parsed_Ok := False;
      end if;
   end Parse_Wire_Line;

end Telemetry_Dispatch;
