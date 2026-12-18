pragma Ada_2022;

package body Fsi_Watchdog_Mmio
   with SPARK_Mode => On
is

   procedure Pet_Hardware_Watchdog (Fault_Detected : out Boolean) is
      Snapshot : constant Watchdog_Status_Reg := Status_Reg;
   begin
      if not Snapshot.Enabled or else Snapshot.Timeout_Fault then
         Fault_Detected := True;
         return;
      end if;

      Command_Reg    := Watchdog_Pet_Token;
      Fault_Detected := False;
   end Pet_Hardware_Watchdog;

end Fsi_Watchdog_Mmio;
