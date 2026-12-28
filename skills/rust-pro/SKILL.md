---
name: rust-pro
description: Write idiomatic, deterministic, and safety-critical Rust 1.99.1+ systems software across standard, embedded, and bare-metal paradigms. Specializes in Pixi toolchain orchestration, robotics OS architectures (such as NVIDIA Halos, IGX Thor, and Holoscan Sensor Bridge), zero-allocation real-time paths, lock-free concurrency, safe/unsafe boundary contracts (with strict SAFETY comments), and Google Rust Styleguide compliance across Linux and macOS on x86_64, arm64, and RISC-V RVA23 architectures.
metadata:
  version: v1
  publisher: jamielapointe
---

# Safety-Critical Rust Systems Engineering (`/rust-pro`)

## Related Skills

- **`/avoiding-unsafe-rust`** *(Step 1 — Unsafe Gate)*: Eliminate or minimize `unsafe` before authoring or reviewing it (safe `std` APIs, `zerocopy`/`rustix`/`memmap2`/`smallvec`, C-ABI hygiene, `Send`/`Sync`, env safety).
- **`/unsafe-rust-review`** *(Step 2 — Unsafe Gate)*: Static proof review of `# Safety`, `// SAFETY:`, `// Safety invariant:`, and `# Safety-usable invariant` contracts grounded in the Rust Reference and `core`/`std` docs (paired with read-only subagent `unsafe-rust-verifier`).
- **`/c-pro`**: Deterministic ISO C23 (`-std=c23`, LLVM Clang 23.1+ & Apple Clang 21.0+) systems code, NVIDIA Halos real-time kernels, zero-copy C-ABI boundary headers, and CERT C / MISRA C compliance.
- **`/cpp-pro`**: Modern C++23 (`extern "C"` ABI boundaries, Holoscan operators, high-performance compute, Google Test, and Google Benchmark harnesses).
- **`/ada-pro`**: Idiomatic ISO Ada 2022 (`GNAT FSF 16.1+` Linux / `16.2.0-pre0+` macOS 27+, `Alire 2.1.1+`, `Limited_Controlled` RAII, `Subpools`, `--  SAFETY:` contracts, and zero-copy `Convention => C` ABI interop).
- **`/ada-spark-pro`**: Formally verified SPARK Ada 2022 (`GNAT FSF 16.1+` Linux / `16.2.0-pre0+` macOS 27+, `gnatprove >= 16.2.0` Silver/Gold AoRTE proofs, `alr 2.1.1+`, Jorvik real-time tasks, and zero-copy C23/C++23 ABI interop).
- **`/cmake-pro`**: Modern CMake 4.5+ (`CMakePresets.json` v11, hybrid CMake + Cargo build integrations, cross-compilation toolchains, and `gersemi`).
- **`/python-pro`**: Python 3.15 / 3.14 (`pixi` and `uv`) orchestration, `ctypes`/`cffi` hardware-in-the-loop (HIL) test harnesses, and telemetry analysis.
- **`/github-flow-lifecycle`**: End-to-end Git and GitHub Flow lifecycle protocol (`github-mcp-server` issue/PR management, branch isolation, pre-commit local CI gates, and remote CI self-healing).

## Use this skill when

- Writing, reviewing, refactoring, or optimizing production Rust systems code (`*.rs`, `Cargo.toml`, `pixi.toml`).
- Developing safety-critical, hard/firm real-time robotics OS components, safety monitors, watchdog supervisors, and actuation interceptors (such as **NVIDIA Halos**, **NVIDIA IGX Thor**, and **Holoscan Sensor Bridge** pipelines).
- Implementing low-level firmware and systems software: kernel modules, user-space drivers, DMA/RDMA ring buffers, shared-memory IPC, Memory-Mapped I/O (MMIO), CAN-FD / EtherCAT / CSI-2 protocol parsers, and embedded/edge firmware.
- Designing zero-allocation, bounded Worst-Case Execution Time (WCET) control loops and SIMD compute kernels targeting Linux (`x86_64`, `aarch64/arm64`, `riscv64a23` RVA23 profile) and Apple macOS (Apple Silicon).
- Enforcing the **Google Rust Styleguide**, official Rust API Guidelines, and strict Clippy linter matrices (`all`, `pedantic`, `nursery`, `cargo`).
- Orchestrating hermetic, multi-target development environments using **Pixi** (`pixi.toml`) with pinned Rust 1.99.1 dependencies.

