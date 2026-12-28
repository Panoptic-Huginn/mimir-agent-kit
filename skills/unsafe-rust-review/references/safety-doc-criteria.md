# Criteria for `# Safety` Documentation

> **Origin & Modification Notice (Apache-2.0 Section 4(b)):** Adapted from [`google/rust-skills`](https://github.com/google/rust-skills) (`unsafe_rust_review/SKILL.md` @ [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/SKILL.md)), Copyright 2026 Google LLC (primary development by `@joshlf`, extensions by `@manishearth`, incorporating [`google/rust-crate-audits`](https://github.com/google/rust-crate-audits)), licensed under the [Apache License, Version 2.0](../../../LICENSE) (see [`../../../NOTICE`](../../../NOTICE), [`../UPSTREAM.md`](../UPSTREAM.md), and [`./upstream-readme.md`](./upstream-readme.md)). **Modifications by Panoptic-Huginn (2026-12-28):** Extracted `[doc.*]` (`doc.party`..`doc.absent-impl`) from monolithic upstream `SKILL.md` into a standalone `< 24 KB` reference shard for [`../SKILL.md`](../SKILL.md), converted the `[doc.folklore]` Pandoc `:` multiline table to valid GFM, updated the `UCG#414` cross-link to [`./references-and-hazards.md`](./references-and-hazards.md), and normalized Markdown formatting while preserving 100% of upstream rules and `[area.slug]` IDs.

## Criteria for `# Safety` documentation `[doc]`

A `# Safety` section must satisfy all criteria in this section.

### 1. Name the responsible party `[doc.party]`

State whether the obligations are on the caller, implementer, linker, host
environment, foreign code, whole program, or some combination.

Use this for unsafe functions:

```rust
/// # Safety
///
/// The caller must ensure ...
```

Use this for unsafe traits:

```rust
/// # Safety
///
/// Implementors must ensure ...
```

Do not use vague subjects such as "it must be ensured." Say who must ensure it.

### 2. Be complete enough to imply soundness `[doc.complete]`

The contract must include every precondition needed to prevent UB through this
API. A proof reviewer should be able to derive the safety of every internal
unsafe operation from:

- the `# Safety` section;
- local code facts;
- documented dependency lemmas;
- documented project-local invariants;
- documented callee guarantees (`# Safety` postconditions,
  `# Safety-usable invariant`s);
- Reference and std axioms.

Do not write:

```rust
/// # Safety
/// The pointer must be valid.
```

Write the exact validity required:

```rust
/// # Safety
///
/// The caller must ensure that `ptr` is non-null, properly aligned for `T`,
/// points to `len` consecutive initialized `T` values, is valid for reads of
/// `len * size_of::<T>()` bytes, and that the entire range lies within a
/// single live allocation.
```

Pointer validity is operation-specific. A pointer is not simply "valid" in the
abstract. It may be valid for one kind of access, one byte range, one lifetime,
or one aliasing mode, but invalid for another.

### 3. Specify temporal scope `[doc.temporal]`

Every obligation must say when it must hold.

Examples:

```rust
/// The memory must remain valid for reads for the entire lifetime `'a` of the
/// returned slice.
```

```rust
/// For the duration in which the returned `&mut T` is relied upon, the pointee
/// must not be accessed through any pointer or reference whose access is not
/// permitted by the applicable mutable-reference rules. `UnsafeCell` does not
/// relax the uniqueness guarantee of `&mut`; it only permits mutation of its
/// contents through shared references.
```

```rust
/// For `!Unpin` data, the pointee must remain pinned in memory (never moved,
/// deallocated, or repurposed without dropping) until its destructor completes.
/// Dropping a temporary `Pin<&mut T>` wrapper does not release this obligation.
```

```rust
/// For this unsafe async function, `ptr` must remain valid until the returned
/// future is dropped or completes.
```

Do not say only "during the call" unless the obligation truly ends before the
function returns. Returned references, futures, iterators, guards, trait
objects, raw handles, and pinned values often extend obligations beyond the
initial call.

### 4. Specify byte ranges, allocation identity, alignment, and initialization `[doc.ranges]`

For pointer, slice, buffer, allocation, and FFI APIs, the contract must state
every relevant low-level condition:

- read validity vs write validity;
- exact byte count;
- exact element count;
- alignment for the accessed type;
- non-nullness;
- initialization state;
- Rust value validity for type `T`;
- allocation liveness;
- whether the entire range lies in one allocation;
- provenance or allocation origin when relevant;
- aliasing and exclusivity;
- mutation permissions;
- arithmetic constraints;
- maximum size constraints such as `isize::MAX`;
- no address-space wraparound;
- deallocation layout, allocator identity, and capacity when reconstructing
  ownership.

Example:

```rust
/// # Safety
///
/// The caller must ensure that:
///
/// 1. `ptr` is non-null and aligned for `T` (e.g. `NonNull::dangling()` for ZSTs or zero capacity).
/// 2. If `size_of::<T>() != 0 && cap != 0`, `ptr` was allocated by the global allocator
///    with layout `Layout::array::<T>(cap).unwrap()`, and `cap` is the allocation capacity.
/// 3. The first `len` elements are initialized valid `T` values.
/// 4. `len <= cap`.
/// 5. `cap * size_of::<T>() <= isize::MAX as usize`.
/// 6. No other owner will read, write, drop, or deallocate the allocation after
///    this function takes ownership.
```

Unlike raw pointers, Rust reference parameters (`&T`, `&mut T`) on an `unsafe
fn` already enforce non-nullness, alignment, and call-duration aliasing through
the type system. Do not require `# Safety` to restate those baseline reference
invariants; document only additional obligations (such as lifetimes or
non-aliasing extending beyond the call, or uninitialized out-parameters per
`[ref.uninit]`).

### 5. Distinguish validity, initialization, and aliasing `[doc.validity-init-aliasing]`

These are separate proof obligations.

A pointer can be:

- non-null but dangling;
- live but misaligned;
- aligned but not initialized;
- initialized but invalid for type `T`;
- valid for reads but not writes;
- valid for writes but not reads of initialized `T`;
- valid for one byte range but not another;
- valid at one time but invalid after reallocation or deallocation;
- valid for raw access but not valid for creating a reference;
- non-aliasing at one point but aliased after a callback or reentrant call.

Never collapse these into "valid pointer." State each property explicitly when
relevant. (This applies to `# Safety` contracts on `unsafe fn`; for `// SAFETY:`
comments on call sites deriving raw pointers directly from live Rust
references, owned values, or safe views, see `[rej.pointer-valid]`.)

### 6. Do not rely on folklore facts `[doc.folklore]`

Reject any proof sentence whose source is "everyone knows Rust works this way."

Examples of facts that must be grounded in Reference or std docs:

| Claimed fact | Required source |
| :--- | :--- |
| `bool` has only two valid values | Rust Reference validity rules |
| a reference must be non-null, aligned, and non-dangling | Rust Reference validity rules |
| zero-length slices still need non-null aligned pointers | `slice::from_raw_parts` / `from_raw_parts_mut` docs |
| `ptr::read` creates a bitwise copy and can cause double-use issues for non-`Copy` values | `ptr::read` docs |
| `ptr::write` does not drop the old value | `ptr::write` docs |
| unaligned packed-field raw pointer creation must avoid an intermediate reference | `ptr::read_unaligned` docs |
| `transmute` requires both source and result to be valid at their types | `mem::transmute` docs |
| `Vec::from_raw_parts` requires matching allocator layout/capacity when `cap > 0` and `size_of::<T>() > 0`; otherwise non-null aligned pointer & `len <= cap` | `Vec` docs |
| raw pointer arithmetic has same-allocation and `isize` constraints | primitive pointer docs |

The safety proof should cite or paraphrase exact contracts rather than importing
informal knowledge.

### 7. Do not impose hidden safety obligations on safe callers `[doc.hidden-obligations]`

A safe function must not require the caller to uphold unchecked memory-safety
preconditions. If such preconditions are required, the function should be
`unsafe` or the function should validate the preconditions dynamically.

Public safe API surfaces include more than `pub fn`. Public fields,
constructors, safe methods, safe trait methods, and macro-generated APIs all
count as safe API surfaces. Treat all of the following as surfaces that safe
caller code may use adversarially:

- public fields;
- public constructors and builder methods;
- public safe methods and inherent impls;
- safe trait methods and safe trait impl surfaces;
- public macros and proc macros;
- macro-generated APIs;
- re-exported APIs;
- safe callbacks, closures, comparators, allocators, and trait methods
  accepted by public APIs;
- public types whose auto traits, blanket impls, `Deref`, `Drop`, or interior
  mutability can affect unsafe invariants.

A public field is a safe mutator. A public constructor is a safe
invariant-establishing boundary. A macro-generated safe function is still a safe
function. If any such surface lets safe caller code create a value or state that
later makes internal unsafe code unsound, the abstraction is unsound unless the
condition is dynamically checked, made impossible by the type system, or moved
behind an unsafe contract.

Bad:

```rust
/// Caller must pass a pointer valid for reads of `len` elements.
pub fn from_ptr<T>(ptr: *const T, len: usize) -> &'static [T] {
    unsafe { core::slice::from_raw_parts(ptr, len) }
}
```

The caller can call this safe function with an invalid pointer. That would let
safe code trigger UB. The function is unsound.

Use a different heading for internal invariants of safe types:

```rust
/// # Invariants
///
/// `ptr` is either null or points to an allocation created by `Box<T>`.
```

Do not write a `# Safety` section for a safe API to shift unchecked
memory-safety obligations onto a safe caller.

This rule applies to private helper functions as well. Do not rely on module
privacy to hide memory-safety preconditions on a safe function. If a private
helper function must only be called under certain conditions to prevent UB, mark
it `unsafe` and document those conditions under `# Safety` (optional for a
nested `unsafe fn`, `[conv.nested-fn]`). Do not make it safe
and rely on "internal module invariants" without an explicit safety contract, as
future changes to the module might violate those invariants.

**Exception for FFI-exported functions (`extern "C"`):** The rule against safe
functions imposing unchecked preconditions applies to **safe Rust callers**.
Every call from C or C++ is already outside Rust's type-system guarantees on the
foreign side. A `pub extern "C" fn` (or Crubit/UniFFI export) that accepts
references or `Option<&T>` / `Option<&mut T>` (e.g., so `cbindgen` emits `T*`
while Rust gets automatic null checking via niche optimization) does **not**
need to be marked `unsafe extern "C" fn` if safe Rust callers cannot cause UB
through its signature:

- If a `pub extern "C" fn` takes `Option<&T>` or `Option<&mut T>`, safe Rust
  callers are already forced by the compiler to pass valid, aligned,
  non-aliasing references. Satisfying alignment, dereferenceability, and
  non-aliasing on the C/C++ side is the foreign caller's responsibility. Do
  not flag such a function for lacking `unsafe` or demand raw pointers
  `*mut T` instead of `Option<&mut T>`.
- By contrast, if a `pub extern "C" fn` accepts raw pointers (`*const T` or
  `*mut T`) and dereferences them internally without validating them, it
  **must** be marked `unsafe extern "C" fn` (with `# Safety` documentation),
  because otherwise *safe Rust* code could call it with a dangling or invalid
  pointer and trigger UB.
- For C/C++ out-parameters passed as `&mut T` or `Option<&mut T>` (which C/C++
  callers commonly pass pointing to uninitialized stack memory), apply the
  [Uninitialized memory behind references (`UCG#414`)](./references-and-hazards.md#uninitialized-memory-behind-references-ucg414-refuninit)
  rules below.
- Safe Rust APIs wrapping foreign state may rely on invariants actually
  upheld by foreign code (as a project-local FFI invariant
  `[evidence.project]` or trusted foreign contract `[evidence.deps]`, such
  as non-concurrent foreign mutation) without being `unsafe fn`, provided
  safe Rust code cannot violate them. If such an upheld foreign invariant is
  undocumented, flag incomplete documentation rather than demanding
  `unsafe fn`; if foreign code is untrusted or may concurrently mutate the
  state without synchronization, flag a soundness bug.
- When an FFI binding generator (such as UniFFI) cannot express `unsafe fn` or
  `unsafe trait` on FFI-only entry points or callback interfaces, do not treat
  the missing `unsafe` keyword on the FFI boundary itself as a soundness bug
  when foreign-side preconditions are documented. Still flag actual UB in the
  body, raw integer-to-pointer handles where the generator supports safe
  opaque objects or validated handle tables, and safe-Rust exposure outside an
  FFI-only boundary (where restricting Rust visibility or wrapping Rust-side
  adapters in `unsafe` is possible).

### 8. Do not strengthen contracts you do not own `[doc.no-strengthen]`

For unsafe functions inside traits, the implementation cannot arbitrarily
require stricter preconditions than the trait method's contract allows. A caller
who satisfies the trait-defined contract must be able to call the implementation
soundly.

Bad pattern:

```rust
unsafe trait Trait {
    /// # Safety
    /// Caller must pass any non-null pointer.
    unsafe fn f(ptr: *const u8);
}

struct Impl;

unsafe impl Trait for Impl {
    /// # Safety
    /// Caller must pass a pointer to at least 16 initialized bytes.
    unsafe fn f(ptr: *const u8) {
        // implementation relies on stronger condition
    }
}
```

The implementation has silently strengthened the trait contract. Unsafe code
using the trait may call according to the trait contract, not the
implementation's private contract. This is unsound unless the trait contract
permits the strengthening.

### 9. Separate semantic preconditions from memory-safety preconditions `[doc.semantic-vs-memory]`

A function may have ordinary semantic requirements, but memory-safety
requirements belong in `# Safety` only if violation can lead to UB.

For safe APIs, semantic preconditions must be handled safely:

- return `Result`;
- panic;
- clamp;
- ignore;
- validate;
- document as a logic error that cannot cause UB.

For unsafe APIs, the `# Safety` section must contain all unchecked memory-safety
preconditions. Do not hide memory-safety preconditions in prose under `#
Panics`, `# Errors`, examples, type names, module docs, or comments elsewhere.

### 10. Include postconditions when unsafe callers may rely on them `[doc.postconditions]`

A `# Safety` section should usually state not only what the caller must
guarantee, but also what the function guarantees in return when those
preconditions hold.

Examples:

```rust
/// If these preconditions hold, the returned slice contains exactly the `len`
/// initialized `T` values starting at `ptr`, and no safe operation on the slice
/// can mutate the memory except through `UnsafeCell`.
```

```rust
/// If these preconditions hold, this function takes exclusive ownership of the
/// allocation and will deallocate it exactly once using the original layout.
```

Postconditions are especially important for unsafe traits and unsafe
constructors whose results are later used by safe code or other unsafe proofs.

### 11. Do not rely on the absence of an impl `[doc.absent-impl]`

An `unsafe impl`'s obligation must be discharged with facts that remain true
under program extension: new crates, new types, new impls. The impl set of a
safe trait is open and extendable by safe code, and the absence of a trait
implementation on a type is not such a fact.

The suspect pattern:

```rust
/// # Safety
/// If a type implements both `UnsafeTr` and `SafeTr`, `SafeTr` must behave
/// a certain way.
unsafe trait UnsafeTr {}
```

This conditions an unsafe obligation on the behavior of a safe trait.
Whichever impl completes the pair `UnsafeTr + SafeTr` last decides soundness,
and the `SafeTr` half can be completed in safe code. Classify as follows.

Bad:

1. The unsafe trait is dyn-compatible. Downstream safe code may write:

    ```rust
    trait Sub: UnsafeTr {}
    impl SafeTr for dyn Sub { // impl that behaves incorrectly }
    ```

   `dyn Sub: UnsafeTr` holds via the built-in supertrait impl; no `unsafe`
   appears downstream. Reject the contract as designed unless the defining
   crate owns a blanket `impl<T: UnsafeTr + ?Sized> SafeTr for T` (making
   every such downstream impl a coherence error), or the unsafe trait is
   non-dyn-compatible *by construction* — an explicit dyn-incompatible
   supertrait or other property that would be a semver-breaking-change
   to remove. A bare marker trait is dyn-compatible by default.

2. A blanket `unsafe impl` over a `#[fundamental]` constructor:

    ```rust
    unsafe impl<T: UnsafeTr> UnsafeTr for Box<T> {}
    ```

   No party can discharge this. A downstream crate owning `Local` may
   soundly write `unsafe impl UnsafeTr for Local` (vacuous: `Local` has no
   `SafeTr` impl) and then, because `Box` is fundamental, legally write
   `impl SafeTr for Box<Local>` in safe code. `Box<Local>: UnsafeTr + SafeTr`
   now violates a contract that no single impl broke. Reject
   fundamental blankets under a conditional cross-trait contract unless the
   defining crate owns the matching safe-trait blanket for the same coverage
   (`impl<T: UnsafeTr> SafeTr for Box<T>`).

Iffy (accept, with an explicit label):

3. Coherence-based negative reasoning about a concrete local type:

    ```rust
    // dyn-incompatible; same safety requirements.
    unsafe trait UnsafeTr: Sized {}

    // SAFETY: `ExampleStruct` has no `SafeTr` impl in this crate, and
    // the orphan rule prevents any other crate from adding one, so the
    // conditional obligation is vacuous.
    unsafe impl UnsafeTr for ExampleStruct {}
    ```

   Sound today, but only because current coherence rules forbid the downstream
   impl. The orphan rule exists to make enforcing coherence easier, but it is
   not a stated soundness guarantee, and active proposals would weaken it.
   Accept only when cases 1 and 2 are absent (non-dyn-compatible unsafe trait,
   no fundamental blankets) and the premise is flagged as orphan-rule-reliant
   so it can be found and re-audited if coherence rules change. Flag as fragile
   and prefer a restructuring below.

Good:

- Move the constrained behavior into the unsafe trait itself, so each
  `unsafe impl` carries the obligation directly (such as by making `SafeTr`
  a supertrait, or tying the constrained behaviour to an unsafe marker
  trait which is a subtrait of both).
- Validate dynamically before unsafe reliance (check the returned value,
  then use the checked value).
- Have the defining crate own the safe trait's impl for the entire
  `T: UnsafeTr + ?Sized` coverage, closing the impl set by coherence.
- Seal the safe trait, with sealing airtight per the sealing rule.
