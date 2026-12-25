---
name: pdf-notebook-splitter
description: >-
  Splits large Arm, SPARK, and technical reference PDFs into upload-ready
  chunks or bookmark-matched section bundles staying well below December 2026
  Gemini Notebook (NotebookLM) per-source limits. Use when preparing oversized
  manuals for Gemini Notebook ingestion or extracting chapter slices via
  `pixi run split-pdf`. Do NOT use for general PDF authoring, OCR of scanned
  images, or querying/uploading sources inside Gemini Notebook itself (use the
  `gemini-notebook` MCP server for notebook operations).
metadata:
  version: v1
  publisher: jamielapointe
---

# Gemini Notebook PDF Splitter (`pdf-notebook-splitter`)

Use [pdf_notebook_splitter.py](../../scripts/pdf_notebook_splitter.py) through Pixi (`pixi run split-pdf`) to inspect
PDF outlines, extract targeted chapter/register bundles, or auto-split multi-thousand-page manuals for **December 2026
Gemini Notebook (NotebookLM)**.

## Related Skills

- **`/python-pro`**: Python 3.15 (3.14 floor), `pixi`, `ruff`, `basedpyright`/`ty`, and `pytest` 9+ standards governing `scripts/pdf_notebook_splitter.py`.
- **`/github-flow-lifecycle`**: 6-stage Git/GitHub Flow code-delivery protocol when updating the splitter script, skill, or tests.

## December 2026 Gemini Notebook Limits & Safe Budgets

| Constraint | Hard Ceiling | Default Safe Budget | Notes |
| :--- | :--- | :--- | :--- |
| **Words per source** | `500,000` words | `250,000` words (`--max-words`) | Enforced via text extraction; Arm TRMs usually hit word caps first |
| **Size per source** | `200 MB` | `40.0 MiB` (`--max-mib`) | Post-write size verified with automatic bisection if exceeded |
| **Pages per source** | No hard limit | `600` pages (`--max-pages`) | Soft retrieval guardrail (`--max-pages 0` disables) |
| **Sources per notebook** | `50` (Free) to `600` (AI Ultra) | Checked in manifest | `manifest.json` records `fits_free_tier_50_sources` |
| **PDF requirements** | Unencrypted + text layer | Verified per part | Encrypted PDFs fail fast; empty-text parts emit a warning |

## Workflows

### 1. Auto-Split a Large PDF for Gemini Notebook

Splits a manual across its full page range along bookmark boundaries (falling back to balanced page splits for oversized
sections and automatic bisection on dense/image-heavy byte spikes):

```bash
pixi run split-pdf \
  --pdf /path/to/DDI0487M_d_a-profile_architecture_reference_manual.pdf \
  --split-for-notebook \
  --word-count-mode sampled \
  --name-prefix DDI0487M_d \
  --out-dir /tmp/ddi0487_parts
```

Optional tuning flags:

- `--word-count-mode sampled` — precomputes a bounded document-wide grid sample with a `1.25x` safety multiplier for
  rapid O(1) span chunking of 15,000+ page specs.
- `--name-prefix DDI0487M_d` — overrides the raw PDF stem so section-descriptive filenames stay concise in Gemini
  Notebook's Sources panel (e.g., `DDI0487M_d_part05_of_37_C6_2_A64_Base_Instruction_ABS_to_LDUMIN.pdf`); pass
  `--no-section-slugs` to emit plain `<prefix>_partXX_of_YY.pdf` names.
- `--max-words 200000 --max-mib 35 --max-pages 500` — tighten budgets below defaults for denser retrieval.
- `--keep-annots` — preserve PDF `/Annots` link dictionaries (slower on huge manuals; stripped by default).

### 2. Inspect Bookmarks and Extract Targeted Sections

```bash
# Inspect top-level bookmarks and page spans
pixi run split-pdf \
  --pdf /path/to/manual.pdf \
  --list-bookmarks --max-depth 1 --filter "MPAM"

# Extract specific bookmark-matched chapters into one PDF
pixi run split-pdf \
  --pdf /path/to/manual.pdf \
  --prefix "B2 The AArch64" \
  --prefix "K11 Barrier Litmus" \
  --out /tmp/memory_model.pdf

# Run a declarative JSON batch specification
pixi run split-pdf \
  --config slices_spec.json \
  --raw-dir /path/to/raw_pdfs \
  --out-dir /path/to/sliced \
  --manifest-out /path/to/sliced/manifest.json \
  --readme-out /path/to/sliced/README.md
```

## Verification Steps

1. Inspect the generated `manifest.json` and `README.md` in `--out-dir` to confirm every part reports
   `word_count <= max_words`, `size_bytes <= max_bytes`, `has_extractable_text == true`, and exact contiguous source
   page coverage.
2. Run the unit and integration test suite after editing the splitter:

```bash
pixi run pytest tests/test_pdf_notebook_splitter.py -v
```
