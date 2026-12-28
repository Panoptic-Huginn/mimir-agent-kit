# Reject Patterns and Dependency / Caller-Code Trust Rules

> **Origin & Modification Notice (Apache-2.0 Section 4(b)):** Adapted from [`google/rust-skills`](https://github.com/google/rust-skills) (`unsafe_rust_review/SKILL.md` @ [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/SKILL.md)), Copyright 2026 Google LLC (primary development by `@joshlf`, extensions by `@manishearth`, incorporating [`google/rust-crate-audits`](https://github.com/google/rust-crate-audits)), licensed under the [Apache License, Version 2.0](../../../LICENSE) (see [`../../../NOTICE`](../../../NOTICE), [`../UPSTREAM.md`](../UPSTREAM.md), and [`./upstream-readme.md`](./upstream-readme.md)). **Modifications by Panoptic-Huginn (2026-12-28):** Extracted `[rej.*]` (`rej.pointer-valid`..`rej.other-body`, including `[rej.miri-passes]`) and `[dep.*]` (`dep.selected`..`dep.hostile`) from monolithic upstream `SKILL.md` into a standalone `< 24 KB` reference shard for [`../SKILL.md`](../SKILL.md) and normalized Markdown list/whitespace formatting to GFM while preserving 100% of upstream rules and `[area.slug]` IDs.

## Reject patterns `[rej]`

The following patterns should fail review.

### 1. "Pointer is valid" `[rej.pointer-valid]`

Reject:

```rust
// SAFETY: `ptr` is valid.
unsafe { ptr.read() }
```

Require:

```rust
// SAFETY:
// Contract from `ptr::read`: `ptr` must be properly aligned, valid for reads of
// `size_of::<T>()` bytes, and point to an initialized `T`.
// Evidence:
// - ...
```

For slices or ranges, require the full range:

```rust
// SAFETY:
// `ptr` is non-null, aligned for `T`, valid for reads of
// `len * size_of::<T>()` bytes, points to `len` initialized `T`s, and the full
// range lies in one live allocation.
```

**Exception for pointers derived locally from live Rust references, values, or
safe views:** When a raw pointer is created directly in local code from a safe
Rust reference (`&x`, `&mut x`), owned value, slice (`s.as_ptr()`), or safe
view/wrapper type whose documented representation guarantees a live pointee,
non-nullness, alignment, dereferenceability, and initialization follow
mechanically from the source type. Do not reject concise bundled phrasing such as
`"valid, non-null pointer"`, `"valid <T> pointer"`, or `"live
reference-equivalent pointer"`, and do not demand separate clauses for
`aligned`, `dereferenceable`, `initialized`, or `single allocation` unless a
specific hazard applies (such as `#[repr(packed)]`, `MaybeUninit`,
zero-length/ZST slices, pointer arithmetic, or casting to a stricter type).

Concise FFI comments must still establish the properties that vary across calls
and are not implied by the source type alone:

1. **Nullability and validity**: one brief phrase covering each raw pointer
   argument.
2. **Temporal scope and non-retention**: whether the pointee only needs to
   outlive the call without being retained, or must remain live longer or
   transfers ownership.
3. **Type-erased casts**: why `*const c_void`/`*mut c_void` or a reinterpreted
   pointer matches the callee's expected concrete type.
4. **Non-trivial aliasing or mutability**: when shared/mutable aliasing rules
   are not self-evident from `&T`/`&mut T`.

### 2. "Caller guarantees it" `[rej.caller-guarantees]`

Reject:

```rust
// SAFETY: The caller guarantees this.
unsafe { callee(ptr, len) }
```

Require:

```rust
// SAFETY:
// Contract from `callee`: requires P, Q, and R.
// By this function's `# Safety` contract, the caller guarantees P and Q.
// Local check `len <= cap` plus invariant I imply R.
// No intervening code can invalidate P, Q, or R.
// Therefore all obligations of `callee` are satisfied.
unsafe { callee(ptr, len) }
```

### 3. "Miri passes" `[rej.miri-passes]`

Reject as proof:

```rust
// SAFETY: Miri passes.
unsafe { ... }
```

Miri, fuzzing, sanitizers, compiler lints, tests, model checking, and examples
are bug-finding or confidence-building tools. They are not axioms and do not
replace a proof. Similarly, while `const { assert!(...) }` is a valid proof
premise for the safe expression it asserts (for example, `N > 5` or `size_of`),
an `unsafe` operation passing `const` evaluation (CTFE) does not prove it is
sound or substitute for a documented layout or UB guarantee.

Acceptable use:

```rust
// Not a proof premise: Miri tests cover this path. The proof is above.
```

A test provides evidence only if it would actually fail if UB is present. For
example, a test that builds a reference from a dangling pointer but never loads
through it does execute UB, but would likely pass under ASan nevertheless.

### 4. "Zero length means null is fine" `[rej.zero-len-null]`

Reject for slice references:

```rust
// SAFETY: `len == 0`, so null is okay.
let s = unsafe { core::slice::from_raw_parts(core::ptr::null(), 0) };
```

The standard-library slice constructors require non-null aligned pointers even
for zero-length slices and ZSTs. Use a proper dangling-but-non-null aligned
pointer where the API permits it.

When a pointer is guaranteed non-null by a trusted library or specification
invariant rather than a runtime check, require documenting that invariant in
`// SAFETY:` (or, when checking defensively, fail closed with an assertion or
error, or map `(null, 0)` to `&[]` where empty is valid). Never recommend
silently skipping or dropping data on a null pointer, as masking a violated
invariant can introduce logic or security bugs.

