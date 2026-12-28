---
description: Edition 2024 Rust safety invariants, two-step unsafe avoidance/review routing, and Miri/Clippy verification gates.
trigger: glob
globs: "*.rs, **/*.rs, Cargo.toml, **/Cargo.toml"
---

# Rust Edition 2024 Safety & Unsafe Audit Invariants

When editing or verifying Rust sources (`*.rs`) or manifests (`Cargo.toml`), enforce these invariants:

1. **Mandatory Two-Step Unsafe Gate**:
   - **Step 1 — Eliminate First**: Before authoring or retaining any `unsafe`, apply `/avoiding-unsafe-rust` to replace raw pointers, `transmute`, FFI wrappers, `MaybeUninit`, `Pin`, or manual `Send`/`Sync` with safe `core`/`std` APIs or vetted safe-abstraction crates.
   - **Step 2 — Soundness Proof & Clean-Context Audit**: For every remaining `unsafe {}`, `unsafe fn`, `unsafe trait`, `unsafe impl`, `unsafe extern`, or `#[unsafe(...)]` (and safe wrappers relied upon by `unsafe`), apply `/unsafe-rust-review` and delegate final review to the read-only `unsafe-rust-verifier` subagent.

2. **Compiler Lints & Proof-Obligation Contracts**:
   - Enforce Rust Edition 2024 `unsafe` hygiene: deny `unsafe_op_in_unsafe_fn`, `clippy::undocumented_unsafe_blocks`, and `clippy::missing_safety_doc`; warn on `clippy::multiple_unsafe_ops_per_block` (prefer `unsafe_code = "deny"` when a crate has no audited unsafe modules).
   - Every `unsafe fn` / `unsafe trait` must declare caller obligations in `# Safety`; every `unsafe {}` / `unsafe impl` must discharge each precondition in `// SAFETY:`; safe wrappers/fields relied on by `unsafe` must state `# Safety-usable invariant`.

3. **Verification Gates & Non-Proof Rule**:
   - Run `cargo clippy --all-targets -- -D warnings`, `cargo +nightly miri test` (`-Zmiri-tree-borrows -Zmiri-strict-provenance` plus Stacked Borrows), and `cargo-careful` when available.
   - Passing Miri or sanitizers hunts UB counterexamples only and **never** proves soundness (`[rej.miri-passes]`).

4. **Skill Routing & Axiom Isolation**:
   - Route general idiomatic Rust architecture, `no_std`, FFI layout, and Pixi/Cargo workflows to `/rust-pro`.
   - Keep `[evidence.axioms]` anchored strictly to the Rust Reference (`https://doc.rust-lang.org/reference/`) and `core`/`std` docs—never conflate Rust soundness proofs with SPARK `gnatprove` or Ada validity models.
