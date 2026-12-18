pragma Ada_2022;

with Interfaces;              use Interfaces;
with System;
with System.Storage_Elements; use System.Storage_Elements;

package Fsi_Watchdog_Mmio
   with SPARK_Mode => On,
        Always_Terminates
is
   type UInt6  is mod 2**6  with Size => 6;
   type UInt24 is mod 2**24 with Size => 24;

   --  32-bit hardware status register layout (LRM 13.3, 13.5.3)
   type Watchdog_Status_Reg is record
      Enabled       : Boolean;
      Timeout_Fault : Boolean;
      Reserved      : UInt6;
      Counter_Ticks : UInt24;
   end record
      with Size        => 32,
           Object_Size => 32,
           Bit_Order   => System.Low_Order_First;

   for Watchdog_Status_Reg use record
      Enabled       at 0 range 0 .. 0;
      Timeout_Fault at 0 range 1 .. 1;
      Reserved      at 0 range 2 .. 7;
      Counter_Ticks at 0 range 8 .. 31;
   end record;

   Wdt_Base_Addr : constant Integer_Address := 16#4002_1000#;

   --  Dedicated 32-bit MMIO status register at 0x4002_1000; no software alias exists.
   pragma Warnings
     (GNATprove, Off,
      "address specification on ""Status_Reg"" is imprecisely supported*",
      Reason => "Dedicated MMIO register at 0x4002_1000 without software aliasing");
   Status_Reg : Watchdog_Status_Reg
      with Volatile,
           Full_Access_Only,
           Async_Writers    => True,
           Async_Readers    => False,
           Effective_Reads  => True,
           Effective_Writes => False,
           Import,
           Address          => To_Address (Wdt_Base_Addr);
   pragma Warnings
     (GNATprove, On,
      "address specification on ""Status_Reg"" is imprecisely supported*");

   --  Dedicated 32-bit MMIO command pet register at 0x4002_1004; no software alias exists.
   pragma Warnings
     (GNATprove, Off,
      "address specification on ""Command_Reg"" is imprecisely supported*",
      Reason => "Dedicated MMIO register at 0x4002_1004 without software aliasing");
   Command_Reg : Unsigned_32
      with Volatile,
           Full_Access_Only,
           Async_Writers    => False,
           Async_Readers    => True,
           Effective_Reads  => False,
           Effective_Writes => True,
           Import,
           Address          => To_Address (Wdt_Base_Addr + 4);
   pragma Warnings
     (GNATprove, On,
      "address specification on ""Command_Reg"" is imprecisely supported*");

   Watchdog_Pet_Token : constant Unsigned_32 := 16#5AFE_F00D#;

   procedure Pet_Hardware_Watchdog (Fault_Detected : out Boolean)
      with Global  => (In_Out => (Status_Reg, Command_Reg)),
           Depends => (Fault_Detected => Status_Reg,
                       Status_Reg     => Status_Reg,
                       Command_Reg    => (Command_Reg, Status_Reg));

end Fsi_Watchdog_Mmio;