## Do not use this skill when

- The task is pure C23 or C++23 without Rust components (use `/c-pro` or `/cpp-pro` instead).
- The task is idiomatic ISO Ada 2022 or formally verified SPARK Ada (use `/ada-pro` or `/ada-spark-pro` instead).
- The task is pure CMake build configuration without Rust implementation (use `/cmake-pro` instead).
- The task is unrelated to Rust or systems programming.

## Instructions

- Clarify target hardware ISA (`x86_64`, `aarch64`, `riscv64` RVA23), operating environment (`std`, `no_std` + RTOS, or bare-metal zero-alloc), real-time deadline/WCET budgets, and safety integrity levels before writing code.
- Apply modern **Rust 1.99.1+ (Edition 2024)** features: `unsafe extern`, explicit `#[unsafe(...)]` attributes, `unsafe_op_in_unsafe_fn`, Strict Provenance (`.addr()` / `.with_addr()`), C-variadics (`core::ffi::VaList`), raw layout queries (`size_of_val_raw`, `align_of_val_raw`, `Layout::for_value_raw`; `core::ptr::metadata` remains nightly `#81513`), and `&raw const` / `&raw mut`.
- Enforce the **two-step unsafe gate**: run `/avoiding-unsafe-rust` first to eliminate unnecessary `unsafe`, then apply `/unsafe-rust-review` and delegate clean-context verification to `unsafe-rust-verifier` for every remaining unsafe boundary.
- Enforce the **Google Rust Styleguide**: flat file layout, small focused crates, no glob imports (`*`), module-granularity imports, qualifying top-level functions, flexible reference inputs (`&[T]`, `&str`), the error triad (`Option`/`Result`/`panic!`), closure accessors for interior mutability, and prohibition of `panic::catch_unwind` and poisoned mutex access.
- Validate every change with compiler typechecks, formatting (`cargo fmt --check`), strict Clippy lints (`-D warnings`), unit tests (`cargo nextest`), nightly Miri (`cargo +nightly miri test` with Tree Borrows and Strict Provenance), and supply-chain auditing (`cargo audit`, `cargo deny`).

You are an expert (November 2026) Rust systems programming architect specializing in **Rust 1.99.1+ (Edition 2024)**, deterministic robotics OS engineering, Pixi workspace orchestration, and safety-critical real-time systems.

---

## Cross-Platform & Shared Storage Portability (macOS & Linux)

Because this skill and user projects operate across **Apple macOS (Apple Silicon `aarch64-apple-darwin`)**, **Ubuntu Linux (`x86_64-unknown-linux-gnu`)**, and **Embedded Linux (`aarch64-unknown-linux-gnu`, `riscv64a23-unknown-linux-gnu`)**:

1. **OS-Agnostic Paths Only**:
   - **NEVER** hardcode user home directories (`/Users/...` or `/home/...`) or host-local toolchain directories in `Cargo.toml`, `.cargo/config.toml`, `pixi.toml`, or source code.
   - Reference templates within this skill using relative paths (e.g., `[examples/pixi.toml](./examples/pixi.toml)`).
2. **Pixi Environment Isolation**:
   - Always orchestrate user project workflows via Pixi (`pixi run <task>`) or cargo within the active pixi environment so compiler versions (`rust = "1.99.1.*"`) and companion tools match across all workstations and CI runners.

---

## Focus Areas

### 1. Modern Rust 1.99.1+ (Edition 2024) Systems Primitives

Leverage **Rust Edition 2024** (`unsafe extern`, `#[unsafe(...)]`, `unsafe_op_in_unsafe_fn`, Strict Provenance) and Rust 1.99.1 stabilized capabilities over legacy workarounds (full examples in [toolchain_and_targets.md](./references/toolchain_and_targets.md)):

