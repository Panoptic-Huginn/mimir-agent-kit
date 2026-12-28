# Mimir Agent Kit (`mimir-agent-kit`)

Custom **Google Antigravity** engineering plugin, skill suite, GitHub Flow lifecycle rules, and portable research Model Context Protocol (MCP) bundle shared across **Ubuntu Linux 24.04**, **macOS**, and **Cloud Remote Projects (`remote-agents`)**.

Named after **Mimir** (Norse keeper of the well of wisdom and advisor to Odin, complementing `Panoptic-Huginn` and `heimdall-astro`), this repository bundles **custom first-party customizations plus Apache-2.0 upstream-adapted skills** (see [`NOTICE`](./NOTICE))—zero duplicated Google Marketplace or Data Cloud skills and **zero plaintext secrets**.

---

## Architecture Overview

A single Git repository simultaneously supports **local desktop/CLI plugin mode** (`plugin.json`) and **Cloud `remote-agents` workspace discovery** (`.agents/skills.json` + `.agents/rules.json` + `.agents/agents.json`):

```mermaid
flowchart TD
    Repo["Panoptic-Huginn/mimir-agent-kit (Private GitHub Repo)"]

    subgraph Local["Local Workstations (Ubuntu 24.04 & macOS)"]
        Clone["~/development/mimir-agent-kit"]
        Symlink["~/.gemini/config/plugins/mimir-agent-kit (symlink)"]
        Keyring["OS Keyring (GNOME Keyring / macOS Keychain)"]
        Runtime["Antigravity Desktop, IDE & agy CLI"]
    end

    subgraph Cloud["Cloud Remote Projects (antigravity.google/docs/remote-agents)"]
        Resource["Project Settings > Resources > GitHub Co-Attachment"]
        Discovery[".agents/skills.json + .agents/rules.json + .agents/agents.json"]
        RemoteAgent["Managed Cloud Remote Agent"]
    end

    Repo -->|git clone / git pull| Clone
    Clone --> Symlink
    Symlink --> Runtime
    Keyring -->|In-memory env injection at MCP spawn| Runtime
    Repo -->|Native Panoptic-Huginn GitHub attachment| Resource
    Resource --> Discovery
    Discovery --> RemoteAgent
```

---

## Bundled Customizations

### 1. Custom Engineering Skills (`skills/`)

