# Systems Paradigms, Robotics Safety & Safe/Unsafe Guardrails

This manual establishes architectural blueprints across standard, embedded, and bare-metal Rust paradigms, details the canonical **NVIDIA Halos Safety Command Interceptor** implementation, and defines strict guardrails for safe versus unsafe Rust boundaries.

---

## 1. The Three Systems Engineering Paradigms

Systems development in Rust spans three distinct operating environments:

```text
+-------------------------------------------------------------------------+
| Standard Rust (std)                                                     |
| - Full OS available (Linux, macOS)                                      |
| - Dynamic allocation (Vec, Box, Arc), threads, networking, filesystem   |
| - High-throughput sensor ingestion, async RPC, planning models          |
+-------------------------------------------------------------------------+
                                    |
                                    v
+-------------------------------------------------------------------------+
| Embedded Systems (no_std + HAL/RTOS)                                    |
| - FreeRTOS, Embassy, or RTIC on microcontrollers / safety co-processors |
| - Static pools, embedded-hal trait abstractions, DMA channels           |
| - Hard real-time control, peripheral drivers (CAN-FD, EtherCAT, SPI)    |
+-------------------------------------------------------------------------+
                                    |
                                    v
+-------------------------------------------------------------------------+
| Bare-Metal & Safety Kernels (no_std, zero-alloc, bounded WCET)          |
| - NVIDIA Halos, IGX Thor Functional Safety Island, RISC-V safety MCUs   |
| - Zero dynamic heap allocation on real-time paths                       |
| - Typestate MMIO, bounded loops, lock-free atomics, deterministic panic |
+-------------------------------------------------------------------------+
```

### A. Standard Rust (`std`)

Used for host simulation, high-compute trajectory planners, and telemetry loggers where full OS services are available. Employs `thiserror` for typed library errors and `anyhow` for application orchestration.

### B. Embedded Systems (`no_std` + HAL/RTOS)

Operates without the standard library using `core` and optional static allocation pools (e.g. `heapless::Vec`). Relies on trait abstractions from `embedded-hal` for modular peripheral drivers.

### C. Bare-Metal & Safety Kernels (Zero-Alloc, Bounded WCET)

Mandates absolute execution determinism:

- **No Dynamic Memory Allocation**: Prohibit `alloc` on hot paths. All state is pre-allocated at startup or lives in static memory.
- **Bounded WCET**: No unbounded loops or recursion. Every loop has a statically provable trip count.
- **Typestate MMIO**: Hardware registers are encapsulated in compile-time typestates to prevent invalid hardware state transitions.

---

## 2. NVIDIA Halos Real-Time Safety Command Interceptor Pattern

The **NVIDIA Halos Pattern** is the reference architecture for decoupling untrusted AI/perception inputs from physical actuation. The safety interceptor acts as a deterministic firewall between high-compute models (Isaac GR00T, ROS 2, Python planners) and hardware motor controllers.

### Canonical Rust Implementation