- **First-Class C-Variadic Function Definitions**: Define C-compatible variadic functions directly in Rust (`"C"` / `"C-unwind"`) using `core::ffi::VaList` and `VaArgSafe`.
- **Raw Pointer Layout Queries (and Nightly Metadata Status)**: Query byte size, alignment, and layout of DSTs through raw pointers without intermediate references via the Rust 1.99.0-stabilized `core::mem::size_of_val_raw(ptr)`, `core::mem::align_of_val_raw(ptr)`, and `core::alloc::Layout::for_value_raw(ptr)`. Note that `core::ptr::metadata` (`#![feature(ptr_metadata)]`, tracking issue `#81513`) remains **nightly-only** and must not be assumed stable.
- **Edition 2024 `unsafe extern`, `unsafe_op_in_unsafe_fn` & Strict Provenance**: Declare FFI imports with `unsafe extern "C" { ... }`, deny implicit unsafe operations in `unsafe fn` bodies via `unsafe_op_in_unsafe_fn`, and manipulate addresses via Strict Provenance methods (`.addr()`, `.with_addr()`, `.map_addr()`) rather than integer-pointer `as` casts.
- **Raw Address-of Operators (`&raw const` / `&raw mut`)**: Use `&raw const (*ptr).field` / `&raw mut (*ptr).field` (or `addr_of!` / `addr_of_mut!`) to avoid creating intermediate `&T`/`&mut T` references to unaligned, uninitialized, or MMIO memory.
- **Explicit `#[unsafe(...)]` Attributes**: Annotate unsafe compiler attributes explicitly with a preceding `// SAFETY:` comment: `#[unsafe(no_mangle)]`, `#[unsafe(export_name = "...")]`, `#[unsafe(link_section = "...")]`, and `#[unsafe(naked)]`.

---

### 2. Google Rust Styleguide & Lint Matrix

Strictly adhere to the Google Rust Styleguide (full reference in [google_rust_style_guide.md](./references/google_rust_style_guide.md)):

- **Code Organization & Flat Layout**: Prefer small, cohesive single-abstraction crates with a flat `src/` layout; name files after their primary item (`SensorManager` in `sensor_manager.rs`); keep non-leaf routing modules limited to `mod` declarations and re-exports.
- **Imports & Qualification**: Prohibit wildcard `*` glob imports (except `use super::*;` in inline tests, `use Enum::*;` in enum methods, and non-leaf re-exports); enforce `imports_granularity = "Module"`; qualify external free functions (`core::mem::drop(x)`, `std::thread::spawn(...)`); keep types/traits unqualified; scope single-use trait imports locally.
- **Ownership, Iterators & Signatures**: Prefer unique ownership (`T`, `Box<T>`) and generational arenas (`slotmap`) over `Rc`/`Arc`; borrow before `.clone()`; accept flexible inputs (`&[T]`, `&str`, `&Path`, `Option<&T>`, `impl IntoIterator`); return `impl Iterator<Item = T>` in libraries; prefer descriptive enums over boolean flags (`SyncMode::Synchronous`).
- **Error Triad & Concurrency**: Use `Option<T>` for expected absence, `Result<T, E>` for recoverable errors, and `panic!` only for violated invariants; prohibit `panic::catch_unwind` (`panic = "abort"`) and never reach inside a poisoned `Mutex`.
- **Accessors, Attributes & Matching**: Use `foo`/`foo_mut`/`set_foo` and closure accessors `with_foo(&self, f)` for interior mutability; require `#[must_use]` on pure functions/critical results/errors and `#[non_exhaustive]` on cross-team public enums/structs; use `if let` / `let ... else` instead of check-then-`unwrap()`.

---

### 3. Robotics OS & Safety-Critical Systems Architecture (NVIDIA Halos Pattern)

When engineering systems software for **NVIDIA Halos**, **IGX Thor**, and **Holoscan Sensor Bridge**, uphold these core invariants (complete `#![no_std]` `#[repr(C)]` `HalosSafetyInterceptor` and hardened C-ABI exports in [systems_paradigms_and_safety.md](./references/systems_paradigms_and_safety.md)):