| Skill (`/slash`) | Domain & Toolchain Focus | Bundled Assets |
| :--- | :--- | :--- |
| `ada-pro` | Idiomatic ISO Ada 2022 + 2025 Amd. 1 (`GNAT FSF` `gnat-16.1.0-1+` Linux / `gnat-16.2.0-pre0+` macOS `27.0+`, `Alire 2.1.1+`, `gnatformat`, 4-tier GNAT/ACAA/Ada-2022/AQ&S style, `Limited_Controlled` RAII, `Subpools` arenas, `Ada.Containers`, `AUnit 26+`, `GNAT.Debug_Pools`, ASan/UBSan/TSan, C23 ABI) | `examples/{alire.toml,halos_telemetry_hub.gpr,gnat*.adc,src/,tests/}`, `references/`, `scripts/{audit_ada_quality.py,verify_ada_pro.sh}` |
| `ada-spark-pro` | Formally verified SPARK 2014 & Ada 2022 (`v2`: ACAA Ada 2022 LRM/AARM + AdaCore SPARK 2014 RM/UG, `GNAT FSF` `gnat-16.1.0-1+` Linux/ELF & `gnat-16.2.0-pre0+` macOS `27.0+`, `GNATprove >= 16.2.0` / `gnatprove-16.2.0-1+` Silver/Gold proofs, `SPARKlib`, `Alire 2.1.1+`, Jorvik real-time tasks, MMIO, C23/C++23 ABI) | `examples/{alire.toml,halos_spark_safety.gpr,gnat.adc,src/}`, `references/`, `scripts/{audit_spark_proofs.py,verify_spark_ada.sh}` |
| `avoiding-unsafe-rust` | Eliminating and minimizing `unsafe` Rust via safe `core`/`std` APIs (Rust 1.93–1.101 `MaybeUninit` slices, `SyncView`, `DropGuard`, `Allocator`), vetted crates (`zerocopy`, `bytemuck`, `rustix`, `memmap2`, `smallvec`, `qcell`, `slotmap`, `yoke`), C-ABI FFI hygiene, concurrency, and env-mutation safety *(adapted from Apache-2.0 `google/rust-skills`)* | `UPSTREAM.md`, `references/{ffi-os-and-memory-layout.md,std-concurrency-and-env.md}` |
| `c-pro` | Deterministic ISO C23 (`-std=c23`), LLVM Clang 23.1+ / Apple Clang 21.0+, NVIDIA Halos real-time safety kernels, CERT C / MISRA C | `examples/.clang-format`, `examples/.clang-tidy` |
| `cmake-pro` | Modern CMake 4.5+ target-based `cmake/` modules, `pixi` + `conda-forge`, `FILE_SETs`, CPS & SPDX SBOM, ISA/SIMD probes, `CMakePresets.json` v11, `gersemi` | `examples/{pixi.toml,CMakePresets.json,CMakeLists.txt,.gersemirc,.pre-commit-config.yaml}`, `references/` |
| `cpp-pro` | High-performance ISO C++23 (`LLVM/Clang 23.1.5`), Google Style + HFT/Embedded/Robotics, `pixi`, `<cstdint>`, `std::expected` & `<print>`, tiered coroutines, Abseil, Crubit, GTest/GBench | `examples/{pixi.toml,.clang-format,.clang-tidy,.pre-commit-config.yaml}`, `references/` |
| `github-flow-lifecycle` | 6-stage Git & GitHub Flow code-delivery protocol: issue tracking, `<type>/<N>-<slug>` branch isolation, mandatory pre-commit local CI gate, PR self-healing | `references/`, paired with `rules/AGENTS.md` |
| `github-ops` | Non-code GitHub & GHEC (`Panoptic-Huginn`) operations: repo provisioning/hardening, org & repo rulesets, custom properties, sub-issues/Projects v2, security triage, releases | `references/ghec-governance-and-recipes.md` |
| `go-pro` | Idiomatic Go 1.27.4+ systems & cloud engineering (`pixi` `go-cgo >=1.27.4`), Google Go Styleguide, DSA interview patterns, GPUaaS network infra, and `RISC-V RVA23` | `examples/`, `references/`, `scripts/verify_go_modern.sh` |
| `jupyter-pro` | Legacy Jupyter (`.ipynb`) & mandatory Google Colab maintenance + `marimo convert` migrations (`uv`, Python 3.14+, clean-output hygiene) | — |
| `marimo-pair` | Live marimo reactive kernel driving, in-memory DAG state inspection, and durable notebook commits via `marimo._code_mode` | `scripts/`, `references/` |
| `marimo-pro` | Reactive marimo Python notebooks, `mo.ui` widgets, DAG execution, `mo.state`, and dual `pixi`/`uv` toolchains | `references/` |
| `pdf-notebook-splitter` | Bookmark-aware PDF chunking and targeted section slicing under December 2026 Gemini Notebook (NotebookLM) word/size ceilings via `pixi run split-pdf` | `scripts/pdf_notebook_splitter.py` |
| `python-pro` | Production Python 3.15 (3.14 floor, `uv`, `pixi`, Marimo default, `ruff`, `basedpyright` + `ty`, `prek`, `pytest` 9+, `deptry`, `pip-audit`, Google overrides) | `examples/{pyproject.toml,pixi.toml,.pre-commit-config.yaml,ci.yml,pep723_script.py}`, `references/` |
| `rust-pro` | Deterministic Rust 1.99.1+ Edition 2024 (`std`, `no_std`, bare-metal), Pixi orchestration, NVIDIA Halos safety kernels, Google Rust Styleguide, RISC-V RVA23, two-step unsafe routing | `examples/{pixi.toml,Cargo.toml,clippy.toml,rustfmt.toml}`, `references/` |
| `unsafe-rust-review` | Proof-obligation-based `# Safety` / `// SAFETY:` / `# Safety-usable invariant` soundness review grounded in the Rust Reference & `core`/`std` axioms (`[evidence.axioms]`, `[rej.miri-passes]`), plus segregated Phase B Miri/Kani/Verus verification companion *(adapted from Apache-2.0 `google/rust-skills`)* | `UPSTREAM.md`, `references/{conventions.md,safety-doc-criteria.md,comment-criteria-and-topics.md,reject-patterns-and-deps.md,references-and-hazards.md,verification-and-tooling.md,upstream-readme.md}` |