### 5. Packed field address through intermediate reference `[rej.packed-ref]`

Reject:

```rust
let p = &packed.field as *const Field;
let value = unsafe { p.read_unaligned() };
```

Creating the intermediate reference to a packed field may itself violate
alignment requirements. Use raw address-of syntax when forming a raw pointer for
unaligned access:

```rust
let p = &raw const packed.field;
let value = unsafe { p.read_unaligned() };
```

### 6. "Transmute because same size" `[rej.transmute-size]`

Reject:

```rust
// SAFETY: Same size.
let b: B = unsafe { core::mem::transmute::<A, B>(a) };
```

Require proof that:

- source and destination have the same size;
- the source value is valid at type `A`;
- the resulting bits are valid at type `B`;
- alignment and layout assumptions are documented;
- pointer/integer provenance assumptions are valid;
- ownership and drop obligations are not duplicated or lost;
- there is no safer conversion.

`transmute` is a last-resort operation. Same size is necessary but not
sufficient. Transmuting between types without a documented layout guarantee is
unsound—even inside a `const` check—not merely a missing safety comment.

#### Non-Compositionality of Niches and Outer Layouts

Never assume that layout equivalence of inner types composes to outer types:

- Although `UnsafeCell<T>` and `MaybeUninit<T>` have identical size and alignment
  to `T`, wrapping `T` inside them inhibits or changes niche optimizations for
  enclosing types.
- For example, `Option<core::ptr::NonNull<u8>>` is 8 bytes due to null-pointer
  niche optimization, whereas
  `Option<core::cell::UnsafeCell<core::ptr::NonNull<u8>>>` or
  `Option<core::mem::MaybeUninit<core::ptr::NonNull<u8>>>` may be 16 bytes.
- Transmuting between `Outer<T>` and `Outer<UnsafeCell<T>>` or
  `Outer<MaybeUninit<T>>` is unsound unless the layout of the entire outer type
  is explicitly proved.

#### Padding and Raw Byte Access

When code reads, compares, hashes, serializes, or transmutes raw struct bytes:

- Padding bytes are uninitialized by default and not preserved across typed
  moves/copies.
- Reading or hashing `size_of::<T>()` raw bytes behind `&T` is invalid whenever
  `T` contains uninitialized padding.
- Fieldwise operations should be preferred over whole-object raw byte
  operations.

### 7. "Vec owns this pointer" `[rej.vec-owns]`

Reject:

```rust
// SAFETY: This came from a Vec.
let v = unsafe { Vec::from_raw_parts(ptr, len, cap) };
```

Require proof of:

- **When `size_of::<T>() != 0 && cap != 0`**:
  - original allocator identity;
  - exact allocation layout (`Layout::array::<T>(cap)`);
  - alignment equality, not merely compatibility;
  - capacity from the original allocation;
  - allocation size constraints (`cap * size_of::<T>() <= isize::MAX as usize`);
- **When `size_of::<T>() == 0 || cap == 0`**:
  - `ptr` is non-null and suitably aligned for `T` (e.g.
    `NonNull::dangling()`);
  - no heap allocation required;
- **In all cases**:
  - `len <= cap`;
  - first `len` elements initialized;
  - ownership transfer;
  - no other owner will use or deallocate the allocation;
  - no double-drop or use-after-free path.

#### Sequencing Ownership Transfer

Prefer a consuming standard-library or project API such as `into_raw` or
`into_raw_parts` that ends the old ownership state while yielding the raw
components.

When manual extraction is unavoidable, disable the old owner's automatic `Drop`
(e.g. using `std::mem::ManuallyDrop`) before constructing any replacement owner.
After the replacement owner exists, do not read, move, pass, forget, or
otherwise use the invalidated old value. Audit every possible panic and
early-return point: failure may leak, but must not create two destructors for
the same resource or permit access through an invalid owner.

### 8. Safe trait law relied on for memory safety `[rej.trait-law]`