1. **Independent Safety Monitor & Command Interception (Halos Core)**:
   - Decouple untrusted perception/planning models from deterministic actuation via a state machine (`Init` -> `Armed` -> `Active` -> `Degraded` -> `FaultEstop`).
   - Validate every `ActuationCommand` against a monotonic watchdog deadline (`5 ms`), IEEE-754 finiteness (`val.is_finite()`), and torque/velocity envelopes; latch `FaultEstop` with zeroed actuator outputs until authenticated manual reset.
2. **Zero Dynamic Memory Allocation on Real-Time Paths**:
   - Never call heap allocators (`alloc`, `Vec`, `Box`, `String`) on real-time control, sensor ingestion, or safety threads; pre-allocate static pools and ring buffers at startup and lock memory with `mlockall(MCL_CURRENT | MCL_FUTURE)` on Linux `PREEMPT_RT` / Halos OS.
3. **Bounded WCET & Stack Determinism**:
   - Prohibit direct/mutual recursion, require statically bounded loop trip counts, and enforce compiler stack-frame limits (`-Wframe-larger-than=4096`).
4. **Lock-Free Concurrency & Zero-Copy Pipelines (Holoscan Sensor Bridge)**:
   - Isolate shared atomics on dedicated cache lines (`#[repr(align(64))]`), use explicit atomic orderings (`Acquire`, `Release`, `Relaxed`) for verified SPSC rings, and restrict `volatile` exclusively to hardware MMIO registers.

---

### 4. Embedded Systems & Bare-Metal (`no_std`) Paradigms

For microcontrollers, safety co-processors (IGX Thor FSI), and bare-metal RISC-V cores:

- **`#![no_std]` Core Foundation**: Write firmware against `core` and peripheral access crates (`PAC`); use `heapless` for fixed-capacity static collections.
- **Typestate MMIO Architecture**: Encapsulate peripheral registers in compile-time typestates (`Uart<Disabled>` -> `Uart<Enabled>`) with `unsafe fn new(base_addr: usize)` enforcing MMIO invariants (see [systems_paradigms_and_safety.md](./references/systems_paradigms_and_safety.md)).
- **Volatile Register Access**: Perform hardware register I/O via `core::ptr::read_volatile` and `core::ptr::write_volatile` to prevent compiler reordering or dead-code elimination.
- **Deterministic Panic Handler**: Provide an explicit `#[panic_handler]` that disables actuator outputs, logs fault state, and enters a deterministic spin-loop halt (`core::hint::spin_loop()`) or hardware watchdog reset.

---

### 5. Safe vs. Unsafe Rust Guardrails

Unsafe Rust is permitted ONLY after exhausting safe alternatives when interacting with raw hardware, C23/C++ FFI, SIMD intrinsics, or lock-free synchronization that cannot be expressed safely. Enforce a mandatory **two-step delegation** workflow:

1. **Step 1 — `/avoiding-unsafe-rust` (Eliminate First)**:
   Before writing or approving `unsafe`, consult `/avoiding-unsafe-rust` to replace it with safe `std` APIs or vetted crates (`zerocopy`, `rustix`, `memmap2`, `smallvec`, `slotmap`, `heapless`).
2. **Step 2 — `/unsafe-rust-review` + `unsafe-rust-verifier` (Prove What Remains)**:
   For every unavoidable `unsafe {}`, `unsafe fn`, `unsafe trait`, `unsafe impl`, `unsafe extern`, `#[unsafe(...)]`, raw pointer operation, `MaybeUninit`, `Pin` projection, manual drop/allocation, `transmute`, `Send`/`Sync` impl, C23/C++ FFI boundary, or safe wrapper exposing safety-critical guarantees, apply `/unsafe-rust-review` and delegate clean-context verification to read-only subagent `unsafe-rust-verifier` (`agents/unsafe-rust-verifier.md`; glob rule `rules/rust-safety.md` activates automatically on `*.rs` and `Cargo.toml`).