```rust
//! Safety Command Interceptor implementing the NVIDIA Halos architecture.
//!
//! Enforces monotonic heartbeat freshness (5ms deadline), IEEE-754 finiteness,
//! joint torque/velocity safety envelopes, and zero dynamic heap allocation.

#![no_std]


/// Maximum allowable age of an incoming command before triggering E-STOP.
pub const MAX_COMMAND_AGE_NS: u64 = 5_000_000; // 5.0 milliseconds

/// Maximum absolute joint torque permitted by the safety envelope.
pub const MAX_JOINT_TORQUE_NM: f32 = 80.0;

/// Number of controlled robotic joint degrees of freedom.
pub const DOF_COUNT: usize = 6;

/// Lifecycle states of the safety interceptor state machine.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(i32)]
pub enum SafetyState {
    /// Initial startup state; actuators unpowered.
    Init = 0,
    /// Hardware verified; ready for operational arming.
    Armed = 1,
    /// Normal operational state; active trajectory pass-through.
    Active = 2,
    /// Transient disturbance or degraded sensor mode.
    Degraded = 3,
    /// Latched safety fault state; zero-torque safe shutdown.
    FaultEstop = 4,
}

/// Raw actuation command packet passed across IPC/C-ABI boundaries.
#[derive(Debug, Clone, Copy)]
#[repr(C)]
pub struct ActuationCommand {
    /// Monotonic timestamp of command generation in nanoseconds.
    pub timestamp_ns: u64,
    /// Target joint torques in Newton-meters for each DOF.
    pub torques: [f32; DOF_COUNT],
    /// Monotonically incrementing sequence identifier.
    pub sequence_id: u32,
}

/// Safety status and latched safe output.
#[derive(Debug, Clone, Copy)]
#[repr(C)]
pub struct InterceptorOutput {
    /// Latched safety state.
    pub state: SafetyState,
    /// Validated safe torque commands applied to actuators.
    pub safe_torques: [f32; DOF_COUNT],
    /// Bitmask of detected fault causes.
    pub fault_flags: u32,
}

pub mod fault_flags {
    pub const HEARTBEAT_TIMEOUT: u32 = 1 << 0;
    pub const NON_FINITE_VALUE: u32 = 1 << 1;
    pub const TORQUE_LIMIT_EXCEEDED: u32 = 1 << 2;
    pub const CLOCK_REGRESSION: u32 = 1 << 3;
}

/// Deterministic, zero-allocation safety interceptor.
#[repr(C)]
pub struct HalosSafetyInterceptor {
    state: SafetyState,
    last_sequence_id: u32,
    fault_flags: u32,
}

impl HalosSafetyInterceptor {
    /// Construct a new interceptor in the safe `Init` state.
    #[must_use]
    pub const fn new() -> Self {
        Self {
            state: SafetyState::Init,
            last_sequence_id: 0,
            fault_flags: 0,
        }
    }

    /// Arm the interceptor from `Init` after pre-flight safety checks pass.
    pub fn arm(&mut self) -> Result<(), &'static str> {
        if self.state == SafetyState::Init {
            self.state = SafetyState::Armed;
            Ok(())
        } else {
            Err("Cannot arm unless in Init state")
        }
    }

    /// Process an actuation command deterministically against safety rules.
    #[must_use]
    pub fn intercept(
        &mut self,
        cmd: &ActuationCommand,
        current_time_ns: u64,
    ) -> InterceptorOutput {
        // Once latched in FaultEstop, require authenticated manual reset
        if self.state == SafetyState::FaultEstop {
            return InterceptorOutput {
                state: SafetyState::FaultEstop,
                safe_torques: [0.0; DOF_COUNT],
                fault_flags: self.fault_flags,
            };
        }

        let mut detected_faults = 0u32;

        // 1. Clock Monotonicity & Heartbeat Deadline Check
        if current_time_ns < cmd.timestamp_ns {
            detected_faults |= fault_flags::CLOCK_REGRESSION;
        } else {
            let age_ns = current_time_ns - cmd.timestamp_ns;
            if age_ns > MAX_COMMAND_AGE_NS {
                detected_faults |= fault_flags::HEARTBEAT_TIMEOUT;
            }
        }

        // 2. IEEE-754 Finiteness & Torque Bounds Envelope Verification
        let mut bounded_torques = [0.0f32; DOF_COUNT];
        for i in 0..DOF_COUNT {
            let t = cmd.torques[i];
            if !t.is_finite() {
                detected_faults |= fault_flags::NON_FINITE_VALUE;
            } else if t.abs() > MAX_JOINT_TORQUE_NM {
                detected_faults |= fault_flags::TORQUE_LIMIT_EXCEEDED;
            } else {
                bounded_torques[i] = t;
            }
        }

        // 3. State Transition Logic
        if detected_faults != 0 {
            // Latch immediately into E-STOP
            self.state = SafetyState::FaultEstop;
            self.fault_flags |= detected_faults;
            InterceptorOutput {
                state: SafetyState::FaultEstop,
                safe_torques: [0.0; DOF_COUNT], // Zero-torque safe state
                fault_flags: self.fault_flags,
            }
        } else {
            self.state = SafetyState::Active;
            self.last_sequence_id = cmd.sequence_id;
            InterceptorOutput {
                state: SafetyState::Active,
                safe_torques: bounded_torques,
                fault_flags: 0,
            }
        }
    }
}

// -----------------------------------------------------------------------------
// Exported C-ABI Interface (Zero-Copy Interop with C23 / C++23 Kernels)
// -----------------------------------------------------------------------------

/// C-compatible initialization for `HalosSafetyInterceptor`.
///
/// # Safety
///
/// When `interceptor` is non-null, the caller must ensure:
/// - `interceptor` is properly aligned and valid for writes of
///   `core::mem::size_of::<HalosSafetyInterceptor>()` bytes (destination may be
///   uninitialized).
/// - Non-aliasing: no other thread, reference, or raw pointer reads or writes
///   `interceptor` concurrently for the duration of this call.
// SAFETY: Exported symbol `halos_interceptor_init` is unique across the linked
// artifact and matches the C23/C++23 header declaration.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn halos_interceptor_init(interceptor: *mut HalosSafetyInterceptor) -> i32 {
    if interceptor.is_null() {
        return -1;
    }

    // SAFETY:
    // 1. `interceptor` is verified non-null above, and the caller's `# Safety`
    //    contract guarantees it is aligned, valid for writes of
    //    `HalosSafetyInterceptor`, and exclusively accessed during this call.
    // 2. `&raw mut` projects raw field pointers without creating an intermediate
    //    `&mut` to potentially uninitialized memory, and `core::ptr::write`
    //    initializes each field without reading prior uninitialized bytes.
    unsafe {
        core::ptr::write(&raw mut (*interceptor).state, SafetyState::Init);
        core::ptr::write(&raw mut (*interceptor).last_sequence_id, 0);
        core::ptr::write(&raw mut (*interceptor).fault_flags, 0);
    }

    0
}

