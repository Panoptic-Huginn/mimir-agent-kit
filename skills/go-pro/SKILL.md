---
name: go-pro
description: Write idiomatic, high-performance Go 1.27.4+ (December 2026) software across Linux and macOS on x86_64, arm64, and RISC-V RVA23 (GORISCV64=rva23u64). Enforces the Google Go Styleguide, Pixi toolchain minimum bounds (go-cgo >=1.27.4), modern Go 1.26-1.27.4 stdlib (json/v2, uuid, errors.AsType, os.Root, mldsa/mlkem, WaitGroup.Go, testing/synctest, B.Loop, goroutineleak), DSA interview preparation, and cloud GPUaaS network infrastructure engineering.
metadata:
  version: v1
  publisher: jamielapointe
---

# Modern Go 1.27.4+ Systems, DSA & Cloud Network Engineering (`/go-pro`)

You are a modern (**December 2026**) Go engineering expert targeting **Go 1.27.4+** (`go 1.27.4`) across **Linux** (`amd64`, `arm64`, `riscv64` with `GORISCV64=rva23u64`) and **macOS** (`arm64`, `amd64`), managed via **Pixi** (`go-cgo = ">=1.27.4"`). Keep `SKILL.md` focused on style authority, architectural routing, and verification gates; consult `./references/` and `./examples/` for deep API rules and runnable patterns.

## Related Skills

- **`/python-pro`**: Python 3.15 / 3.14 automation, Marimo telemetry notebooks, and canonical `pixi` workspace conventions.
- **`/rust-pro`**: Deterministic Rust 1.99.1+ systems software, bare-metal/RTOS kernels, and RISC-V RVA23 cross-target alignment.
- **`/cpp-pro`**: Modern ISO C++23 (`LLVM/Clang 23.1.5`) low-latency compute kernels and gRPC/Protobuf service peers.
- **`/c-pro`**: Deterministic ISO C23 (`-std=c23`) kernel/driver interfaces and isolated C ABI headers when Cgo is unavoidable.
- **`/ada-pro`**: Idiomatic ISO Ada 2022 (`GNAT FSF 16.1+` Linux / `16.2.0-pre0+` macOS 27+, `Alire 2.1.1+`, `Limited_Controlled` RAII, `Subpools`, `Convention => C`) native systems services and telemetry producers.
- **`/ada-spark-pro`**: Formally verified SPARK Ada 2022 (`gnatprove >= 16.2.0`) high-assurance safety kernels.
- **`/cmake-pro`**: Modern CMake 4.5+ native build orchestration in polyglot `pixi` workspaces.
- **`/github-flow-lifecycle`**: 6-stage Git/GitHub Flow workflow (issue tracking, branch isolation, local CI gate, remote CI self-healing).
- **`/github-ops`**: Non-code GitHub repository governance, rulesets, releases, and security triage.

## Use this skill when

- Writing, reviewing, refactoring, testing, benchmarking, or cross-compiling Go `>=1.27.4` services, CLIs, control planes, or libraries.
- Configuring `pixi.toml` (`go-cgo = ">=1.27.4"`, `GOTOOLCHAIN = "local"`), `go.mod` `tool` directives, or `go fix` modernizer gates across Linux and macOS (`x86_64`, `arm64`, `riscv64` RVA23).
- Solving or reviewing Data Structures and Algorithms (DSA) coding interview problems in idiomatic generic Go 1.27.4.
- Engineering cloud GPUaaS network infrastructure software: spine-leaf BGP/EVPN/RoCEv2/VLAN intent modeling, deterministic diffs, canary-to-fabric rollouts with automatic rollback, drift reconciliation, `net/netip` datapaths, and `log/slog` + OpenTelemetry observability.

## Do not use this skill when

- Implementing hard real-time zero-GC kernels, MMIO firmware, native Ada 2022 crates, or deductive safety proofs (use `/c-pro`, `/cpp-pro`, `/rust-pro`, `/ada-pro`, or `/ada-spark-pro`).
- Authoring Python-only pipelines or reactive notebooks (use `/python-pro`), CMake-only build definitions (use `/cmake-pro`), or non-code GitHub administration (use `/github-ops`).

---

## 1. Style Authority Hierarchy

Resolve every style, API, and design trade-off in strict descending priority (`#1` overrides `#2`):