Reject:

```rust
// SAFETY: `iter.len()` tells us exactly how many elements will be yielded.
unsafe {
    write_items_without_capacity_checks(iter, dst, iter.len());
}
```

A caller-provided safe trait implementation may lie unless the property is
enforced by an unsafe trait contract, trusted dependency implementation, dynamic
validation, or the type system.

Require:

```rust
// SAFETY:
// This proof does not rely on caller-provided `ExactSizeIterator::len` for
// memory safety. Capacity is checked before every write, and `set_len` is called
// only for the number of elements actually initialized.
```

### 9. Callback cannot panic or reenter `[rej.no-panic]`

Reject:

```rust
// SAFETY: The callback just fills the buffer.
callback(&mut tmp);
unsafe { tmp.set_len(n) }
```

A caller-provided safe callback may panic, reenter, or mutate reachable state
through safe mechanisms. If invariants are temporarily broken, use guards or
avoid callbacks until invariants are restored.

### 10. Dependency trust confused with caller trust `[rej.dep-vs-caller]`

Reject:

```rust
v.sort_by(caller_comparator);
// SAFETY: `Vec::sort_by` sorts the vector, so binary search invariants hold.
unsafe { rely_on_sortedness_for_memory_safety(&v) }
```

`Vec::sort_by` may be trusted as a std dependency, but the caller-provided
comparator is not trusted for memory-safety-relevant semantic correctness. If
sortedness is memory-safety-critical, validate it or require an unsafe contract.

### 11. Proof by reading another function's body `[rej.other-body]`

Reject proofs that refer to the implementation (body) of another function
(including a caller, a callee, or a callback being passed around).

Exception: closures and `fn` items nested inside the function under review are
local code, and the proof may rely on their bodies (`[conv.nested-fn]`).
Stating the fact on the nested item is still preferred.

Require facts about other functions to be established in their documentation
comments. Unsafe functions state their postconditions in the `# Safety` section.
Safe functions use the `# Safety-usable invariant` section. Proofs cite these
facts. This applies equally to private helpers and private fields in other types
or crates: do not discharge a callee's `# Safety` precondition by citing internal
checks in its body, or rely on relationships with private fields of safe types
without a documented `# Safety-usable invariant`. Neither accept nor recommend
proofs that cite undocumented internals.

Given:

```rust
/// # Safety
///
/// `callback` must be `None` or a function that, when called with a `ctx` that
/// points to a live `Ctx` and that nothing else accesses for the duration of
/// the call, returns null or an unlinked node allocated through `ctx`'s
/// allocator. The parser takes ownership of the returned node.
pub unsafe fn register_callback(
    reg: &mut Registry,
    callback: Option<unsafe extern "C" fn(*mut Ctx) -> *mut Node>,
);
```

Reject:

```rust
/// # Safety
///
/// `ctx` must point to a live `Ctx` that nothing else accesses for the
/// duration of the call.
pub unsafe extern "C" fn my_callback(ctx: *mut Ctx) -> *mut Node { ... }

// SAFETY: The implementation of `my_callback` meets `register_callback`'s
// contract: it returns null or an unlinked node allocated through `ctx`'s
// allocator.
unsafe { register_callback(reg, Some(my_callback)) };
```

Accept:

```rust
/// # Safety
///
/// `ctx` must point to a live `Ctx` that nothing else accesses for the
/// duration of the call.
///
/// If these preconditions hold, returns null or an unlinked node allocated
/// through `ctx`'s allocator.
pub unsafe extern "C" fn my_callback(ctx: *mut Ctx) -> *mut Node { ... }

// SAFETY: `my_callback`'s `# Safety` preconditions are those
// `register_callback`'s contract guarantees its caller provides, and its
// postcondition is what that contract requires of the return value.
unsafe { register_callback(reg, Some(my_callback)) };
```

## Safe dependency and caller-provided code review rules `[dep]`

### Rule A: Intentionally selected safe dependencies may be trusted as documented `[dep.selected]`

When this crate intentionally uses a safe dependency API, the proof may assume
the API behaves as documented.

Examples:

```rust
let mut v = vec![3, 1, 2];
v.sort();
// A proof may assume the standard library sort implementation performs its
// documented operation, subject to the behavior of the `Ord` implementation.
```

```rust
let n = trusted_dependency::parse_header(bytes)?;
// A proof may rely on `parse_header` returning the documented result if this
// crate has intentionally chosen and audited/trusted that dependency contract.
```

However, this is a project trust assumption. It should be explicit when
proof-relevant and should be version-aware for third-party dependencies.

### Rule B: Caller-provided safe code is adversarial `[dep.caller-adversarial]`

Do not rely on caller-provided safe code for memory-safety-relevant semantics.

Examples of invalid assumptions:

```rust
// Invalid for safety: caller-provided `Ord` is a total order.
T: Ord
```

```rust
// Invalid for safety: caller-provided `Iterator::size_hint` is accurate.
iter.size_hint()
```

```rust
// Invalid for safety: caller-provided `Hash` is consistent with `Eq`.
T: Hash + Eq
```

```rust
// Invalid for safety: caller-provided `Clone` returns an equivalent value.
x.clone()
```

```rust
// Invalid for safety: caller-provided callback will not panic.
f()
```

```rust
// Invalid for safety: caller-provided `Drop` has no side effects.
drop(x)
```

### Rule C: Safe trait laws are not safety contracts `[dep.trait-laws]`

A safe trait's documentation may impose semantic laws, but violating those laws
must not cause UB in your unsafe abstraction. If unsafe code must rely on a law,
make the trait unsafe, use an existing unsafe trait with the required contract,
validate dynamically, or constrain implementations to trusted types.

#### Sealed-trait reliance must be airtight `[dep.sealed]`

A sealed safe trait may be treated as trusted only if the proof establishes that
all implementations are controlled by this crate or by a trusted opted-in
dependency. "This trait is sealed" is itself a proof obligation, not a
conclusion.

For a sealed-trait argument to discharge a memory-safety obligation, prove all
of the following:

- downstream crates cannot implement the trait directly;
- downstream crates cannot implement the trait indirectly through a public
  supertrait, blanket impl, associated type escape hatch, marker type,
  macro-generated impl hook, feature-gated impl hook, re-exported private
  token, or type alias;
- downstream safe code cannot construct, name, clone, deserialize, or
  otherwise obtain any sealing token through any safe public surface;
- public fields, public constructors, re-exports, macros, proc macros, or
  generated code cannot create values that claim the sealed invariant without
  going through reviewed constructors;
- every cfg and feature combination preserves sealing;
- every existing implementation that can reach the unsafe code is reviewed and
  maintains the required invariant;
- future implementations are forced through the same unsafe-code review gate,
  for example by being inside the crate or inside a reviewed trusted
  dependency;
- future semver-compatible implementation additions, feature additions, or
  macro expansion changes cannot silently admit dishonest downstream behavior
  without forcing re-audit;
- the semantic law being relied on is documented as an invariant of the sealed
  trait, even if the trait itself is safe;
- the proof does not rely on caller-controlled generic parameters inside the
  implementation unless those parameters are constrained by an unsafe
  contract, dynamic checks, type-system facts, or trusted dependency
  implementations.

Do not require an abstraction to remain sound after downstream unsafe code
forges an invalid token with `transmute` or otherwise violates an unsafe
contract. A project may separately review robustness against hostile unsafe
clients or corrupted FFI input, but that is not part of the ordinary safe-client
sealing proof.

If sealing is not airtight, treat the implementation as caller-provided safe
code. Then the law is not a valid memory-safety premise unless it is dynamically
checked, moved into an unsafe trait contract, or avoided entirely.

A private trait is not automatically sealed for review purposes. Check macro
expansion, feature gates, visibility boundaries, re-exports, blanket impls, and
downstream extension points before relying on private or sealed status. A safe
trait method with a default body is still caller-influenced if downstream code
can implement the trait, override methods, choose associated types/constants, or
provide values that the default method uses to establish a
memory-safety-relevant fact.

### Rule D: Dependencies invoking caller code inherit caller-code distrust `[dep.transitive]`

If a trusted dependency calls a caller-provided closure, comparator, allocator,
trait method, or callback, the dependency's trust does not make that
caller-provided code trustworthy.

Proofs must separate:

```text
Trusted: dependency implementation follows its documented behavior.
Untrusted: caller-provided callback or trait implementation may behave arbitrarily within its safe type signature.
```

### Rule E: Safe code may be safe but still hostile to invariants `[dep.hostile]`

Safe caller-provided code cannot be assumed to preserve your undocumented
invariants. It may observe or mutate through any safe capability you give it.
Therefore:

- Do not expose uninitialized or partially initialized storage to caller code
  as initialized `T`, `&T`, `&mut T`, `[T]`, or any other type whose validity
  requires initialization. Typed exposure as `MaybeUninit<T>` (e.g.
  `Vec::spare_capacity_mut`) may be sound when the API keeps initialized
  length/ownership metadata accurate and does not let safe caller actions
  cause uninitialized storage to be read, dropped, or otherwise treated as
  `T`.
- Do not call callbacks while `Vec::len` is inconsistent with initialized
  elements.
- Do not hold invalid references across calls to unknown code.
- Do not assume locks, refcells, or globals remain unchanged across unknown
  calls.
- Do not assume unknown `Drop` implementations are inert.
- Do not assume unknown trait methods are deterministic.