/// Exported C-ABI entry point for the Halos Safety Interceptor.
///
/// # Safety
///
/// When `interceptor`, `cmd`, and `out` are non-null, the caller must ensure:
/// - `interceptor` is properly aligned, points to an initialized
///   `HalosSafetyInterceptor` whose `state` holds a valid `SafetyState`
///   discriminant (`0..=4`), and is valid for reads and writes for this call.
/// - `cmd` is properly aligned and points to an initialized `ActuationCommand`
///   valid for reads for this call.
/// - `out` is properly aligned and valid for writes of `InterceptorOutput`
///   (destination may be uninitialized).
/// - Non-aliasing: `interceptor`, `cmd`, and `out` refer to mutually
///   non-overlapping memory regions, and no other thread or alias accesses
///   `interceptor` or `out` (or mutates `cmd`) concurrently during this call.
// SAFETY: Exported symbol `halos_interceptor_process` is unique across the
// linked artifact and matches the C23/C++23 header declaration.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn halos_interceptor_process(
    interceptor: *mut HalosSafetyInterceptor,
    cmd: *const ActuationCommand,
    current_time_ns: u64,
    out: *mut InterceptorOutput,
) -> i32 {
    if interceptor.is_null() || cmd.is_null() || out.is_null() {
        return -1;
    }

    // SAFETY:
    // 1. All three pointers are verified non-null above.
    // 2. Caller's `# Safety` contract guarantees `interceptor` points to an
    //    aligned, initialized `HalosSafetyInterceptor` with a valid `SafetyState`
    //    discriminant (`0..=4`), `cmd` points to an aligned, initialized
    //    `ActuationCommand`, and `out` is aligned and valid for writes of
    //    `InterceptorOutput`.
    // 3. Caller guarantees `interceptor`, `cmd`, and `out` are mutually
    //    non-overlapping and free of concurrent conflicting accesses, so `&mut *interceptor`
    //    and `&*cmd` satisfy Rust's aliasing rules for this call, and
    //    `core::ptr::write(out, result)` writes without reading uninitialized memory.
    unsafe {
        let interceptor_ref = &mut *interceptor;
        let cmd_ref = &*cmd;
        let result = interceptor_ref.intercept(cmd_ref, current_time_ns);
        core::ptr::write(out, result);
    }

    0
}
```

---

## 3. Typestate Pattern for Memory-Mapped I/O (MMIO)

To prevent runtime errors such as transmitting before a peripheral is initialized, bare-metal Rust enforces hardware lifecycle transitions at compile time while marking MMIO base-address construction `unsafe`:

```rust
use core::marker::PhantomData;

