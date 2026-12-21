# Go 1.27.4 Concurrency, Runtime, and Deterministic Testing Reference

This reference defines structured concurrency, deterministic virtual-clock testing, leak profiling, benchmarking, memory-layout optimization, and SIMD vectorization standards for Go 1.27.4+. See [SKILL.md](../SKILL.md) for concurrency decision trees and [service.go](../examples/concurrent_service/service.go) for an end-to-end runnable service implementation.

## Structured Goroutines with WaitGroup.Go

### Eliminating Add/Done Mismatches with `sync.WaitGroup.Go`

Never write manual `wg.Add(1)` paired with `go func() { defer wg.Done(); ... }()` in Go 1.27.4+. Always launch scoped worker goroutines via `func (wg *sync.WaitGroup) Go(f func())`:

```go
package prober

import (
	"context"
	"fmt"
	"sync"
)

// Result captures the outcome of a single target probe.
type Result struct {
	Target string
	Err    error
}

// ProbeBatch executes bounded concurrent probes and cancels remaining work on first fatal error.
func ProbeBatch(ctx context.Context, maxConcurrency int, targets []string, probeFn func(context.Context, string) error) ([]Result, error) {
	if maxConcurrency <= 0 {
		return nil, fmt.Errorf("maxConcurrency must be positive, got %d", maxConcurrency)
	}
	ctx, cancel := context.WithCancelCause(ctx)
	defer cancel(nil)

	sem := make(chan struct{}, maxConcurrency)
	results := make([]Result, len(targets))
	var wg sync.WaitGroup

	for i, target := range targets {
		wg.Go(func() {
			select {
			case sem <- struct{}{}:
				defer func() { <-sem }()
			case <-ctx.Done():
				results[i] = Result{Target: target, Err: context.Cause(ctx)}
				return
			}

			if err := probeFn(ctx, target); err != nil {
				results[i] = Result{Target: target, Err: err}
				cancel(err)
				return
			}
			results[i] = Result{Target: target}
		})
	}

	wg.Wait()
	if err := context.Cause(ctx); err != nil {
		return results, err
	}
	return results, nil
}
```

### Memory Model and Channel Ownership Invariants

1. **Happens-before guarantee**: Under the Go memory model, the return of `f` inside `wg.Go(f)` synchronizes-before the return of any `wg.Wait()` call it unblocks. Pre-allocated disjoint slice slots (`results[i]`) written before `f` returns can be read safely after `wg.Wait()` without a mutex.
2. **Ordering and reuse**: When a `WaitGroup` is empty, `wg.Go` must execute before `wg.Wait()`. While non-empty, tasks running inside `wg.Go` may spawn child `wg.Go` tasks dynamically. If reusing a `WaitGroup` across waves, all prior `wg.Wait()` calls must return before starting the next `wg.Go` batch.
3. **Panic prohibition**: `WaitGroup.Go` requires that `f` does not panic. Convert untrusted callback failures into explicit `error` values at subsystem boundaries rather than relying on cross-goroutine panic recovery.
4. **Synchronous APIs by default**: Follow Google Go Styleguide concurrency rules: expose synchronous functions and let callers add concurrency only when needed. When a type owns background goroutines, expose an explicit `Run(ctx context.Context) error` or `Close() error` method that blocks until every internal goroutine exits.
5. **Single-writer channel closure**: Only the producer (or coordinator after `wg.Wait()`) closes a channel. Never close a channel from the receiver side or from multiple uncoordinated senders.

## Deterministic Time with testing/synctest

### Go 1.27.4 `testing/synctest` API Contract

Package `testing/synctest` tests concurrent state machines, retries, heartbeats, leases, and timeouts in microseconds with zero wall-clock sleeps or timer flakes. Go 1.27.4 exposes exactly three functions in `testing/synctest`:

- `synctest.Test(t *testing.T, f func(*testing.T))`: Executes `f` as the root goroutine of an isolated concurrency bubble with a synthetic clock starting at `2000-01-01 00:00:00 UTC`. Waits for all bubble goroutines to exit before returning and fails the test immediately on bubble deadlock.
- `synctest.Wait()`: Blocks the calling goroutine until every other goroutine inside the bubble is durably blocked. Must not be called concurrently from multiple goroutines in the same bubble.
- `synctest.Sleep(d time.Duration)`: Advances the bubble clock by `d` and calls `synctest.Wait()` so background goroutines woken at `T + d` finish executing and re-block before the test inspects state.

> **Compiler Truth Guardrail**: The experimental Go 1.24 `synctest.Run(func())` helper was removed prior to Go 1.27.4 (`no symbol Run in package testing/synctest`). Always write `synctest.Test(t, func(t *testing.T) { ... })`.

### Durable Blocking and Bubble Isolation Rules

Time inside a `synctest` bubble advances **only** when every goroutine in the bubble is durably blocked:

| Durably Blocking (Allows Fake Clock Advance) | NOT Durably Blocking (Stalls Fake Clock / Deadlocks Bubble) |
| :--- | :--- |
| `time.Sleep`, `time.Timer`, `time.Ticker` created inside bubble | Real network socket or file descriptor I/O (use `net.Pipe()` instead) |
| Send, receive, or `select` on channels created inside bubble | `sync.Mutex.Lock()` or `sync.RWMutex.Lock()` contention |
| `sync.WaitGroup.Wait()` on a local or heap `*sync.WaitGroup` initialized in bubble | Operating on channels, timers, or tickers created outside the bubble (panics) |
| `sync.Cond.Wait()` woken from inside bubble | Package-global value `var wg sync.WaitGroup` (use local `var wg sync.WaitGroup` or `new(sync.WaitGroup)`) |

Scoped `*testing.T` rules inside `synctest.Test`:

- Always derive contexts from `t.Context()`, whose `Done()` channel is bound to the bubble.
- `t.Cleanup` callbacks execute inside the bubble right before `synctest.Test` returns.
- Never call `t.Run`, `t.Parallel`, or `t.Deadline` on the `*testing.T` passed into `synctest.Test` (run table cases outside `synctest.Test` and enter `synctest.Test` inside each subtest).

```go
func TestLeaseWatchdogExpiresDeterministically(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		ctx, cancel := context.WithCancel(t.Context())
		defer cancel()

		expired := make(chan struct{})
		const leaseTTL = 30 * time.Second

		go func() {
			timer := time.NewTimer(leaseTTL)
			defer timer.Stop()
			select {
			case <-timer.C:
				close(expired)
			case <-ctx.Done():
			}
		}()

		// Advance 1ns short of expiration and settle background goroutines.
		synctest.Sleep(leaseTTL - time.Nanosecond)
		select {
		case <-expired:
			t.Fatal("lease expired prematurely before TTL")
		default:
		}

		// Advance the final 1ns; total wall-clock runtime remains microseconds.
		synctest.Sleep(time.Nanosecond)
		select {
		case <-expired:
		default:
			t.Fatal("lease failed to expire at exact TTL boundary")
		}
	})
}
```

## Goroutine Leak Profiling and HTTP Test Servers

### Detecting Orphaned Concurrency with `goroutineleak` (`runtime/pprof`)

Go 1.27 adds the predefined `"goroutineleak"` profile to `runtime/pprof` (`pprof.Lookup("goroutineleak")` and `/debug/pprof/goroutineleak`). When sampled via `WriteTo(w, debug)`, the runtime triggers a leak-detection garbage collection cycle that identifies goroutines permanently blocked on synchronization primitives (channels, `select`, `sync` objects) unreachable from any runnable goroutine or live root:

```go
package leakcheck

import (
	"bytes"
	"runtime/pprof"
	"strings"
	"testing"
)

// AssertZeroGoroutineLeaks fails tb if runtime GC leak analysis reports unreachable blocked goroutines.
func AssertZeroGoroutineLeaks(tb testing.TB) {
	tb.Helper()
	prof := pprof.Lookup("goroutineleak")
	if prof == nil {
		tb.Fatal("runtime/pprof goroutineleak profile unavailable")
	}
	var buf bytes.Buffer
	if err := prof.WriteTo(&buf, 1); err != nil {
		tb.Fatalf("write goroutineleak profile: %v", err)
	}
	report := buf.String()
	if !strings.Contains(report, "goroutineleak profile: total 0\n") {
		tb.Fatalf("detected leaked goroutines:\n%s", report)
	}
}
```

Operational observability settings in Go 1.27.4:

- **Traceback labels (`tracebacklabels=1`)**: Go 1.27 enables `GODEBUG=tracebacklabels=1` by default, printing `pprof.Labels(...)` attached via `pprof.Do(ctx, pprof.Labels("component", "rollout-wave"), fn)` directly inside panic stack traces and `debug=2` goroutine dumps. Never place secrets or PII into `pprof.Labels`.
- **Linux container awareness**: Go 1.25+ defaults `containermaxprocs=1`, `updatemaxprocs=1`, and `decoratemappings=1` on Linux, dynamically sizing `GOMAXPROCS` to cgroup CPU quotas without external `automaxprocs` imports and labeling anonymous `/proc/self/maps` regions with `[anon: Go: ...]`.

### In-Memory HTTP Integration Tests with `httptest.NewTestServer`

Prefer `httptest.NewTestServer(t testing.TB, handler http.Handler) *httptest.Server` over `httptest.NewServer(handler)` for unit and hermetic integration tests:

- **In-memory transport**: `NewTestServer` binds an in-memory `net.Listener` rather than allocating an OS loopback TCP port, eliminating ephemeral port exhaustion and sandbox socket restrictions.
- **Automatic cleanup**: `NewTestServer` registers `srv.Close` on `t.Cleanup` automatically and returns a `*Server` whose `srv.Client()` is pre-configured to route `srv.URL` requests over the in-memory connection:

```go
func TestHealthHandler(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("ok"))
	})

	srv := httptest.NewTestServer(t, mux)
	req, err := http.NewRequestWithContext(t.Context(), http.MethodGet, srv.URL+"/healthz", nil)
	if err != nil {
		t.Fatalf("NewRequestWithContext: %v", err)
	}
	resp, err := srv.Client().Do(req)
	if err != nil {
		t.Fatalf("GET /healthz: %v", err)
	}
	defer resp.Body.Close()

	if got, want := resp.StatusCode, http.StatusOK; got != want {
		t.Errorf("status = %d, want %d", got, want)
	}
}
```

