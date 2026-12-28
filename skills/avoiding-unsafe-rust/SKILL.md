---
name: avoiding-unsafe-rust
description: >-
  Guides Rust authors in eliminating or minimizing `unsafe` code during design,
  implementation, and pre-review refactoring without sacrificing soundness or
  necessary performance. Covers safe `std` replacements (including Rust 1.93–1.101
  `MaybeUninit` slices/arrays, `Box::into_non_null`, `Vec::into_parts`,
  `DropGuard`, `Allocator`, `SyncView`), vetted crates (`zerocopy`, `rustix`,
  `memmap2`, `smallvec`, `qcell`, `ghost-cell`, `slotmap`, `tinyvec`, `heapless`,
  `yoke`, `self_cell`), C-ABI FFI boundary hygiene, concurrency/`Send`/`Sync`
  discipline, and process-global env mutation. Use when authoring new Rust code
  that might need `unsafe`, auditing a change to reduce `unsafe`, wrapping OS
  syscalls or C APIs, or casting bytes/structs. Don't use for verifying safety
  proofs and `// SAFETY:` comments on unavoidable `unsafe` (use
  `/unsafe-rust-review`) or general idiomatic Rust systems engineering without an
  unsafe-elimination focus (use `/rust-pro`).
metadata:
  version: v1
  publisher: jamielapointe
---

# Avoiding Unsafe Rust

> **Origin & Modification Notice (Apache-2.0 Section 4(b)):** Derived from `google/rust-skills` ([`avoiding_unsafe_rust/SKILL.md`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/avoiding_unsafe_rust/SKILL.md)) at commit [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/tree/c6d134241b9ffa3137e17128b187d0080b03dffc), Copyright 2026 Google LLC (authored by Luca Versari, Google LLC), licensed under the [Apache License, Version 2.0](../../LICENSE) (see also [`../../NOTICE`](../../NOTICE) and [`./UPSTREAM.md`](./UPSTREAM.md)). **Modifications by Panoptic-Huginn (2026-12-28):** Modularized the monolithic 26 KB upstream skill into this `< 24 KB` Antigravity entrypoint plus two progressive-disclosure reference shards ([`./references/ffi-os-and-memory-layout.md`](./references/ffi-os-and-memory-layout.md) and [`./references/std-concurrency-and-env.md`](./references/std-concurrency-and-env.md)), fixed upstream GFM list/wrapping formatting (`MD004`/`MD030`), added negative-trigger routing, and integrated cited Rust 1.93–1.101 standard library APIs and vetted safe-abstraction crates.

## Related Skills

- **`/rust-pro`**: General idiomatic, deterministic, and safety-critical Rust systems software (Edition 2024, Pixi orchestration, Google Rust Styleguide, zero-allocation real-time loops, and embedded/robotics architectures). Use `/rust-pro` for general Rust authoring; invoke `/avoiding-unsafe-rust` as **Step 1** whenever a design or change touches or considers `unsafe`.
- **`/unsafe-rust-review`**: Mandatory **Step 2** static soundness proof review (`# Safety`, `// SAFETY:`, `# Safety-usable invariant`, and Phase B Miri/Kani/tooling verification) for every unavoidable `unsafe` boundary that remains after applying this skill.

## Mission

Write safe Rust by default, reach for vetted abstractions before hand-rolling `unsafe`, and keep any remaining `unsafe` as small, typed, and sound as possible. Never trade a real `unsafe` block for a broken "safe" abstraction — every replacement below lists the exact soundness preconditions that must hold.

## Workflow: Pre-Write & Pre-Review Audit

Run this pass before introducing `unsafe` or before sending a change for review:

1. **Question whether `unsafe` is needed at all.** Check the Quick Decision Table below and the relevant reference shard: can `std`, a pure-Rust redesign, or a vetted dependency replace it?
2. **Confine unavoidable `unsafe` to the boundary.** Put core logic in modules with `#![forbid(unsafe_code)]`, validate inputs once at the FFI/OS boundary, and wrap raw resources in RAII types so `unsafe` does not leak into callers or tests.
3. **Check performance claims.** Do not add `get_unchecked`, `from_utf8_unchecked`, `MaybeUninit`, `ptr::add`, or JNI critical pinning speculatively; write safe code first and introduce `unsafe` only when a benchmark shows a real bottleneck. Conversely, when reviewing or removing *existing* `unsafe`, still suggest the safe alternative so the author or reviewer can weigh the trade-off, **but do not claim it is zero-cost without checking**: flag potential runtime costs (allocations, locks, copies, virtual dispatch, or unelided `unreachable!`/bounds checks) and suggest checking optimized disassembly or a benchmark when on a warm/hot path.
4. **Audit every remaining `unsafe` site for soundness.** For any `unsafe` that genuinely must stay, load the `/unsafe-rust-review` skill to verify proof obligations and write complete `// SAFETY:` / `# Safety` documentation.

## Progressive-Disclosure Reference Map

Load the matching reference manual before making non-trivial FFI, OS, memory-layout, concurrency, or standard-library refactors:

| Domain & Upstream Sections | Reference Manual | Key Topics & Cited Additions |
| :--- | :--- | :--- |
| **Sections 1–3:** FFI, OS/POSIX & Memory Layout | [`./references/ffi-os-and-memory-layout.md`](./references/ffi-os-and-memory-layout.md) | `extern "C"` `Option` pointers, `MaybeUninit` out-params, handle tables, RAII, `safe fn` in `unsafe extern`, `std`/`rustix`/`memmap2`, `pre_exec` async-signal safety, `AsFd`/`OwnedFd`, `mmap` hazards, `zerocopy` v0.8+ (`Immutable`/`KnownLayout`/`TryFromBytes`), `bytemuck::TransparentWrapper` caveat, zero-init & padding, Rust 1.93/1.95 `[MaybeUninit<T>]` slice & array APIs. |
| **Sections 4–6:** `std` Primitives, Concurrency & Env | [`./references/std-concurrency-and-env.md`](./references/std-concurrency-and-env.md) | `Box::into_non_null`, `Vec::into_parts`/`from_parts` (1.99), `DropGuard` (1.100), `Allocator` (1.100), `conjure_zst` (1.100), `SyncView<T>` (1.101), safe pointer math, pure-Rust logic, anti-pattern against cosmetic `unsafe` removal, atomics vs. MMIO volatile, `Pin`/`pin-project`, vetted crates (`qcell`, `ghost-cell`, `slotmap`, `tinyvec`, `heapless`, `yoke`, `self_cell`), nightly `UnsafePinned` `#125735`, Rust 2024 `env::set_var` hygiene. |

## Quick Decision Table

