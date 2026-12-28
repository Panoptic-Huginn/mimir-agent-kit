# Safety Comment Criteria, Authoring Guidance, Proof Topics & Axiom Lookup

> **Origin & Modification Notice (Apache-2.0 Section 4(b)):** Adapted from [`google/rust-skills`](https://github.com/google/rust-skills) (`unsafe_rust_review/SKILL.md` @ [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/SKILL.md)), Copyright 2026 Google LLC (primary development by `@joshlf`, extensions by `@manishearth`, incorporating [`google/rust-crate-audits`](https://github.com/google/rust-crate-audits)), licensed under the [Apache License, Version 2.0](../../../LICENSE) (see [`../../../NOTICE`](../../../NOTICE), [`../UPSTREAM.md`](../UPSTREAM.md), and [`./upstream-readme.md`](./upstream-readme.md)). **Modifications by Panoptic-Huginn (2026-12-28):** Extracted `[comment.*]`, `[auth.*]`, `[topics.*]`, and `[axiom.*]` from monolithic upstream `SKILL.md` into a standalone `< 24 KB` reference shard for [`../SKILL.md`](../SKILL.md), converted the 35-row `[topics]` Pandoc `:` multiline table to valid GFM, updated the `UCG#414` cross-link to [`./references-and-hazards.md`](./references-and-hazards.md), and normalized Markdown formatting while preserving 100% of upstream rules and `[area.slug]` IDs.

## Criteria for safety comments `[comment]`

A safety comment (e.g., using `// safety:`, `// SAFETY:`, or doc comment
equivalents like `/// safety:`) must answer all five questions in this section,
plus any specialized rule that applies to the operation, such as reference
creation, FFI, global state, or target-feature-sensitive execution.

### 1. What exact unsafe operation is being justified? `[comment.operation]`

Bad:

```rust
// SAFETY: This is safe.
unsafe { ptr.add(i).read() }
```

Good:

```rust
// SAFETY:
// Justifies both:
// 1. `ptr.add(i)`
// 2. `.read()` from the resulting pointer
unsafe { ptr.add(i).read() }
```

Stricter rule: prefer one unsafe operation per unsafe block. If a block contains
multiple unsafe operations, the comment must itemize and prove each one
separately.

### 2. What contract is being discharged? `[comment.contract]`

The comment must name the contract source and the relevant obligations.

Example:

```rust
// SAFETY:
// Contract from `ptr::read`: `src` must be valid for reads, properly aligned,
// and point to an initialized `T`.
let value = unsafe { src.read() };
```

For raw pointer arithmetic:

```rust
// SAFETY:
// Contract from `ptr.add`: the offset in bytes must fit in `isize`; if the
// offset is non-zero, the original pointer must be derived from an allocation,
// and the entire range from the original pointer to the result must remain in
// bounds of that allocation without address-space wraparound.
let p = unsafe { ptr.add(i) };
```

Do not merely say "bounds checked above" unless the callee contract is only a
bounds obligation. Most pointer operations have allocation, alignment,
initialization, provenance, aliasing, and size obligations too. (For locally
derived FFI pointers and explicitly documented project-local shorthand
conventions, see `[rej.pointer-valid]` and `[evidence.project]`.)

### 3. Which premises prove the contract? `[comment.premises]`

Every premise must be classified as one of:

- Rust Reference or std axiom;
- documented dependency lemma;
- caller precondition from this function's `# Safety` section;
- implementer precondition from an unsafe trait's `# Safety` section;
- documented type invariant;
- documented module invariant;
- runtime check;
- control-flow fact;
- type-system fact;
- postcondition from a previous proved operation, or documented by a callee
  under its `# Safety` or `# Safety-usable invariant`.

Bad:

```rust
// SAFETY: `i` is in bounds.
let x = unsafe { slice.get_unchecked(i) };
```

Good:

```rust
// SAFETY:
// Contract from `get_unchecked`: `i < slice.len()`.
// Evidence: this branch is reached only after `if i < slice.len()` succeeds.
// `slice` is immutably borrowed and no intervening code can change its length.
// Therefore `i` is a valid element index for `slice` at this call.
let x = unsafe { slice.get_unchecked(i) };
```

### 4. Why do the premises still hold at this program point? `[comment.still-hold]`

The proof must account for intervening code.

Bad:

```rust
// SAFETY: We checked the length above.
unsafe { v.set_len(len) }
```

Good:

```rust
// SAFETY:
// Contract from `Vec::set_len`: `len <= capacity`, and the first `len`
// elements must be initialized.
// Evidence:
// - `len <= v.capacity()` was checked above.
// - Since that check, no code has mutated, reallocated, or moved `v`.
// - The loop initialized exactly indices `0..len` using `MaybeUninit::write`;
//   the loop counter is local and cannot be changed by external code.
// Therefore the new length exposes only initialized elements and does not exceed
// capacity.
unsafe { v.set_len(len) }
```

Many comments fail because they cite a fact that was true earlier but may have
been invalidated by mutation, reallocation, aliasing, callbacks, drops, panics,
or interior mutability.

### 5. What state changes after the unsafe operation? `[comment.state-change]`

Unsafe comments must document postconditions when the operation changes
ownership, initialization, aliasing, lifetime, pinning, or drop obligations.

Example for `ptr::read`:

```rust
// SAFETY:
// Contract from `ptr::read`: `src` is valid for reads, properly aligned, and
// points to an initialized `T`.
// Evidence: ...
// Postcondition: the value at `src` has been bitwise-copied out. Because `T`
// may be non-`Copy`, this code must not later treat the original location as an
// initialized owned `T` unless it is overwritten without first being dropped.
let value = unsafe { src.read() };
```

Postconditions are mandatory for operations such as:

- `ptr::read`
- `ptr::write`
- `ptr::copy` / `copy_nonoverlapping`
- `MaybeUninit::assume_init`
- `Vec::set_len`
- `Vec::from_raw_parts`
- `Box::from_raw`
- `slice::from_raw_parts`
- `mem::transmute`
- `ManuallyDrop` operations
- raw allocation or deallocation
- FFI calls that transfer ownership
- pin projection
- partially initialized arrays or buffers

## Authoring guidance `[auth]`

This section says how to write safety text well. Reviewers do not flag
departures from it; they flag a missing or false proposition.

### Procedure for writing a safety comment `[auth.procedure]`

When adding a `// SAFETY:` comment, follow this step-by-step procedure:

1. **Identify the unsafe operations**: Locate all `unsafe` blocks, `unsafe fn`
   calls, `unsafe impl`s, or unsafe attributes.
2. **Determine the safety contracts**: Look up the exact safety contracts for
   each operation in the Rust Reference or standard library documentation. Do
   not guess.
3. **Audit the surrounding code**: Trace the inputs, lifetime bounds, and state
   transitions of the surrounding code to ensure they satisfy the safety
   contracts.
4. **Write the proof**: Write the `// SAFETY:` comment, explaining step-by-step
   how the contracts are met using the classified premises (Axioms,
   Preconditions, Invariants, Local Facts).
5. **Verify**: Re-read the code and the proof to ensure there are no logical
   gaps.

### State only the property `[auth.property-only]`

A `Safety invariant:` comment or a `# Safety` section states propositions.
Keep the following out of it:

- **Origin.** Do not specify which constructor or operation first
  established the property.
- **Maintainers.** Do not list the sites that currently uphold the invariant.
  Each operation that might break the invariant (e.g., a write) must show
  how it maintains the invariant.
- **Dependents.** Do not list the sites that rely on the invariant. Each
  user of the invariant cites it in its `// SAFETY:` comment.
- **Rationale.** Do not justify a clause inside it. Rationale belongs in
  implementation comments separate from the proposition.

Bad (specifies the origin, lists maintainers and dependents):

```rust
struct Node {
    // Safety invariant: `buf` is null or was allocated by `self.alloc()`, the
    // allocator `Node::new_in()` installed. `push_text()` allocates through
    // `self.alloc()`; `set_literal()` allocates through the parser's allocator,
    // which is the same one; `set_info()` copies a buffer that came from any
    // other allocator. `Drop` and `set_literal()` free the previous `buf`
    // through `self.dealloc()`.
    buf: *mut u8,
}
```

Good:

```rust
struct Node {
    // Safety invariant: `buf` is null or was allocated by `self.alloc()` with
    // `Layout::array::<u8>(self.cap)`.
    buf: *mut u8,
}
```

Note that "allocated by `self.alloc()` with this layout" in this case is a part
of the property, not a mere cross-reference to an origin.

This rule also applies to a `# Safety` section. Bad (origin, rationale):

```rust
/// # Safety
///
/// `ptr` must be null or allocated by `new_in()` through `self.alloc()`,
/// because `Drop` frees it through `self.dealloc()`. Pointers from
/// `self.take_buf()` qualify.
pub unsafe fn set_buf(&mut self, ptr: *mut u8, cap: usize)
```

Good:

```rust
/// # Safety
///
/// `ptr` must be null or allocated by `self.alloc` with
/// `Layout::array::<u8>(cap)`. `self` takes ownership of the allocation.
pub unsafe fn set_buf(&mut self, ptr: *mut u8, cap: usize)
```

Note that "`self` takes ownership of the allocation" is a postcondition the
caller must know (`[doc.postconditions]`), not a statement about dependents.

### Cite a contract; do not copy it `[auth.cite-contract]`

When a function's `# Safety` requires an argument to satisfy another contract (a
type invariant, a function's postcondition, a callback's contract), link that
contract:

