# DSA Interview Patterns and GPUaaS Network Infrastructure Reference

This reference covers algorithmic problem solving in Go 1.27.4 under Google Go Styleguide conventions alongside production architecture for cloud GPU cluster network lifecycle engineering. See [SKILL.md](../SKILL.md) for architecture routing and runnable implementations in [dsa.go](../examples/dsa_patterns/dsa.go) and [fabric.go](../examples/netinfra_fabric/fabric.go).

## DSA Interview Patterns in Go 1.27.4

### Idiomatic Standard Library Primitives (`slices`, `maps`, `cmp`)

Eliminate open-coded sort, deduplication, and comparison boilerplate by composing generic `slices`, `maps`, and `cmp` primitives:

- **Multi-key sorting and binary search**: Combine `slices.SortFunc` (or `slices.SortStableFunc`) with `cmp.Or` and `cmp.Compare` (which orders `NaN` deterministically without panicking):

  ```go
  slices.SortFunc(edges, func(a, b Edge) int {
  	return cmp.Or(
  		cmp.Compare(a.Weight, b.Weight),
  		cmp.Compare(a.From, b.From),
  		cmp.Compare(a.To, b.To),
  	)
  })
  idx, found := slices.BinarySearchFunc(edges, targetWeight, func(e Edge, w int64) int {
  	return cmp.Compare(e.Weight, w)
  })
  ```

- **In-place deduplication and cloning**: Sort first, then call `slices.Compact(s)` (or `slices.CompactFunc(s, eq)`). `Compact` automatically zeroes discarded tail slots between the new and old length so pointer elements do not leak in the backing array, while `slices.Clip(s)` sheds excess capacity when retaining a long-lived compact slice. Use `slices.Clone(s)` and `maps.Clone(m)` for defensive copies.

- **Deterministic map traversal**: Go randomizes map iteration order intentionally. Whenever producing canonical output, diffs, or graph traversals from a `map[K]V`, iterate over `slices.Sorted(maps.Keys(m))` (or `slices.SortedFunc(maps.Keys(m), cmpFn)`).

- **Predeclared builtins**: Use variadic `min(a, b, c)` and `max(a, b)` instead of `math.Min`/`math.Max` float conversions, and `clear(m)` / `clear(s)` to reset allocated map buckets or zero slice backing storage for reuse across test cases or request batches.

### Rune-Safe Windowing and Explicit Iterative Stacks

1. **Byte vs UTF-8 rune indexing**: `len(s)` returns UTF-8 byte length and `s[i]` yields `byte` (`uint8`), whereas `for bytePos, r := range s` yields byte offsets and decoded `rune` code points. In sliding-window string problems over arbitrary Unicode, avoid converting `[]rune(s)` when `O(1)` extra space is expected; advance the left byte index using `_, width := utf8.DecodeRuneInString(s[left:])` (`left += width`).
2. **Explicit stack frames over unbounded recursion**: Deep DFS over skewed trees or `10^6`-vertex graphs risks goroutine stack-growth spikes. Model recursive state machines explicitly with pre-allocated `stack := make([]frame, 0, initialCap)` slices whenever input depth is adversarial or unbounded.
3. **Google Go Style discipline in interviews**: Keep initialisms uppercase (`BFS`, `DFS`, `LRU`, `DAG`, `ID`), use short consistent receiver names (`h *MinHeap[T]`, `uf *DisjointSet`), pre-size slices (`make([]int, 0, n)`), always use `any` or constrained type parameters rather than pre-Go-1.18 empty interfaces, and return explicit `error` or `(V, bool)` tuples rather than sentinel `-1` magic numbers when the domain permits negative values.

### Complexity and Correctness Verification (`B.Loop` and `testing.F`)

