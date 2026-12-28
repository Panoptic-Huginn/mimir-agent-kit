# Reference Creation, Uninitialized Memory, Interior Mutability & High-Risk Hazards

> **Origin & Modification Notice (Apache-2.0 Section 4(b)):** Adapted from [`google/rust-skills`](https://github.com/google/rust-skills) (`unsafe_rust_review/SKILL.md` @ [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/SKILL.md)), Copyright 2026 Google LLC (primary development by `@joshlf`, extensions by `@manishearth`, incorporating [`google/rust-crate-audits`](https://github.com/google/rust-crate-audits)), licensed under the [Apache License, Version 2.0](../../../LICENSE) (see [`../../../NOTICE`](../../../NOTICE), [`../UPSTREAM.md`](../UPSTREAM.md), and [`./upstream-readme.md`](./upstream-readme.md)). **Modifications by Panoptic-Huginn (2026-12-28):** Extracted `[ref.creation]`, `[ref.uninit]`, `[ref.interior-mut]`, and `[hazard.*]` (`hazard.send-sync`..`hazard.edge-domain`) from monolithic upstream `SKILL.md` into a standalone `< 24 KB` reference shard for [`../SKILL.md`](../SKILL.md), replaced Pandoc custom heading-ID anchor syntax on `[ref.uninit]` with the standard GFM heading anchor, normalized Markdown formatting, and added a cited Rust 1.101.0 nightly-only status note for `UnsafePinned` (`#125735`) and `unsafe_fields` (`#132922`) while preserving 100% of upstream rules and `[area.slug]` IDs.

## Reference creation is the unsafe operation `[ref.creation]`

Creating a Rust reference-like value from raw parts is itself a safety
assertion. The operation being justified is not merely the later load, store,
slice access, or method call. The proof must establish that the reference-like
value is valid at the exact moment it is created.

This applies to creating or reconstructing:

- `&T`;
- `&mut T`;
- `&[T]`;
- `&mut [T]`;
- `&str`;
- `&CStr`;
- `Box<T>`;
- `Pin<&mut T>` or `Pin<Box<T>>`;
- trait-object references;
- any other value whose type carries Rust reference, ownership, aliasing,
  lifetime, or validity guarantees.

The proof for reference creation must establish every relevant obligation at
creation time:

- non-nullness where the reference-like type requires it;
- alignment for the referenced type;
- all pointed-to bytes are in live allocations for the full referenced extent;
- initialization and Rust value validity for the referenced type (or, if
  temporarily pointing to uninitialized memory without reading or dropping it,
  explicit documentation per
  [Uninitialized memory behind references (`UCG#414`)](#uninitialized-memory-behind-references-ucg414-refuninit));
- correct metadata for slices and trait objects;
- no violation of shared-reference immutability rules;
- no violation of mutable-reference exclusivity rules;
- the referenced value outlives the produced lifetime;
- the resulting reference does not overstate the real ownership, pinning,
  lifetime, or mutation permissions.

Prefer the narrowest reference possible, created as late as possible, and held
for the shortest possible lifetime. Do not create a broad `&mut [T]` merely to
access one element. Do not create a reference if raw pointer operations can
express the actual invariant more honestly.

Narrowness is only an auditing discipline. A narrow reference must still be
valid at the point of creation. A one-element `&mut T` is unsound if another
live reference aliases that element. A zero-length slice reference may still
need a non-null aligned pointer if the constructor's documented contract
requires it. A short-lived reference to misaligned, dangling, or aliased memory
is still UB.

Do not accept a proof that says only "the reference is as narrow as possible."
That proves at most that the author reduced the size of the assertion. It does
not prove that the assertion is true. The proof must still establish each
validity, aliasing, lifetime, and metadata obligation at creation time.

### Uninitialized memory behind references (`UCG#414`) `[ref.uninit]`

Per
[Rust Unsafe Code Guidelines Issue #414](https://github.com/rust-lang/unsafe-code-guidelines/issues/414)
(and the
[Rust Reference on undefined behavior](https://doc.rust-lang.org/reference/behavior-considered-undefined.html)),
the validity invariant of a reference (`&T`, `&mut T`, `&[T]`, `&mut [T]`) is
shallow: it does **not** depend on the initialized contents of the pointed-to
memory. Merely constructing a reference or slice reference to uninitialized
memory is **not** immediate UB, provided the pointer is non-null, properly
aligned, dereferenceable for the full extent of `T`, and obeys Rust's aliasing
rules.

However, having references temporarily point to uninitialized memory is still
risky. When reviewing or authoring code involving uninitialized memory, apply
the following distinctions strictly:

1. **Actual Soundness Violations (Undefined Behavior)**:
    - **Uninitialized stack/by-value `T` or reads**: Producing an
      uninitialized value `T` by value (e.g., an uninitialized stack variable,
      `MaybeUninit::assume_init()`, `ptr::read`, `mem::transmute`, or reading
      through `*r` before initialization) is immediate UB for any type `T`
      whose validity invariant requires initialized bytes (such as integers,
      floats, `bool`, `char`, references, `Box`, enums, or structs containing
      them).
    - **Overwriting uninitialized `&mut T` when `T` has drop glue**: Assigning
      `*r = val` through `r: &mut T` evaluates the place `*r` and drops the
      existing value in place before writing `val`. If `*r` is uninitialized
      and `T` has drop glue (`core::mem::needs_drop::<T>()`), `*r = val` drops
      uninitialized memory, which is immediate UB. Overwriting `*r = val` on
      uninitialized memory is sound **only** when `T` is `Copy` or trivially
      has no drop glue; otherwise, `ptr::write` or `MaybeUninit` is required.
    - **Exposing uninitialized references to code that assumes
      initialization**: Returning or passing `&T`, `&mut T`, `&[T]`, or
      `&mut [T]` pointing to uninitialized memory across a safe public API boundary,
      to untrusted callbacks, or to internal code that is not documented as
      accepting uninitialized references is unsound, because ordinary Rust
      code is entitled to read from `&T`/`&[T]`/`&mut T` or assign to `&mut T`
      (running drop glue). Passing or returning an uninitialized reference to
      an `unsafe` function or internal helper is only sound when that boundary
      explicitly documents that the reference may be uninitialized so the Rust
      code handling it knows not to read or drop it (e.g., using `ptr::write`
      or only assigning when `T` has no drop glue).
2. **Sound Reference Creation to Uninitialized Memory (Documentation
   Obligation)**:
    - If `&T`, `&mut T`, `&[T]`, or `&mut [T]` is created pointing to
      uninitialized memory and is **not** used unsafely (i.e., it is never
      read before initialization, never assigned via `*r = val` when `T` has
      drop glue, and never passed to code that assumes initialization), the
      code is **sound**.
    - **Review classification**: Treat undocumented creation or passing of a
      reference or slice to uninitialized memory as **Incomplete Safety
      Documentation** (the same severity and category as a missing or
      incomplete safety comment, **not** a soundness bug).
    - **Required documentation**: Require that the code document *somehow* (in
      a `// SAFETY:` comment or function/helper comment) that the reference
      may point to uninitialized memory and how it is handled safely (e.g.,
      that it is only written to via `ptr::write` or `*r = val` on a
      `Copy`/no-drop-glue type, and never read before initialization). The
      comment does **not** need to explicitly cite
      [UCG#414](https://github.com/rust-lang/unsafe-code-guidelines/issues/414)
      (though reviewers may reference UCG#414 when explaining why this pattern
      is sound). Recommend `MaybeUninit<T>` or raw pointers (`*mut T` /
      `ptr::write`) as preferred alternatives where practical, but **accept
      the code as sound** once the uninitialized state is documented.
3. **FFI Out-Parameters (`&mut T` / `Option<&mut T>`)**:
    - C and C++ callers routinely pass pointers to uninitialized stack
      variables as out-parameters (e.g., `size_t out; ffi_fn(&out);`), and
      header generators like `cbindgen` map `Option<&mut T>` to `T*` while
      failing to unwrap `MaybeUninit<T>`.
    - Accept `pub extern "C" fn` (and internal FFI helpers) that take `&mut T`
      or `Option<&mut T>` for C/C++ out-parameters when `T` is `Copy` (or has
      no drop glue) and the implementation only writes to `*out` (or
      initializes it via `ptr::write`) without reading or dropping it first.
      Because Rust code handling `*out` must know that the value may be
      uninitialized so it can handle it properly (e.g., using `ptr::write` or
      avoiding reads/drops), this should be documented *somehow* (e.g., in the
      function/helper doc comment or an enclosing comment, without needing a
      `UCG#414` citation); if completely undocumented, flag it as **Incomplete
      Safety Documentation** (not a soundness bug).

### Shared references, `UnsafeCell`, and opaque handles `[ref.interior-mut]`

`UnsafeCell` is not a general aliasing eraser. It permits interior mutation
through shared references only for a pointed-to `UnsafeCell` value itself. A
shared reference `&T` where `T` contains `UnsafeCell` allows mutating the cell
contents safely (e.g. via `Cell::set`), but creating `&mut T` while a shared
`&T` exists is still undefined behavior, even if no code reads or writes the
`UnsafeCell`. Similarly, mutating a shared reference value directly without
going through `UnsafeCell` is UB.

For zero-sized opaque FFI handles (such as `#[repr(C)]` structs containing only
`[u8; 0]` and `PhantomData`), `&T` covers zero Rust-visible bytes. Passing a
pointer derived from `&T` to a mutating foreign API does not violate Rust's
shared-reference immutability rule when all APIs exposed on `&T` support
concurrent thread-safe access and mutation on the foreign object, or when `T`
is `!Sync` (and single-threaded shared access does not invalidate active Rust
borrows). Instead, verify that `Sync` matches the foreign object's
thread-safety and that the wrapper's `# Safety` contracts do not contradict
shared mutation (flag a contradiction as incomplete documentation rather than
demanding `&mut T`).

## High-Risk Hazard Checklists `[hazard]`

Reviewers must explicitly audit the following high-risk Rust soundness hazards:

1. **`unsafe impl Send` / `unsafe impl Sync` vs. Thread-Affinity & Unsynchronized Shared Mutation `[hazard.send-sync]`**:
   `Send` allows moving a value to *another* OS thread; `Sync` (`&T: Send`)
   allows concurrent access from *multiple* OS threads. A comment claiming
   "only used on one thread" or "wrapped in thread-local storage by callers"
   does **not** make a publicly or module-accessible wrapper type safely `Send`
   or `Sync` unless the type's API prevents cross-thread transfer or
   unsynchronized interior mutation (`*mut T`, `UnsafeCell`, raw FFI handles).
2. **Safe Public/Module Functions Wrapping `unsafe` Operations `[hazard.safe-fn-wrap]`**:
   Any safe `fn` (without the `unsafe` keyword) that converts raw pointers,
   offsets, or indices into references/slices (`slice::from_raw_parts`,
   `&*ptr`, `ptr.add`, `offset_from`, `get_unchecked`) or passes
   caller-controlled pointers/lengths to FFI without validating bounds,
   alignment, non-nullness, and lifetime tying is **unsound** (it must either
   validate all preconditions at runtime or be marked `unsafe fn` with a
   `# Safety` section).
3. **Lifetime & Mutability Upgrade Scrutiny (`&self` -> `&mut T` / `'a` -> `'static`) `[hazard.lifetime-mut]`**:
   Upgrading `&self` to `&mut T` (via raw pointer casts or `UnsafeCell` without
   a runtime borrow flag, `Mutex`, or `&mut self` witness) or extending a
   lifetime `'a` to `'static` (e.g. for async tasks, threads, or callbacks)
   without guaranteeing the pointee outlives all possible uses is immediate
   aliasing or use-after-free UB.
4. **Cross-Allocation Pointer Arithmetic & Provenance `[hazard.provenance]`**:
   `ptr::offset_from`, `ptr::add`, and `slice::from_raw_parts` require both
   pointers (or the start and end of the range) to be derived from the **same
   allocation** (`allocated object`). Computing offsets between arbitrary slice
   references or separate heap allocations is immediate UB in Rust even if only
   used as a diagnostic offset. Paired ownership/allocation APIs (`into_raw*`
   and `from_raw*`, `alloc` and `dealloc`) must also preserve allocation
   identity, layout, and drop symmetry across empty (`is_empty()`) and ZST
   (`size_of::<T>() == 0`) branches.
5. **Pre-Check Against Callee/Trait Encapsulation Before Flagging `[hazard.encapsulation]`**:
   Before flagging a caller of an `unsafe` helper or macro, inspect the
   definition of the helper or trait in the same module/crate to check whether
   preconditions (such as alignment, `size_of::<T>()` bounds, or `repr(C)`) are
   already enforced by `const` assertions, trait bounds (e.g., `FromBytes`,
   `IntoBytes`, `Immutable`), or constructor invariants.

### Four-Item Edge-Domain Checklist `[hazard.edge-domain]`

Explicitly substitute these four boundary cases into every `unsafe` expression
before concluding it is sound:

1. **Zero-Sized Types & Zero Lengths (`size_of::<T>() == 0`, `len == 0`)**:
   Does `Box::into_raw` or `Vec::as_ptr` yield `NonNull::dangling()` when
   `size_of::<T>() == 0` or `cap == 0` (violating "allocated by `A`" invariants
   when `len > 0` on `[(); N]` or dropping the allocator early)? Does `len == 0`
   get passed to foreign functions that compute `len - 1` or dereference
   `ptr[0]`?
2. **Allocator Alignment & Signed/Unsigned Casts (`0 < size < align`, `c_int < 0`, `usize -> u32`)**:
   When implementing `Allocator` or `GlobalAlloc` over C
   `malloc`/`calloc`/`realloc`, can `0 < layout.size() < layout.align()` return
   an under-aligned pointer? Can a signed integer (`c_int`, `isize`, `i32`) be
   negative before `as usize`, or can `usize` truncate when cast to `u32`/`i32`?
   Are all signed/unsigned type tags handled without panicking across
   non-unwind FFI boundaries?
3. **Pointer Stride & Final-Iteration Stepping (`i == n - 1`)**:
   Does `.add(stride)` or `.offset(stride)` on the **final loop iteration**
   step more than one byte past the end of the allocation (which is immediate
   UB even if not dereferenced)?
4. **`core::mem::forget` & Drop-Based Lifetime Guards**:
   Does a safe API pass a non-`'static` borrow or pointer (`'a`) to a
   background thread, FFI callback, or hardware/DMA table and rely on `Drop` to
   stop access before `'a` ends (or implement `Deref` on a static wrapper
   without requiring `'static`)? Because `core::mem::forget` is safe, relying
   on `Drop` for soundness of borrowed lifetimes is unsound. Similarly, when a
   struct relies on field drop order to keep a backing resource guard alive for
   handles or child objects that can escape (via `Rc`/`Arc`, cloning, or
   external registration), check whether safe code can outlive the parent—and
   when one guard has this hazard, audit every sibling resource guard and raw
   handle on the same struct separately.

### Nightly-Only Status Note: `UnsafePinned` and `unsafe_fields`

> **Status Note (Cited under `[evidence.axioms]` — Rust 1.101.0):** Neither
> `UnsafePinned<T>` ([RFC 3467](https://github.com/rust-lang/rfcs/blob/master/text/3467-unsafe-pinned.md),
> tracking issue [`rust-lang/rust#125735`](https://github.com/rust-lang/rust/issues/125735),
> `#![feature(unsafe_pinned)]`) nor `unsafe_fields` ([RFC 3458](https://github.com/rust-lang/rfcs/blob/master/text/3458-unsafe-fields.md),
> tracking issue [`rust-lang/rust#132922`](https://github.com/rust-lang/rust/issues/132922),
> `#![feature(unsafe_fields)]`) is stabilized as of **Rust 1.101.0**; both remain
> **nightly-only**. Do not assume their availability or cite unstable aliasing
> or unsafe-field encapsulation guarantees in stable-Rust proofs: continue to
> enforce `[ref.interior-mut]` for aliasing, `[conv.field-invariant]` (`// Safety invariant:`)
> and module privacy for field invariants, and `[hazard.lifetime-mut]` / `[topics]`
> pinning rules for `!Unpin` and self-referential types.