```rust
/// - `callback`: `None`, or a function meeting the [`CallbackTy`] `# Safety`
///   contract.
```

Do not paste the contract's text: copies drift, and an intra-doc link lets
rustdoc catch a rename.

This rule only applies to a `# Safety` section that delegates part of its
contract to another documented contract. For `// SAFETY:` proofs, a proof still
enumerates the callee's obligations and discharges them one by one
(`[comment.contract]`), except where `[evidence.project]` permits citing an
explicitly documented project-local FFI shorthand convention or
`[rej.pointer-valid]` permits bundled validity phrasing for locally derived
pointers.

## Required proof topics checklist `[topics]`

For every unsafe site, check whether each topic is relevant. If relevant, the
proof must address it explicitly.

| Topic | What the proof must establish |
| :--- | :--- |
| UB scope | Safe code cannot trigger UB through this abstraction without crossing an unsafe contract. |
| Operation identity | The exact unsafe operation or unsafe contract being discharged is named. |
| Pointer validity | Operation-specific validity: read/write, byte range, liveness, provenance/allocation, alignment. |
| Nullness | Whether null is permitted; references and slices often require non-null even for zero-size or zero-length cases when docs say so. |
| Alignment | Alignment for the accessed type, not merely byte-addressability. |
| Initialization | Memory contains initialized values where the operation reads, drops, or exposes initialized values (for uninitialized memory behind references, see [UCG#414](./references-and-hazards.md#uninitialized-memory-behind-references-ucg414-refuninit)). |
| Type validity | Values satisfy Rust validity invariants, such as valid discriminants, valid references, valid `bool`, valid `char`, valid `NonZero*`, and valid enum tags. |
| Aliasing | Shared/mutable reference rules, exclusivity, `UnsafeCell`, raw pointer interleavings, and no invalid reference creation. |
| Reference creation | Every produced reference or reference-like owner is valid at creation; narrow creation is preferred but not sufficient. |
| Mutability | No mutation through immutable/shared references except through `UnsafeCell`; no mutation of immutable bytes. |
| Allocation identity | Whole range lies in one allocation when required; allocator, layout, capacity, and alignment match when reconstructing ownership. |
| Pointer arithmetic | Same-allocation range, `isize` fit, no wraparound, no out-of-bounds projection when the API requires in-bounds. |
| Temporal scope | Each obligation states what event ends it. Do not infer that dropping a temporary reference, guard, iterator, future, or `Pin<Ptr>` ends obligations attached to the underlying allocation, pointee, or async operation. |
| Ownership | Exactly one owner is responsible for drop/deallocation; ownership transfers are explicit. |
| Drop / destructor elision | No double drop, use-after-move, or drop of uninitialized storage. Safety must not depend on a destructor running: safe code may use `mem::forget`, leak a guard or proxy, or form reference cycles. A leak may be acceptable; later safe access to invalid state is not. |
| Panic / unwind | Treat every call to caller-controlled safe code as a potential panic and reentrancy point. At each such point, invariants are either fully restored or protected so unwinding can leak but cannot expose UB, double-drop, or invalid state. |
| FFI/ABI | Correct ABI, FFI-safe representations, valid foreign contracts, unwind behavior, ownership transfer, retention behavior, callbacks, global state, and target-platform assumptions. A Rust panic reaching a non-`-unwind` ABI boundary (e.g. `extern "C"`) safely aborts after running local Rust destructors rather than unwinding across FFI; cross-boundary unwinding is UB only when a panic exits an `-unwind` ABI (e.g. `extern "C-unwind"`) into a foreign frame that cannot handle it, or when a foreign exception enters Rust across a non-`-unwind` ABI or into `catch_unwind`. |
| Global state | Global or process-wide state is assumed concurrent/reentrant unless synchronization or an explicit out-of-band guarantee proves otherwise. |
| Configuration matrix | Every supported cfg/feature/target/SIMD/allocator/debug/generated-code combination in scope is sound. |
| Concurrency | No data races; atomics, locks, or other synchronization justify shared mutation. |
| Memory ordering / happens-before | When atomics publish data or transfer ownership between threads, identify the precise synchronization edge (e.g. Release store synchronizes-with Acquire load), the data it orders, and why the chosen orderings establish the needed happens-before relationship. |
| Mixed-size / overlapping atomics | When atomic and non-atomic accesses, or differently sized atomic accesses, may refer to overlapping bytes, prove the access pattern is permitted by the documented memory model. Do not infer safety merely from each individual operation being atomic. |
| Mutex poisoning | Mutex and RwLock poisoning is advisory. If memory safety depends on a lock-protected invariant, prove the invariant is restored or inaccessible after a panic without assuming poisoning always occurs or is always checked. |
| Generic wrapper semantics | For a type that logically borrows, owns, or may drop data not represented by ordinary Rust fields, verify that its inferred variance, `PhantomData` markers, and drop-check behavior match the real lifetime and ownership contract. |
| Reentrancy | Caller-provided callbacks or trait methods cannot observe or exploit broken intermediate invariants. |
| Safe trait laws | Unsafe code does not rely on caller-provided safe trait implementations being semantically correct. |
| Dependency trust | Any reliance on safe dependency semantics is deliberate, documented when proof-relevant, and does not extend to caller-supplied code. |
| Traits | Unsafe trait implementer obligations are satisfied and not silently strengthened. |
| Pinning | Identify the pointee and the event that ends its pinning guarantee—commonly destruction of the pointee. Dropping a temporary `Pin<&mut T>` handle alone does not make the pointee movable. Projection and pinned-drop rules remain satisfied for the full required duration. |
| Layout/repr | Any layout assumption is guaranteed by `repr`, Reference, or std docs, not compiler accident. |
| Nested layout / niches | A direct representation guarantee for `A` and `B` does not automatically imply that `Outer<A>` and `Outer<B>` have the same layout, ABI, niches, or transmutability. Prove the enclosing representation from its own `repr` and documented guarantees. In particular, account for niche suppression by `UnsafeCell`. |
| Padding / object representation | When code reads, compares, hashes, serializes, transmutes, or attempts to preserve a value's raw bytes, prove that every observed byte is permitted to be read and that no claim depends on padding being initialized or preserved unless an authoritative contract guarantees it. |
| Niche/validity optimizations | Non-null/aligned/reference validity assumptions are respected even when data length is zero. |
| Integer arithmetic | Size computations are checked for overflow and documented as mathematical-integer facts where APIs require that. |
| Interior mutability | `UnsafeCell`, `Cell`, `RefCell`, atomics, locks, and global state are accounted for. |

### Copy Function-Pointer Statics `[topics.func-ptr]`

Calling a `Copy` method (such as `.expect(...)` or `.unwrap()`) on a `static
mut` holding `Option<unsafe fn(...)>` (or reading the function pointer by value)
copies the function pointer by value and does **not** create a long-lived shared
reference (`static_mut_refs` UB) across the subsequent indirect call, provided
no concurrent mutation races with the read.

## Core axiom lookup discipline `[axiom]`

When a proof relies on a Rust fact, trace it to the relevant Reference or std
documentation.

### Undefined behavior and validity `[axiom.ub]`

Use the Rust Reference for:

- the list of behavior considered undefined;
- the fact that the UB list is not necessarily exhaustive;
- dangling or misaligned place access;
- breaking pointer aliasing rules;
- mutating immutable bytes;
- producing invalid values;
- validity requirements for primitive types;
- validity requirements for references and `Box`;
- validity requirements for arrays, tuples, structs, and enums;
- layout facts guaranteed by `repr` attributes.

Example proof phrasing:

```rust
// AXIOM: The Reference requires a `bool` value to be either `0` or `1`.
// Evidence: `b` was produced by comparing two integers, not by reading raw
// bytes as `bool`. Therefore `b` is a valid `bool`.
```

### Standard-library unsafe contracts `[axiom.std]`

Use the std docs for exact contracts of standard-library unsafe APIs. Do not
approximate.

Common APIs that require exact contract extraction:

- `core::slice::from_raw_parts`
- `core::slice::from_raw_parts_mut`
- raw pointer `read`, `write`, `copy`, `copy_nonoverlapping`
- raw pointer `add`, `sub`, `offset`, `offset_from`
- `core::ptr::read_unaligned`
- `core::mem::transmute`
- `MaybeUninit::assume_init`
- `Vec::set_len`
- `Vec::from_raw_parts`
- `Box::from_raw`
- `CString::from_raw`
- `Arc::from_raw`
- `Rc::from_raw`
- allocator APIs
- `Pin::new_unchecked`
- `Pin::map_unchecked` and related projection APIs
- `NonNull::new_unchecked`
- `str::from_utf8_unchecked`
- unchecked indexing APIs
- SIMD and target-feature APIs

For each such call, copy the contract into proof obligations and discharge them
one by one.