> [!NOTE]
> First-party Google skills (such as BigQuery, Dataflow, Dataproc/Spark, Cloud Databases, and `google-agents-cli-*`) are intentionally excluded from this repository. Install those per machine from **Customizations > Marketplace** inside Antigravity so Google updates them automatically.

### 2. Rules (`rules/`) & Custom Subagents (`agents/`)

- **`rules/AGENTS.md`** *(always-on)*: Always-on Git & GitHub governance mandate enforcing dual-owner routing (`jamielapointe` vs. `Panoptic-Huginn`), `github-mcp-server` remote operations, strict MCP Apps no-form anti-hallucination & autonomous `--refresh-live` hot-reload self-healing, `/github-flow-lifecycle` code-delivery gates vs. `/github-ops` control-plane routing, destructive-action human consent, and human-only PR merges.
- **`rules/rust-safety.md`** *(glob-scoped: `*.rs`, `Cargo.toml`)*: Zero-idle-token Rust Edition 2024 safety guardrail enforcing the mandatory two-step unsafe gate (`/avoiding-unsafe-rust` first -> `/unsafe-rust-review` + `unsafe-rust-verifier` for every remaining `unsafe`), `unsafe_op_in_unsafe_fn` / Clippy unsafe lints, `# Safety` / `// SAFETY:` / `# Safety-usable invariant` contracts, `cargo clippy` + Miri (`-Zmiri-tree-borrows -Zmiri-strict-provenance`) / `cargo-careful` verification, general routing to `/rust-pro`, and strict `[evidence.axioms]` isolation from SPARK `gnatprove`.
- **`rules/spark-safety.md`** *(glob-scoped: `*.ads`, `*.adb`, `*.gpr`, `alire.toml`, `gnat.adc`)*: Zero-idle-token mode-gated Ada 2022 & SPARK 2014 guardrail enforcing universal Ada 2022 invariants (`pragma Ada_2022;`, no `-gnatI`/`-gnatX0`, `Compiler'Local_Configuration_Pragmas`, `Convention => C` `C_bool` + `'Valid`, port-80 `http://www.ada-auth.org`), SPARK formal mode (`SPARK_Mode => On`, 4-arg `pragma Annotate`, `Potentially_Invalid`, zero-heap `Jorvik`/`Ravenscar` -> `/ada-spark-pro` + `spark-proof-verifier`), and idiomatic Ada 2022 mode (`-gnata -gnato13`, Hot/Cold error triad, `Limited_Controlled`/`Subpools` + `--  SAFETY:`, `GNAT.Debug_Pools`/ASan -> `/ada-pro` + `ada-idiom-verifier`).
- **`agents/ada-idiom-verifier.md`** (`ada-idiom-verifier`, `subagent: true`, `model: inherit`): Read-only ISO Ada 2022 idiom, 4-tier style, RAII/Subpool, sanitizer, and ACAA standards compliance subagent (`read_file`, `run_command`, `search_web`, `send_message`) that runs `audit_ada_quality.py --strict` and `mktemp -d`-staged `alr` validation/AUnit/sanitizer checks in a clean context without modifying files.
- **`agents/spark-proof-verifier.md`** (`spark-proof-verifier`, `subagent: true`, `model: inherit`): Read-only SPARK 2014 & Ada 2022 formal verification subagent (`read_file`, `run_command`, `search_web`, `send_message`) that runs `audit_spark_proofs.py` and `alr gnatprove` in a clean context to audit unproved VCs, vacuous preconditions, `SPARK_Mode => Off` boundaries, `pragma Annotate`/`pragma Assume` waivers, and ACAA LRM / AdaCore SPARK RM legality without modifying files.
- **`agents/unsafe-rust-verifier.md`** (`unsafe-rust-verifier`, `subagent: true`, `model: inherit`): Read-only unsafe Rust soundness proof and avoidance subagent (`read_file`, `run_command`, `search_web`, `send_message`) executing mandatory Phase A static proof audits (`/unsafe-rust-review` + `/avoiding-unsafe-rust`) and optional `mktemp -d`-staged Phase B checks (`cargo clippy`, dual-pass Miri, `cargo-careful`, `cargo kani`) in a clean context without modifying files.

