# Upstream Provenance: `unsafe-rust-review`

## Source Metadata

| Field | Value |
| :--- | :--- |
| **Upstream Repository** | <https://github.com/google/rust-skills> |
| **Pinned Commit SHA** | [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/tree/c6d134241b9ffa3137e17128b187d0080b03dffc) |
| **Upstream Commit Date** | `2026-12-22` (`2026-12-22 13:27:35 -0800`) |
| **Sync Date** | `2026-12-28` |
| **License** | Apache License, Version 2.0 ([`../../LICENSE`](../../LICENSE), [`../../NOTICE`](../../NOTICE)) |
| **Upstream Copyright & Attributions** | Copyright 2026 Google LLC; primary development by `@joshlf`, extensions and policy alignment by `@manishearth`, incorporating findings from [`google/rust-crate-audits`](https://github.com/google/rust-crate-audits) (see [`./references/upstream-readme.md`](./references/upstream-readme.md)) |

## Verbatim File Mapping & SHA-256 Digests

| Upstream Path | Local Path | Lines | Bytes | SHA-256 |
| :--- | :--- | ---: | ---: | :--- |
| [`unsafe_rust_review/SKILL.md`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/SKILL.md) | [`references/upstream-skill.md`](./references/upstream-skill.md) | 2,266 | 100,710 | `95ed168a418aa53c0ed1d0226110d696bbe21fecb9d27f9435af3a3a87c93ae6` |
| [`unsafe_rust_review/README.md`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/unsafe_rust_review/README.md) | [`references/upstream-readme.md`](./references/upstream-readme.md) | 30 | 1,262 | `96260ba17d579d6d0e14f6bcf1554c7451286fddaf35efbd62d41b9af0fce80f` |

## Modification Summary (Apache-2.0 Section 4(b))

- **PR #1 Verbatim Baseline (`Refs #75`):**
  - Renamed skill directory from upstream `unsafe_rust_review` to kebab-case `unsafe-rust-review` to match the frontmatter `name:` field and Google Antigravity naming rules (`SKL003`).
  - Placed **0-byte-altered verbatim copies** of upstream `unsafe_rust_review/SKILL.md` (100,710 bytes) and `unsafe_rust_review/README.md` (1,262 bytes) at [`./references/upstream-skill.md`](./references/upstream-skill.md) and [`./references/upstream-readme.md`](./references/upstream-readme.md) because `SKILL.md` exceeds the 24,000-byte Antigravity platform cap (`RUL004` / `SKL005`).
  - Added [`./SKILL.md`](./SKILL.md) as a `< 24 KB` Antigravity entrypoint shim preserving upstream `name` and `description`, adding `metadata`, and directing agents to read `./references/upstream-skill.md` in full.
  - Added this `UPSTREAM.md` manifest and repository root [`../../NOTICE`](../../NOTICE).
  - Excluded upstream `unsafe_rust_review/EVAL.yml`, `unsafe_rust_review/testcases/` (disallowed top-level skill subdirectory under `SKL006`), root `README.md`, `CONTRIBUTING.md`, `LICENSE.md` (identical Apache-2.0 text already provided in [`../../LICENSE`](../../LICENSE)), and `unsafe_rust_review_experimental/`.

## Re-Sync Instructions

1. Clone or fetch `https://github.com/google/rust-skills` outside this repository (e.g., `/tmp/rust-skills-upstream`) and check out the target commit SHA.
2. Diff `/tmp/rust-skills-upstream/unsafe_rust_review/{SKILL.md,README.md}` against `skills/unsafe-rust-review/references/upstream-{skill,readme}.md`.
3. Copy the updated files verbatim into `skills/unsafe-rust-review/references/upstream-{skill,readme}.md` without reformatting.
4. Recompute `sha256sum`, line counts, and byte sizes, then update this `UPSTREAM.md`, `SKILL.md` (if upstream frontmatter changed), and root `NOTICE`.
5. Run `./scripts/ci/run_local_ci.sh` before committing on a feature branch.