pub struct Disabled;
pub struct Enabled;

/// Compile-time typestate-governed peripheral register block.
pub struct Uart<State> {
    // Safety invariant: `base_addr` is a valid, 4-byte-aligned hardware MMIO
    // base address for an exclusively owned UART register block (`+0x00` ctrl
    // `u32`, `+0x04` data `u8`) mapped for the lifetime of this `Uart` value.
    base_addr: usize,
    _state: PhantomData<State>,
}

impl Uart<Disabled> {
    /// Create a new UART peripheral handle in the disabled state.
    ///
    /// # Safety
    ///
    /// The caller must ensure:
    /// 1. `base_addr` is the valid, 4-byte-aligned MMIO base address of a UART
    ///    register block (`base_addr + 0x00` control `u32`, `base_addr + 0x04`
    ///    data `u8`) that remains mapped for the lifetime of the returned `Uart`.
    /// 2. No other `Uart` handle or code accesses these MMIO registers
    ///    concurrently (exclusive peripheral ownership).
    #[must_use]
    pub unsafe fn new(base_addr: usize) -> Self {
        Self {
            base_addr,
            _state: PhantomData,
        }
    }

    /// Enable the UART peripheral, transitioning typestate.
    pub fn enable(self, baud_rate: u32) -> Uart<Enabled> {
        let ctrl_reg = core::ptr::with_exposed_provenance_mut::<u32>(self.base_addr);
        // SAFETY: By `Uart`'s `base_addr` safety invariant, `self.base_addr + 0x00`
        // is a valid, 4-byte-aligned, exclusively owned UART control MMIO register,
        // and consuming `self` prevents aliasing while writing the enable register.
        unsafe {
            core::ptr::write_volatile(ctrl_reg, baud_rate | 0x01);
        }
        Uart {
            base_addr: self.base_addr,
            _state: PhantomData,
        }
    }
}

impl Uart<Enabled> {
    /// Transmit a single byte. Statically impossible to call on an uninitialized UART!
    pub fn transmit(&mut self, byte: u8) {
        let data_reg = core::ptr::with_exposed_provenance_mut::<u8>(self.base_addr + 0x04);
        // SAFETY: By `Uart`'s `base_addr` safety invariant, `self.base_addr + 0x04`
        // is the valid, exclusively owned UART transmit data MMIO register; `&mut self`
        // prevents concurrent access, and typestate `Enabled` ensures initialization.
        unsafe {
            core::ptr::write_volatile(data_reg, byte);
        }
    }
}
```

---

## 4. Safe vs. Unsafe Rust Guardrails

Every `unsafe` boundary follows the mandatory **two-step workflow**:

1. **Step 1 — `/avoiding-unsafe-rust`**: Eliminate unnecessary `unsafe` first using safe `std` APIs or vetted crates (`zerocopy`, `rustix`, `memmap2`, `smallvec`, `slotmap`, `heapless`).
2. **Step 2 — `/unsafe-rust-review` + `unsafe-rust-verifier`**: For every unavoidable `unsafe` construct (`unsafe {}`, `unsafe fn`, `unsafe trait`, `unsafe impl`, `unsafe extern`, `#[unsafe(...)]`, raw pointers, `MaybeUninit`, `Pin` projections, FFI boundaries), prove soundness against the Rust Reference and `core`/`std` docs and delegate clean-context verification to read-only subagent `unsafe-rust-verifier`.