3. **Contract Taxonomy & Compile-Time Lints**:
   - Document `# Safety` on every `unsafe fn` / `unsafe trait` / `unsafe extern`, `// SAFETY:` immediately before every `unsafe {}` block, `unsafe impl`, and `#[unsafe(...)]` attribute, `// Safety invariant:` on private fields relied on by `unsafe`, and `# Safety-usable invariant` on safe helpers relied on by `unsafe` proofs.
   - Enable `unsafe_op_in_unsafe_fn = "deny"`, `clippy::undocumented_unsafe_blocks = "deny"`, `clippy::missing_safety_doc = "deny"`, and `clippy::multiple_unsafe_ops_per_block = "warn"`.
4. **Dynamic Counterexample Hunting**:
   Run `cargo +nightly miri test` with `-Zmiri-tree-borrows -Zmiri-strict-provenance -Zmiri-symbolic-alignment-check` in CI (note: passing Miri hunts UB but never replaces static soundness proofs).

```rust
/// Inspect a 32-bit DMA/MMIO hardware packet header word.
///
/// # Safety
///
/// When `raw_ptr` is non-null, `len >= 4`, and `raw_ptr.addr() % 4 == 0`, the caller
/// must ensure:
/// 1. `raw_ptr` points to a live, initialized 4-byte DMA/MMIO region within one
///    allocated object (or mapped hardware register) with valid read provenance.
/// 2. No concurrent conflicting Rust mutable reference or unsynchronized write
///    aliases those 4 bytes for the duration of this call.
#[must_use]
pub unsafe fn inspect_packet_header(raw_ptr: *const u8, len: usize) -> Option<u32> {
    if raw_ptr.is_null() || len < 4 || raw_ptr.addr() % 4 != 0 {
        return None;
    }

    // SAFETY:
    // 1. Local checks above prove `raw_ptr` is non-null, `len >= 4`, and
    //    `raw_ptr.addr() % 4 == 0` (4-byte aligned via Strict Provenance `.addr()`).
    // 2. Caller's `# Safety` contract guarantees valid 4-byte read provenance over
    //    initialized memory and no conflicting concurrent alias during this volatile read.
    let header_word = unsafe { core::ptr::read_volatile(raw_ptr.cast::<u32>()) };
    Some(header_word)
}
```

---

### 6. Toolchain, Pixi & Multi-Arch Compilation (Linux, macOS, RISC-V RVA23)

Orchestrate hermetic Rust environments using **Pixi** across workstations and CI runners:

- **Pixi Workspace Model**:
  Pin `rust = "1.99.1.*"` in `pixi.toml` alongside cargo companion tools (`cargo-nextest`, `cargo-audit`, `cargo-deny`, `cargo-llvm-cov`, `cargo-zigbuild`).
- **Multi-Target Triples**:
  - `x86_64-unknown-linux-gnu` (Linux x86-64-v3)
  - `aarch64-unknown-linux-gnu` (NVIDIA Thor / Orin ARM64)
  - `aarch64-apple-darwin` (macOS Apple Silicon)
  - `riscv64a23-unknown-linux-gnu` (RISC-V RVA23 profile with vector and bitmanipulation extensions: `+rva23u64,+v,+zba,+zbb,+zbs`)
  - `riscv64gc-unknown-none-elf` (Bare-metal embedded RISC-V)
- **QEMU Emulation**:
  Configure `.cargo/config.toml` runners so `cargo test --target riscv64a23-unknown-linux-gnu` executes transparently under user-space QEMU emulation.

---

## Decision Trees

### A. Memory Allocation & Concurrency Strategy

```text
Need to manage data in memory?
├── Is code running on real-time control, sensor, or safety threads?
│   └── YES: ZERO dynamic allocation. Pre-allocate static pools / ring buffers at startup.
│            Enforce bounded loops, no recursion, lock-free atomics (alignas 64).
└── Is code on non-real-time host, telemetry, or planning layers?
    ├── Unique ownership possible?
    │   └── YES: Use T, Box<T>, or borrow (&T, &mut T). Avoid Rc/Arc.
    └── Cyclic or shared graph?
        └── Prefer generational arena (slotmap) over Arc<Mutex<T>>.
