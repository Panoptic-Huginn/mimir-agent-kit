pragma Ada_2022;

with Ada.Containers.Bounded_Indefinite_Holders;
with Ada.Containers.Bounded_Synchronized_Queues;
with Ada.Containers.Synchronized_Queue_Interfaces;
with Ada.Containers.Vectors;
with Interfaces;
with Interfaces.C;
with System.Atomic_Operations.Modular_Arithmetic;
with System.Storage_Elements;
with Telemetry_Domain;

package Telemetry_Dispatch is

   use type Telemetry_Domain.Channel_Number;

   --  Shallow tagged interface and synchronized interface composition
   --  with mandatory 'overriding' indicators (-gnatyO).
   type Packet_Sink_Interface is limited interface;

   procedure Accept_Packet
     (Sink : in out Packet_Sink_Interface; Packet : Telemetry_Domain.Calibrated_Packet)
   is abstract;

   function Accepted_Total (Sink : Packet_Sink_Interface) return Natural is abstract;

   type Health_Probe_Interface is limited interface;

   function Is_Healthy (Probe : Health_Probe_Interface) return Boolean is abstract;

   type Synchronized_Collector_Interface is
     synchronized interface and Packet_Sink_Interface and Health_Probe_Interface;

   protected type Protected_Collector is new Synchronized_Collector_Interface with

      overriding
      procedure Accept_Packet (Packet : Telemetry_Domain.Calibrated_Packet);

      overriding
      function Accepted_Total return Natural;

      overriding
      function Is_Healthy return Boolean;

      function Latest_Packet return Telemetry_Domain.Calibrated_Packet;

   private
      Total_Accepted : Natural := 0;
      Healthy_State  : Boolean := True;
      Last_Seen      : Telemetry_Domain.Calibrated_Packet := (others => <>);
   end Protected_Collector;

   type Memory_Packet_Sink is limited
     new Packet_Sink_Interface
     and Health_Probe_Interface with private;

   overriding
   procedure Accept_Packet
     (Sink : in out Memory_Packet_Sink; Packet : Telemetry_Domain.Calibrated_Packet);

   overriding
   function Accepted_Total (Sink : Memory_Packet_Sink) return Natural;

   overriding
   function Is_Healthy (Sink : Memory_Packet_Sink) return Boolean;

   function Last_Scaled_Mv (Sink : Memory_Packet_Sink) return Integer;

   procedure Dispatch_Polymorphic
     (Sink : in out Packet_Sink_Interface'Class; Packet : Telemetry_Domain.Calibrated_Packet);

   --  Bounded lock-safe producer/consumer queue (LRM A.18.29).
   package Packet_Queue_Interfaces is new
     Ada.Containers.Synchronized_Queue_Interfaces
       (Element_Type => Telemetry_Domain.Calibrated_Packet);

   package Bounded_Packet_Queues is new
     Ada.Containers.Bounded_Synchronized_Queues
       (Queue_Interfaces => Packet_Queue_Interfaces,
        Default_Capacity => 16);

   procedure Drain_Queue
     (Queue   : in out Bounded_Packet_Queues.Queue;
      Sink    : in out Packet_Sink_Interface'Class;
      Drained : out Natural);

   --  Ada 2022 zero-heap stack holder for indefinite String topics (LRM A.18.32).
   Max_Topic_Storage : constant System.Storage_Elements.Storage_Count := 64;

   package Topic_Holders is new
     Ada.Containers.Bounded_Indefinite_Holders
       (Element_Type                         => String,
        Max_Element_Size_In_Storage_Elements => Max_Topic_Storage);

   function Build_Topic_Holder
     (Channel : Telemetry_Domain.Active_Channel_Id) return Topic_Holders.Holder;

   --  Ada.Containers.Vectors populated via Ada 2022 '[]' container aggregate.
   package Channel_Vectors is new
     Ada.Containers.Vectors
       (Index_Type   => Positive,
        Element_Type => Telemetry_Domain.Active_Channel_Id);

   function Default_Poll_Schedule return Channel_Vectors.Vector;

   --  Lock-free modular sequence counter (LRM C.6.5).
   type Sequence_Mod is mod 2**64 with Atomic;

   type Atomic_Sequence_Counter is limited private;

   procedure Next_Sequence (Counter : in out Atomic_Sequence_Counter; Issued : out Sequence_Mod);

   function Peek_Sequence (Counter : Atomic_Sequence_Counter) return Sequence_Mod;

   function Is_Counter_Lock_Free (Counter : Atomic_Sequence_Counter) return Boolean;

   --  Bit-exact C23 ABI frame with explicit Size, Object_Size, Alignment,
   --  Interfaces.C.C_bool, and zero unintended bit padding holes (-gnatR2jms).
   type Telemetry_Severity_C is (Severity_Nominal, Severity_Warning, Severity_Critical)
   with Convention => C, Size => 32;

   for Telemetry_Severity_C use
     (Severity_Nominal => 0, Severity_Warning => 1, Severity_Critical => 2);

   type Telemetry_Frame_C is record
      Timestamp_Ns : Interfaces.Unsigned_64 := 0;
      Scaled_Mv    : Interfaces.Integer_32 := 0;
      Severity     : Telemetry_Severity_C := Severity_Nominal;
      Sequence_No  : Interfaces.Unsigned_32 := 0;
      Channel_Id   : Interfaces.Unsigned_16 := 1;
      Healthy_Flag : Interfaces.C.C_bool := Interfaces.C.C_bool (True);
      Valid_Flag   : Interfaces.C.C_bool := Interfaces.C.C_bool (True);
   end record
   with Convention => C, Size => 192, Object_Size => 192, Alignment => 8;

   for Telemetry_Frame_C use
     record
       Timestamp_Ns at 0 range 0 .. 63;
       Scaled_Mv at 8 range 0 .. 31;
       Severity at 12 range 0 .. 31;
       Sequence_No at 16 range 0 .. 31;
       Channel_Id at 20 range 0 .. 15;
       Healthy_Flag at 22 range 0 .. 7;
       Valid_Flag at 23 range 0 .. 7;
     end record;

   procedure Export_Frame_To_C
     (Channel_Id   : Interfaces.Unsigned_16;
      Raw_Mv       : Interfaces.Integer_32;
      Scaled_Mv    : Interfaces.Integer_32;
      Sequence_No  : Interfaces.Unsigned_32;
      Timestamp_Ns : Interfaces.Unsigned_64;
      Healthy_Flag : Interfaces.C.C_bool;
      Out_Frame    : out Telemetry_Frame_C)
   with Export => True, Convention => C, External_Name => "halos_telemetry_export_frame";

   function To_C_Frame
     (Packet       : Telemetry_Domain.Calibrated_Packet;
      Timestamp_Ns : Interfaces.Unsigned_64;
      Healthy      : Boolean) return Telemetry_Frame_C;

   --  Variadic C stdlib bridge (LRM B.3(60.11/5)): snprintf uses C_Variadic_3
   --  (3 fixed C arguments: buf, size, fmt) and sscanf uses C_Variadic_2
   --  (2 fixed C arguments: src, fmt).
   function Format_Wire_Line (Frame : Telemetry_Frame_C) return String;

   procedure Parse_Wire_Line
     (Wire_Text     : String;
      Channel_Out   : out Integer;
      Scaled_Mv_Out : out Integer;
      Parsed_Ok     : out Boolean);

private

   type Memory_Packet_Sink is limited new Packet_Sink_Interface and Health_Probe_Interface
   with record
      Count       : Natural := 0;
      Last_Scaled : Integer := 0;
      Nominal_Ok  : Boolean := True;
   end record;

   package Sequence_Atomics is new
     System.Atomic_Operations.Modular_Arithmetic (Atomic_Type => Sequence_Mod);

   type Atomic_Sequence_Counter is limited record
      Value : aliased Sequence_Mod := 0;
   end record;

end Telemetry_Dispatch;
