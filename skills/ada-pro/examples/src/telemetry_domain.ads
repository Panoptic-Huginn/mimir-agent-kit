pragma Ada_2022;

with Ada.Strings.Text_Buffers;

package Telemetry_Domain is

   --  Hardware bus channels; reserved diagnostic/loopback slots 0, 7, 13..15
   --  are excluded via Ada 2022 Static_Predicate (LRM 3.2.4).
   type Channel_Number is range 0 .. 15;

   subtype Active_Channel_Id is Channel_Number
   with Static_Predicate => Active_Channel_Id in 1 .. 6 | 8 .. 12;

   Min_Sensor_Mv : constant := -36_000;
   Max_Sensor_Mv : constant := 36_000;

   subtype Raw_Millivolt_Range is Integer range Min_Sensor_Mv .. Max_Sensor_Mv;

   --  Static expression functions (LRM 6.8) usable in both compile-time static
   --  contexts and zero-overhead runtime range guards.
   function Clamp_Millivolts_Raw (Reading : Integer) return Raw_Millivolt_Range
   is (if Reading < Min_Sensor_Mv
       then Min_Sensor_Mv
       elsif Reading > Max_Sensor_Mv
       then Max_Sensor_Mv
       else Reading)
   with Static;

   function Is_Nominal_Rail_Raw (Reading : Raw_Millivolt_Range) return Boolean
   is (Reading >= 4_500 and then Reading <= 28_000)
   with Static;

   Default_Rail_Raw : constant Raw_Millivolt_Range := Clamp_Millivolts_Raw (12_000);

   --  1-field record wrapper with Integer_Literal (LRM 4.2.1) and Put_Image
   --  (LRM 4.10) declared prior to the type's freeze point in the package spec.
   type Millivolts is record
      Raw : Raw_Millivolt_Range := Default_Rail_Raw;
   end record
   with Integer_Literal => From_Literal, Put_Image => Put_Millivolts_Image;

   function From_Literal (Value : String) return Millivolts;

   procedure Put_Millivolts_Image
     (Buffer : in out Ada.Strings.Text_Buffers.Root_Buffer_Type'Class; Item : Millivolts);

   type History_Slot is range 1 .. 4;
   type Sample_History is array (History_Slot) of Raw_Millivolt_Range;

   Min_Gain_Permille : constant := 500;
   Max_Gain_Permille : constant := 2_000;

   type Sensor_Packet is record
      Channel       : Active_Channel_Id := 1;
      Sequence_No   : Natural := 0;
      Voltage       : Millivolts := (Raw => Default_Rail_Raw);
      History_Mv    : Sample_History := [others => Default_Rail_Raw];
      Gain_Permille : Positive := 1_000;
   end record
   with Put_Image => Put_Packet_Image;

   procedure Put_Packet_Image
     (Buffer : in out Ada.Strings.Text_Buffers.Root_Buffer_Type'Class; Item : Sensor_Packet);

   --  Cross-field domain invariant enforced via Dynamic_Predicate (LRM 3.2.4).
   subtype Calibrated_Packet is Sensor_Packet
   with
     Dynamic_Predicate =>
       Calibrated_Packet.Gain_Permille in Min_Gain_Permille .. Max_Gain_Permille
       and then abs (Calibrated_Packet.Voltage.Raw - Calibrated_Packet.History_Mv (1))
                <= Max_Sensor_Mv;

   --  Ada 2022 declare expression (LRM 4.5.9) scaling millivolts by permille gain.
   function Scaled_Millivolts (Packet : Calibrated_Packet) return Integer
   is (declare
         Scaled_Numerator : constant Integer := Packet.Voltage.Raw * Packet.Gain_Permille;
       begin
         Scaled_Numerator / 1_000);

   --  Updates Sequence_No, Voltage, and History_Mv using target-name '@'
   --  (LRM 5.2.1) plus record and array 'with delta' aggregates (LRM 4.3.4).
   procedure Record_Sample
     (Packet : in out Calibrated_Packet; New_Voltage : Millivolts; Slot : History_Slot)
   with
     Post =>
       Packet.Sequence_No = Packet'Old.Sequence_No + 1
       and then Packet.Voltage = New_Voltage
       and then Packet.History_Mv (Slot) = New_Voltage.Raw;

   --  Hot-path discriminated Result variant record avoiding exceptions for
   --  expected sensor bus validation errors.
   type Parse_Error_Kind is (Err_Invalid_Channel, Err_Voltage_Out_Of_Range, Err_Gain_Out_Of_Range);

   type Parse_Result (Ok : Boolean := False) is record
      case Ok is
         when True =>
            Packet : Calibrated_Packet;

         when False =>
            Error     : Parse_Error_Kind := Err_Invalid_Channel;
            Raw_Value : Integer := 0;
      end case;
   end record;

   function Parse_Raw_Sample
     (Channel_Raw : Integer; Reading_Raw : Integer; Gain_Raw : Integer) return Parse_Result;

   --  Cold-path exact rational calibration summary using runtime Big_Reals
   --  (LRM A.5.7) with zero IEEE-754 rounding drift.
   type Packet_Batch is array (Positive range <>) of Calibrated_Packet;

   type Calibration_Summary is record
      Sample_Count     : Natural := 0;
      Rounded_Mean_Mv  : Integer := 0;
      Max_Abs_Drift_Mv : Natural := 0;
      Within_Tolerance : Boolean := False;
   end record;

   function Summarize_Calibration
     (Batch : Packet_Batch; Reference_Mv : Millivolts; Tolerance_Mv : Natural)
      return Calibration_Summary
   with Pre => Batch'Length > 0;

end Telemetry_Domain;
