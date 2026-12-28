# Safety Documentation vs. Safety Comments Conventions

> **Origin & Modification Notice (Apache-2.0 Section 4(b)):** Adapted from [`google/rust-skills`](https://github.com/google/rust-skills) (`unsafe_rust_review/SKILL.md` @ [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/SKILL.md)), Copyright 2026 Google LLC (primary development by `@joshlf`, extensions by `@manishearth`, incorporating [`google/rust-crate-audits`](https://github.com/google/rust-crate-audits)), licensed under the [Apache License, Version 2.0](../../../LICENSE) (see [`../../../NOTICE`](../../../NOTICE), [`../UPSTREAM.md`](../UPSTREAM.md), and [`./upstream-readme.md`](./upstream-readme.md)). **Modifications by Panoptic-Huginn (2026-12-28):** Extracted `[conv.*]` (`conv.docs`..`conv.dedup`) from monolithic upstream `SKILL.md` into a standalone `< 24 KB` reference shard for [`../SKILL.md`](../SKILL.md) and normalized list/whitespace Markdown formatting to GFM while preserving 100% of upstream rules and `[area.slug]` IDs.

## Core distinction: documentation vs comments `[conv]`

### Safety documentation `[conv.docs]`

Safety documentation belongs on unsafe APIs and unsafe extension points. It
states the theorem that callers or implementers must satisfy.

Examples:

```rust
/// # Safety
///
/// The caller must ensure that ...
pub unsafe fn f(...) -> ...
```

```rust
/// # Safety
///
/// Implementors must ensure that ...
pub unsafe trait T { ... }
```

```rust
/// # Safety
///
/// The caller must ensure that this function is called only when ...
unsafe extern "C" fn callback(...) { ... }
```

### Safety comments `[conv.comments]`

Safety comments belong next to concrete unsafe operations. They prove that the
exact operation is valid at the exact program point.

For unsafe attributes, use a safety comment to justify the whole-program,
linkage, ABI, symbol, section, or target-feature obligation being asserted.

#### Comment Formatting `[conv.format]`

- **Canonical spelling:** Generate `// SAFETY:` immediately before an unsafe
  operation or `unsafe impl`. This form is recognized by Clippy's
  `undocumented_unsafe_blocks` lint.
- **Review significance:** Capitalization or punctuation differences (such as
  `// Safety`, `/// safety`, or `// safety:`) do not change the semantic
  adequacy of a safety proof. When a project enables a lint that rejects the
  local spelling, mention the canonical form as a brief tooling note; do not
  report it as a soundness defect or let it dominate the review.
- **Doc Comments**: Safety comments can be regular comments (e.g., `// safety`)
  or doc comments (e.g., `/// safety`).
- **Safety Comments on `unsafe impl`**: A doc comment or regular comment
  placed directly on an `unsafe impl` is a completely acceptable and valid
  safety comment.
- **Public API Documentation**: Use `/// # Safety` for the caller or
  implementer contract on public unsafe functions and traits.

Example:

```rust
// SAFETY:
// Operation: `core::slice::from_raw_parts(ptr, len)`.
// Required contract: `ptr` must be non-null, properly aligned, valid for reads
// of `len * size_of::<T>()` bytes, refer to one allocation, and point to `len`
// initialized `T` values. The memory must not be mutated by any alias for `'a`
// except through nested `UnsafeCell`.
// Evidence:
// - By this function's `# Safety` precondition, the caller provides a live
//   allocation containing `len` initialized `T` values starting at `ptr`.
// - The same precondition requires `ptr` to be non-null and aligned for `T`.
// - `len` was checked above so that `len * size_of::<T>() <= isize::MAX`, and
//   no intervening code mutates `len` or `ptr`.
// - By `# Safety` precondition, the caller guarantees that for the full returned
//   lifetime `'a`, no access path—including pre-existing raw pointers, aliases,
//   callbacks, reentrant code, foreign code, or concurrent agents—will mutate the
//   range except within nested `UnsafeCell` values.
// - Between accepting that precondition and constructing the slice, this function
//   invokes no unknown code and performs no state transition that can invalidate it.
// Therefore all obligations of `from_raw_parts` are discharged.
let s = unsafe { core::slice::from_raw_parts(ptr, len) };
```

Concise comments are acceptable—and preferred over boilerplate—whenever every
relevant obligation is still clear and checkable. Comments do not need rigid
`Operation:` / `Contract:` / `Evidence:` headings or Rust standardese if plain
prose unambiguously discharges each obligation:

```rust
// SAFETY: `msg` (`*const Foo` via `IsFoo`'s `# Safety-usable invariant`) and
// `ctx` are valid, non-null pointers for this call; `ffi_process` does not
// retain either pointer.
unsafe { ffi_process(msg.as_raw(), ctx as *const Ctx) }
```

When flagging an incomplete safety comment during review, suggest a concise
replacement covering only the missing obligations (matching the local style)
rather than demanding a multi-section `Operation:` / `Contract:` / `Evidence:`
template.

Example for unsafe attributes:

```rust
// SAFETY:
// This `export_name` is globally unique in the final linked artifact, and no
// other object defines an incompatible symbol with this name.
#[unsafe(export_name = "my_custom_symbol")]
```

The comment must not merely restate "caller guarantees this." It must show that
the caller's documented obligation, plus local facts and invariants, logically
implies the callee's documented safety contract.

### Nested `unsafe fn` `[conv.nested-fn]`

For an `unsafe fn` declared inside another function body, the `# Safety`
section is optional. Whether to write one is a judgment call for the author and
reviewers: a nested fn with a simple contract usually does without, one with a
complex contract usually should have it.

The nested fn's proof obligations must still be discharged: every use of it (a
call or an FFI/callback registration) is an `unsafe` operation whose
`// SAFETY:` comment must establish the nested fn's preconditions, and `unsafe`
blocks inside its body still need their own `// SAFETY:` comments. Every other
`unsafe fn` must document its preconditions under `# Safety`.

