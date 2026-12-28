---
name: unsafe-rust-review
description: Write and review unsafe Rust `# Safety` documentation and safety comments (e.g., `// safety:` or `/// safety:` in any capitalization) as proof obligations grounded in the Rust Reference, standard library documentation, trusted opted-in dependency contracts, and explicit project invariants.
metadata:
  version: v1
  publisher: jamielapointe
---

# Unsafe Rust Review (Upstream Baseline Shim)

> **Origin & Modification Notice (Apache-2.0):** Derived from `google/rust-skills` (`unsafe_rust_review/SKILL.md` and `unsafe_rust_review/README.md`) at commit [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/SKILL.md), Copyright 2026 Google LLC, licensed under the [Apache License, Version 2.0](../../LICENSE). This file is an Antigravity `< 24 KB` entrypoint shim added by Panoptic-Huginn; the unmodified verbatim upstream skill and attribution README are preserved in [`./references/upstream-skill.md`](./references/upstream-skill.md) and [`./references/upstream-readme.md`](./references/upstream-readme.md).

## Instructions

This is the **PR #1 verbatim upstream baseline** prior to PR #2 modular sharding. When this skill activates:

1. Read [`./references/upstream-skill.md`](./references/upstream-skill.md) **in full** before reviewing or authoring unsafe Rust `# Safety` documentation, `// SAFETY:` comments, or soundness proofs.
2. Enforce every core model rule, evidence hierarchy rule (`[evidence.axioms]`), fact classification (`[fact.classify]`), documentation/comment criterion (`[doc.*]`, `[comment.*]`), reject pattern (`[rej.*]`), dependency rule (`[dep.*]`), reference creation rule (`[ref.*]`), and high-risk hazard checklist (`[hazard.*]`) verbatim from [`./references/upstream-skill.md`](./references/upstream-skill.md).
3. Cite sections by stable `[area.slug]` ID as required by the upstream methodology.

## Provenance & References

- **Verbatim Upstream Skill (Read in Full):** [`./references/upstream-skill.md`](./references/upstream-skill.md)
- **Upstream Background & Attributions:** [`./references/upstream-readme.md`](./references/upstream-readme.md)
- **Upstream Provenance & Checksums:** [`./UPSTREAM.md`](./UPSTREAM.md)
- **Third-Party Attribution & License:** [`../../NOTICE`](../../NOTICE) and [`../../LICENSE`](../../LICENSE)
