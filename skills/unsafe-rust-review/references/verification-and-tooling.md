# Phase B: Dynamic Counterexample Hunting & Machine-Checked Verification

> **Origin & Modification Notice (Apache-2.0 Section 4(b)):** Segregated Phase B verification companion added by Panoptic-Huginn (2026-12-28) to the [`unsafe-rust-review`](../SKILL.md) skill adapted from [`google/rust-skills`](https://github.com/google/rust-skills) (`unsafe_rust_review/SKILL.md` @ [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/SKILL.md)), Copyright 2026 Google LLC (primary development by `@joshlf`, extensions by `@manishearth`, incorporating [`google/rust-crate-audits`](https://github.com/google/rust-crate-audits)), licensed under the [Apache License, Version 2.0](../../../LICENSE) (see [`../../../NOTICE`](../../../NOTICE), [`../UPSTREAM.md`](../UPSTREAM.md), and [`./upstream-readme.md`](./upstream-readme.md)). Strictly governed by upstream `[evidence.axioms]` and `[rej.miri-passes]` — dynamic tools and formal harnesses never substitute for Phase A static soundness proofs.

## Mandatory Phase Separation (`[evidence.axioms]` & `[rej.miri-passes]`)

**Run Phase B strictly *after* completing Phase A static proof review** across [`../SKILL.md`](../SKILL.md) and its five normative reference shards (`[conv.*]`, `[doc.*]`, `[comment.*]`, `[rej.*]`, `[dep.*]`, `[ref.*]`, `[hazard.*]`).

- **Sole Core Axioms (`[evidence.axioms]`):** The Rust Reference and the Rust standard library documentation remain the **only** core axioms for UB, validity, aliasing, layout, provenance, and `std` contracts. Tool outputs, interpreter semantics, sanitizer runs, and compiler lints are **not** axioms.
- **Passing Tests Never Prove Soundness (`[rej.miri-passes]`):** A green Miri, sanitizer, fuzzer, Clippy, or bounded model-checking run proves only that the tested execution paths did not trigger a detected failure under that tool's model. It **never** discharges a `# Safety` obligation or justifies an undocumented or logically incomplete `// SAFETY:` proof.
- **Role of Phase B:** Hunt concrete UB counterexamples, stress `[hazard.edge-domain]` boundary inputs, expose aliasing/provenance/data-race defects, machine-check formal harnesses, and enforce syntactic/supply-chain guardrails.

---

## 1. Miri Dual-Pass (Stacked Borrows, Tree Borrows & Strict Provenance)

Run **both** aliasing models on every unsafe crate/module that can execute in Rust (excluding raw FFI bodies that Miri cannot interpret) using [Miri (`rust-lang/miri`)](https://github.com/rust-lang/miri):

```bash
# Pass 1: Default Stacked Borrows + Strict Provenance + Symbolic Alignment
MIRIFLAGS="-Zmiri-strict-provenance -Zmiri-symbolic-alignment-check -Zmiri-many-seeds=0..64" \
  cargo +nightly miri test

# Pass 2: Tree Borrows (PLDI 2025) + Strict Provenance + Symbolic Alignment
MIRIFLAGS="-Zmiri-tree-borrows -Zmiri-strict-provenance -Zmiri-symbolic-alignment-check -Zmiri-many-seeds=0..64" \
  cargo +nightly miri test
```

- **Why Dual-Pass:** Stacked Borrows and [Tree Borrows (PLDI 2025)](https://plf.inf.ethz.ch/research/pldi25-tree-borrows.html) are experimental operational aliasing models (advisory per `[evidence.advisory]`) with non-identical rejection sets. Code that triggers UB under *either* model warrants Phase A inspection against Reference aliasing rules.
- **Key Flags:**
  - `-Zmiri-strict-provenance`: rejects integer-to-pointer casts that lose provenance (reinforces `[hazard.provenance]`).
  - `-Zmiri-symbolic-alignment-check`: catches misaligned pointer dereferences even when runtime addresses happen to be aligned by chance.
  - `-Zmiri-many-seeds=0..64`: explores multiple allocation layouts and thread interleavings (`-Zmiri-preemption-rate` for concurrency stress).
- **Blind Spots:** Miri only checks executed branches and concrete test inputs; it cannot execute foreign C/C++ object code across `extern "C"` boundaries.

---

## 2. `cargo-careful` & Valid `rustc` Sanitizers

For code paths that Miri cannot execute (FFI boundaries, SIMD intrinsics, OS syscalls, large workloads), combine [`cargo-careful`](https://github.com/RalfJung/cargo-careful) with valid `rustc` sanitizers ([Unstable Book: `-Z sanitizer`](https://doc.rust-lang.org/beta/unstable-book/compiler-flags/sanitizer.html)):

```bash
# Run with stdlib UB checks and debug assertions enabled across compiled code & FFI
cargo +nightly careful test

# Valid rustc sanitizers: address | thread | memory | hwaddress | leak
# Always pass -Zbuild-std and explicit --target so std is instrumented too
RUSTFLAGS="-Zsanitizer=address" \
  cargo +nightly test -Zbuild-std --target "$(rustc -vV | awk '/host:/ {print $2}')"

RUSTFLAGS="-Zsanitizer=thread" \
  cargo +nightly test -Zbuild-std --target "$(rustc -vV | awk '/host:/ {print $2}')"
```

- **Valid `rustc` Sanitizer Set:** `address` (ASan), `thread` (TSan), `memory` (MSan), `hwaddress` (HWASan, aarch64), and `leak` (LSan).
- **No `rustc` `-Zsanitizer=undefined`:** `rustc` does **not** expose an `undefined` sanitizer; never invoke `-Zsanitizer=undefined` or `-Zsanitizer=address,undefined` on `rustc`. Use Miri and `cargo-careful` for Rust-side UB checks, and apply C/C++ UBSan (`-fsanitize=undefined`) separately when compiling foreign C/C++ translation units linked across FFI.
- **Sanitizer Blind Spot (`[rej.miri-passes]`):** ASan does not catch dangling reference creation without loads, aliasing violations, or invalid enum discriminants that never reach an invalid memory address.

---

## 3. Concurrency Model Checking & Adversarial Wrapper Fuzzing

Model caller-provided code as adversarial (`[model.soundness]`, `[dep.caller-adversarial]`, `[hazard.edge-domain]`):

- **Exhaustive & Randomized Concurrency Testing:**
  - [`loom`](https://github.com/tokio-rs/loom): exhaustive permutation testing under the C11/Rust atomic memory model for small lock-free data structures and `Send`/`Sync` synchronization edges (`[topics]` memory ordering / happens-before).
  - [`shuttle`](https://github.com/awslabs/shuttle): randomized concurrency scheduler for larger concurrent state spaces where exhaustive `loom` exploration explodes.
- **Adversarial Safe-API Fuzzing & Property Testing:**
  - [`bolero`](https://github.com/camshaft/bolero): unified harness driver supporting libFuzzer, AFL, `proptest`, and **Kani** from one test harness.
  - [`cargo-fuzz`](https://github.com/rust-fuzz/cargo-fuzz): coverage-guided libFuzzer harnesses (combine with `-Zsanitizer=address` to fuzz safe wrappers over FFI or custom allocators).
  - [`proptest`](https://github.com/proptest-rs/proptest) and [`arbtest`](https://github.com/matklad/arbtest): deterministic shrunk property tests targeting zero-length inputs, ZSTs, panicking callbacks (`[rej.no-panic]`), lying iterators (`[rej.trait-law]`), and `core::mem::forget` (`[hazard.edge-domain]`).

---

## 4. Machine-Checked Formal Verification (Kani, Verus & Safe Complements)

When a crate contains critical unsafe invariants (allocators, ring buffers, parsing kernels, synchronization primitives), supplement Phase A prose proofs with machine-checked harnesses:

- **Kani Bounded Model Checker ([`model-checking/kani`](https://github.com/model-checking/kani)):**
  - Bit-precise CBMC-backed model checking over Rust MIR (including raw pointers, `transmute`, uninitialized memory, and arithmetic overflow) up to configured unwind bounds.
  - Supports modular [Kani Experimental Function Contracts](https://model-checking.github.io/kani/reference/experimental/contracts.html) (`#[kani::requires]`, `#[kani::ensures]`, `#[kani::modifies]`) and powers standard-library proof challenges in [`model-checking/verify-rust-std`](https://github.com/model-checking/verify-rust-std).
  - *Scope caveat:* Bounded unwind limits and stubbed/abstracted callees restrict soundness to the verified bound and contract assumptions; never treat a passing Kani harness as overriding `[evidence.axioms]`.
- **Verus Unbounded SMT Verification ([Verus Guide](https://verus-lang.github.io/verus/guide/)):**
  - Deductive SMT-backed verifier supporting unbounded functional correctness and memory-safety proofs for low-level systems Rust via linear ghost permissions (`PPtr` / `PointsTo`).
- **Safe-Rust Deductive & Refinement Complements:**
  - [**Creusot**](https://github.com/creusot-rs/creusot) (Why3 deductive verification), [**Flux**](https://github.com/flux-rs/flux) (refinement types), and [**Aeneas**](https://github.com/AeneasVerif/aeneas) (functional translation to Lean, Coq, HOL4, and F*) verify safe Rust invariants (bounds, state machines, arithmetic invariants) that unsafe boundaries rely on as `# Safety-usable invariant`s; unsafe primitives themselves remain subject to Phase A proof review.

---

## 5. Static Lints, Supply-Chain Auditing & Standards Alignment

### Compiler & Clippy Unsafe Lint Suite

Enable the strict unsafe hygiene lints from `rustc` and [Clippy (`rust-lang.github.io/rust-clippy`)](https://rust-lang.github.io/rust-clippy/master/index.html) in `Cargo.toml`:

```toml
[lints.rust]
unsafe_op_in_unsafe_fn = "deny"

[lints.clippy]
undocumented_unsafe_blocks = "deny"
multiple_unsafe_ops_per_block = "warn"
missing_safety_doc = "deny"
unnecessary_safety_comment = "warn"
```

- Lints enforce *syntactic* presence and scoping (`[conv.format]`, `[comment.operation]`), **not** logical validity — always run Claim-vs-Code Decomposition (`[conv.anti-gullibility]`).

### Dependency & API Soundness Supply-Chain Gates

- **[`cargo-vet`](https://mozilla.github.io/cargo-vet/) (`ub-risk-0`..`ub-risk-4`):** Establishes auditable trust boundaries for `[evidence.deps]` using the undefined-behavior risk hierarchy maintained in [`google/rust-crate-audits`](https://github.com/google/rust-crate-audits) (`ub-risk-0`: no unsafe; `ub-risk-1`/`ub-risk-2`: expert-reviewed unsafe with negligible UB risk; `ub-risk-3`: moderate risk requiring policy exception; `ub-risk-4`: unacceptable UB risk).
- **[`cargo-semver-checks`](https://github.com/obi1kenobi/cargo-semver-checks):** Detects accidental public API, trait-sealing, or representation regressions across releases that could break `[dep.sealed]` or `[doc.absent-impl]`.

### Safety-Critical Specifications & Guidelines (Advisory per `[evidence.advisory]`)

- **[Ferrocene Language Specification (FLS)](https://rust-lang.github.io/fls/):** Structured language specification aligned with safety-critical qualification workflows.
- **[Safety-Critical Rust Consortium (SCRC) Coding Guidelines](https://coding-guidelines.arewesafetycriticalyet.org/):** Community-maintained coding rules for safety-critical Rust systems.
- Per `[evidence.advisory]`, cite FLS and SCRC guidelines for qualification alignment and coding discipline, while anchoring all UB, validity, aliasing, and layout proof obligations in the Rust Reference and `core`/`std` documentation (`[evidence.axioms]`).