| If you are about to write... | Prefer instead | Key soundness caveat |
| :--- | :--- | :--- |
| `libc::*` POSIX/OS syscalls or manual `extern "C"` OS bindings | `std` (`chroot`, `UnixStream`, `FileExt::read_at`, `BorrowedFd::try_clone_to_owned`, `OwnedFd`) → `rustix` / `memmap2` | Inside `CommandExt::pre_exec`, pass only pre-built `&CStr` (never `&Path`/`&str` that can heap-allocate). |
| Raw `*const T` / `*mut T` / `*mut *mut T` in `extern "C"` exports | `Option<&T>`, `Option<&mut T>` (initialized), `Option<Box<T>>`, or `Option<&mut MaybeUninit<T>>` (uninitialized out-params, plus handle tables for opaque handles) | Never use `Option<&mut T>` if C may alias arguments or pass uninitialized memory (use `Option<&mut MaybeUninit<T>>` + `write` for all uninitialized out-params). |
| `unsafe trait Pod`, `read_unaligned`, `from_raw_parts(&x as *const u8, ...)` | `zerocopy` v0.8+ (`FromBytes`/`IntoBytes`/`FromZeros`/`Unaligned`/`Immutable`/`KnownLayout`/`TryFromBytes`) or `to_le_bytes`/`from_ne_bytes`/`first_chunk` | Never derive transparent-wrapper traits (e.g., `bytemuck::TransparentWrapper`) on newtypes with extra safety invariants; use `TryFromBytes` when not all bit patterns are valid. |
| `std::mem::zeroed()` or `Box::new_zeroed().assume_init()` | Struct literal / `Default`, or `T::new_box_zeroed()?` (`zerocopy::FromZeros`) | Returning a zeroed struct/union by value does not guarantee padding or inactive bytes stay zeroed; if C `memcmp`s or hashes all bytes, zero in place (`FromZeros::zero`, `new_box_zeroed`, or `ptr::write_bytes`) and pass by pointer. |
| Manual `ptr::copy_nonoverlapping` or `transmute` on uninitialized arrays/slices | Rust 1.93/1.95 `[MaybeUninit<T>]` (`write_copy_of_slice`, `write_clone_of_slice`, `assume_init_ref`/`mut`/`drop`) & `MaybeUninit<[T; N]>` `From`/`AsRef`/`AsMut`, or safe `copy_from_slice` / `SmallVec` / `tinyvec` / `heapless` | `assume_init_*` methods remain `unsafe` and require proving every element is initialized; `write_copy_of_slice` panics on length mismatch. |
| `std::mem::transmute` for enums or callback/ref-to-ptr shims | `match` / `num_enum` / `open_enum` / `zerocopy::TryFromBytes`, safe conversion traits, or matching callback type aliases | For integer-to-enum conversions, handle unknown discriminants explicitly (e.g., return `Option<Self>`); an invalid Rust `enum` value is already UB before `match`. |
| `NonNull::new_unchecked(Box::into_raw(b))`, `NonNull::as_ref`, `ptr::offset_from` | `Box::into_non_null(b)` (Rust 1.99+), `Vec::into_parts`/`from_parts` (1.99+), `NonNull::as_ptr`, `ptr.addr().checked_sub(base.addr())`, `ptr::slice_from_raw_parts_mut` | Keep `ptr::add` when profiled hot loops rely on `inbounds` optimization; use `wrapping_add` / `wrapping_byte_add` for cold address math, logging, or mmap/MMIO offsets; `Vec::from_parts` remains `unsafe fn`. |
| Manual `alloc`/`dealloc` containers or ad-hoc `ManuallyDrop` rollback guards | `core::alloc::Allocator` (Rust 1.100+) with `Vec::new_in`/`Box::new_in`, `core::mem::DropGuard` (Rust 1.100+) with `DropGuard::dismiss`, or `#[repr(C, align(N))]` in `Vec`/`Box` | `DropGuard` guarantees rollback on `?` and unwinds (prefer `DropGuard::dismiss` over `mem::forget` so captured state drops cleanly); custom `Allocator` impls remain `unsafe trait` requiring proof under `/unsafe-rust-review`. |
| `mem::zeroed()` / `transmute_copy()` to materialize a zero-sized type (ZST) | `Default`, direct struct construction, or existing witness value; only when generic code lacks `Default`, `core::mem::conjure_zst::<T>()` (Rust 1.100+) | `conjure_zst` is `unsafe` and panics if `size_of::<T>() != 0`; **never** conjure uninhabited types (`!`) or capability/witness ZSTs (which intentionally omit `Default`/`Clone` to uphold safety invariants). |
| `unsafe impl Send` / `Sync` on types holding `!Sync` fields | Let the compiler auto-derive; use `std::sync::SyncView<T>` (Rust 1.101+) for exclusive-only `!Sync` fields, or redesign ownership (`&mut self`, `Mutex`, `Arc`) | Never wrap `&!Sync` in a `Send` raw-pointer newtype to satisfy `+ Send` async futures; `SyncView<T>` grants `&mut T` only (shared `&T` still requires `T: Sync`) and does not make `!Send` types `Send`. |
| Raw-pointer graphs, doubly linked lists, or self-referential structs | `slotmap` (generational arenas), `qcell` / `ghost-cell` (compile-time branded cells), or `yoke` / `self_cell` (self-referential owner + view) | `core::pin::UnsafePinned` (`rust-lang/rust#125735`) remains **nightly-only**; never hand-roll self-referential raw pointers under `&mut self` assuming `Pin` alone suppresses `noalias`. |
| `read_volatile` / `write_volatile` on shared RAM, or `static mut` | `AtomicU64` / `AtomicU32` / `&[AtomicU8]` with uniform width and proper ordering; `Atomic*` / `OnceLock` / `LazyLock` | Keep `read_volatile` / `write_volatile` for **MMIO hardware registers**; never mix atomic widths on overlapping bytes. |
| `std::env::set_var` / `remove_var` (unsafe in Rust 2024) | Inject config via parameters, options structs, or an env-lookup closure; use `Command::env` for child processes | Never mutate process-global env when other threads (including C/C++ runtime threads) may exist. |