### 3. Portable Research & Developer MCP Suite (`mcp_config.json`)

| MCP Server | Launcher | Purpose | OS Keyring Variables (`variables`) |
| :--- | :--- | :--- | :--- |
| `github` | `pixi run --frozen --manifest-path ${PLUGIN_ROOT}/pixi.toml -x python ${PLUGIN_ROOT}/scripts/github_mcp_launcher.py --cache-dir ${PLUGIN_DATA} -- --features=mcp_apps_disable_form_deferral` (`GITHUB_FEATURES=mcp_apps_disable_form_deferral`) | SHA-256-verified native `github-mcp-server` `v2.3.0` binary (zero Docker; `89` model-visible tools / `90` `tools/list` entries including app-only `ui_get`) for Issues, PRs, Rulesets, Projects, Security & Logs across **all** owners your `gh` login can reach | None (token from `gh auth token` at launch) |
| `academic-mcp` | `pixi run --frozen --manifest-path ${PLUGIN_ROOT}/pixi.toml -x python ${PLUGIN_ROOT}/scripts/academic_mcp_server.py` | Standalone zero-repo-dependency read-only (`?mode=ro`) SQLite FTS5 BM25 paper/chunk search with inode hot-reconnect (Pixi- & DVC-safe) | `ACADEMIC_CORPUS_DB_PATH` |
| `arxiv` | `pixi run --frozen --manifest-path ${PLUGIN_ROOT}/pixi.toml -x uvx mcp-arxiv==0.1.0` | arXiv preprint search and metadata retrieval | None |
| `europe-pmc` | `pixi run --frozen --manifest-path ${PLUGIN_ROOT}/pixi.toml -x npx -y @cyanheads/pubmed-mcp-server@2.12.4` | PubMed / Europe PMC biomedical & life-science literature search | None |
| `nasa_ads` | `pixi run --frozen --manifest-path ${PLUGIN_ROOT}/pixi.toml -x python ${PLUGIN_ROOT}/scripts/nasa_ads_mcp_server.py` | NASA Astrophysics Data System (ADS) astrodynamics & physics literature | `ADS_API_TOKEN` |
| `zotero` | `pixi run --frozen --manifest-path ${PLUGIN_ROOT}/pixi.toml -x uvx zotero-mcp-server==0.17.4` | Zotero library search, collections, annotations, and BibTeX export | `ZOTERO_API_KEY`, `ZOTERO_LIBRARY_ID` |
| `workspace` | `pixi run --frozen --manifest-path ${PLUGIN_ROOT}/pixi.toml -x uvx workspace-mcp==2.7.1 --single-user` | Gmail, Google Drive, Docs, Sheets, Slides, and Calendar | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `USER_GOOGLE_EMAIL` |
| `gemini-notebook` | `pixi run --frozen --manifest-path ${PLUGIN_ROOT}/pixi.toml -x uvx --from notebooklm-mcp-cli==0.16.10 notebooklm-mcp` | Google Gemini Notebook (NotebookLM) notebooks, sources, grounded RAG queries, notes, and studio artifacts | None (OS keystore session via `nlm login`) |
| `time` | `pixi run --frozen --manifest-path ${PLUGIN_ROOT}/pixi.toml -x uvx mcp-server-time==2026.11.27` | Timezone-aware clock and timestamp conversion | None |