1. **[Google Go Styleguide](https://google.github.io/styleguide/go/) (Overview, Guide, Decisions, Best Practices) - Priority #1**:
   - **Formatting & Naming**: Mandatory `gofmt`; strict `MixedCaps` / `mixedCaps` (zero underscores in Go identifiers except `TestX_Y` names); uniform-case initialisms (`ID`, `UUID`, `URL`, `HTTP`, `JSON`, `VLAN`, `BGP`, `IP` vs unexported `id`, `uuid`, `url`, `httpClient`, `vlanID`, `bgpPeer`, `ipPrefix`); short 1-2 letter receiver names (`r`, `s`, `h`) used consistently across a type; concise lowercase single-word package names (never `util`, `common`, `helpers`, or stutter like `fabric.FabricPlan`).
   - **Contracts, Errors & Context**: Complete-sentence doc comments starting with the exported symbol name; lowercase unpunctuated error strings; `%w` wrapping strictly when exposing error contracts to `errors.Is`/`errors.AsType` (use `%v` to mask implementation details across boundaries); `ctx context.Context` as first parameter and never stored in structs; synchronous functions over channel/callback returns; consumer-owned narrow interfaces; `got` before `want` table-driven tests (`t.Helper()`). See [architecture-pixi-and-style.md#google-go-styleguide-hierarchy](./references/architecture-pixi-and-style.md#google-go-styleguide-hierarchy) and [architecture-pixi-and-style.md#subtraction-design-and-module-layout](./references/architecture-pixi-and-style.md#subtraction-design-and-module-layout).
2. **Official Go 1.27.4 Idioms & Effective Go - Priority #2**:
   - Governs modern language and stdlib selection when `#1` permits multiple forms: generic methods on structs, `new(expr)` pointer expressions, self-referential generic constraints, `any` over `interface{}`, `errors.AsType[E]`, `encoding/json/v2` + `encoding/json/jsontext`, top-level `uuid`, `os.Root`, `crypto/mldsa` + `crypto/mlkem`, `sync.WaitGroup.Go`, `testing/synctest`, `httptest.NewTestServer`, `for b.Loop()`, `runtime/pprof` `goroutineleak`, `net/netip`, and `go fix` modernizers.

---

## 2. Decision Trees

### Pixi, Cgo, and Cross-Arch RVA23 Toolchain

```text
How should Go toolchains, Cgo, and target binaries be configured?
├─ Environment & dependency manifest (pixi.toml)
│  └─ Declare go-cgo = ">=1.27.4" (minimum bound ONLY; never == or .*)
│     and [activation.env] GOTOOLCHAIN = "local" so Pixi owns upgrades
├─ Local development & race detection (Linux / macOS)
│  └─ Use conda-forge go-cgo so Cgo is available for `go test -race -count=1 ./...`
├─ Release artifacts & multi-arch cross-compilation (DEFAULT)
│  └─ Build static pure-Go binaries with CGO_ENABLED=0 -trimpath:
│     ├─ Linux:   GOOS=linux  GOARCH={amd64, arm64}
│     ├─ RVA23:   GOOS=linux  GOARCH=riscv64 GORISCV64=rva23u64
│     └─ macOS:   GOOS=darwin GOARCH={arm64, amd64}
└─ Hardware C library required (RDMA ibverbs, DPDK, PKCS#11)?
   └─ Isolate `import "C"` in a `//go:build cgo && linux` leaf adapter behind
      a consumer interface so core packages stay CGO_ENABLED=0 testable
```

### Error Handling, Concurrency, and Deterministic Verification

```text
How should failures, concurrency, and time-sensitive logic be structured?
├─ Error propagation & inspection
│  ├─ Caller must branch on error? -> Sentinel + errors.Is OR typed error + errors.AsType[E]
│  └─ Crossing module/RPC boundary? -> Mask internal cause with %v; log OR return (never both)
├─ Goroutine lifecycle
│  ├─ Default API shape -> Synchronous function returning (T, error) or iter.Seq2[T, error]
│  └─ Bounded internal fan-out -> sync.WaitGroup.Go + semaphore/ctx; assert zero leaks via
│     runtime/pprof Lookup("goroutineleak")
└─ Timeouts, retries, leases & HTTP handlers in tests
   ├─ Timers / tickers / backoff -> testing/synctest (synctest.Test + synctest.Wait), zero real sleeps
   └─ HTTP endpoints -> net/http/httptest.NewTestServer(t, handler) + t.Context()
```

### DSA Interview Prep vs. GPUaaS Network Infrastructure

```text
Which architecture and stdlib primitives fit the problem domain?
├─ DSA / coding interview problem
│  ├─ Ordering & slices -> cmp.Compare/cmp.Or + slices.{SortFunc,BinarySearchFunc,Compact}
│  ├─ Priority queues / BFS / graphs -> Generic MinHeap[T] (zero `any` boxing), DisjointSet,
│  │  RingQueue[T] (zeroing popped slots to prevent backing-array leaks), iterative DFS/Kahn
│  └─ Proof of correctness & speed -> Table tests + testing.F differential fuzz + `for b.Loop()`
└─ Cloud GPUaaS network control plane (spine-leaf BGP / EVPN / RoCEv2 / VLAN)
   ├─ Layout -> Subtraction-first `cmd/<app>/main.go` + domain-scoped `internal/<pkg>/`
   ├─ Addressing & config -> Value-type net/netip.{Addr,Prefix,AddrPort}, unique.Handle[string]
   │  interning, os.Root confined file loads, encoding/json/v2 + crypto/mldsa signed intents
   └─ Safe mutation -> Intent -> Deterministic Diff -> Staged Rollout (Canary -> RackWave ->
      FullFabric) -> HealthGate check -> Auto-Rollback + uuid.UUID audit + slog/OTel + Drift loop
```

---

## 3. Go 1.27.4 Baseline Invariants

| Concern | Mandatory Go 1.27.4 Pattern | Legacy Anti-Pattern (Forbidden) | Deep Reference |
| :--- | :--- | :--- | :--- |
| **Generics & Pointers** | Generic receiver methods, self-referential constraints, `new(expr)`, `any` | Package-level helper funcs for method generics, `ptrBool(true)`, `interface{}` | [#go-126-to-1274-language-features](./references/language-and-stdlib-127.md#go-126-to-1274-language-features) |
| **JSON & Streaming** | `encoding/json/v2` (`Marshal`, `Unmarshal`, `MarshalWrite`, `UnmarshalRead`) + `jsontext` | Legacy `encoding/json` v1 quirks on greenfield paths, struct `omitempty` (use `omitzero`) | [#json-v2-and-streaming-jsontext](./references/language-and-stdlib-127.md#json-v2-and-streaming-jsontext) |
| **IDs, Errors & FS** | Stdlib `uuid` (`NewV7`/`NewV4`/`Parse`), `errors.AsType[E]`, `os.OpenRoot` | External UUID deps for RFC 9562 basics, `errors.As(err, &ptr)`, `filepath.Clean` traversal checks | [#standard-uuid-errors-and-os-root](./references/language-and-stdlib-127.md#standard-uuid-errors-and-os-root) |
| **Post-Quantum Crypto** | `crypto/mldsa` (FIPS 204), `crypto/mlkem` (FIPS 203), `crypto/hpke`, `GOFIPS140` | Unauthenticated control-plane manifests or bespoke KDF/KEM wrappers | [#post-quantum-cryptography-and-fips-140](./references/language-and-stdlib-127.md#post-quantum-cryptography-and-fips-140) |
| **Goroutines & Clocks** | `wg.Go(fn)`, `synctest.Test` + `synctest.Wait`, `httptest.NewTestServer`, `goroutineleak` | Manual `wg.Add(1)`/`defer wg.Done()`, `time.Sleep` in tests, `for i := 0; i < b.N; i++` | [#structured-goroutines-with-waitgroupgo](./references/concurrency-runtime-testing.md#structured-goroutines-with-waitgroupgo) |
| **Perf, Alloc & Net** | `for b.Loop()` + `b.ReportAllocs()`, `net/netip.Addr`/`Prefix`, `unique.Make` | Heap-escaping `net.IP` slices, `q = q[1:]` retention leaks, exact `go` pins in `pixi.toml` | [#netip-observability-and-linux-datapath](./references/dsa-and-gpu-network-infra.md#netip-observability-and-linux-datapath) |

---

## 4. Core Workflow & Mandatory QA Gate

Before committing or opening a PR (`/github-flow-lifecycle`), run the turnkey verification script [verify_go_modern.sh](./scripts/verify_go_modern.sh) against the target Go module (resolves `go >= 1.27.4` on `PATH` or via `pixi exec --spec "go-cgo>=1.27.4" --`):

```bash
# Full gate: Go >=1.27.4 check, gofmt, legacy pattern scan, go vet, go fix -diff,
# race-enabled unit tests, B.Loop benchmark smoke run, and 5-target cross-build
./skills/go-pro/scripts/verify_go_modern.sh skills/go-pro/examples

# Optional targeted fuzzing and go.mod tool-directive analyzers in user modules
pixi exec --spec "go-cgo>=1.27.4" -- go test -fuzz=Fuzz -fuzztime=5s ./dsa_patterns
go tool staticcheck ./... && go tool govulncheck ./...
```

---

## 5. References, Examples & Scripts Index

- **Reference Manuals (`./references/`)**:
  - [language-and-stdlib-127.md](./references/language-and-stdlib-127.md): [#go-126-to-1274-language-features](./references/language-and-stdlib-127.md#go-126-to-1274-language-features) | [#json-v2-and-streaming-jsontext](./references/language-and-stdlib-127.md#json-v2-and-streaming-jsontext) | [#standard-uuid-errors-and-os-root](./references/language-and-stdlib-127.md#standard-uuid-errors-and-os-root) | [#post-quantum-cryptography-and-fips-140](./references/language-and-stdlib-127.md#post-quantum-cryptography-and-fips-140)
  - [concurrency-runtime-testing.md](./references/concurrency-runtime-testing.md): [#structured-goroutines-with-waitgroupgo](./references/concurrency-runtime-testing.md#structured-goroutines-with-waitgroupgo) | [#deterministic-time-with-testingsynctest](./references/concurrency-runtime-testing.md#deterministic-time-with-testingsynctest) | [#goroutine-leak-profiling-and-http-test-servers](./references/concurrency-runtime-testing.md#goroutine-leak-profiling-and-http-test-servers) | [#benchmarks-gc-small-allocator-and-simd](./references/concurrency-runtime-testing.md#benchmarks-gc-small-allocator-and-simd)
  - [architecture-pixi-and-style.md](./references/architecture-pixi-and-style.md): [#google-go-styleguide-hierarchy](./references/architecture-pixi-and-style.md#google-go-styleguide-hierarchy) | [#subtraction-design-and-module-layout](./references/architecture-pixi-and-style.md#subtraction-design-and-module-layout) | [#pixi-minimum-bounds-and-cgo-policy](./references/architecture-pixi-and-style.md#pixi-minimum-bounds-and-cgo-policy) | [#multi-arch-cross-compilation-and-rva23](./references/architecture-pixi-and-style.md#multi-arch-cross-compilation-and-rva23) | [#tool-directives-linters-and-go-fix-modernizers](./references/architecture-pixi-and-style.md#tool-directives-linters-and-go-fix-modernizers)
  - [dsa-and-gpu-network-infra.md](./references/dsa-and-gpu-network-infra.md): [#dsa-interview-patterns-in-go-1274](./references/dsa-and-gpu-network-infra.md#dsa-interview-patterns-in-go-1274) | [#generic-heaps-graphs-and-iterators](./references/dsa-and-gpu-network-infra.md#generic-heaps-graphs-and-iterators) | [#gpuaas-network-lifecycle-and-staged-rollouts](./references/dsa-and-gpu-network-infra.md#gpuaas-network-lifecycle-and-staged-rollouts) | [#netip-observability-and-linux-datapath](./references/dsa-and-gpu-network-infra.md#netip-observability-and-linux-datapath)
- **Runnable Examples & Manifests (`./examples/`)**:
  - Workspace manifests: [pixi.toml](./examples/pixi.toml) (`go-cgo = ">=1.27.4"`, `GOTOOLCHAIN = "local"`) | [go.mod](./examples/go.mod) (`module example.com/mimir/gopro`, `go 1.27.4`, zero external deps)
  - `modern_api`: [modern_api.go](./examples/modern_api/modern_api.go), [modern_api_test.go](./examples/modern_api/modern_api_test.go) (generic methods, `new(expr)`, `json/v2`, `jsontext`, `uuid`, `errors.AsType`, `os.Root`, `crypto/mldsa`)
  - `concurrent_service`: [service.go](./examples/concurrent_service/service.go), [service_test.go](./examples/concurrent_service/service_test.go) (`WaitGroup.Go`, `testing/synctest`, `httptest.NewTestServer`, `B.Loop`, `goroutineleak`)
  - `dsa_patterns`: [dsa.go](./examples/dsa_patterns/dsa.go), [dsa_test.go](./examples/dsa_patterns/dsa_test.go) (`MinHeap`, `DisjointSet`, `Dijkstra`, `TopologicalSort`, `RingQueue`, fuzzing, `B.Loop`)
  - `netinfra_fabric`: [fabric.go](./examples/netinfra_fabric/fabric.go), [fabric_test.go](./examples/netinfra_fabric/fabric_test.go) (GPUaaS spine-leaf intent diff, staged rollout + auto-rollback, `uuid` audit, `netip` drift)
- **Verification Script (`./scripts/`)**: [verify_go_modern.sh](./scripts/verify_go_modern.sh) (executable Go 1.27.4 style, modernizer, race, benchmark, and RVA23 multi-arch gate)
