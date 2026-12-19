pragma Ada_2022;

with Interfaces;   use Interfaces;
with Interfaces.C; use Interfaces.C;

package Halos_Safety_Gate
   with SPARK_Mode => On,
        Always_Terminates
is
   Halos_Dof_Count      : constant := 6;
   Halos_Max_Cmd_Age_Ns : constant Unsigned_64 := 5_000_000; --  5 ms watchdog

   type Dof_Index is range 0 .. Halos_Dof_Count - 1;

   --  Constrained finite domain subtypes (statically exclude IEEE-754 NaN and +/-Inf)
   Max_Hardware_Torque_Nm : constant := 500.0;
   subtype Safe_Torque_Scalar is
      C_float range -Max_Hardware_Torque_Nm .. Max_Hardware_Torque_Nm;
   subtype Non_Negative_Torque is
      C_float range 0.0 .. Max_Hardware_Torque_Nm;

   type Safe_Torque_Array is array (Dof_Index) of Safe_Torque_Scalar
      with Convention => C;

   type Torque_Limit_Array is array (Dof_Index) of Non_Negative_Torque
      with Convention => C;

   --  Unconstrained C23 boundary command types validated via Potentially_Invalid + 'Valid
   type Raw_Torque_Array_C is array (Dof_Index) of C_float
      with Convention => C;

   type Raw_Joint_Cmd_C is record
      Timestamp_Ns      : Unsigned_64;
      Desired_Torque_Nm : Raw_Torque_Array_C;
      Arm_Enable        : C_bool;
   end record
      with Convention => C;

   type Halos_Status is
     (Halos_Ok,
      Halos_Err_Not_Active,
      Halos_Err_Stale_Heartbeat,
      Halos_Err_Non_Finite_Input,
      Halos_Err_Torque_Limit_Exceeded)
      with Convention => C,
           Size       => 32;

   for Halos_Status use
     (Halos_Ok                        => 0,
      Halos_Err_Not_Active            => 1,
      Halos_Err_Stale_Heartbeat       => 2,
      Halos_Err_Non_Finite_Input      => 3,
      Halos_Err_Torque_Limit_Exceeded => 4);

   pragma Warnings (Off, "the size of enums in C is implementation-defined");
   type Halos_Safety_State is
     (State_Init,
      State_Active,
      State_Fault_Estop)
      with Convention => C,
           Size       => 8;
   pragma Warnings (On, "the size of enums in C is implementation-defined");

   for Halos_Safety_State use
     (State_Init        => 0,
      State_Active      => 1,
      State_Fault_Estop => 2);

   type Halos_Safety_Envelope is record
      Max_Abs_Torque_Nm : Torque_Limit_Array;
      State             : Halos_Safety_State;
      Fault_Count       : Unsigned_32;
   end record
      with Convention => C;

   --  Ghost domain predicates for Gold-level functional contracts
   function Is_Zero_Torque (Torques : Safe_Torque_Array) return Boolean is
     (for all I in Dof_Index => Torques (I) = 0.0)
      with Ghost;

   function Heartbeat_Is_Fresh
     (Cmd_Time_Ns : Unsigned_64;
      Now_Ns      : Unsigned_64) return Boolean
   is
     (declare
        Is_Ordered : constant Boolean := Now_Ns >= Cmd_Time_Ns;
      begin
        Is_Ordered and then (Now_Ns - Cmd_Time_Ns) <= Halos_Max_Cmd_Age_Ns)
      with Ghost;

   function Raw_Torques_Within_Envelope
     (Desired : Raw_Torque_Array_C;
      Limits  : Torque_Limit_Array) return Boolean
   is
     (for all I in Dof_Index =>
        Desired (I) >= -Limits (I) and then Desired (I) <= Limits (I))
      with Ghost;

   function Matches_Requested_Torques
     (Actual  : Safe_Torque_Array;
      Desired : Raw_Torque_Array_C) return Boolean
   is
     (for all I in Dof_Index => Actual (I) = Desired (I))
      with Ghost;

   function Next_Fault_Count (Count : Unsigned_32) return Unsigned_32 is
     (if Count < Unsigned_32'Last then Count + 1 else Count)
      with Ghost;

   --  Gold-proved C23 boundary safety command interceptor; Cmd_In is validated
   --  with 'Valid / 'Valid_Scalars before finite float range comparison.
   procedure Intercept_Joint_Cmd
     (Env             : in out Halos_Safety_Envelope;
      Cmd_In          :        Raw_Joint_Cmd_C;
      Now_Ns          :        Unsigned_64;
      Safe_Torque_Out :    out Safe_Torque_Array;
      Status          :    out Halos_Status)
      with Export              => True,
           Convention          => C,
           External_Name       => "halos_spark_intercept_joint_cmd",
           Potentially_Invalid => Cmd_In,
           Global              => null,
           Always_Terminates,
           Contract_Cases      =>
             (Env.State /= State_Active =>
                Status = Halos_Err_Not_Active
                and then Env = Env'Old
                and then Is_Zero_Torque (Safe_Torque_Out),

              Env.State = State_Active
              and then not Cmd_In'Valid_Scalars =>
                Status = Halos_Err_Non_Finite_Input
                and then Env =
                  (Env'Old with delta
                     State       => State_Fault_Estop,
                     Fault_Count => Next_Fault_Count (Env'Old.Fault_Count))
                and then Is_Zero_Torque (Safe_Torque_Out),

              Env.State = State_Active
              and then Cmd_In'Valid_Scalars
              and then not Boolean (Cmd_In.Arm_Enable) =>
                Status = Halos_Err_Not_Active
                and then Env =
                  (Env'Old with delta
                     State       => State_Fault_Estop,
                     Fault_Count => Next_Fault_Count (Env'Old.Fault_Count))
                and then Is_Zero_Torque (Safe_Torque_Out),

              Env.State = State_Active
              and then Cmd_In'Valid_Scalars
              and then Boolean (Cmd_In.Arm_Enable)
              and then not Heartbeat_Is_Fresh (Cmd_In.Timestamp_Ns, Now_Ns) =>
                Status = Halos_Err_Stale_Heartbeat
                and then Env =
                  (Env'Old with delta
                     State       => State_Fault_Estop,
                     Fault_Count => Next_Fault_Count (Env'Old.Fault_Count))
                and then Is_Zero_Torque (Safe_Torque_Out),

              Env.State = State_Active
              and then Cmd_In'Valid_Scalars
              and then Boolean (Cmd_In.Arm_Enable)
              and then Heartbeat_Is_Fresh (Cmd_In.Timestamp_Ns, Now_Ns)
              and then not Raw_Torques_Within_Envelope
                             (Cmd_In.Desired_Torque_Nm, Env.Max_Abs_Torque_Nm) =>
                Status = Halos_Err_Torque_Limit_Exceeded
                and then Env =
                  (Env'Old with delta
                     State       => State_Fault_Estop,
                     Fault_Count => Next_Fault_Count (Env'Old.Fault_Count))
                and then Is_Zero_Torque (Safe_Torque_Out),

              Env.State = State_Active
              and then Cmd_In'Valid_Scalars
              and then Boolean (Cmd_In.Arm_Enable)
              and then Heartbeat_Is_Fresh (Cmd_In.Timestamp_Ns, Now_Ns)
              and then Raw_Torques_Within_Envelope
                         (Cmd_In.Desired_Torque_Nm, Env.Max_Abs_Torque_Nm) =>
                Status = Halos_Ok
                and then Env = Env'Old
                and then Matches_Requested_Torques
                           (Safe_Torque_Out, Cmd_In.Desired_Torque_Nm));

end Halos_Safety_Gate;
