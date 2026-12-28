# Avoiding Unsafe Rust — `std` Primitives, Concurrency & Env (Sections 4–6)

> **Origin & Modification Notice (Apache-2.0 Section 4(b)):** Derived from `google/rust-skills` ([`avoiding_unsafe_rust/SKILL.md`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/avoiding_unsafe_rust/SKILL.md), Sections 4–6) at commit [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/tree/c6d134241b9ffa3137e17128b187d0080b03dffc), Copyright 2026 Google LLC (authored by Luca Versari, Google LLC), licensed under the [Apache License, Version 2.0](../../../LICENSE) (see [`../../../NOTICE`](../../../NOTICE) and [`../UPSTREAM.md`](../UPSTREAM.md)). **Modifications by Panoptic-Huginn (2026-12-28):** Sharded Sections 4–6 from the monolithic upstream file into this `< 24 KB` reference manual, fixed the upstream line-340 wrapped `+` bullet parse defect (`MD004`) and list spacing (`MD030`), and integrated cited Rust 1.99–1.101 standard library APIs (`Vec::into_parts`/`from_parts`, `DropGuard`, `Allocator`, `conjure_zst`, `SyncView<T>`) plus vetted safe-abstraction crates (`qcell`, `ghost-cell`, `slotmap`, `tinyvec`, `heapless`, `yoke`, `self_cell`) and nightly `UnsafePinned` (`#125735`) status.
>
> **Navigation:** [Skill Entrypoint](../SKILL.md) | [Sections 1–3: FFI, OS/POSIX & Memory Layout](./ffi-os-and-memory-layout.md) | [Upstream Provenance](../UPSTREAM.md)

## 4. Safe `std` Primitives, Pure-Rust Logic & Scope Hygiene

### Safe `std` Pointer, Allocation & Guard APIs

Use modern `core`/`std` APIs instead of hand-rolled pointer, allocation, and cleanup `unsafe`:

