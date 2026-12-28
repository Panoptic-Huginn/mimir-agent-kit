# Avoiding Unsafe Rust — FFI, OS/POSIX & Memory Layout (Sections 1–3)

> **Origin & Modification Notice (Apache-2.0 Section 4(b)):** Derived from `google/rust-skills` ([`avoiding_unsafe_rust/SKILL.md`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/avoiding_unsafe_rust/SKILL.md), Sections 1–3) at commit [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/tree/c6d134241b9ffa3137e17128b187d0080b03dffc), Copyright 2026 Google LLC (authored by Luca Versari, Google LLC), licensed under the [Apache License, Version 2.0](../../../LICENSE) (see [`../../../NOTICE`](../../../NOTICE) and [`../UPSTREAM.md`](../UPSTREAM.md)). **Modifications by Panoptic-Huginn (2026-12-28):** Sharded Sections 1–3 from the monolithic upstream file into this `< 24 KB` reference manual, normalized GFM list spacing (`MD030`), and added cited Rust 1.93 / 1.95 `[MaybeUninit<T>]` slice and array APIs plus `zerocopy` v0.8+ (`Immutable`, `KnownLayout`, `TryFromBytes`) and `bytemuck::TransparentWrapper` contract details.
>
> **Navigation:** [Skill Entrypoint](../SKILL.md) | [Sections 4–6: `std` Primitives, Concurrency & Env](./std-concurrency-and-env.md) | [Upstream Provenance](../UPSTREAM.md)

## 1. C-ABI / FFI Boundary Hygiene

Even when a C ABI is unavoidable, most `unsafe` in FFI crates comes from leaking raw pointers into internal Rust code or expressing C ownership manually.

- **Convert raw pointers once at the outer `extern "C"` boundary.** Validate nullness, alignment, and lengths in a thin `ffi.rs` entry point, build `&[T]`, `&mut [T]`, `&str`, or `Option<&T>` once, and pass safe Rust types into `#![forbid(unsafe_code)]` core modules. Do not propagate raw pointers into private `unsafe fn` helpers deep inside business logic, and do not hide raw pointer dereferences behind non-`unsafe` utility wrappers.
- **Encode nullable and owned pointers in `extern "C"` signatures.** Under null-pointer optimization, `Option<&T>`, `Option<&mut T>`, and `Option<Box<T>>` match C `T*` ABI (`None` = `NULL`) while keeping safe Rust callers and null checks sound:
  - **Aliasing constraint:** Do not take `Option<&mut T>` alongside another `Option<&T>` or `Option<&mut T>` if C callers are permitted to pass aliased pointers (such as in-place `foo(buf, buf)`).
  - **Uninitialized C out-parameters:** Use `Option<&mut MaybeUninit<T>>` and call safe `out.write(...)` uniformly for every uninitialized C out-parameter (`T out; foo(&out);`). Assigning `*out = val` through `Option<&mut T>` drops the previous value in place — which is immediate UB whenever `T` has drop glue (e.g., `Option<Box<T>>`) or gains a `Drop` field later — whereas `MaybeUninit<T>` has zero runtime cost and never reads or drops the prior bytes.
  - **Optional value returns:** Prefer returning a `#[repr(C)]` struct by value (with all fields initialized to valid values when absent) over writing through nullable `*mut T` out-pointers.
- **Use handle tables instead of raw pointer-as-integer handles.** Across C or JNI boundaries, do not pass `Box::into_raw(b) as i64` and reconstruct with `Box::from_raw`, which turns stale or forged IDs into UAF/double-free. Store values in a `LazyLock<Mutex<HashMap<i64, T>>>` or generational slab (such as `slotmap`) and pass opaque integer keys so duplicate or unknown keys fail safely.
- **Shrink the FFI surface and lifecycle boilerplate:**
  - Wrap raw C handles immediately in a single RAII struct (`Drop`) rather than duplicating `unsafe { free_fn(...) }` across error branches and tests.
  - Return immutable metadata once at creation (or via out-struct) and cache it as plain Rust fields instead of making repeated `unsafe` FFI getter calls.
  - Prefer caller-allocated retry buffers (or owned RAII handles for async DMA/IO) over transferring `ManuallyDrop<Vec<T>>` across FFI or borrowing slices across asynchronous boundaries.
  - Replace `unsafe extern "C" fn` function-pointer arguments to internal helpers with a closed Rust enum dispatching to concrete functions.
  - Prefer returning updated status flags from FFI methods over invoking raw `extern "C" fn(*mut c_void, ...)` push callbacks when polling works.
  - Do not implement `Deref` / `DerefMut` on opaque C handle wrappers if callers only pass the handle by ownership or borrow; exposing `&mut C` invites `mem::swap` corruption and aliasing UB.
  - Do not add speculative `unsafe extern "C"` helpers with no production callers, and omit stub callbacks when C already null-checks optional callback slots.