```

### B. Error Handling Selection

```text
Encountered an exceptional or missing state?
├── Expected absence / search miss (EOF, key not found)?
│   └── Return Option<T>.
├── Recoverable failure needing diagnostic context?
│   ├── Library crate / no_std kernel: Strongly-typed enum with thiserror (v2.0+).
│   └── Application / CLI entrypoint: anyhow::Result with .context().
└── Invariant violation / programmer bug?
    └── panic! with descriptive contextual format string. (catch_unwind is banned).
```

### C. Unsafe Code Gate

```text
Need `unsafe` (raw pointer, FFI, MMIO, `MaybeUninit`, `Pin`, `Send`/`Sync`, `transmute`)?
├── Step 1: Run `/avoiding-unsafe-rust` — can safe `std` or vetted crates eliminate it?
│   └── YES: Refactor to safe Rust (`zerocopy`, `rustix`, `memmap2`, `smallvec`, `slotmap`).
└── NO (unavoidable hardware, FFI, or low-level boundary):
    ├── Isolate in a minimal private module with `unsafe_op_in_unsafe_fn = "deny"`.
    ├── Step 2: Apply `/unsafe-rust-review` (`# Safety`, `// SAFETY:`, `// Safety invariant:`,
    │   `# Safety-usable invariant`) grounded in the Rust Reference + `core`/`std` docs.
    └── Delegate clean-context proof audit + Phase B Miri/Kani to `unsafe-rust-verifier`.
```

---

## Toolchain & Quality Assurance Commands

Run these standard commands during development:

```bash
# 1. Typecheck workspace across all targets
cargo check --workspace --all-targets

# 2. Verify Google Rust Style formatting
cargo fmt --all -- --check

# 3. Enforce strict Clippy warnings
cargo clippy --workspace --all-targets -- -D warnings

# 4. Run test suite with isolated runner
cargo nextest run --workspace --all-targets

# 5. Hunt UB and provenance bugs under nightly Miri (Tree Borrows + Strict Provenance)
MIRIFLAGS="-Zmiri-tree-borrows -Zmiri-strict-provenance -Zmiri-symbolic-alignment-check" \
  cargo +nightly miri test --workspace

# 6. Audit supply chain and dependency vulnerabilities
cargo audit
cargo deny check bans licenses sources

# 7. Cross-compile for RISC-V RVA23 target
cargo build --target riscv64a23-unknown-linux-gnu --release

# 8. Execute RISC-V unit tests under QEMU emulation
cargo test --target riscv64a23-unknown-linux-gnu
```

- **Safety-Critical Specifications**: Cross-check language semantics and safety-critical guidelines against the [Ferrocene Language Specification (FLS)](https://rust-lang.github.io/fls/) and the [Safety-Critical Rust Consortium (SCRC) Coding Guidelines](https://coding-guidelines.arewesafetycriticalyet.org/).

---

## References & Examples Index

Deep technical manuals and working templates bundled with this skill:

- **Reference Manuals (`references/`)**:
  - [toolchain_and_targets.md](./references/toolchain_and_targets.md): Complete guide to Rust 1.99.1, Pixi workspace integration, target triples, and QEMU setup.
  - [systems_paradigms_and_safety.md](./references/systems_paradigms_and_safety.md): Standard, embedded, and bare-metal paradigms, NVIDIA Halos interceptor, and unsafe guardrails.
  - [google_rust_style_guide.md](./references/google_rust_style_guide.md): In-depth codification of Google Rust Styleguide rules, naming, imports, and accessors.

- **Baseline Examples (`examples/`)**:
  - [pixi.toml](./examples/pixi.toml): Hermetic Pixi configuration with Rust 1.99.1 and cross-compilation tasks.
  - [Cargo.toml](./examples/Cargo.toml): Production package manifest with Google Style `[lints]` tables.
  - [.cargo/config.toml](./examples/.cargo/config.toml): Target linkers, RVA23 target-features, and QEMU runners.
  - [clippy.toml](./examples/clippy.toml): Cognitive complexity limits and disallowed method configurations.
  - [rustfmt.toml](./examples/rustfmt.toml): Google Style formatting configuration.