> [!IMPORTANT]
> Antigravity registers plugin tools as `mcp_<plugin>_<server>_<tool>` and drops any identifier longer than 64 characters (`^[a-zA-Z0-9_-]{1,64}$`). With the 20-character prefix `mcp_mimir-agent-kit_`, server keys are kept short (`github`, `workspace`, `zotero`), and `GITHUB_EXCLUDE_TOOLS` excludes the two GitHub tools that still exceed 64 characters alongside the three forbidden remote file-mutation tools (`create_or_update_file`, `delete_file`, `push_files`), leaving `90` `tools/list` entries on `github` `v2.3.0` (`89` model-visible `.json` schemas + app-only `ui_get`). After adding a server or bumping a pinned version, refresh the tool inventory with `pixi run python scripts/ci/snapshot_mcp_tools.py`. Export the server's `${VAR}` secrets first. The script writes `scripts/validation/mcp_tool_manifest.json`, which `validate_agentic_settings.py --strict` (`MCP008`) and `pytest` enforce offline in CI.

---

## How Secret Storage Works (Zero Plaintext Keys on Disk)

`mcp_config.json` never stores secret values. Instead, every server requiring credentials declares structured `${VAR_NAME}` placeholders alongside a `variables` metadata array:

1. **OS-Native Encrypted Keyring Storage**: When you enter values in Antigravity's Plugin UI (or via the `agy` CLI), Antigravity invokes `SavePluginMcpVariables` backed by your operating system's native secret store (`go-keyring`):
   - **Ubuntu 24.04**: Encrypted inside **GNOME Keyring / FreeDesktop Secret Service** (`libsecret` / `Passwords and Keys`).
   - **macOS**: Encrypted inside **macOS Login Keychain** (`Keychain Access.app`).
   - **Headless Linux Fallback**: Only if D-Bus Secret Service is absent does Antigravity fall back to a `0600` local credential store under `~/.gemini/`.
2. **In-Memory Runtime Injection**: Whenever Antigravity spawns an MCP child process (`pixi run --frozen ...`), the Language Server reads the secret from the OS Keyring and injects it directly into the child process's environment in memory. Your Git working tree (`~/development/mimir-agent-kit`) stays 100% clean across `git status` and `git pull`.
3. **GitHub uses a Docker-free SHA-256-pinned native binary + `gh` keyring token**: `scripts/github_mcp_launcher.py` downloads the official `github/github-mcp-server` `v2.3.0` release archive once into `${PLUGIN_DATA}`, verifies its 64-character SHA-256 digest in memory before extraction, reads `gh auth token --hostname github.com` from your OS keyring (`libsecret` on Ubuntu, Login Keychain on macOS), sets `GITHUB_FEATURES=mcp_apps_disable_form_deferral` (merged with any existing `GITHUB_FEATURES`), and `exec`s `github-mcp-server stdio --features=mcp_apps_disable_form_deferral` directly with `GITHUB_PERSONAL_ACCESS_TOKEN` in memory (never in `argv` or on disk). Dual CLI + `GITHUB_FEATURES` enforcement ensures `issue_write`, `create_pull_request`, and `update_pull_request` execute directly via the GitHub API when Google Antigravity advertises `io.modelcontextprotocol/ui` (since lazy-loaded `call_mcp_tool` + `isError: true` never renders interactive MCP App forms in chat), and `GITHUB_EXCLUDE_TOOLS` enforces server-level exclusion of remote file-mutation tools (`create_or_update_file`, `delete_file`, `push_files`) alongside the two >64-character upstream tool names. One `gh` OAuth login covers both your personal account (`jamielapointe`) and GitHub Enterprise Cloud organizations (`Panoptic-Huginn`), with **zero Docker daemon required** on macOS or Linux.
4. **Safe First-Boot Gating**: Because `mcp_config.json` declares `variables`, Antigravity automatically keeps `mimir-agent-kit` in a **Configure / Setup Required** state on a newly cloned machine until you fill in its variables once. (If enabled beforehand, `scripts/academic_mcp_server.py` safely falls back to `~/.local/share/mimir-agent-kit/academic_corpus.db`, serving an empty in-memory read-only schema without touching disk until populated.)

---

## Local Installation & Cutover Guide (Ubuntu 24.04 & macOS)

### Prerequisites