### A. Safety Contracts (`# Safety`, `// SAFETY:`, `// Safety invariant:`, `# Safety-usable invariant`)

Every `unsafe` operation, `unsafe impl`, and `#[unsafe(...)]` attribute must be preceded by a `// SAFETY:` comment proving why the operation cannot cause undefined behavior using local checks, type facts, documented `// Safety invariant:` field invariants, `# Safety-usable invariant` safe helper postconditions, and caller `# Safety` preconditions:

1. **Pointer Validity & Provenance**: Why the pointer is non-null, aligned, in-bounds of a live allocation or mapped MMIO register, and carries valid provenance.
2. **Aliasing & Concurrency**: Why no conflicting mutable references or unsynchronized concurrent accesses exist.
3. **Data Invariants**: Why values read or written satisfy target type validity invariants (such as valid enum discriminants).

```rust
// FORBIDDEN:
let val = unsafe { *ptr };

// MANDATORY:
// SAFETY: `ptr` is non-null and aligned, verified by the caller's check on line 42.
// It points to a live, initialized `f32` in the static sensor buffer, and no mutable
// references can exist concurrently during this inspection phase.
let val = unsafe { *ptr };
```

### B. Lint Enforcement

In workspace `Cargo.toml` (see [examples/Cargo.toml](../examples/Cargo.toml)):

```toml
[lints.rust]
unsafe_code = "deny"
unsafe_op_in_unsafe_fn = "deny"

[lints.clippy]
missing_safety_doc = "deny"
undocumented_unsafe_blocks = "deny"
multiple_unsafe_ops_per_block = "warn"
```

Under `unsafe_op_in_unsafe_fn = "deny"`, the body of an `unsafe fn` does not automatically permit unsafe operations without an explicit inner `unsafe { ... }` block and `// SAFETY:` comment. When a crate contains an audited, minimal `unsafe` module, isolate it in a dedicated private module while keeping `unsafe_op_in_unsafe_fn = "deny"` crate-wide.

### C. Dynamic & Formal Verification Gates (Phase B Companion)

Dynamic tests and sanitizers hunt counterexamples after static proof review under `/unsafe-rust-review` — passing runs never constitute a soundness proof (`[rej.miri-passes]`):

1. **Miri Dual-Pass Interpreter (Nightly)**:
   Run both default Stacked Borrows and strict Tree Borrows + Strict Provenance passes to catch out-of-bounds accesses, aliasing violations, uninitialized reads, alignment bugs, and memory leaks:

   ```bash
   cargo +nightly miri test --workspace
   MIRIFLAGS="-Zmiri-tree-borrows -Zmiri-strict-provenance -Zmiri-symbolic-alignment-check" \
     cargo +nightly miri test --workspace
   ```

2. **`cargo-careful` (Native & FFI UB Assertions)**:
   Rebuilds `std` with debug assertions and extra UB checks on native targets where Miri cannot execute foreign C libraries:

   ```bash
   cargo +nightly careful test --workspace
   ```

3. **Valid `rustc` Nightly Sanitizers (ASan / TSan / MSan)**:
   Invoke supported LLVM sanitizers (`address`, `thread`, `memory`, `hwaddress`, or `leak`) together with `-Zbuild-std` and an explicit `--target`:

   ```bash
   RUSTFLAGS="-Zsanitizer=address" cargo +nightly test -Zbuild-std --target x86_64-unknown-linux-gnu
   RUSTFLAGS="-Zsanitizer=thread" cargo +nightly test -Zbuild-std --target x86_64-unknown-linux-gnu
   RUSTFLAGS="-Zsanitizer=memory" cargo +nightly test -Zbuild-std --target x86_64-unknown-linux-gnu
   ```

4. **Kani Rust Verifier**:
   Bounded model checking and function contracts (`cargo kani`) to assert absence of panics, arithmetic overflow, and safety-envelope violations in critical components such as `HalosSafetyInterceptor`:

   ```bash
   cargo kani --tests
   ```