- **`safe fn` inside `unsafe extern "C"`.** Mark a foreign function `safe fn` (supported in `unsafe extern` blocks across all editions since Rust 1.82) only when it is unconditionally sound for **every** type-valid argument value in **every** thread and initialization state (no pointer dereference preconditions, no data races on globals, no unwinding across `"C"`). This centralizes the proof on the declaration rather than eliminating it; audit every `safe fn` foreign declaration under `/unsafe-rust-review`.

## 2. OS / POSIX Syscalls, File Descriptors & `mmap`

Avoid writing raw `libc::*` calls or manual `unsafe extern "C"` OS bindings:

1. **Check `std` first:**
   - **Filesystem / FD duplication:** `std::os::unix::fs::chroot`, `std::os::unix::fs::FileExt::{read_at, write_all_at}` (instead of `libc::pread`/`pwrite`), `BorrowedFd::try_clone_to_owned()` (duplicates with `F_DUPFD_CLOEXEC` instead of `libc::fcntl` + `from_raw_fd`), and `std::fs::File::from(owned_fd)` + `metadata()` / `Read` / `Write`.
   - **Networking:** `std::os::unix::net::{UnixStream, UnixListener}` instead of raw `libc::send`, `libc::recv`, and `libc::listen`.
   - **Threads & stack sizing:** `std::thread::Builder::new().stack_size(...)` instead of manual stack switching (`psm::on_stack`), and `std::thread::spawn` / `std::process::Command` instead of `libc::fork` without `exec` in a multithreaded process (which risks mutex/allocator deadlocks).
   - **Process memory inspection:** `/proc/self/mem` with `FileExt::read_exact_at` (or `process_vm_readv`) instead of parsing `/proc/self/maps` and calling `slice::from_raw_parts` on raw addresses.
2. **Use safe I/O-safe POSIX crates (`rustix`, `memmap2`)** for syscalls `std` does not cover (`openat`, `fstat`/`fstatat`, `fcntl`, `fallocate`, `waitid`/`waitpid`, `pipe`, `prctl`, `mount`, `getrlimit`/`setrlimit`, `mmap`):
   - **`CommandExt::pre_exec` async-signal-safety:** `pre_exec` itself remains `unsafe`. Inside the closure, pass only pre-built `&CStr` values prepared before `fork()` — passing `&Path`, `&str`, or `&[u8]` to wrapper crates (for example, `rustix::path::Arg` on long paths) can heap-allocate a `CString` and deadlock after `fork()`. Avoid panics, formatting, locking, and dropping heap allocations inside `pre_exec`. When you only need a new Linux mount namespace without `fork`+`exec`, prefer `std::thread::spawn` + `rustix::thread::unshare_unsafe` (`rustix` 1.1+; with `UnshareFlags::NEWNS`, never `UnshareFlags::FILES` across shared fd tables) over `pre_exec` to avoid post-fork async-signal-safety hazards.
3. **Expose I/O-safety traits, not `RawFd`.** Implement `std::os::fd::AsFd` and `From<Wrapper> for OwnedFd` on descriptor-owning types, and wrap new raw descriptors in `OwnedFd` immediately so `Drop` replaces manual `libc::close`. Do not call `OwnedFd::from_raw_fd` inside a safe `pub fn` when sole ownership of the descriptor depends on unverified external or process-wide invariants (keep it `unsafe fn` or private to the trusted constructor). Remember that `AsFd` guarantees an open descriptor, **not** that a file is immutable or non-truncatable under `mmap`.
4. **Avoid `mmap` on regular host files.** Regular files can be truncated externally, causing `SIGBUS` UB and violating Rust immutability. Use `FileExt::read_at` / `write_all_at` for regular files and restrict `mmap` to dedicated character/DAX devices or cases where external mutation is impossible. Do not assume `sysconf(_SC_PAGESIZE)` alignment makes `mmap(MAP_FIXED)` safe on an arbitrary `&File` — filesystems such as `hugetlbfs` can round `offset`/`len` up to the huge-page size even without `MAP_HUGETLB`, clobbering adjacent mappings. Note that `read_at` is not atomic across concurrent writers, so protocols like seqlocks still need framing/retry validation.

## 3. Byte Casting, Zero-Init, `transmute` & Memory Layout

### Byte Reinterpretation (`zerocopy` v0.8+, `bytemuck`, and `std`)

