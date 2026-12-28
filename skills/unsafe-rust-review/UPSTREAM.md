# Upstream Provenance: `unsafe-rust-review`

> **Origin & Modification Notice (Apache-2.0 Section 4(b)):** Derived from [`google/rust-skills`](https://github.com/google/rust-skills) (`unsafe_rust_review/SKILL.md` and `unsafe_rust_review/README.md` @ [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/tree/c6d134241b9ffa3137e17128b187d0080b03dffc)), Copyright 2026 Google LLC (primary development by `@joshlf`, extensions by `@manishearth`, incorporating [`google/rust-crate-audits`](https://github.com/google/rust-crate-audits)), licensed under the [Apache License, Version 2.0](../../LICENSE) (see [`../../NOTICE`](../../NOTICE) and [`./references/upstream-readme.md`](./references/upstream-readme.md)). **Modifications by Panoptic-Huginn (2026-12-28):** Preserved bit-for-bit verbatim upstream baseline in PR #1 (`d3a51ae`), then sharded `unsafe_rust_review/SKILL.md` into `< 24 KB` GFM files in PR #2 while preserving 100% of upstream rules and `[area.slug]` IDs, keeping `references/upstream-readme.md` bit-for-bit untouched, and adding segregated Phase B verification guidance.

## Source Metadata

| Field | Value |
| :--- | :--- |
| **Upstream Repository** | <https://github.com/google/rust-skills> |
| **Pinned Commit SHA** | [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/tree/c6d134241b9ffa3137e17128b187d0080b03dffc) |
| **Upstream Commit Date** | `2026-12-22` (`2026-12-22 13:27:35 -0800`) |
| **PR #1 Verbatim Baseline Commit** | `d3a51ae` on `main` (`chore(skills): vendor verbatim google/rust-skills baseline @ c6d13424 (#75) (#76)`) |
| **Sync / Modularization Date** | `2026-12-28` |
| **License** | Apache License, Version 2.0 ([`../../LICENSE`](../../LICENSE), [`../../NOTICE`](../../NOTICE)) |
| **Upstream Copyright & Attributions** | Copyright 2026 Google LLC; primary development by `@joshlf`, extensions and policy alignment by `@manishearth`, incorporating findings from [`google/rust-crate-audits`](https://github.com/google/rust-crate-audits) (see [`./references/upstream-readme.md`](./references/upstream-readme.md)) |

## PR #1 Verbatim Baseline Digests (Archived in `d3a51ae`)

| Upstream Path | PR #1 Local Path | PR #2 Status | Lines | Bytes | SHA-256 |
| :--- | :--- | :--- | ---: | ---: | :--- |
| [`unsafe_rust_review/SKILL.md`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/SKILL.md) | `references/upstream-skill.md` | Replaced by modular shards below; verbatim original permanently archived in `git show d3a51ae:skills/unsafe-rust-review/references/upstream-skill.md` | 2,266 | 100,710 | `95ed168a418aa53c0ed1d0226110d696bbe21fecb9d27f9435af3a3a87c93ae6` |
| [`unsafe_rust_review/README.md`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/README.md) | [`references/upstream-readme.md`](./references/upstream-readme.md) | **100% bit-for-bit untouched** | 30 | 1,262 | `96260ba17d579d6d0e14f6bcf1554c7451286fddaf35efbd62d41b9af0fce80f` |

## PR #2 Modular Sharding Map (`Closes #75`)

Every upstream rule and all 78 unique backticked `[area.slug]` / `[area]` identifiers from `d3a51ae:skills/unsafe-rust-review/references/upstream-skill.md` are preserved across strictly `< 24,000`-byte GFM shards:

| Local File | Upstream Source Range | Covered `[area.slug]` IDs | Key PR #2 Adaptations |
| :--- | :--- | :--- | :--- |
| [`SKILL.md`](./SKILL.md) | L8–L394 | `[area.slug]`, `[model.*]`, `[evidence.*]`, `[fact.classify]` | Negative-trigger frontmatter (`/avoiding-unsafe-rust`, `/rust-pro`), Apache-2.0 Sec. 4(b) header, `## Related Skills`, Mandatory Reference Shard Map, updated `UCG#414` link, GFM cleanup. |
| [`references/conventions.md`](./references/conventions.md) | L395–L602 | `[conv.*]` (`conv.docs`..`conv.dedup`) | Extracted shard + Apache-2.0 Sec. 4(b) header + GFM list/blank-line normalization. |
| [`references/safety-doc-criteria.md`](./references/safety-doc-criteria.md) | L603–L1061 | `[doc.*]` (`doc.party`..`doc.absent-impl`) | Extracted shard + Apache-2.0 Sec. 4(b) header + converted Pandoc `:` table (L780–L799) to valid GFM + updated `UCG#414` cross-link + blank lines around code fences (L985, L1004). |
| [`references/comment-criteria-and-topics.md`](./references/comment-criteria-and-topics.md) | L1062–L1532 | `[comment.*]`, `[auth.*]`, `[topics.*]`, `[axiom.*]` | Extracted shard + Apache-2.0 Sec. 4(b) header + converted 35-row `[topics]` Pandoc `:` table (L1341–L1464) to valid GFM + updated `UCG#414` cross-link. |
| [`references/reject-patterns-and-deps.md`](./references/reject-patterns-and-deps.md) | L1533–L2034 | `[rej.*]` (`rej.pointer-valid`..`rej.other-body`), `[dep.*]` (`dep.selected`..`dep.hostile`) | Extracted shard + Apache-2.0 Sec. 4(b) header + unweakened `[rej.miri-passes]` + normalized inline hyphen bullet paragraphs in `[rej.transmute-size]` (L1700–L1717) to GFM lists. |
| [`references/references-and-hazards.md`](./references/references-and-hazards.md) | L2035–L2266 | `[ref.creation]`, `[ref.uninit]`, `[ref.interior-mut]`, `[hazard.*]` | Extracted shard + Apache-2.0 Sec. 4(b) header + replaced Pandoc custom heading-ID syntax on `[ref.uninit]` with standard GFM anchor `#uninitialized-memory-behind-references-ucg414-refuninit` + cited nightly-only note for `UnsafePinned` (`#125735`) & `unsafe_fields` (`#132922`). |
| [`references/verification-and-tooling.md`](./references/verification-and-tooling.md) | Panoptic-Huginn Phase B companion | Governed by `[evidence.axioms]` & `[rej.miri-passes]` | Strictly segregated post-proof dynamic counterexample hunting & formal verification manual (never substitutes for Phase A proofs). |
| [`references/upstream-readme.md`](./references/upstream-readme.md) | `unsafe_rust_review/README.md` | N/A | Preserved **100% bit-for-bit untouched** (`sha256: 96260ba1...`). |

## Modification Summary (Apache-2.0 Section 4(b))

- **PR #1 Verbatim Baseline (`d3a51ae`, `Refs #75`):**
  - Renamed skill directory from upstream `unsafe_rust_review` to kebab-case `unsafe-rust-review` (`SKL003`).
  - Committed bit-for-bit unaltered `references/upstream-skill.md` and `references/upstream-readme.md` behind a temporary `< 24 KB` shim `SKILL.md` with root `NOTICE` and `UPSTREAM.md`.
  - Excluded upstream `EVAL.yml`, `testcases/` (`SKL006`), root `README.md`, `CONTRIBUTING.md`, `LICENSE.md` (already provided in [`../../LICENSE`](../../LICENSE)), and `unsafe_rust_review_experimental/`.
- **PR #2 Modular Sharding & Cited Phase B Additions (`Closes #75`):**
  - Sharded `references/upstream-skill.md` into `SKILL.md` + 5 normative `references/*.md` files (every file strictly `< 24,000` bytes raw and body) and removed `references/upstream-skill.md` (permanently archived in `d3a51ae`).
  - Converted both Pandoc `:` multiline tables (`[doc.folklore]` L780–L799 and `[topics]` L1341–L1464) to standard GFM tables, replaced Pandoc custom heading-ID syntax on `[ref.uninit]` with standard GFM heading anchor `#uninitialized-memory-behind-references-ucg414-refuninit`, and normalized list/fence spacing for zero `rumdl` warnings across all modified/created files.
  - Added prominent Apache-2.0 Section 4(b) modification headers on every modified/created file while keeping `references/upstream-readme.md` 100% bit-for-bit untouched.
  - Kept `[evidence.axioms]` and `[rej.miri-passes]` completely unweakened and anchored strictly to Rust Reference and `core`/`std` semantics without external language proof-system coupling.

## Cited PR #2 Sources

| Topic / Tool | Primary Reference URL |
| :--- | :--- |
| `UnsafePinned` (RFC 3467, nightly-only as of Rust 1.101.0) | <https://github.com/rust-lang/rust/issues/125735> / <https://github.com/rust-lang/rfcs/blob/master/text/3467-unsafe-pinned.md> |
| `unsafe_fields` (RFC 3458, nightly-only as of Rust 1.101.0) | <https://github.com/rust-lang/rust/issues/132922> / <https://github.com/rust-lang/rfcs/blob/master/text/3458-unsafe-fields.md> |
| Miri (`-Zmiri-tree-borrows`, `-Zmiri-strict-provenance`, `-Zmiri-symbolic-alignment-check`, `-Zmiri-many-seeds`) | <https://github.com/rust-lang/miri> |
| Tree Borrows (PLDI 2025) | <https://plf.inf.ethz.ch/research/pldi25-tree-borrows.html> |
| `cargo-careful` | <https://github.com/RalfJung/cargo-careful> |
| `rustc` `-Z sanitizer` (`address`, `thread`, `memory`, `hwaddress`, `leak`) | <https://doc.rust-lang.org/beta/unstable-book/compiler-flags/sanitizer.html> |
| Concurrency & Fuzzing (`loom`, `shuttle`, `bolero`, `cargo-fuzz`, `proptest`, `arbtest`) | <https://github.com/tokio-rs/loom>, <https://github.com/awslabs/shuttle>, <https://github.com/camshaft/bolero>, <https://github.com/rust-fuzz/cargo-fuzz>, <https://github.com/proptest-rs/proptest>, <https://github.com/matklad/arbtest> |
| Kani Model Checker, Experimental Contracts & `verify-rust-std` | <https://github.com/model-checking/kani>, <https://model-checking.github.io/kani/reference/experimental/contracts.html>, <https://github.com/model-checking/verify-rust-std> |
| Verus, Creusot, Flux & Aeneas | <https://verus-lang.github.io/verus/guide/>, <https://github.com/creusot-rs/creusot>, <https://github.com/flux-rs/flux>, <https://github.com/AeneasVerif/aeneas> |
| Clippy Unsafe Lint Suite | <https://rust-lang.github.io/rust-clippy/master/index.html> |
| `cargo-vet` (`ub-risk-0`..`ub-risk-4`) & `google/rust-crate-audits` | <https://mozilla.github.io/cargo-vet/>, <https://github.com/google/rust-crate-audits> |
| `cargo-semver-checks` | <https://github.com/obi1kenobi/cargo-semver-checks> |
| Ferrocene Language Specification (FLS) & SCRC Coding Guidelines | <https://rust-lang.github.io/fls/>, <https://coding-guidelines.arewesafetycriticalyet.org/> |

## Re-Sync Runbook

1. Clone or fetch `https://github.com/google/rust-skills` outside this repository (e.g., `/tmp/rust-skills-upstream`) and check out the target commit SHA.
2. Recover the pinned verbatim PR #1 baseline via `git show d3a51ae:skills/unsafe-rust-review/references/upstream-skill.md > /tmp/baseline-skill.md`, then run `diff -u /tmp/baseline-skill.md /tmp/rust-skills-upstream/unsafe_rust_review/SKILL.md` (and diff `README.md` against `skills/unsafe-rust-review/references/upstream-readme.md`).
3. Propagate upstream changes into the corresponding shard in the Sharding Map above (`SKILL.md`, `references/{conventions,safety-doc-criteria,comment-criteria-and-topics,reject-patterns-and-deps,references-and-hazards}.md`), converting any new Pandoc `:` tables or Pandoc custom heading-ID anchors to valid GFM.
4. Keep `references/upstream-readme.md` verbatim-synced with upstream `README.md` without reformatting, and update SHA-256 digests, pinned commit SHA, Apache-2.0 Sec. 4(b) modification dates, this `UPSTREAM.md`, and root [`../../NOTICE`](../../NOTICE).
5. Verify 100% `[area.slug]` parity against upstream, `< 24,000` bytes per file, `pixi run rumdl check --config pyproject.toml --no-exclude skills/unsafe-rust-review/SKILL.md skills/unsafe-rust-review/UPSTREAM.md skills/unsafe-rust-review/references/{conventions,safety-doc-criteria,comment-criteria-and-topics,reject-patterns-and-deps,references-and-hazards,verification-and-tooling}.md`, and `./scripts/ci/run_local_ci.sh` before committing on a feature branch.
