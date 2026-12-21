pragma Ada_2022;

with Ada.Numerics.Big_Numbers.Big_Integers;
with Ada.Numerics.Big_Numbers.Big_Reals;
with Ada.Strings;
with Ada.Strings.Fixed;

package body Telemetry_Domain is

   function Trim_Int (Value : Integer) return String
   is (Ada.Strings.Fixed.Trim (Value'Image, Ada.Strings.Both));

   function From_Literal (Value : String) return Millivolts is
      Parsed : constant Integer := Integer'Value (Value);
   begin
      if Parsed not in Min_Sensor_Mv .. Max_Sensor_Mv then
         raise Constraint_Error with "Millivolts literal out of range";
      end if;
      return (Raw => Parsed);
   end From_Literal;

   procedure Put_Millivolts_Image
     (Buffer : in out Ada.Strings.Text_Buffers.Root_Buffer_Type'Class; Item : Millivolts) is
   begin
      Buffer.Put (Trim_Int (Item.Raw) & " mV");
   end Put_Millivolts_Image;

   procedure Put_Packet_Image
     (Buffer : in out Ada.Strings.Text_Buffers.Root_Buffer_Type'Class; Item : Sensor_Packet) is
   begin
      Buffer.Put
        ("Packet(ch="
         & Trim_Int (Integer (Item.Channel))
         & ", seq="
         & Trim_Int (Item.Sequence_No)
         & ", v=");
      Put_Millivolts_Image (Buffer, Item.Voltage);
      Buffer.Put (", gain=" & Trim_Int (Item.Gain_Permille) & ")");
   end Put_Packet_Image;

   procedure Record_Sample
     (Packet : in out Calibrated_Packet; New_Voltage : Millivolts; Slot : History_Slot)
   is
      Updated_History : constant Sample_History :=
        (Packet.History_Mv with delta Slot => New_Voltage.Raw);
   begin
      Packet.Sequence_No := @ + 1;
      Packet := (@ with delta Voltage => New_Voltage, History_Mv => Updated_History);
   end Record_Sample;

   function Parse_Raw_Sample
     (Channel_Raw : Integer; Reading_Raw : Integer; Gain_Raw : Integer) return Parse_Result is
   begin
      if Channel_Raw not in Integer (Channel_Number'First) .. Integer (Channel_Number'Last)
        or else Channel_Number (Channel_Raw) not in Active_Channel_Id
      then
         return (Ok => False, Error => Err_Invalid_Channel, Raw_Value => Channel_Raw);
      end if;

      if Reading_Raw not in Min_Sensor_Mv .. Max_Sensor_Mv then
         return (Ok => False, Error => Err_Voltage_Out_Of_Range, Raw_Value => Reading_Raw);
      end if;

      if Gain_Raw not in Min_Gain_Permille .. Max_Gain_Permille then
         return (Ok => False, Error => Err_Gain_Out_Of_Range, Raw_Value => Gain_Raw);
      end if;

      return
        (declare
           Valid_Ch : constant Active_Channel_Id := Channel_Number (Channel_Raw);
           Valid_Mv : constant Millivolts := (Raw => Reading_Raw);
         begin
           (Ok     => True,
            Packet =>
              (Channel       => Valid_Ch,
               Sequence_No   => 1,
               Voltage       => Valid_Mv,
               History_Mv    => [others => Reading_Raw],
               Gain_Permille => Gain_Raw)));
   end Parse_Raw_Sample;

   function Summarize_Calibration
     (Batch : Packet_Batch; Reference_Mv : Millivolts; Tolerance_Mv : Natural)
      return Calibration_Summary
   is
      use Ada.Numerics.Big_Numbers.Big_Integers;
      use Ada.Numerics.Big_Numbers.Big_Reals;

      Thousand     : constant Big_Real := To_Real (1_000);
      Ref_Real     : constant Big_Real := To_Real (Reference_Mv.Raw);
      Tol_Real     : constant Big_Real := To_Real (Tolerance_Mv);
      Count_Int    : constant Positive := Batch'Length;
      Sum_Exact    : Big_Real := To_Real (0);
      Sum_Scaled_I : Integer := 0;
      Max_Drift_I  : Natural := 0;
   begin
      for Packet of Batch loop
         declare
            Sample_Exact : constant Big_Real :=
              To_Real (Packet.Voltage.Raw * Packet.Gain_Permille) / Thousand;
            Scaled_Int   : constant Integer := Scaled_Millivolts (Packet);
            Sample_Drift : constant Natural := abs (Scaled_Int - Reference_Mv.Raw);
         begin
            Sum_Exact := @ + Sample_Exact;
            Sum_Scaled_I := @ + Scaled_Int;
            if Sample_Drift > Max_Drift_I then
               Max_Drift_I := Sample_Drift;
            end if;
         end;
      end loop;

      declare
         Mean_Exact : constant Big_Real := Sum_Exact / To_Real (Count_Int);
         Mean_Drift : constant Big_Real := abs (Mean_Exact - Ref_Real);
         Within_Ok  : constant Boolean :=
           Mean_Drift <= Tol_Real
           and then To_Big_Integer (Max_Drift_I) <= To_Big_Integer (Tolerance_Mv);
      begin
         return
           (Sample_Count     => Count_Int,
            Rounded_Mean_Mv  => Sum_Scaled_I / Count_Int,
            Max_Abs_Drift_Mv => Max_Drift_I,
            Within_Tolerance => Within_Ok);
      end;
   end Summarize_Calibration;

end Telemetry_Domain;
