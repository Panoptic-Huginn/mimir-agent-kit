# Upstream Provenance: `avoiding-unsafe-rust`

## Source Metadata

| Field | Value |
| :--- | :--- |
| **Upstream Repository** | <https://github.com/google/rust-skills> |
| **Pinned Commit SHA** | [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/tree/c6d134241b9ffa3137e17128b187d0080b03dffc) |
| **Upstream Commit Date** | `2026-12-22` (`2026-12-22 13:27:35 -0800`) |
| **Sync Date** | `2026-12-28` |
| **License** | Apache License, Version 2.0 ([`../../LICENSE`](../../LICENSE), [`../../NOTICE`](../../NOTICE)) |
| **Upstream Copyright & Attribution** | Copyright 2026 Google LLC (authored by Luca Versari, Google LLC) |

## Verbatim File Mapping & SHA-256 Digests

| Upstream Path | Local Path | Lines | Bytes | SHA-256 |
| :--- | :--- | ---: | ---: | :--- |
| [`avoiding_unsafe_rust/SKILL.md`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/avoiding_unsafe_rust/SKILL.md) | [`references/upstream-skill.md`](./references/upstream-skill.md) | 373 | 26,161 | `a9765baf5d518242393870c1c5216dd02cad58083c5282f073702aa936cc8b13` |

## Modification Summary (Apache-2.0 Section 4(b))

- **PR #1 Verbatim Baseline (`Refs #75`):**
  - Renamed skill directory from upstream `avoiding_unsafe_rust` to kebab-case `avoiding-unsafe-rust` to match the frontmatter `name:` field and Google Antigravity naming rules (`SKL003`).
  - Placed the **0-byte-altered verbatim copy** of upstream `avoiding_unsafe_rust/SKILL.md` (26,161 bytes) at [`./references/upstream-skill.md`](./references/upstream-skill.md) because it exceeds the 24,000-byte Antigravity `SKILL.md` platform cap (`RUL004` / `SKL005`).
  - Added [`./SKILL.md`](./SKILL.md) as a `< 24 KB` Antigravity entrypoint shim preserving upstream `name` and `description`, adding `metadata`, and directing agents to read `./references/upstream-skill.md` in full.
  - Added this `UPSTREAM.md` manifest and repository root [`../../NOTICE`](../../NOTICE).
  - Excluded upstream `avoiding_unsafe_rust/EVAL.yml`, root `README.md`, `CONTRIBUTING.md`, `LICENSE.md` (identical Apache-2.0 text already provided in [`../../LICENSE`](../../LICENSE)), and `unsafe_rust_review_experimental/`.

## Re-Sync Instructions

1. Clone or fetch `https://github.com/google/rust-skills` outside this repository (e.g., `/tmp/rust-skills-upstream`) and check out the target commit SHA.
2. Diff `/tmp/rust-skills-upstream/avoiding_unsafe_rust/SKILL.md` against `skills/avoiding-unsafe-rust/references/upstream-skill.md`.
3. Copy the updated file verbatim into `skills/avoiding-unsafe-rust/references/upstream-skill.md` without reformatting.
4. Recompute `sha256sum`, line count, and byte size, then update this `UPSTREAM.md`, `SKILL.md` (if upstream frontmatter changed), and root `NOTICE`.
5. Run `./scripts/ci/run_local_ci.sh` before committing on a feature branch.