Use `httptest.NewServer` or `httptest.NewTLSServer` only when testing real TCP socket options, TLS handshakes over kernel sockets, or out-of-process HTTP clients.

## Benchmarks, GC, Small Allocator, and SIMD

### Reliable Microbenchmarks with `testing.B.Loop`

Never write legacy `for i := 0; i < b.N; i++` loops. Always write `for b.Loop()` paired with `b.ReportAllocs()`:

```go
func BenchmarkParsePrefix(b *testing.B) {
	inputs := []string{"10.64.0.0/16", "fd00:100::/48"}
	b.ReportAllocs()

	for b.Loop() {
		for _, raw := range inputs {
			_, err := netip.ParsePrefix(raw)
			if err != nil {
				b.Fatal(err)
			}
		}
	}
}
```

Why `for b.Loop()` is mandatory:

1. **Single-shot setup and teardown**: `b.Loop()` resets the timer on its first iteration and stops the timer when returning `false`, running setup before the loop exactly once per benchmark instead of re-executing setup across multiple `b.N` calibration invocations.
2. **Compiler dead-code elimination immunity**: The Go compiler instruments statements syntactically inside `for b.Loop() { ... }` with `runtime.KeepAlive` barriers on call arguments, return values, and assigned variables, preventing pure functions from being optimized into no-ops. Keep the loop condition written literally as `for b.Loop()` and never combine `b.Loop()` with an inner `b.N` loop (read `b.N` only *after* the loop if computing custom `b.ReportMetric` rates).

### Green Tea GC, `<80`-Byte Small Allocator, and `structs.HostLayout`

Design hot-path data structures around Go 1.27's memory subsystem:

- **Green Tea GC spatial locality**: The runtime's span-oriented collector scans memory pages with high cache-line locality rather than chasing scattered object pointers across distant heap spans. Store graph vertices, ring-buffer entries, and routing tables in contiguous value slices (`[]RouteEntry`) with integer indices rather than pointer graphs (`[]*RouteEntry`), and minimize pointer-bearing fields inside hot structs so spans can be marked noscan where possible.

- **Size-specialized `<80`-byte allocator and stack-backed slices**: Go 1.27 uses size-specialized fast paths for small heap allocations under 80 bytes and stack-allocates variable-length or `append`-grown backing arrays when escape analysis proves the slice never outlives the stack frame. Order struct fields from 8-byte down to 1-byte alignment to avoid padding bloat that pushes hot structs above 64 or 80 bytes, and accept caller-owned destination buffers (`AppendText(dst []byte)`) to keep allocations on the stack (`0 allocs/op`).

- **Deterministic ABI layout with `structs.HostLayout`**: The Go specification permits the compiler to reorder or pad ordinary structs unless constrained. Whenever passing structs across Cgo, `ebpf` ringbuffers/maps, Linux `netlink` binary payloads, or MMIO shared memory, place `_ structs.HostLayout` as the first field:

  ```go
  import "structs"

  // FlowKey matches the host C ABI layout for eBPF map lookups.
  type FlowKey struct {
  	_        structs.HostLayout
  	SrcIP    [16]byte
  	DstIP    [16]byte
  	SrcPort  uint16
  	DstPort  uint16
  	Protocol uint8
  	Pad      [3]byte
  }
  ```

  Remember that `structs.HostLayout` is **non-transitive**: mark every nested struct type individually.

### Experimental Hardware Vectorization (`GOEXPERIMENT=simd`)

Go 1.27 provides opt-in standard library SIMD packages gated behind `GOEXPERIMENT=simd`:

- **Portable `simd` package**: Exposes width-agnostic vector types (`simd.Float32s`, `simd.Float64s`, `simd.Int32s`, `simd.Uint8s`, `simd.Mask32s`), runtime introspection (`simd.VectorBitSize() int`, `simd.Emulated() bool`), full-lane loads (`simd.LoadFloat32s(s)`), and tail-safe partial loads (`simd.LoadFloat32sPart(s)` returning `(Float32s, int)`). Maps to hardware AVX/AVX2/AVX-512 on `amd64` or NEON on `arm64`, with pure-Go fallback elsewhere.
- **Target-specific `simd/archsimd` package**: Exposes explicit lane widths (`archsimd.Float32x8`, `archsimd.Int64x4`, `archsimd.Uint8x32`) and CPU feature gates (`archsimd.X86.AVX2()`, `archsimd.X86.AVX512()`, `archsimd.X86.FMA()`).
- **Isolation mandate**: Gate `simd` / `archsimd` implementations behind `//go:build goexperiment.simd` alongside a baseline `//go:build !goexperiment.simd` scalar implementation so default `pixi` builds without `GOEXPERIMENT=simd` always compile cleanly across `linux/amd64`, `linux/arm64`, `linux/riscv64` (`GORISCV64=rva23u64`), and `darwin/*`. Verify equivalence with `testing.F` differential fuzzing against the scalar loop.