Verify algorithmic invariants with two complementary standard testing harnesses (detailed in [concurrency-runtime-testing.md](./concurrency-runtime-testing.md#benchmarks-gc-small-allocator-and-simd)):

- **Differential fuzzing (`testing.F`)**: Inside `f.Fuzz(func(t *testing.T, raw []byte) { ... })`, decode bounded random graph/array inputs and assert that the `O(N log N)` implementation produces identical output to a simple reference oracle (`slices.Sort` or brute-force `O(N^2)` check on small inputs).
- **Zero-allocation benchmarks (`for b.Loop()`)**: Pre-allocate scratch buffers in benchmark setup, call `b.ReportAllocs()`, and assert steady-state `0 allocs/op` on reusable data structures.

## Generic Heaps, Graphs, and Iterators

### Zero-Boxing Generic Binary Heap (`MinHeap[T]`)

Standard library `container/heap` operates on `any`, forcing every `Push(x any)` and `Pop() any` of value types (`int64`, `(dist, node)` structs) to box onto the heap. A direct generic `MinHeap[T any]` parameterized with `cmp func(a, b T) int` stores elements contiguously in `[]T` with zero boxing allocations and supports Go 1.27 generic projection methods:

```go
package dsapatterns

// MinHeap maintains a binary heap ordered by cmp(a, b) < 0 without interface boxing.
type MinHeap[T any] struct {
	items []T
	cmp   func(a, b T) int
}

// NewMinHeap constructs a MinHeap pre-sized to capacity with comparator cmp.
func NewMinHeap[T any](capacity int, cmp func(a, b T) int) *MinHeap[T] {
	return &MinHeap[T]{
		items: make([]T, 0, max(0, capacity)),
		cmp:   cmp,
	}
}

// Push inserts v into h in O(log n) time.
func (h *MinHeap[T]) Push(v T) {
	h.items = append(h.items, v)
	h.siftUp(len(h.items) - 1)
}

// Pop removes and returns the minimum element in O(log n) time, or (zero, false) if empty.
func (h *MinHeap[T]) Pop() (T, bool) {
	n := len(h.items)
	if n == 0 {
		var zero T
		return zero, false
	}
	top := h.items[0]
	last := n - 1
	h.items[0] = h.items[last]
	var zero T
	h.items[last] = zero // Release pointer references for GC immediately.
	h.items = h.items[:last]
	if last > 0 {
		h.siftDown(0)
	}
	return top, true
}

func (h *MinHeap[T]) siftUp(i int) {
	for i > 0 {
		parent := (i - 1) / 2
		if h.cmp(h.items[i], h.items[parent]) >= 0 {
			break
		}
		h.items[i], h.items[parent] = h.items[parent], h.items[i]
		i = parent
	}
}

func (h *MinHeap[T]) siftDown(i int) {
	n := len(h.items)
	for {
		smallest := i
		left, right := 2*i+1, 2*i+2
		if left < n && h.cmp(h.items[left], h.items[smallest]) < 0 {
			smallest = left
		}
		if right < n && h.cmp(h.items[right], h.items[smallest]) < 0 {
			smallest = right
		}
		if smallest == i {
			break
		}
		h.items[i], h.items[smallest] = h.items[smallest], h.items[i]
		i = smallest
	}
}

// DrainMapped pops all elements in sorted order and maps each element via a Go 1.27 generic method.
func (h *MinHeap[T]) DrainMapped[U any](fn func(T) U) []U {
	out := make([]U, 0, len(h.items))
	for v, ok := h.Pop(); ok; v, ok = h.Pop() {
		out = append(out, fn(v))
	}
	return out
}
```

### Disjoint-Set (Union-Find), Dijkstra, and Kahn Topological Sort

- **Disjoint-Set (`Union` by rank + `Find` path compression)**: Store `parent []int` and `rank []uint8` in flat slices (`O(n)` single allocation). Path halving (`parent[x] = parent[parent[x]]`) or two-pass iterative compression avoids recursion while delivering `O(alpha(n))` amortized connectivity queries and component counting (`components--` on successful merge).
- **Generic Lazy Dijkstra (`Dijkstra[Node comparable]`)**: Push `(dist, node)` value structs onto `MinHeap`. Because Go heaps do not need pointer-heavy `decreaseKey` indices, push updated shorter paths directly and skip stale popped entries with `if cur.dist > best[cur.node] { continue }`. Validate `edge.Weight >= 0` explicitly so callers never silently run Dijkstra on negative-weight graphs.
- **Kahn Topological Sort with Typed Cycle Reporting**: Compute `inDegree[node]`, seed a queue with deterministic zero-indegree nodes, and append each popped node to `order`. If `len(order) < totalNodes`, collect remaining positive-indegree nodes into a typed `*CycleError[Node]` so callers inspect cycle participants via `errors.AsType` (see [language-and-stdlib-127.md](./language-and-stdlib-127.md#standard-uuid-errors-and-os-root)).

### Ring-Buffer BFS Queue (`RingQueue[T]`) vs Slice Reslicing Leaks

Never implement a long-lived FIFO queue in Go as `v := q[0]; q = q[1:]`:

1. Reslicing from the front advances the slice pointer and shrinks capacity without freeing the consumed prefix of the underlying array, causing unbounded memory growth under steady enqueue/dequeue traffic.
2. Even if reset when empty, unzeroed popped slots retain pointers until overwritten, delaying GC reclamation.

Use a circular `RingQueue[T]` backed by `buf []T` with `head`, `tail`, and `count` indices:

- On `Pop()`, copy `val := q.buf[q.head]`, assign `var zero T; q.buf[q.head] = zero`, advance `q.head = (q.head + 1) % len(q.buf)`, and decrement `q.count`.
- Grow to `max(4, 2*len(q.buf))` when `q.count == len(q.buf)` using two contiguous `copy` calls unwrapping `[head:]` and `[:tail]`.
- Expose `func (q *RingQueue[T]) All() iter.Seq[T]` for non-destructive inspection and compose lockstep graph/tree comparisons via `iter.Pull(q.All())`.

## GPUaaS Network Lifecycle and Staged Rollouts

### Cloud GPU Fabric Architecture (Spine-Leaf, RoCEv2, eBGP, EVPN)

Large-scale AI training clusters (Nebius-style GPUaaS pods interconnecting thousands of GPUs over 400G/800G Ethernet) impose far stricter determinism than general cloud VPC networks because collective communication (`NCCL` `AllReduce`, `AllToAll`) stalls on the slowest rail (`tail latency == job throughput`):

- **Rail-optimized Clos spine-leaf topology**: Each server's NICs connect to dedicated rail leaf switches uplinking across non-blocking spines with ECMP / adaptive routing, jumbo MTU (`9100` or `9216`), and per-switch `/32` IPv4 + `/128` IPv6 loopbacks.
- **Lossless RoCEv2 QoS invariants**: Priority-based Flow Control (PFC) on lossless traffic classes paired with ECN congestion marking thresholds (`min_threshold`, `max_threshold`, `drop_probability`) and hardware PFC watchdog timers to isolate deadlocked ports before pause frames cascade upstream.
- **Underlay/Overlay routing**: Point-to-point eBGP sessions (private/4-byte ASNs, BFD sub-second failure detection) carrying underlay reachability and EVPN-VXLAN / VLAN tenant segmentation across multi-tenant GPU slices.

### Source-of-Truth Intent and Deterministic Day-0 / Day-N Diffing

Model fabric configuration as a declarative pipeline rather than imperative SSH/CLI scripts:

```text
+-----------------------+     DiffFabricIntent      +------------------------+
| Desired FabricIntent  | ------------------------> | Deterministic          |
| (Git/DB SoT, JSON v2) |                           | Idempotent ChangePlan  |
+-----------------------+                           +-----------+------------+
                                                                |
       +--------------------------------------------------------+
       v
+------+---------------------------------------------------------------------+
| RolloutEngine: WaveCanary -> WaveRack -> WaveFullFabric                    |
| - Bounded concurrent device apply per wave (sync.WaitGroup.Go)             |
| - HealthVerifier gate after every wave (BGP Up, 0 PFC storms, drop < SLA)  |
| - Reverse-order automatic rollback + uuid.NewV7() AuditRecord on breach    |
+----------------------------------------------------------------------------+
```

Design rules for `DiffFabricIntent(current, desired FabricIntent) ChangePlan`:

1. **Pure deterministic calculation**: `DiffFabricIntent` performs zero network I/O and produces byte-identical JSON v2 (`json.Deterministic(true)`) plans regardless of input map ordering by sorting switches, ports, VLANs, and BGP neighbors via `slices.SortFunc`.
2. **Blast-radius classification**: Tag every `DeviceAction` with operation risk (`Additive`, `InPlace`, `DrainRequired`). Changing BGP ASNs, link MTUs, or lossless PFC queue mappings requires draining compute traffic before mutation, whereas adding an unused tenant VLAN is non-disruptive.
3. **Cryptographic provenance**: Sign serialized `ChangePlan` manifests at CI/approval gates with `crypto/mldsa` (`MLDSA65`) so regional rollout agents verify plan authenticity prior to touching switch control planes.

### Staged Wave State Machine, Health Gates, and Automatic Rollback

Implement `RolloutEngine` with explicit dependency-injected interfaces (`DeviceApplier`, `HealthVerifier`) so full wave choreography and failure-injection paths execute in milliseconds inside `testing/synctest`:

1. **Wave partitioning (`Canary` -> `RackWave` -> `FullFabric`)**: Apply changes to a single canary leaf first, then single-rack/rail batches, and finally remaining fabric switches.
2. **Bounded per-wave concurrency**: Inside a single wave, fan out per-switch transactions via `sync.WaitGroup.Go` gated by a concurrency semaphore and per-wave `context.WithTimeout`. Capture pre-change `SwitchSpec` snapshots before mutating each switch.
3. **Mandatory post-wave `HealthVerifier` gate**: After all switches in wave $k$ succeed, block progression until `verifier.VerifyWave(ctx, waveSwitches)` confirms BGP `Established` state, zero PFC pause-storm alarms, and telemetry drop/ECN counters within guardrail thresholds over a bake window.
4. **Reverse-order automatic rollback**: If any switch apply or `VerifyWave` check fails in wave $k$, halt immediately and re-apply pre-change snapshots for wave $k, k-1, \dots, 0$ in reverse order using a bounded rollback context (`context.WithoutCancel(ctx)` wrapped with an explicit rollback timeout so a canceled parent rollout still completes device recovery).
5. **Immutable `uuid.NewV7()` audit trail**: Stamp every wave start, switch mutation, health-gate verdict, and rollback step with `uuid.NewV7()` so post-incident timelines sort chronologically across distributed control-plane replicas.

### Continuous Drift Detection and Reconciliation

Out-of-band break-glass CLI edits on switches silently erode RoCEv2 symmetry and tenant isolation. Run a periodic reconciler loop invoking pure `DetectDrift(desired, observed FabricIntent) []DriftFinding`:

- Compare desired vs observed switch loopbacks, port admin/MTU state, VLAN membership sets, BGP peer ASNs/prefixes, and PFC/ECN profiles.
- Separate **detection** (always emit structured `slog` events + metrics for every `DriftFinding`) from **auto-remediation** (auto-reconcile only safe additive drift within maintenance policy; quarantine switches exhibiting unexpected ASN/MTU/PFC changes for operator approval or automated drain).

## netip, Observability, and Linux Datapath

### Always Use `net/netip` Value Types Over `net.IP`

Never use `net.IP`, `net.IPNet`, or `net.TCPAddr` in domain models, routing tables, or diff engines:

| Property | Legacy `net.IP` / `net.IPNet` | Modern `netip.Addr` / `netip.Prefix` / `netip.AddrPort` |
| :--- | :--- | :--- |
| Memory layout | Heap-allocated mutable `[]byte` slice | Immutable 24-byte stack value (`0 allocs/op`) |
| Map key / `==` | Illegal (`[]byte` is not comparable) | Directly comparable (`map[netip.Prefix]Route`) |
| IPv4 representation | Ambiguous 4-byte vs 16-byte `::ffff:` slice | Distinct `Is4()`, `Is4In6()`, canonical `.Unmap()` |
| CIDR canonicalization | Manual `ip.Mask(mask)` mutation traps | Pure `prefix.Masked()`, `.Overlaps(other)`, `.Contains(ip)` |
| Serialization | Allocates intermediate strings | Implements `encoding.TextAppender` (`AppendText`) and `AppendTo([]byte)` |

Always normalize parsed user/telemetry prefixes at ingestion boundaries via `p = p.Masked()` (or reject non-canonical host bits when `p != p.Masked()`) so `10.64.0.1/24` cannot masquerade as distinct from `10.64.0.0/24`.

### Interned Labels, `log/slog`, and OpenTelemetry Triage

Control-plane daemons tracking `100,000+` ports, BGP paths, and flow counters across multi-region GPU fabrics quickly bottleneck on duplicate string headers and reflection-heavy logging:

- **Topology label interning (`unique.Handle[string]`)**: Store recurring metadata (`Site`, `Fabric`, `Rack`, `SwitchRole`, `QoSClass`) as `unique.Handle[string]` via `unique.Make(raw)`. Memory footprint drops to one 8-byte handle per struct and rack/site equality filters run in single-instruction pointer comparisons.
- **Zero-allocation structured logging (`log/slog`)**: Use `*slog.Logger` with `Logger.LogAttrs(ctx, slog.LevelInfo, "wave verified", slog.String("rollout_id", id.String()), slog.String("site", site.Value()), slog.Int("switches", count))` and implement `slog.LogValuer` on domain structs so disabled debug levels incur zero formatting allocations.
- **Multi-site correlation**: Propagate OpenTelemetry trace/span identifiers inside `context.Context` via a thin `slog.Handler` wrapper and attach `pprof.Labels("fabric", fabricName, "wave", waveName)` around rollout workers so CPU/goroutine profiles, logs, and metrics share identical triage keys.

### Pure-Go Linux Datapath (`CGO_ENABLED=0`) vs Isolated Cgo Boundaries

Default to `CGO_ENABLED=0` across all Linux network control-plane and host-agent binaries:

1. **Pure-Go kernel datapath (`CGO_ENABLED=0`)**: Program Linux VRFs, bridges, VXLAN VTEPs, route tables, neighbor entries, and TC filters directly over `AF_NETLINK` sockets, and load/pin eBPF XDP/TC telemetry or packet-steering programs using pure-Go eBPF loaders with `structs.HostLayout` map value types. Static pure-Go binaries deploy cleanly into distroless initramfs/SONiC/host containers across `linux/amd64`, `linux/arm64`, and `linux/riscv64` (`GORISCV64=rva23u64`) without glibc version skew.
2. **Isolated Cgo hardware SDK boundary (`CGO_ENABLED=1`)**: When interfacing directly with C user-space bypass libraries (`rdma-core` `libibverbs`, DPDK PMDs, or switch ASIC SAI libraries), quarantine all `import "C"` files inside an internal leaf adapter package (`internal/datapath/rdmacgo`) behind build tags (`//go:build linux && cgo && rdma`). Batch operations across ring buffers to amortize Go-to-C stack switches, pin Go memory explicitly with `runtime.Pinner` only for the bounded C call lifetime, and inject a pure-Go mock implementation behind a domain interface so `95%+` of unit, fuzz, race, and `synctest` suites run hermetically without hardware NICs.