### Field invariants `[conv.field-invariant]`

If a struct has private fields whose values are constrained by invariants that
are necessary for the correctness of unsafe code inside the struct, those
invariants must be documented on the fields.

The comment must start with `// Safety invariant:`.

```rust
struct Foo {
    // Safety invariant: `ptr` is non-null and points to a valid `Bar`.
    ptr: *mut Bar,
}
```

Additionally, any safe code that mutates these fields must maintain the
invariant, and any such mutation should be documented with a comment explaining
how the invariant is maintained.

### Safety-usable invariants on safe helpers `[conv.safety-usable]`

Sometimes, safe helper functions exist to establish or verify invariants. While
these are safe to call, unsafe code may rely on their correctness for soundness.
In this case, the helper function should document this contract under a `/// #
Safety-usable invariant` heading.

```rust
impl Foo {
    /// # Safety-usable invariant
    ///
    /// This function guarantees that the returned index is valid for `self.buffer`.
    fn find_index(&self) -> usize { ... }
}
```

The unsafe code that relies on this helper must then document this in its `//
SAFETY:` comment:

```rust
// SAFETY:
// ...
// - Relies on the safety-usable invariant of `find_index` to ensure that
//   the index is in bounds.
```

### Anti-Gullibility Verification (Claim-vs-Code Decomposition) `[conv.anti-gullibility]`

Treat every `// SAFETY:` comment or `# Safety` doc section as an unverified
hypothesis that must be proven by executable code or caller contracts. Before
accepting any existing or newly added `// SAFETY:` or `# Safety` comment,
decompose it into:

1. **Required Preconditions**: The exact obligations required by the callee's
   `# Safety` contract or Rust Reference rules (for raw pointer dereference,
   `Send`/`Sync`, pointer provenance, lifetime transmutation, uninitialized
   memory, or allocator layout).
2. **Author's Stated Justification**: What the comment claims holds at this
   program point.
3. **Syntactic/Local Proof Check**: What the surrounding types, trait bounds,
   dominating runtime checks (`assert!`, `if len < ...`, `.get()`,
   `.checked_mul()`), synchronization primitives, and lifetimes actually
   guarantee in code.

Follow a two-pass verification order: first derive the required preconditions
and check whether the surrounding code enforces them (ignoring the comment
prose); only then check whether the `// SAFETY:` comment accurately states that
proof. An explanatory comment without an enforcement mechanism in types, bounds,
caller `# Safety` contracts, or control flow is an **unproven safety claim**,
not a valid discharge of the obligation. Check that every factual claim in the
comment (including where a value or handle originates) matches actual data flow
and that every callee precondition is addressed; flag inaccurate claims or
omitted preconditions as documentation defects even when they do not
independently cause UB. In particular, if an `unsafe` block sits inside a **safe
`fn`** and its `// SAFETY:` comment asserts a property of a caller-supplied
argument that is not checked in code, the function is unsound.

### Closed Proof Kernel Grouping (Deduplication) `[conv.dedup]`

When multiple `unsafe` operations within the same function or module fail due to
the exact same missing precondition or broken invariant (a single shared proof
kernel), group them into a single finding anchored at the root site rather than
emitting duplicate findings for each downstream operation.