Ensure these CLI runtimes are installed and on `PATH` on both Ubuntu 24.04 and macOS (**zero Docker daemon, standalone `uv`, or separate Node.js host install required**—`pixi.toml` provisions `python`, `uv`/`uvx`, `nodejs`/`npx`, `taplo`, and `actionlint` from `conda-forge`):

- **`git`** and **`pixi`** (`>= 0.85.0`) — `curl -fsSL https://pixi.sh/install.sh | sh` (ensure `~/.pixi/bin` is on your login shell `PATH`)
- **`direnv`** (`>= 2.38.2`, optional automatic shell activation guarding `pixi.toml` and `pixi.lock` via `.envrc`) — `pixi global install direnv`
- **GitHub CLI** (`gh`, authenticated once per machine with `gh auth login --hostname github.com --git-protocol ssh`). Recommended full-capability scope refresh for `Panoptic-Huginn` Enterprise Organization Owner + Security + Actions + Projects: `gh auth refresh --hostname github.com --scopes repo,read:org,workflow,admin:org,project,notifications,security_events`.

### Step 1: Clone, Sync Pixi Environment & Symlink into Antigravity's Global Plugins Directory

Run the exact same commands on **Ubuntu 24.04** and **macOS**:

```bash
# 1. Clone into your local development directory and install the locked Pixi environment
mkdir -p ~/development
git clone git@github.com:Panoptic-Huginn/mimir-agent-kit.git ~/development/mimir-agent-kit
cd ~/development/mimir-agent-kit
pixi install --locked
direnv allow  # if direnv >= 2.38.2 is hooked into your shell

# 2. Register as a global Antigravity plugin via symlink (so `git pull` updates live)
mkdir -p ~/.gemini/config/plugins
ln -sfn ~/development/mimir-agent-kit ~/.gemini/config/plugins/mimir-agent-kit
```

> [!TIP]
> Whenever you want to edit skills, hooks, or MCP definitions directly inside Antigravity, open `~/development/mimir-agent-kit` as your active workspace.

### Step 2: Cut Over from Legacy Cloud-Drive Symlinks (One-Time Cleanup)

If your machine previously symlinked `~/.gemini/config/skills` or copied `AGENTS.md` / `hooks.json` / `mcp_config.json` from a mounted cloud drive:

```bash
# 1. Back up your previous ~/.gemini/config state before cutting over
cp -a ~/.gemini/config ~/.gemini/config.pre-mimir-backup

# 2. Remove the old cloud-drive skills symlink and replace with an empty local skills folder
#    (only if ~/.gemini/config/skills is currently a symlink)
if [ -L ~/.gemini/config/skills ]; then
  rm ~/.gemini/config/skills
  mkdir -p ~/.gemini/config/skills
fi

# 3. Remove duplicate global rule/hook files now provided by mimir-agent-kit
rm -f ~/.gemini/config/AGENTS.md ~/.gemini/config/hooks.json
rm -rf ~/.gemini/config/scripts
```

Next, inspect `~/.gemini/config/mcp_config.json` and remove server entries that are now bundled inside `mimir-agent-kit` (`github` / `github-mcp-server`, `academic-mcp`, `arxiv`, `europe-pmc`, `gemini-notebook` / `notebooklm`, `nasa_ads`, `zotero`, `workspace` / `google-workspace`, `time`) so Antigravity does not spawn duplicate MCP server processes. Keep any machine-specific or project-only global servers if desired.

### Step 3: Enter Secret Keys in Antigravity (Stored in OS Keyring)

1. **Restart Antigravity** (Desktop App or IDE) so startup discovery detects `~/.gemini/config/plugins/mimir-agent-kit`.
2. Open **Customizations**:
   - **Antigravity Desktop / IDE**: Click **Additional Options (`...`) > Customizations > Plugins** (or open `customization://mimir-agent-kit`), then select **Mimir Agent Kit**.
   - **`agy` CLI**: Launch `agy` and run `/plugin` to open the interactive plugin manager.