- **`Box::into_non_null(b)`** (Rust 1.99+) instead of `unsafe { NonNull::new_unchecked(Box::into_raw(b)) }`.
- **`Vec::into_parts` / `Vec::from_parts`** (Rust 1.99.0, [`std::vec::Vec::into_parts`](https://doc.rust-lang.org/std/vec/struct.Vec.html#method.into_parts)) — and their allocator-aware counterparts `into_parts_with_allocator` / `from_parts_in` — instead of `into_raw_parts` / `from_raw_parts` + `NonNull::new_unchecked`, preserving `NonNull<T>` in the type signature. **Soundness caveat:** `Vec::from_parts` remains `unsafe fn` and requires proving matching allocator, layout, length `<= capacity`, and ownership under `/unsafe-rust-review`.
- **`core::alloc::Allocator`** (Rust 1.100.0, [`std::alloc::Allocator`](https://doc.rust-lang.org/std/alloc/trait.Allocator.html)): Prefer `Allocator`-parameterized standard collections (`Vec::new_in`, `Box::new_in`, arena/bump/pool allocators) over hand-rolled `std::alloc::alloc` / `dealloc` + custom `Drop` containers when custom placement or bounded pools are required. **Soundness caveat:** implementing `Allocator` itself remains an `unsafe trait` requiring full soundness review under `/unsafe-rust-review`.
- **`core::mem::DropGuard`** (Rust 1.100.0, [`std::mem::DropGuard`](https://doc.rust-lang.org/std/mem/struct.DropGuard.html)): Wrap state with `DropGuard::new(inner, |inner| ...)` for deterministic cleanup or invariant rollback on early `?` returns and panics, and disarm on success with `DropGuard::dismiss(guard)`. `DropGuard` implements `Deref` / `DerefMut` and replaces ad-hoc `ManuallyDrop` / `mem::forget` unwind guards cleanly (prefer `DropGuard::dismiss` over `mem::forget` so variables captured by the cleanup closure are dropped rather than leaked).
- **`core::mem::conjure_zst`** (Rust 1.100.0, [`std::mem::conjure_zst`](https://doc.rust-lang.org/std/mem/fn.conjure_zst.html)): Avoid conjuring ZSTs whenever `Default`, direct struct construction, or passing a witness value works. Only in generic code that legitimately knows `T` is an inhabited ZST without a `Default` bound, prefer `conjure_zst::<T>()` over `mem::zeroed()` / `MaybeUninit::uninit().assume_init()` / `transmute_copy()` (it panics if `size_of::<T>() != 0`). **Critical soundness caveat:** `conjure_zst` is `unsafe` and must **never** be called on uninhabited types (`!`, zero-variant enums) or on **capability/witness ZSTs** (private-field CPU-feature witnesses, branded tokens like `GhostToken`, or initialization proofs that intentionally omit `Default`/`Clone` to gate unsound operations) — conjuring such a token forges its proof and causes UB.
- **`NonNull::as_ptr()`** instead of `unsafe { NonNull::as_ref() }` just to obtain a raw pointer (avoids creating an intermediate reference).
- **`core::ptr::slice_from_raw_parts_mut(ptr, len)`** instead of `unsafe { slice::from_raw_parts_mut(ptr, len) }` when constructing a `*mut [T]` for `Box::from_raw`.
- **Strict-provenance slice containment checks:** `tail.cast::<u8>().addr().checked_sub(base.as_ptr().addr())` + `slice.get(offset..)` instead of `unsafe { tail.offset_from(base) }` when checking whether an FFI pointer falls inside a slice.
- **Wrapping vs. in-bounds pointer arithmetic:** `ptr.wrapping_add(n)` / `ptr.wrapping_byte_add(n)` for cold address arithmetic, logging/comparison, or `mmap`/MMIO offsets outside a single Rust allocated object. Note that `wrapping_add` is not strictly better than `ptr::add`: `ptr::add` emits LLVM `inbounds` metadata that can enable optimizations in profiled hot loops, and neither removes the bounds/alignment/liveness proof required when dereferencing.
- **Permanent `'static` test buffers:** `Box::leak(slice)` (rooted in a `static` if leak-checked) instead of `slice::from_raw_parts` to create permanently leaked `'static` test buffers — do **not** use `Box::leak` if you later reconstruct `Box` with `Box::from_raw`.
- **Exclusive `UnsafeCell` access:** `UnsafeCell::get_mut()` when you already hold `&mut UnsafeCell<T>`, instead of `unsafe { &mut *cell.get() }` or `as_mut_unchecked()`.
- **Secret memory scrubbing:** `zeroize::Zeroize` instead of hand-rolled `ptr::write_volatile` + `compiler_fence` memory-scrubbing loops (note that `Vec::zeroize` also zeroes spare capacity, not just initialized `len` — stronger scrubbing, not identical codegen).

### Pure-Rust Logic & Unprofiled Micro-Optimizations

- **Keep pure computation in safe Rust.** Do not cross FFI for simple string splitting, ASCII/UTF-8 counting, hex/base64 encoding (`hex`/`base64` crates), `HashSet` deduplication, or stateless checksums.
- **Skip unprofiled micro-optimizations and pointer tricks.** Prefer:
  - Safe slice indexing (`slice.first()`, `slice.last()`, `slice.get(..)`, `split_first`, `split_first_chunk`) over `get_unchecked`.
  - `str::to_ascii_uppercase` over `from_utf8_unchecked`.
  - `JFloatArray::get_region` over JNI `get_elements_critical`.
  - Safe `unreachable!()` / `.expect(...)` over `std::hint::unreachable_unchecked()` / `unwrap_unchecked()` on cold paths, locked paths, or wildcards `_ =>` over foreign enums received as integers or open newtypes. Note two caveats: (1) if a foreign value is already a closed Rust `enum`, an unknown discriminant is UB *before* the `match`, so receive an integer or open newtype at FFI instead; (2) across async combinators, atomics, or helpers containing error-logging paths that block inlining unless outlined into `#[cold] #[inline(never)]`, LLVM often retains `unreachable!()` panic stubs or bounds checks, so check optimized disassembly before claiming zero codegen delta on a hot path.
  - Safe tuple keys instead of raw-pointer bit-packing.
  - By-value proxy structs `Field<'a>(&'a Row, usize)` instead of DST fat-pointer punning just to implement `Index`.
  - Two-phase APIs (e.g., `poll_advance` + `current`) instead of casting `&mut Self` through `ptr::from_mut` to work around borrow-checker NLL limits.

### Factor Unavoidable `unsafe` & Localize Proofs

- **Minimize each `unsafe` block.** Wrap only the exact unsafe operation — prefer multiple small `unsafe` blocks over one large block, and never wrap surrounding assertions, null checks, or whole closures.
- **Encapsulate non-local invariants.** When code relies on non-local properties, encapsulate the `unsafe` in a small struct with private fields and a documented struct-level safety invariant (`// Safety invariant: ...`), and uphold that invariant at every constructor and mutator.
- **Anti-pattern — cosmetic `unsafe` removal via direct construction:** Do **not** replace calls to an `unsafe fn` invariant-checking constructor (such as `unsafe { Self::new_unchecked(p) }`, `Self::from_raw(p)`, or a private `unsafe fn new()`) with direct `Self(p)` / `Self { ... }` struct-literal construction inside the same module just to lower the `unsafe` keyword count (and likewise do not drop `unsafe` from a private helper by moving its exact unchecked preconditions into a plain comment, or merge unrelated `unsafe` blocks just to cut block count). The same safety invariant still spans the module's privacy boundary; bypassing the `unsafe fn` funnel only removes the compiler-enforced `unsafe` marker and `// SAFETY:` site check, making documentation and auditability worse. Keep the `unsafe fn` funnel (or place the type in a tight submodule whose sole entry point is that constructor).
- **Eliminate proof repetition cleanly.** If many `unsafe` sites in a file repeat the same preconditions, first extract a shared helper or wrapper struct. Where repetition truly remains, write one complete per-file/module comment documenting the shared invariant and cite it from each `// SAFETY:` comment alongside any call-site-specific conditions — never use repetition as an excuse for terse or incomplete proofs. Every newly introduced or refactored `unsafe fn` (even private) and `unsafe extern "C"` boundary must carry a complete, self-contained `# Safety` section (without relying on links to private internals), and any claimed foreign-header contract must be verified against the actual header rather than copied from an existing comment.

## 5. Concurrency, `Send`/`Sync`, Shared Memory, `Pin` & Vetted Crates

### `Send` / `Sync` Discipline & `std::sync::SyncView<T>`

- **Do not write redundant or unsound `unsafe impl Send` / `Sync`.** Omit manual impls when all fields already auto-derive them (use `PhantomData<fn() -> T>` when an unused type parameter suppresses auto-traits). Never wrap `&T` (where `T: !Sync`) in a `Send` raw-pointer newtype to make an async future `Send` — take `&mut self` (since `&mut T: Send` when `T: Send`), add `Mutex`/`RwLock`, or drop `+ Send`. Never mark single-waiter handles `Sync`; take `self` by value or `&mut self` instead.
- **Use `std::sync::SyncView<T>` for exclusive-only `!Sync` fields (Rust 1.101.0):** [`std::sync::SyncView`](https://doc.rust-lang.org/std/sync/struct.SyncView.html) (re-exported from `core::sync::SyncView`) unconditionally implements `Sync` even when `T: !Sync`, because it exposes mutable/exclusive access (`AsMut`, `from_mut`, `from_pin_mut`, `as_pin_mut`, `into_inner`) while gating shared `&T` access (`AsRef`, `as_pin_ref`) strictly behind `T: Sync`. Use `SyncView<T>` instead of hand-rolling `unsafe impl Sync` when a struct must be `Sync` yet only ever accesses a `!Sync` field (such as a `Future`, channel receiver, or `Cell`-bearing state) via `&mut self` or `Pin<&mut self>`. **Soundness caveat:** `SyncView<T>` does not enable concurrent `&T` reads on `!Sync` types (it withholds `&T` entirely), and it does not make `!Send` types `Send`.

### Atomics vs. MMIO Volatile

- **Use atomics for shared RAM, volatile only for MMIO.** Replace `static mut` with `Atomic*`, `OnceLock`, or `LazyLock`. For lock-free shared-memory buffers (such as seqlocks), model headers and payloads with `AtomicU64`/`AtomicU32`/`&[AtomicU8]` instead of `read_volatile` / `write_volatile` on non-atomic pointers: use **uniform atomic width** on overlapping bytes (never mix `AtomicU8` and `AtomicU64`) and proper `Acquire`/`Release` ordering on sequence counters. Reserve `read_volatile` and `write_volatile` for **MMIO hardware registers** with side effects.

### `Pin` Projection, Capability Witnesses & Vetted Crates

- **Avoid manual `Pin` projection and raw-pointer interior mutability.** Accept `Pin<&mut T>` directly rather than calling `Pin::new_unchecked`, use `pin-project` (`#[pin]` + `#[pinned_drop]`) or `pin-project-lite` (`#[pin]` + `impl PinnedDrop` inside `pin_project!`) for structural field projection instead of `map_unchecked_mut` or `Pin::into_inner_unchecked`, use safe `Pin::as_ref().get_ref()` or `Pin::into_ref(self).get_ref()` when only `&Self` is needed, use safe `Pin::set` to replace `Unpin` values, do not assume `!Sized` prevents moving out of `&mut T`, and never fabricate `&mut *self.raw` under `&self` on a `Sync` type.
- **Prefer safe types over `unsafe trait`.** Model compile-time/runtime capabilities (such as CPU feature tokens) as zero-sized witness structs with a private `()` field and a safe trait, separate key indirection into a safe trait rather than aliasing keys on `Option<T>` or `dyn Trait`, and add `PhantomData<&'a _>` lifetimes to handles instead of governing `'static` handles with an `unsafe trait`.
- **Reach for vetted safe-abstraction crates before writing raw-pointer data structures:**
  - **Graphs, cyclic structures & aliased mutation without raw pointers:**
    - [`qcell`](https://docs.rs/qcell/latest/qcell/) (`QCell`, `TCell`, `TLCell`, `LCell`) and [`ghost-cell`](https://docs.rs/ghost-cell/latest/ghost-cell/) (`GhostToken` + `GhostCell`): decouple ownership tokens from aliased cells so graph/tree/linked-list mutation is checked statically at compile time with zero runtime `RefCell` overhead.
    - [`slotmap`](https://docs.rs/slotmap/latest/slotmap/): generational arena with versioned keys providing O(1) insert/lookup/delete without raw pointers, ABA stale-index bugs, or `Rc`/`Arc` cycles.
  - **Inline and `#![no_std]` small buffers without hand-rolled `MaybeUninit`:**
    - [`tinyvec`](https://docs.rs/tinyvec/latest/tinyvec/): `#![forbid(unsafe_code)]` inline/spilling vectors (`TinyVec`, `ArrayVec`) for `T: Default` types (zero `unsafe` inside the crate; trade-off: requires `Default` unlike `smallvec`).
    - [`heapless`](https://docs.rs/heapless/latest/heapless/): fixed-capacity stack/`static` `Vec`, `String`, `Deque`, and maps for `#![no_std]` and bounded real-time systems with zero heap allocation.
  - **Self-referential structs without aliasing UB:**
    - [`yoke`](https://docs.rs/yoke/latest/yoke/): pairs zero-copy borrowed views (`Yokeable`) with their owning `StableDeref` backing cart inside one movable value.
    - [`self_cell`](https://docs.rs/self_cell/latest/self_cell/): safe macro-generated owner + dependent-borrow structs.
    - **Nightly status caveat:** `core::pin::UnsafePinned` ([rust-lang/rust#125735](https://github.com/rust-lang/rust/issues/125735), RFC 3467) remains **nightly-only** (`#![feature(unsafe_pinned)]`) as of Rust 1.101.0. Do not hand-roll self-referential raw pointers inside a struct passed as `&mut self` assuming `Pin` alone suppresses LLVM `noalias`; prefer `yoke`, `self_cell`, or offset/index representations.

## 6. Process-Global Environment Mutation

In Rust 2024, `std::env::set_var` and `std::env::remove_var` are `unsafe` because concurrent `getenv` calls in other threads (including C/C++ runtime threads) cause UB.

- **Production code:** Store runtime configuration in an in-memory options struct initialized once from `std::env::var`, rather than writing config back into the process environment.
- **Unit tests:** Inject configuration explicitly via function parameters, an options struct, or an env-lookup closure (`impl Fn(&str) -> Option<String>`). When testing real environment-variable handling end-to-end, spawn a child process with `std::process::Command::env` / `env_remove`.

## References

- The Rust Reference — Behavior considered undefined: <https://doc.rust-lang.org/reference/behavior-considered-undefined.html>
- The Rustonomicon: <https://doc.rust-lang.org/nomicon/>
- Announcing Rust 1.99.0 (`Box::into_non_null`, `Vec::into_parts`/`from_parts`): <https://blog.rust-lang.org/2026/10/01/Rust-1.99.0/>
- Announcing Rust 1.100.0 (`DropGuard`, `Allocator`, `conjure_zst`): <https://blog.rust-lang.org/2026/11/12/Rust-1.100.0/>
- Announcing Rust 1.101.0 (`SyncView`): <https://blog.rust-lang.org/2026/12/24/Rust-1.101.0/>
- `std::sync::SyncView`: <https://doc.rust-lang.org/std/sync/struct.SyncView.html>
- `std::mem::DropGuard`: <https://doc.rust-lang.org/std/mem/struct.DropGuard.html>
- `std::alloc::Allocator`: <https://doc.rust-lang.org/std/alloc/trait.Allocator.html>
- `std::vec::Vec::into_parts`: <https://doc.rust-lang.org/std/vec/struct.Vec.html#method.into_parts>
- `std::mem::conjure_zst`: <https://doc.rust-lang.org/std/mem/fn.conjure_zst.html>
- `UnsafePinned` tracking issue (`#125735`, nightly-only): <https://github.com/rust-lang/rust/issues/125735>
- Vetted crate documentation: [`qcell`](https://docs.rs/qcell/latest/qcell/), [`ghost-cell`](https://docs.rs/ghost-cell/latest/ghost-cell/), [`slotmap`](https://docs.rs/slotmap/latest/slotmap/), [`tinyvec`](https://docs.rs/tinyvec/latest/tinyvec/), [`heapless`](https://docs.rs/heapless/latest/heapless/), [`yoke`](https://docs.rs/yoke/latest/yoke/), [`self_cell`](https://docs.rs/self_cell/latest/self_cell/)