- **Fixed-width integer decoding:** Use `bytes.get(..4)?.try_into()` + `u32::from_le_bytes` (or `slice::first_chunk`) instead of `ptr.cast::<u32>().read_unaligned()`.
- **Structured wire/header types (`zerocopy` v0.8+):** Replace hand-rolled `unsafe trait Pod` and `slice::from_raw_parts(&hdr as *const _ as *const u8, ...)` with `zerocopy` derives ([`zerocopy` docs](https://docs.rs/zerocopy/latest/zerocopy/)), which verify padding, alignment, interior mutability, and bit-pattern validity at compile time:
  - Derive `#[derive(zerocopy::FromBytes, IntoBytes, Unaligned)]` (plus `FromZeros`, `Immutable`, and `KnownLayout` in `zerocopy` v0.8+) for arbitrary-bit-pattern POD headers and wire frames.
  - Derive **`Immutable`** (`zerocopy` v0.8+) to prove at compile time that a type contains no `UnsafeCell` / interior mutability — required whenever casting shared references `&T <-> &[u8]` so concurrent mutation cannot alias a shared byte slice.
  - Derive **`KnownLayout`** (`zerocopy` v0.8+) alongside `FromBytes` / `TryFromBytes` to enable safe zero-copy casts not only for `Sized` types but also for dynamically sized slice DSTs (such as `#[repr(C)]` headers with trailing `[u8]` / `[T]` payloads) without manual pointer metadata or `slice::from_raw_parts`.
  - Derive **`TryFromBytes`** (`zerocopy` v0.8+) for structs and enums whose fields have restricted valid bit patterns (`bool`, `NonZero*`, `#[repr(u8)]` enums): `try_ref_from_bytes`, `try_mut_from_bytes`, and `try_read_from_bytes` validate bit patterns at runtime **before** forming a Rust reference, eliminating `transmute` and preventing instant UB on malformed wire inputs.
- **Transparent-wrapper soundness boundary (`bytemuck::TransparentWrapper`):** If a codebase uses `bytemuck` ([`bytemuck` docs](https://docs.rs/bytemuck/latest/bytemuck/)), derive or implement `bytemuck::TransparentWrapper<Inner>` **only** on `#[repr(transparent)]` types that satisfy every structural and semantic requirement:
  - The wrapper must contain a single non-ZST field of type `Inner` (or another transparent wrapper over `Inner`), only trivially constructible (`Zeroable`) ZST fields (such as `PhantomData`), no additional alignment requirement, and no overridden trait methods.
  - Most critically, the wrapper must impose **no safety invariants beyond `Inner`** and must not restrict mutability, pinning, or `Send`/`Sync` relative to `Inner`. Because `wrap`, `wrap_ref`, `wrap_mut`, `wrap_slice`, and `cast_ref` are public safe functions, deriving `TransparentWrapper` on an invariant-bearing newtype (analogous to unsoundly implementing `TransparentWrapper<[u8]>` for `str`) lets safe code forge invalid instances and causes immediate UB.

### Zero-Initialization & Padding Bytes

- Replace `unsafe { std::mem::zeroed() }` on structs of primitives and raw pointers with explicit struct literals (`0`, `ptr::null_mut()`) or `Default`.
- For large heap-allocated zeroed structs (avoiding stack temporaries), use `<T as zerocopy::FromZeros>::new_box_zeroed()?` (`T::new_box_zeroed()?`, which returns `Result<Box<T>, AllocError>`) instead of `Box::new_zeroed().assume_init()`.
- **C unions and padding bytes:** Initializing a single union variant with a literal leaves trailing/inactive bytes and padding uninitialized. That is fine if C only reads the active variant; if C `memcmp`s or hashes the whole object, returning a zeroed value by value (`FromZeros::new_zeroed()` or `MaybeUninit::zeroed()`) does **not** guarantee padding bytes stay zeroed across the return/move. Zero **in place** at the destination instead — using `zerocopy::FromZeros::zero(&mut dst)`, `T::new_box_zeroed()?`, or `ptr::write_bytes` on the destination — and pass a pointer/reference without moving by value.

### Avoiding `std::mem::transmute`

- **Integer-to-enum:** Write an explicit `match` returning `Option<Self>`, or use `num_enum`, `open_enum`, or `zerocopy::TryFromBytes`. Handle unknown discriminants before constructing the Rust `enum`; an invalid discriminant value is already UB before `match` runs.
- **Callback type mismatches:** Define callback type aliases using the same struct type rather than transmuting function pointers.

### Aligned Heap Buffers, `MaybeUninit` (Rust 1.93 / 1.95) & `ManuallyDrop`

- **Aligned heap buffers:** Replace manual `std::alloc::alloc_zeroed` + `dealloc` aligned buffers with a `#[repr(C, align(N))]` element type in `Vec`/`Box` (when `N` is constant), or an over-allocated `Vec<u8>` sliced at `buf.as_ptr().align_offset(align)` wrapped in a non-resizing struct that verifies `align.is_power_of_two()` and `offset != usize::MAX`.
- **Safe slice and collection replacements:** Replace manual `MaybeUninit` / `ptr::copy_nonoverlapping` shifting and copying with `slice::copy_from_slice`, `first_chunk_mut`, `rotate_left`/`rotate_right`, `VecDeque::with_capacity`, `SmallVec`, `tinyvec`, or `heapless` (which also collapses duplicated stack-array + heap-`Vec` `unsafe` branches).
- **Rust 1.93 `[MaybeUninit<T>]` slice APIs** ([Announcing Rust 1.93.0](https://blog.rust-lang.org/2026/01/22/Rust-1.93.0/)): When uninitialized buffers (such as `Vec::spare_capacity_mut()` or FFI scratch buffers) genuinely remain justified by benchmarks or C ABI constraints, eliminate raw pointer casts and manual loops with the stabilized slice methods on `[MaybeUninit<T>]`:
  - **Safe bulk writes:** `dst.write_copy_of_slice(src)` (for `T: Copy`) and `dst.write_clone_of_slice(src)` (for `T: Clone`, which drops any already-cloned elements if a subsequent `.clone()` panics) initialize `dst` safely and return `&mut [T]` — replacing manual `ptr::copy_nonoverlapping` and element-by-element drop guards. Both panic if `dst.len() != src.len()`.
  - **Typed initialization transitions:** `slice.assume_init_ref()`, `slice.assume_init_mut()`, and `slice.assume_init_drop()` replace hand-rolled `ptr::slice_from_raw_parts` / `transmute` / `ptr::drop_in_place` casts on `[MaybeUninit<T>]`. **Soundness caveat:** all three `assume_init_*` methods remain `unsafe` and require proving every element in the slice is initialized (and for `Vec::spare_capacity_mut()`, updating `vec.set_len(...)` remains `unsafe` — prefer safe `Vec::extend_from_slice` unless profiling demonstrates a bottleneck).
- **Rust 1.95 `MaybeUninit<[T; N]>` array conversions** ([Announcing Rust 1.95.0](https://blog.rust-lang.org/2026/04/16/Rust-1.95.0/)): Use the stabilized `From` / `AsRef` / `AsMut` implementations bridging `MaybeUninit<[T; N]>` with `[MaybeUninit<T>; N]` and `[MaybeUninit<T>]` (`MaybeUninit::<[T; N]>::from(arr)`, `<[MaybeUninit<T>; N]>::from(uninit_arr)`, `.as_mut()` as `&mut [MaybeUninit<T>]`) instead of `transmute` or pointer casts when initializing fixed-size stack arrays element-wise or slice-wise.
- **Delayed initialization and moving fields out of `self`:**
  - For delayed initialization of an `Unpin` field, use `Option<T>` instead of `MaybeUninit<T>` + `assume_init_mut`/`assume_init_drop`.
  - To move fields out of `self` without `ManuallyDrop` + `ptr::read`: if `Self` does not itself implement `Drop`, destructure `Self` directly; if `Self` implements `Drop` and extracts a pointer/box field, store `Option<Box<T>>` / `Option<Pin<Box<T>>>` (zero size overhead via niche) and call `.take()`.

## References

- The Rust Reference — Behavior considered undefined: <https://doc.rust-lang.org/reference/behavior-considered-undefined.html>
- The Rustonomicon: <https://doc.rust-lang.org/nomicon/>
- Announcing Rust 1.93.0 (`[MaybeUninit<T>]` slice APIs): <https://blog.rust-lang.org/2026/01/22/Rust-1.93.0/>
- Announcing Rust 1.95.0 (`MaybeUninit<[T; N]>` array conversions & references): <https://blog.rust-lang.org/2026/04/16/Rust-1.95.0/>
- `zerocopy` v0.8+ crate docs (`FromBytes`, `IntoBytes`, `FromZeros`, `Unaligned`, `Immutable`, `KnownLayout`, `TryFromBytes`): <https://docs.rs/zerocopy/latest/zerocopy/>
- `bytemuck` crate docs (`TransparentWrapper` safety contract): <https://docs.rs/bytemuck/latest/bytemuck/>
- `rustix` crate docs: <https://docs.rs/rustix/latest/rustix/>
- `memmap2` crate docs: <https://docs.rs/memmap2/latest/memmap2/>
