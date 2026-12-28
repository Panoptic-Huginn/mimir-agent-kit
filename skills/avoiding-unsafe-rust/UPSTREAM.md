# Upstream Provenance: `avoiding-unsafe-rust`

## Source Metadata

| Field | Value |
| :--- | :--- |
| **Upstream Repository** | <https://github.com/google/rust-skills> |
| **Pinned Commit SHA** | [`c6d134241b9ffa3137e17128b187d0080b03dffc`](https://github.com/google/rust-skills/tree/c6d134241b9ffa3137e17128b187d0080b03dffc) |
| **Upstream Commit Date** | `2026-12-22` (`2026-12-22 13:27:35 -0800`) |
| **Sync Date** | `2026-12-28` |
| **PR #1 Verbatim Baseline Commit** | `d3a51ae` on `main` (permanently archives bit-for-bit `references/upstream-skill.md`) |
| **License** | Apache License, Version 2.0 ([`../../LICENSE`](../../LICENSE), [`../../NOTICE`](../../NOTICE)) |
| **Upstream Copyright & Attribution** | Copyright 2026 Google LLC (authored by Luca Versari, Google LLC) |

## PR #1 Verbatim Baseline Record & SHA-256 Digest

The bit-for-bit unmodified upstream file is permanently archived in commit `d3a51ae` on `main` (`git show d3a51ae:skills/avoiding-unsafe-rust/references/upstream-skill.md`) and was superseded on `HEAD` by the PR #2 modular shards below.

| Upstream Path | Archived Path (at `d3a51ae`) | Lines | Bytes | SHA-256 |
| :--- | :--- | ---: | ---: | :--- |
| [`avoiding_unsafe_rust/SKILL.md`](https://github.com/google/rust-skills/blob/c6d134241b9ffa3137e17128b187d0080b03dffc/avoiding_unsafe_rust/SKILL.md) | `skills/avoiding-unsafe-rust/references/upstream-skill.md` | 373 | 26,161 | `a9765baf5d518242393870c1c5216dd02cad58083c5282f073702aa936cc8b13` |

## PR #2 Sharding Map (`Closes #75`)

| Upstream Scope (`avoiding_unsafe_rust/SKILL.md`) | Local Destination | Structural & Formatting Changes |
| :--- | :--- | :--- |
| Frontmatter, Mission, 4-Step Audit Workflow, Quick Decision Table, References | [`./SKILL.md`](./SKILL.md) | Retained `< 24 KB` Antigravity entrypoint, added `metadata`, negative triggers (`/unsafe-rust-review`, `/rust-pro`), Apache-2.0 Sec. 4(b) notice, `## Related Skills`, expanded Quick Decision Table, boundary anti-pattern summary, and shard routing map. |
| Sections 1–3 (C-ABI/FFI, OS/POSIX/`mmap`, Byte Casting/Zero-Init/`transmute`/Memory Layout) | [`./references/ffi-os-and-memory-layout.md`](./references/ffi-os-and-memory-layout.md) | Converted to `< 24 KB` progressive-disclosure shard with Apache-2.0 Sec. 4(b) header, normalized GFM list spacing (`MD030`), and integrated Rust 1.93/1.95 `MaybeUninit` and `zerocopy` v0.8+ / `bytemuck` citations. |
| Sections 4–6 (`std` Primitives, Concurrency/`Send`/`Sync`/`Pin`, Process-Global Env Mutation) | [`./references/std-concurrency-and-env.md`](./references/std-concurrency-and-env.md) | Converted to `< 24 KB` progressive-disclosure shard with Apache-2.0 Sec. 4(b) header, fixed upstream L340 wrapped `+` bullet parse defect (`MD004`) and list spacing (`MD030`), and integrated Rust 1.99–1.101 `std` APIs and vetted safe-abstraction crates. |
| Temporary PR #1 monolithic archive (`references/upstream-skill.md`) | *Deleted in PR #2* | Permanently retained in `main` git history at commit `d3a51ae`; excluded upstream `EVAL.yml`, root `README.md`, `CONTRIBUTING.md`, `LICENSE.md`, and `unsafe_rust_review_experimental/`. |

## Modification Summary & Cited Additions (Apache-2.0 Section 4(b))

- **PR #1 Verbatim Baseline (`Refs #75`, commit `d3a51ae`):**
  - Renamed skill directory from upstream `avoiding_unsafe_rust` to kebab-case `avoiding-unsafe-rust` (`SKL003`).
  - Archived the 0-byte-altered verbatim copy of upstream `avoiding_unsafe_rust/SKILL.md` (26,161 bytes) behind a `< 24 KB` entrypoint shim, plus `UPSTREAM.md` and repository root [`../../NOTICE`](../../NOTICE).
- **PR #2 Modular Sharding & Cited Enhancements (`Closes #75`):**
  - Replaced the PR #1 shim + monolithic archive with [`./SKILL.md`](./SKILL.md), [`./references/ffi-os-and-memory-layout.md`](./references/ffi-os-and-memory-layout.md), and [`./references/std-concurrency-and-env.md`](./references/std-concurrency-and-env.md), each strictly `< 24,000` bytes and `rumdl` GFM-clean.
  - Added prominent Apache-2.0 Section 4(b) modification headers on every modified/sharded file.
  - Fixed upstream L340 wrapped `+` CommonMark list-marker defect (`MD004`) and 2/3-space list-marker indentation (`MD030`).
  - Added every cited technical enhancement below, verified against live official documentation:

| Addition | Local File(s) | Version / Status | Primary Source URL |
| :--- | :--- | :--- | :--- |
| `[MaybeUninit<T>]` slice APIs (`write_copy_of_slice`, `write_clone_of_slice`, `assume_init_ref`/`mut`/`drop`) | `SKILL.md`, `references/ffi-os-and-memory-layout.md` | Rust 1.93.0 | <https://blog.rust-lang.org/2026/01/22/Rust-1.93.0/> |
| `MaybeUninit<[T; N]>` array `From` / `AsRef` / `AsMut` conversions | `SKILL.md`, `references/ffi-os-and-memory-layout.md` | Rust 1.95.0 | <https://blog.rust-lang.org/2026/04/16/Rust-1.95.0/> |
| `zerocopy` v0.8+ `Immutable`, `KnownLayout`, and `TryFromBytes` | `SKILL.md`, `references/ffi-os-and-memory-layout.md` | `zerocopy` v0.8+ | <https://docs.rs/zerocopy/latest/zerocopy/> |
| `bytemuck::TransparentWrapper` invariant-newtype safety contract | `SKILL.md`, `references/ffi-os-and-memory-layout.md` | `bytemuck` | <https://docs.rs/bytemuck/latest/bytemuck/> |
| `rustix` & `memmap2` I/O-safe OS wrappers | `references/ffi-os-and-memory-layout.md` | `rustix` 1.1+ / `memmap2` | <https://docs.rs/rustix/latest/rustix/>, <https://docs.rs/memmap2/latest/memmap2/> |
| `Vec::into_parts` / `Vec::from_parts` & `Box::into_non_null` | `SKILL.md`, `references/std-concurrency-and-env.md` | Rust 1.99.0 | <https://doc.rust-lang.org/std/vec/struct.Vec.html#method.into_parts>, <https://blog.rust-lang.org/2026/10/01/Rust-1.99.0/> |
| `core::mem::DropGuard` (`new` / `dismiss`) | `SKILL.md`, `references/std-concurrency-and-env.md` | Rust 1.100.0 | <https://doc.rust-lang.org/std/mem/struct.DropGuard.html>, <https://blog.rust-lang.org/2026/11/12/Rust-1.100.0/> |
| `core::alloc::Allocator` trait | `SKILL.md`, `references/std-concurrency-and-env.md` | Rust 1.100.0 | <https://doc.rust-lang.org/std/alloc/trait.Allocator.html> |
| `core::mem::conjure_zst` & capability-witness ZST warning | `SKILL.md`, `references/std-concurrency-and-env.md` | Rust 1.100.0 | <https://doc.rust-lang.org/std/mem/fn.conjure_zst.html> |
| `std::sync::SyncView<T>` | `SKILL.md`, `references/std-concurrency-and-env.md` | Rust 1.101.0 | <https://doc.rust-lang.org/std/sync/struct.SyncView.html>, <https://blog.rust-lang.org/2026/12/24/Rust-1.101.0/> |
| `core::pin::UnsafePinned` nightly-only status | `SKILL.md`, `references/std-concurrency-and-env.md` | Nightly (`#125735`) | <https://github.com/rust-lang/rust/issues/125735> |
| Vetted graph/arena crates (`qcell`, `ghost-cell`, `slotmap`) | `SKILL.md`, `references/std-concurrency-and-env.md` | Stable crates | <https://docs.rs/qcell/latest/qcell/>, <https://docs.rs/ghost-cell/latest/ghost-cell/>, <https://docs.rs/slotmap/latest/slotmap/> |
| Vetted inline / `#![no_std]` crates (`tinyvec`, `heapless`) | `SKILL.md`, `references/std-concurrency-and-env.md` | Stable crates | <https://docs.rs/tinyvec/latest/tinyvec/>, <https://docs.rs/heapless/latest/heapless/> |
| Vetted self-referential crates (`yoke`, `self_cell`) | `SKILL.md`, `references/std-concurrency-and-env.md` | Stable crates | <https://docs.rs/yoke/latest/yoke/>, <https://docs.rs/self_cell/latest/self_cell/> |
| Rust Reference UB & Rustonomicon | `SKILL.md`, both reference shards | Official Rust docs | <https://doc.rust-lang.org/reference/behavior-considered-undefined.html>, <https://doc.rust-lang.org/nomicon/> |

## Re-Sync Runbook

1. Clone or fetch `https://github.com/google/rust-skills` outside this repository (e.g., `/tmp/rust-skills-upstream`) and check out the target upstream commit SHA.

2. Recover the previous verbatim baseline from git history and diff upstream changes:

   ```bash
   git show d3a51ae:skills/avoiding-unsafe-rust/references/upstream-skill.md > /tmp/avoiding-unsafe-prev.md
   diff -u /tmp/avoiding-unsafe-prev.md /tmp/rust-skills-upstream/avoiding_unsafe_rust/SKILL.md
   ```

3. Port every upstream delta into the corresponding modular shard per the Sharding Map above (`SKILL.md`, `references/ffi-os-and-memory-layout.md`, or `references/std-concurrency-and-env.md`), keeping every Markdown file strictly `< 24,000` bytes and preserving Apache-2.0 Section 4(b) modification headers.

4. Re-verify all cited Rust stdlib / crate URLs and nightly-status notes (such as `UnsafePinned` `#125735`), update the pinned SHA, commit date, sync date, and SHA-256 digest in this `UPSTREAM.md`, and update repository root [`../../NOTICE`](../../NOTICE) if upstream copyright or authorship changed.

5. Verify locally on a feature branch before committing:

   ```bash
   pixi run rumdl check --config pyproject.toml --no-exclude skills/avoiding-unsafe-rust
   pixi run python scripts/ci/check_agentic_hygiene.py --repo . --format text --strict
   pixi run python scripts/validate_agentic_settings.py --strict
   ./scripts/ci/run_local_ci.sh
   ```