## Boundary Discipline & Anti-Patterns to Reject

Even after eliminating every unnecessary `unsafe`, enforce these structural rules on what remains (details in [`./references/ffi-os-and-memory-layout.md`](./references/ffi-os-and-memory-layout.md) and [`./references/std-concurrency-and-env.md`](./references/std-concurrency-and-env.md)):

- **Keep `#![forbid(unsafe_code)]` on core modules.** Validate nullness, alignment, lengths, and discriminants once at the thin FFI/OS boundary (`ffi.rs`), convert to safe Rust slices/options/RAII wrappers, and keep raw pointers out of business logic and unit tests.
- **Reject cosmetic `unsafe` reduction.** Never replace calls to an `unsafe fn` invariant-enforcing constructor (e.g., `unsafe { Self::new_unchecked(p) }`) with direct `Self(p)` / `Self { ... }` struct-literal construction inside the same module just to lower the `unsafe` keyword count, never drop `unsafe` from a private helper by moving unchecked preconditions into comments, and never merge unrelated `unsafe` blocks solely to cut block count.
- **One narrow `unsafe` block per distinct unsafe operation.** Do not wrap surrounding null checks, bounds checks, assertions, or full closures in `unsafe { ... }`. Pair with `[lints.rust] unsafe_op_in_unsafe_fn = "deny"` and Clippy's `undocumented_unsafe_blocks`, `missing_safety_doc`, and `multiple_unsafe_ops_per_block`.
- **Hand off every remaining `unsafe` site to `/unsafe-rust-review`.** Eliminating unnecessary `unsafe` is Step 1; proving soundness on every unavoidable `unsafe {}`, `unsafe fn`, `unsafe trait`, `unsafe impl`, `unsafe extern`, and `#[unsafe(...)]` attribute is Step 2 under `/unsafe-rust-review`.

## Primary References & Provenance

- **Reference Shards:** [`./references/ffi-os-and-memory-layout.md`](./references/ffi-os-and-memory-layout.md) and [`./references/std-concurrency-and-env.md`](./references/std-concurrency-and-env.md)
- **Upstream Provenance & Citation Ledger:** [`./UPSTREAM.md`](./UPSTREAM.md)
- **License & Attribution:** [`../../NOTICE`](../../NOTICE) and [`../../LICENSE`](../../LICENSE)
- **The Rust Reference — Behavior considered undefined:** <https://doc.rust-lang.org/reference/behavior-considered-undefined.html>
- **The Rustonomicon:** <https://doc.rust-lang.org/nomicon/>
- **Rust Releases Cited (1.93–1.101):** [Rust 1.93.0](https://blog.rust-lang.org/2026/01/22/Rust-1.93.0/), [Rust 1.95.0](https://blog.rust-lang.org/2026/04/16/Rust-1.95.0/), [Rust 1.99.0](https://blog.rust-lang.org/2026/10/01/Rust-1.99.0/), [Rust 1.100.0](https://blog.rust-lang.org/2026/11/12/Rust-1.100.0/), and [Rust 1.101.0](https://blog.rust-lang.org/2026/12/24/Rust-1.101.0/)