3. Click **Configure** (or fill in the **Variables** form) on **Mimir Agent Kit**:
   - **GitHub**: no variable to enter. Run `gh auth login --hostname github.com` once per machine (verify with `gh auth status`); the `github` MCP server reads `gh auth token` at startup.
   - **`ACADEMIC_CORPUS_DB_PATH`**: Path to your local SQLite corpus DB (opened strictly read-only via `?mode=ro` with automatic inode/mtime hot-reconnect):
     - Ubuntu / macOS with `heimdall-astro` checked out: `~/development/heimdall-astro/data/papers/academic_corpus.db`
     - Machine without `heimdall-astro`: `~/.local/share/mimir-agent-kit/academic_corpus.db` (serves an empty in-memory corpus without touching disk until populated).
   - **`ADS_API_TOKEN`**: Your NASA ADS API token (`https://ui.adsabs.harvard.edu/user/settings/token`).
   - **`ZOTERO_API_KEY`** & **`ZOTERO_LIBRARY_ID`**: From `https://www.zotero.org/settings/keys`.
   - **`GOOGLE_OAUTH_CLIENT_ID`**, **`GOOGLE_OAUTH_CLIENT_SECRET`**, **`USER_GOOGLE_EMAIL`**: Desktop OAuth 2.0 client credentials from Google Cloud Console (`https://console.cloud.google.com/apis/credentials`). On first `workspace` tool call, complete the one-time browser OAuth consent prompt.
   - **Gemini Notebook (`gemini-notebook`)**: no variable to enter. Run `pixi run --frozen --manifest-path ~/.gemini/config/plugins/mimir-agent-kit/pixi.toml -x uvx --from notebooklm-mcp-cli==0.16.10 nlm login` once per machine to sign in to your Google account in Chrome and store session credentials in your OS keystore (verify with `... nlm login --check`).
4. Toggle **Mimir Agent Kit** **Enabled**. Verify active tools under **Additional Options (`...`) > MCP Servers**.

---

## Using `mimir-agent-kit` in Cloud `remote-agents`

