# Architecture, Pixi Toolchains, Cross-Compilation, and Google Go Style

This reference defines the governing style hierarchy, subtraction-first module layout, Pixi `conda-forge` environment contract, multi-architecture cross-compilation matrix (including RISC-V RVA23), and static analysis / `go fix` modernization pipeline enforced by [`/go-pro`](../SKILL.md) for **Go 1.27.4+** (December 2026).

---

## Google Go Styleguide Hierarchy

Resolve every formatting, naming, API shape, and testing question using this strict 2-tier authority hierarchy (`#1` overrides `#2` whenever they intersect):

| Priority | Authority | Governing Scope |
| :--- | :--- | :--- |
| **1 (Highest)** | [Google Go Styleguide](https://google.github.io/styleguide/go/) (*Overview*, *Style Guide*, *Decisions*, *Best Practices*) | Clarity over cleverness, `gofmt`, `MixedCaps` + initialisms, receiver/package naming, doc comments, error strings, `%w` vs `%v` boundaries, `context.Context` placement, synchronous APIs, option structs vs functional options, and `got`/`want` table tests |
| **2** | **Official Go 1.27.4 Language/Stdlib Idioms & Effective Go** | Modern language constructs and stdlib packages when `#1` permits multiple designs: generic methods, `new(expr)`, `any`, `errors.AsType[E]`, `encoding/json/v2`, `uuid`, `os.Root`, `crypto/mldsa`, `sync.WaitGroup.Go`, `testing/synctest`, `for b.Loop()`, `net/netip`, and `go fix` |

### Naming, Initialisms, and Package Discipline

1. **`MixedCaps` Only**: Go identifiers use `MixedCaps` (exported) or `mixedCaps` (unexported). Never place underscores in Go variable, constant, type, or method names. Underscores are permitted only in test/benchmark/fuzz/example function names (`TestRolloutEngine_CanaryRollback`), low-level OS/Cgo interop identifiers, and generated files.
2. **Uniform-Case Initialisms**: Words that are initialisms or acronyms keep the exact same case across every letter of the initialism:
   - **Exported or mid-identifier**: `ID`, `UUID`, `URL`, `URI`, `HTTP`, `HTTPS`, `JSON`, `XML`, `RPC`, `API`, `TLS`, `SSH`, `TCP`, `UDP`, `IP`, `VIP`, `VLAN`, `VXLAN`, `BGP`, `ASN`, `EVPN`, `MTU`, `DSCP`, `PFC`, `ECN`, `RDMA`, `CPU`, `GPU`, `BFS`, `DFS`. Examples: `SwitchID`, `ParseUUID`, `HTTPServer`, `VLANID`, `BGPPeer`, `IPPrefix`.
   - **Leading unexported identifier**: Lowercase the entire initialism: `id`, `uuidBytes`, `urlString`, `httpClient`, `jsonPayload`, `vlanID`, `bgpASN`, `ipAddr`. Never write `Url`, `Http`, `Json`, `Id`, `Uuid`, `Vlan`, or `Bgp`.
3. **Package Naming & Anti-Stutter**:
   - Package names are short, concise, lowercase single-word nouns (`fabric`, `rollout`, `netconf`, `dsapatterns`) without underscores or `mixedCaps`.
   - **Forbidden grab-bag names**: Never create packages named `util`, `utils`, `common`, `helpers`, `shared`, `misc`, `base`, or `types`. Name packages after the concrete domain capability they provide (`retry`, `netbox`, `topology`).
   - **Eliminate call-site stutter**: Because callers qualify exported symbols with the package name, name a type inside package `fabric` as `Plan` (`fabric.Plan`), never `FabricPlan` (`fabric.FabricPlan`).
4. **Receiver Naming & Pointer/Value Consistency**:
   - Choose a 1-letter or 2-letter abbreviation of the type name (`s` for `Switch`, `re` or `e` for `Engine`, `h` for `MinHeap`) and use that **identical receiver name** on every method of the type. Never use `this`, `self`, or `me`.
   - Keep receiver kind uniform across a type: if *any* method mutates fields, embeds non-copyable state (`sync.Mutex`, `atomic.Int64`), or operates on a large struct, declare **pointer receivers** on all methods of that type. Reserve value receivers for small, immutable value types (`netip.Addr`, `time.Time`, `Pair`).
5. **Complete-Sentence Doc Comments**:
   - Every exported package (`// Package fabric computes ...`), type, constant group, variable, function, and method must carry a doc comment composed of complete English sentences starting with the exact exported symbol name so `go doc` and `pkgsite` index summaries cleanly.

### Error Strings, `%w` vs `%v` Boundaries, and `errors.AsType`

- **Error String Formatting**: Format error strings in lowercase without trailing punctuation (`fmt.Errorf("dial BGP neighbor %s: %v", peer, err)`). Capitalize the first word only when it is an all-caps initialism (`BGP`, `UUID`, `VLAN`), proper noun, or exported Go identifier.
- **Handle Every Error Once**: Either log an error while degrading gracefully at a top-level handler, or annotate and return it up the stack. Logging *and* returning the same error creates duplicate multi-line noise during incident triage.
- **`%w` vs. `%v` Boundary Discipline**:
  - Use `%w` (`fmt.Errorf("apply switch %s: %w", id, err)`) **only** when the underlying error type or sentinel is an intentional part of your function's public contract (documented and tested for callers using `errors.Is` or `errors.AsType`).
  - Use `%v` at service, RPC, storage, and subsystem boundaries whenever you want human diagnostic context without leaking internal driver or transport error types into your API surface.
- **Generic Error Extraction (`errors.AsType`)**: Prefer Go 1.26+ [`errors.AsType`](./language-and-stdlib-127.md#standard-uuid-errors-and-os-root) over legacy pointer-to-variable `errors.As` calls:

```go
// GOOD: Type-safe single-statement extraction with zero pre-declared target pointer.
if driftErr, ok := errors.AsType[*DriftError](
	err,
); ok {
	return driftErr.SwitchID, nil
}
```

### `context.Context`, Synchronous APIs, and Configuration Shapes

1. **`context.Context` Placement**:
   - Always place `ctx context.Context` as the **first parameter** of any function or method that performs network/disk I/O, blocks on synchronization, or participates in request/rollout cancellation: `func (e *Engine) Apply(ctx context.Context, plan Plan) error`.
   - **Never store `context.Context` inside a struct**. Pass `ctx` explicitly to every method call that needs lifetime or trace propagation. In tests, derive cancellation-bound contexts from `t.Context()`.
2. **Synchronous Functions Over Callback or Channel Returns**:
   - Write functions synchronously (`func FetchNeighbors(ctx context.Context) ([]Neighbor, error)` or `iter.Seq2[Neighbor, error]`).
   - Returning a `<-chan T` hides goroutine lifetimes, hardcodes channel buffer policy, and leaks producer goroutines whenever a caller returns early before draining the channel. Let callers add concurrency explicitly via [`sync.WaitGroup.Go`](./concurrency-runtime-testing.md#structured-goroutines-with-waitgroupgo).
3. **Option Structs vs. Functional Options**:
   - **Default to an `Options` / `Config` struct** (`func NewRolloutEngine(cfg RolloutConfig) (*RolloutEngine, error)`) when there are a modest number of fields, zero values represent sensible defaults, and callers benefit from inspecting, diffing, or serializing configuration. In Go 1.26+, `new(expr)` makes optional pointer fields ergonomic inline (`MaxRetries: new(5)`).
   - **Reserve Functional Options** (`type Option func(*options)`) for high-fanout library constructors where most callers override 0-2 knobs out of many, defaults require computed state, or external packages contribute custom options.
4. **Table-Driven Tests (`got` Before `want`)**:
   - Structure unit tests as table slices executed with `t.Run(tc.name, func(t *testing.T) { ... })`.
   - Format assertions directly with stdlib comparisons (`slices.Equal`, `maps.Equal`, `cmp.Compare`) in **`got` before `want`** order (`t.Errorf("Diff(%s) = %+v, want %+v", tc.name, got, tc.want)`) without third-party assertion frameworks. Mark test helpers with `t.Helper()` on line 1.

---

## Subtraction Design and Module Layout

Great Go systems grow by **subtraction**: every layer, interface, generic type parameter, and dependency must earn its keep by eliminating concrete complexity rather than anticipating hypothetical future plugins.

### Subtraction-First Rules

- **Accept Narrow Interfaces, Return Concrete Types**: Producer packages export concrete structs (`*Engine`, `*MinHeap[T]`, `ChangePlan`). Consumer packages declare 1-2 method interfaces (`type HealthVerifier interface { VerifyWave(ctx context.Context, wave Wave) error }`) right where they are called, decoupling packages without a central `interfaces/` dependency magnet.
- **Delete Single-Implementation Abstractions**: Never wrap a concrete struct in a `FooService` interface solely for unit mocks when an in-memory concrete fake, `os.Root` temp directory, `httptest.NewTestServer`, or `synctest.Test` exercises real code deterministically.
- **Make Zero Values Useful Where Safe**: Design value types and internal buffers so the zero value works immediately (`var q RingQueue[int]`), and require explicit `New...` constructors whenever invariants (non-empty `netip.Prefix`, confined `*os.Root`, verified PQC public keys) must be validated upfront.
- **Zero Unjustified External Dependencies**: Go 1.27.4 ships `encoding/json/v2`, `uuid`, `os.Root`, `crypto/mldsa`, `crypto/mlkem`, `log/slog`, `net/netip`, `slices`, `maps`, `cmp`, `iter`, `unique`, and `testing/synctest` in the standard library. Reach for third-party modules only for genuinely external protocols (gRPC/Protobuf, OpenTelemetry exporters, Linux `netlink`/`ebpf`, database drivers).

### Canonical Module Layout

- **Library or Single-Purpose Package**: Keep files flat at the module root (`go.mod`, `fabric.go`, `fabric_test.go`). Never create a `src/` or `pkg/` directory.
- **Multi-Binary Service or Control Plane**:

```text
gpu-net-controller/
├── pixi.toml                        # go-cgo = ">=1.27.4", GOTOOLCHAIN = "local"
├── go.mod                           # module ..., go 1.27.4, tool (...) directives
├── cmd/
│   ├── netctld/main.go              # Thin daemon wiring: flags, signal ctx, slog/OTel, run()
│   └── netctl/main.go               # Operator CLI entrypoint; zero domain logic
└── internal/
    ├── intent/                      # Spine-leaf topology & RoCEv2/BGP/VLAN models + json/v2
    ├── diff/                        # Deterministic Day-0 / Day-N ChangePlan planner
    ├── rollout/                     # Staged Canary -> RackWave -> FullFabric state machine
    ├── reconcile/                   # Periodic drift detector & audit record emitter
    └── datapath/                    # Linux netlink / eBPF or build-tagged Cgo leaf adapters
```

Keep `cmd/<app>/main.go` under ~80 lines by delegating to `func run(ctx context.Context, args []string, stdout, stderr io.Writer) error`, making the binary entrypoint directly testable in-process without `os/exec`. See [`./dsa-and-gpu-network-infra.md#gpuaas-network-lifecycle-and-staged-rollouts`](./dsa-and-gpu-network-infra.md#gpuaas-network-lifecycle-and-staged-rollouts) for the complete control-plane lifecycle.

---

## Pixi Minimum Bounds and Cgo Policy

All Go workspaces managed with Pixi standardize on **`conda-forge`** using **minimum version bounds** and local toolchain lockdown (demonstrated in [`../examples/pixi.toml`](../examples/pixi.toml) and [`../examples/go.mod`](../examples/go.mod)):

```toml
[workspace]
name = "go-service"
channels = ["conda-forge"]
platforms = ["linux-64", "linux-aarch64", "osx-64", "osx-arm64"]
requires-pixi = ">=0.84.2"

[activation.env]
GOTOOLCHAIN = "local"

[dependencies]
go-cgo = ">=1.27.4"
```

### Three Non-Negotiable Pixi + Cgo Invariants

1. **Minimum Bounds Only (`go-cgo = ">=1.27.4"`, Never Exact Pins)**:
   - Always express compiler dependencies as lower bounds (`>=1.27.4`), **never** exact pins (`==1.27.4` or `"1.27.4.*"`). Lower bounds allow `pixi update` and multi-tool workspaces to absorb compiler security patches seamlessly while `pixi.lock` guarantees bit-for-bit reproducibility in deployed repositories.
2. **`GOTOOLCHAIN = "local"` Activation Guard**:
   - Without `GOTOOLCHAIN = "local"`, Go's automatic toolchain switcher may download prebuilt upstream binaries from `storage.googleapis.com` into user caches if `go.mod` bumps a patch version, bypassing `conda-forge` provenance and failing in air-gapped CI runners. Setting `GOTOOLCHAIN = "local"` forces `go` to use the exact Pixi-provided toolchain or fail fast with an actionable version error.
3. **`go-cgo` in Workspace, `CGO_ENABLED=0` in Release & Cross-Builds**:
   - On `conda-forge`, the `go` metapackage defaults to `go-nocgo` (`CGO_ENABLED=0` baked in), which **cannot run `go test -race`** because Go's ThreadSanitizer runtime requires Cgo linkage on Linux and macOS.
   - Selecting `go-cgo = ">=1.27.4"` equips developers and CI runners with Cgo support for `go test -race -count=1 ./...`, while all production binary and cross-architecture build tasks explicitly pass `CGO_ENABLED=0` so deployed artifacts remain static, reproducible, and decoupled from target host `libc` versions.
   - If a Linux datapath component must call a C library (such as `libibverbs` or DPDK), isolate `import "C"` inside an `internal/datapath/rdmacgo` leaf package guarded by `//go:build cgo && linux` alongside a `!cgo` stub so pure-Go packages compile and test cleanly everywhere.

---

## Multi-Arch Cross-Compilation and RVA23

Go 1.27.4 cross-compiles pure-Go (`CGO_ENABLED=0`) static binaries across workstation, cloud server, ARM64 GPU host, and **RISC-V RVA23** platforms from any single Linux or macOS host without external cross-linkers:

| Target Platform | Environment Variables | Hardware Profile & Notes |
| :--- | :--- | :--- |
| **Linux x86_64** | `CGO_ENABLED=0 GOOS=linux GOARCH=amd64` | Default `GOAMD64=v1`; set `GOAMD64=v3` when targeting homogeneous AVX2/BMI2 cloud fleets |
| **Linux ARM64** | `CGO_ENABLED=0 GOOS=linux GOARCH=arm64` | NVIDIA Grace / IGX Thor / AWS Graviton (`GOARM64=v8.0` default; `v8.2`..`v9.5` + `,lse` optional) |
| **Linux RISC-V RVA23** | `CGO_ENABLED=0 GOOS=linux GOARCH=riscv64 GORISCV64=rva23u64` | Mandatory RVA23 user-mode profile (`rva20u64` default, `rva22u64`, `rva23u64` valid in Go 1.27.4) |
| **macOS Apple Silicon** | `CGO_ENABLED=0 GOOS=darwin GOARCH=arm64` | Native M-series workstation & CI target |
| **macOS Intel** | `CGO_ENABLED=0 GOOS=darwin GOARCH=amd64` | Legacy Darwin x86_64 compatibility target |

### RISC-V RVA23 Compilation & Binary Provenance Inspection

Setting `GORISCV64=rva23u64` instructs the Go 1.27.4 compiler and assembler to emit instructions from the ratified RISC-V **RVA23U64** application profile (including RVV 1.0 vector support and Zba/Zbb/Zbs bit-manipulation instructions, eliminating software fallbacks for bit counts, rotations, and unaligned accesses):

```bash
# Build reproducible RVA23 static binary and verify embedded build metadata
CGO_ENABLED=0 GOOS=linux GOARCH=riscv64 GORISCV64=rva23u64 \
  go build -trimpath -ldflags="-s -w" -o /tmp/netctld-riscv64 ./cmd/netctld
go version -m /tmp/netctld-riscv64   # Confirms GOOS=linux, GOARCH=riscv64, GORISCV64=rva23u64

# Cross-compile test binary for user-space QEMU RVA23 execution when needed
CGO_ENABLED=0 GOOS=linux GOARCH=riscv64 GORISCV64=rva23u64 \
  go test -c -o /tmp/fabric_riscv64.test ./netinfra_fabric
qemu-riscv64 -cpu rva23u64 /tmp/fabric_riscv64.test -test.v
```

Always write modern boolean `//go:build` constraints (`//go:build linux && (amd64 || arm64 || riscv64)`), never legacy `// +build` lines. For architecture-tuned compute kernels (`GOEXPERIMENT=simd` `simd/archsimd` on `amd64`), always ship a portable pure-Go fallback under `!goexperiment.simd || !amd64`; see [`./concurrency-runtime-testing.md#benchmarks-gc-small-allocator-and-simd`](./concurrency-runtime-testing.md#benchmarks-gc-small-allocator-and-simd).

---

## Tool Directives, Linters, and go fix Modernizers

### Go 1.24+ `go.mod` `tool` Directives

Track developer linters and vulnerability scanners directly in `go.mod` using native `tool` directives rather than `//go:build tools` `tools.go` workarounds:

```go
module example.com/gpu-net-controller

go 1.27.4

tool (
	golang.org/x/vuln/cmd/govulncheck
	honnef.co/go/tools/cmd/staticcheck
)
```

- Add or upgrade tools with `go get -tool honnef.co/go/tools/cmd/staticcheck@latest` and `go get -tool golang.org/x/vuln/cmd/govulncheck@latest`.
- Execute module-pinned tools deterministically via `go tool staticcheck ./...` and `go tool govulncheck ./...` (`go tool` prepends `$GOROOT/bin` to `PATH` so child analyzers always invoke the active Pixi Go 1.27.4 toolchain).
- Note: Standalone stdlib reference modules such as [`../examples/go.mod`](../examples/go.mod) intentionally keep zero external `require` / `tool` entries so hermetic offline verification runs without contacting `proxy.golang.org`.

### `go vet` and Rewritten Go 1.26-1.27.4 `go fix` Modernizers

In Go 1.26-1.27.4, `cmd/fix` (`go fix`) is powered by the `golang.org/x/tools/go/analysis` framework (`go tool fix help`), transforming `go fix` from a legacy pre-Go-1 syntax migrator into a continuous semantic modernizer:

- **CI & Pre-Commit Check Mode (`-diff`)**: Run `go fix -diff ./...` (enforced automatically by [`../scripts/verify_go_modern.sh`](../scripts/verify_go_modern.sh)). Instead of mutating files, `-diff` prints a unified patch and exits non-zero if any analyzer finds an unapplied modernization.
- **Selective Analyzer Execution**: All 26 registered modernizers run by default. Enable a subset with `go fix -waitgroupgo -errorsastype -diff ./...` or exclude a specific pass with `go fix -omitzero=false ./...`.

| Category | Registered `go tool fix` Analyzers in Go 1.27.4 | Automated Rewrite |
| :--- | :--- | :--- |
| **Types & Expressions** | `any`, `newexpr`, `embedlit`, `minmax`, `forvar`, `rangeint` | Replaces `interface{}` with `any`, pointer helpers with Go 1.26 [`new(expr)`](./language-and-stdlib-127.md#go-126-to-1274-language-features), redundant embedded struct field selectors, `if/else` clamps with `min`/`max`, redundant loop-var copies, and 3-clause integer loops with `for range n` |
| **Errors, Sync & Tests** | `errorsastype`, `waitgroupgo`, `testingcontext`, `atomictypes` | Rewrites `errors.As` to `errors.AsType[T]`, `wg.Add(1)`/`go`/`defer wg.Done()` to `wg.Go`, test `context.WithCancel` to `t.Context()`, and scalar `sync/atomic` calls to `atomic.Int64`/`atomic.Bool` |
| **Collections & Strings** | `slicescontains`, `slicessort`, `slicesbackward`, `mapsloop`, `stditerators`, `stringsbuilder`, `stringscut`, `stringscutprefix`, `stringsseq` | Adopts `slices.*`, `maps.*`, iterator APIs, `strings.Builder`, `Cut`/`CutPrefix`, and allocation-free `strings.SplitSeq`/`FieldsSeq` range loops |
| **Tags, Unsafe & Net** | `omitzero`, `reflecttypefor`, `unsafefuncs`, `hostport`, `buildtag`, `plusbuild` | Flags ineffective `omitempty` on struct-typed fields in favor of `omitzero`, rewrites `reflect.TypeOf` to `reflect.TypeFor[T]()`, upgrades raw pointer arithmetic to `unsafe.Add`/`unsafe.Slice`, enforces `net.JoinHostPort`, and cleans `//go:build` directives |
| **Zero-Cost API Evolution** | `inline` (`-inline.allow_binding_decl`) | Rewrites callers across packages when deprecated wrapper functions or constants carry `//go:fix inline` directives |

### Automated Deprecation Bridges with `//go:fix inline`

When renaming an exported function or constant in a shared library, pair `// Deprecated:` with `//go:fix inline` so downstream repositories migrate automatically on their next `go fix ./...` pass:

```go
// Deprecated: Use ParseFabricUUID instead.
//
//go:fix inline
func ParseSwitchUUID(raw string) (uuid.UUID, error) {
	return ParseFabricUUID(raw)
}
```

Combine `gofmt -l .`, `go vet ./...` (checking `copylocks`, `lostcancel`, `printf`, `slog`, `stdversion`, and `testinggoroutine`), `go fix -diff ./...`, `go test -race -count=1 ./...`, and `CGO_ENABLED=0` multi-arch builds inside [`../scripts/verify_go_modern.sh`](../scripts/verify_go_modern.sh) before every commit.
