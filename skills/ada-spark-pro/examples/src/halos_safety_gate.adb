pragma Ada_2022;

package body Halos_Safety_Gate
   with SPARK_Mode => On
is

   procedure Latch_Estop (Env : in out Halos_Safety_Envelope)
      with Global => null,
           Post   =>
             Env =
               (Env'Old with delta
                  State       => State_Fault_Estop,
                  Fault_Count => Next_Fault_Count (Env'Old.Fault_Count))
   is
   begin
      Env := (@ with delta State => State_Fault_Estop);
      if Env.Fault_Count < Unsigned_32'Last then
         Env.Fault_Count := @ + 1;
      end if;
   end Latch_Estop;

   procedure Intercept_Joint_Cmd
     (Env             : in out Halos_Safety_Envelope;
      Cmd_In          :        Raw_Joint_Cmd_C;
      Now_Ns          :        Unsigned_64;
      Safe_Torque_Out :    out Safe_Torque_Array;
      Status          :    out Halos_Status)
   is
   begin
      Safe_Torque_Out := [others => 0.0];

      if Env.State /= State_Active then
         Status := Halos_Err_Not_Active;
         return;
      end if;

      if not Cmd_In.Arm_Enable'Valid then
         Latch_Estop (Env);
         Status := Halos_Err_Non_Finite_Input;
         return;
      end if;

      for I in Dof_Index loop
         if not Cmd_In.Desired_Torque_Nm (I)'Valid then
            Latch_Estop (Env);
            Status := Halos_Err_Non_Finite_Input;
            return;
         end if;

         pragma Loop_Invariant
           (for all K in Dof_Index'First .. I =>
              Cmd_In.Desired_Torque_Nm (K)'Valid);
      end loop;

      if not Boolean (Cmd_In.Arm_Enable) then
         Latch_Estop (Env);
         Status := Halos_Err_Not_Active;
         return;
      end if;

      if Now_Ns < Cmd_In.Timestamp_Ns
        or else (Now_Ns - Cmd_In.Timestamp_Ns) > Halos_Max_Cmd_Age_Ns
      then
         Latch_Estop (Env);
         Status := Halos_Err_Stale_Heartbeat;
         return;
      end if;

      for I in Dof_Index loop
         declare
            Req   : constant C_float             := Cmd_In.Desired_Torque_Nm (I);
            Limit : constant Non_Negative_Torque := Env.Max_Abs_Torque_Nm (I);
         begin
            if Req < -Limit or else Req > Limit then
               Latch_Estop (Env);
               Safe_Torque_Out := [others => 0.0];
               Status          := Halos_Err_Torque_Limit_Exceeded;
               return;
            end if;

            Safe_Torque_Out (I) := Req;
         end;

         pragma Loop_Invariant
           (Env = Env'Loop_Entry
            and then
            (for all K in Dof_Index'First .. I =>
               Safe_Torque_Out (K) = Cmd_In.Desired_Torque_Nm (K)
               and then Cmd_In.Desired_Torque_Nm (K) >= -Env.Max_Abs_Torque_Nm (K)
               and then Cmd_In.Desired_Torque_Nm (K) <= Env.Max_Abs_Torque_Nm (K)));
      end loop;

      Status := Halos_Ok;
   end Intercept_Joint_Cmd;

end Halos_Safety_Gate;
