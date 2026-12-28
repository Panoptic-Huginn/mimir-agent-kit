---
name: avoiding-unsafe-rust
description: >-
  Guides Rust authors in eliminating or minimizing `unsafe` code during design,
  implementation, and pre-review refactoring without sacrificing soundness or
  necessary performance. Covers safe `std` replacements, vetted crates
  (`zerocopy`, `rustix`, `memmap2`, `smallvec`), C-ABI FFI
  boundary hygiene (nullable/owned `Option` pointer types, `MaybeUninit`, RAII,
  handle tables), concurrency and `Send`/`Sync` discipline, and process-global
  env mutation. Use when authoring new Rust code that might need `unsafe`,
  auditing a change to reduce `unsafe`, wrapping OS syscalls or C APIs, casting
  bytes/structs, or addressing review feedback to avoid `unsafe`. Don't use for
  verifying safety proofs and `// SAFETY:` comments on unavoidable `unsafe` (use
  `unsafe-rust-review`).
metadata:
  version: v1
  publisher: jamielapointe
---

# Avoiding Unsafe Rust (Upstream Baseline Shim)

> **Origin & Modification Notice (Apache-2.0):** Derived from `google/rust-skills` (`avoiding_unsafe_rust/SKILL.md`) at commit [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/avoiding_unsafe_rust/SKILL.md), Copyright 2026 Google LLC, licensed under the [Apache License, Version 2.0](../../LICENSE). This file is an Antigravity `< 24 KB` entrypoint shim added by Panoptic-Huginn; the unmodified verbatim upstream skill is preserved in [`./references/upstream-skill.md`](./references/upstream-skill.md).

## Instructions

This is the **PR #1 verbatim upstream baseline** prior to PR #2 modular sharding. When this skill activates:

1. Read [`./references/upstream-skill.md`](./references/upstream-skill.md) **in full** before authoring, auditing, or refactoring Rust code to eliminate or minimize `unsafe`.
2. Follow every rule, decision table entry, and soundness caveat defined in [`./references/upstream-skill.md`](./references/upstream-skill.md).
3. For any unavoidable `unsafe` code that remains after applying this skill, activate `unsafe-rust-review` to verify proof obligations and `// SAFETY:` / `# Safety` documentation.

## Provenance & References

- **Verbatim Upstream Skill (Read in Full):** [`./references/upstream-skill.md`](./references/upstream-skill.md)
- **Upstream Provenance & Checksums:** [`./UPSTREAM.md`](./UPSTREAM.md)
- **Third-Party Attribution & License:** [`../../NOTICE`](../../NOTICE) and [`../../LICENSE`](../../LICENSE)