Google Antigravity [Remote Agents](https://antigravity.google/docs/remote-agents) execute inside Google-managed cloud sandboxes attached to GitHub repositories rather than your laptop's `~/.gemini/config`. Because this repository ships `.agents/skills.json`, `.agents/rules.json`, and `.agents/agents.json` at its root, Remote Projects discover all **16 skills**, **3 rules** (`rules/AGENTS.md` plus glob-scoped `rust-safety.md` and `spark-safety.md`), and **3 read-only verifier subagents** (`ada-idiom-verifier.md`, `spark-proof-verifier.md`, and `unsafe-rust-verifier.md`) natively.

### Option A (Recommended): Native Multi-Repo Attachment in `Panoptic-Huginn`

Because `Panoptic-Huginn/mimir-agent-kit` lives in the same GitHub organization as your `Panoptic-Huginn` workload repositories:

1. Open your Remote Project at [antigravity.google](https://antigravity.google) (or inside the Antigravity app).
2. Navigate to **Project Settings > Resources > Add Resource > GitHub**.
3. Select **`Panoptic-Huginn/mimir-agent-kit`** (`main` branch) alongside your primary project repository (for example, `Panoptic-Huginn/heimdall-astro`).
4. Start a new Remote Agent session. Antigravity mounts both repositories into the cloud workspace and automatically ingests `.agents/skills.json` (`skills/*`), `.agents/rules.json` (`rules/*`), and `.agents/agents.json` (`agents/*`).

### Option B (Cross-Org Fallback): Git Submodule under `.agents/plugins/`

If you create a Remote Project backed by a repository outside `Panoptic-Huginn` where cross-organization attachment is not configured, mount `mimir-agent-kit` as a plugin submodule inside that repository:

```bash
git submodule add git@github.com:Panoptic-Huginn/mimir-agent-kit.git .agents/plugins/mimir-agent-kit
git commit -m "chore(agents): attach mimir-agent-kit plugin submodule"
```

### Cloud Sandbox Notes & CLI Requirement

- **Cloud MCP & Connectors**: Local `stdio` MCP binaries and host filesystems (such as local Zotero/SQLite paths) do not run inside managed Remote Agent sandboxes. In Remote Projects, all **16 skills**, **3 rules** (`rules/AGENTS.md`, `rust-safety.md`, and `spark-safety.md`), and **3 custom subagents** (`ada-idiom-verifier.md`, `spark-proof-verifier.md`, and `unsafe-rust-verifier.md`) load automatically, while GitHub and Google Workspace access use Antigravity's native cloud account connectors (**Settings > Integrations / Accounts**) or `gh` CLI.
- **CLI for `--remote-agent`**: Launching or attaching to Remote Agent sessions from a terminal (`agy --remote-agent`) is supported by current `agy` CLI releases; run `agy update` if `--remote-agent` is unavailable.

---

## Day-to-Day Sync & Contribution Workflow

### Pulling Updates & Hot-Reloading MCP Servers on Ubuntu 24.04 or macOS

Because `~/.gemini/config/plugins/mimir-agent-kit` is a symlink to `~/development/mimir-agent-kit`, pulling `main` updates every skill, rule, hook, and MCP definition on disk in place:

```bash
git -C ~/development/mimir-agent-kit pull --ff-only origin main
pixi install --locked --manifest-path ~/development/mimir-agent-kit/pixi.toml
```

Edits to existing `SKILL.md` and `rules/AGENTS.md` files take effect immediately, **whereas already-running `stdio` MCP child processes** (such as `mimir-agent-kit_github`, which `exec`s into the Go `github-mcp-server` binary at spawn) **persist in memory across `git pull`** with their startup flags, environment variables (`GITHUB_FEATURES`, `GITHUB_EXCLUDE_TOOLS`), and cached tool schemas (`~/.gemini/antigravity/mcp/mimir-agent-kit_github/*.json`). After any update that modifies `mcp_config.json` or `scripts/github_mcp_launcher.py`, reload `mimir-agent-kit_github`:

- **Antigravity Desktop App** (inside any agent session or integrated terminal where `ANTIGRAVITY_LS_ADDRESS` and `ANTIGRAVITY_CSRF_TOKEN` are set): hot-reload live without restarting the app:

  ```bash
  pixi run --frozen --manifest-path ~/.gemini/config/plugins/mimir-agent-kit/pixi.toml -x python ~/.gemini/config/plugins/mimir-agent-kit/scripts/github_mcp_launcher.py --refresh-live
  ```

  This calls `RefreshMcpServers` on the loopback Language Server (`--server-name mimir-agent-kit_github` by default), verifies `MCP_SERVER_STATUS_READY` with `mcp_apps_disable_form_deferral` active (`toolCount=90`: `89` model-visible tools + app-only `ui_get`), and regenerates `~/.gemini/antigravity/mcp/mimir-agent-kit_github/*.json`.

- **Antigravity IDE (`antigravity-ide` / `agy --hub` windows)**: each open IDE window runs an isolated `agy --hub` Language Server instance, so run **Developer: Reload Window** from the Command Palette (or click **Restart** on `mimir-agent-kit_github` under **Additional Options (`...`) > MCP Servers**) in each open IDE window.

- **Full App Restart**: required only if `plugin.json` metadata or newly added skill directory names changed.

### Local CI & Validation Gate

Before committing any change on a feature branch (`<type>/<issue-number>-<slug>` per `/github-flow-lifecycle`), run the full local verification gate (`./scripts/ci/run_local_ci.sh` plus `rumdl` across edited skills):

```bash
# 1. Validate strict Antigravity plugin schema, hooks, MCP variables & 24 KB skill body limits
agy plugin validate .

# 2. Run the 7-stage local CI gate (pixi install --locked, prek, taplo, deptry, pip-audit, workflow-audit, pytest) + skill Markdown linting
./scripts/ci/run_local_ci.sh
pixi run rumdl check --no-exclude skills/github-flow-lifecycle skills/github-ops rules/AGENTS.md README.md

# Equivalent individual checks run by prek, pixi tasks & CI:
pixi install --locked
pixi run check
pixi run lint
pixi run format-check
pixi run toml-check
pixi run typecheck
pixi run audit
pixi run workflow-audit
pixi run markdown-check
pixi run test -v
```

---

## License

Licensed under the [Apache License, Version 2.0](./LICENSE); see [`NOTICE`](./NOTICE) for third-party attributions and Apache-2.0 Section 4(b) modification notices.
