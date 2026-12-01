package concurrentservice_test

import (
	"bytes"
	"context"
	"encoding/json/v2"
	"errors"
	"net/http"
	"net/http/httptest"
	"runtime/pprof"
	"sync/atomic"
	"testing"
	"testing/synctest"
	"time"

	concurrentservice "example.com/mimir/gopro/concurrent_service"
)

func assertZeroLeakedGoroutines(t *testing.T) {
	t.Helper()
	prof := pprof.Lookup("goroutineleak")
	if prof == nil {
		t.Fatal("pprof.Lookup(\"goroutineleak\") returned nil")
	}
	var buf bytes.Buffer
	if err := prof.WriteTo(&buf, 1); err != nil {
		t.Fatalf("goroutineleak WriteTo() error: %v", err)
	}
	if got := prof.Count(); got != 0 {
		t.Fatalf("goroutineleak profile count = %d, want 0:\n%s", got, buf.String())
	}
}

func TestDispatcherValidation(t *testing.T) {
	noopProbe := func(_ context.Context, _ concurrentservice.ProbeTarget) (int64, error) {
		return 1, nil
	}

	tests := []struct {
		name    string
		cfg     concurrentservice.Config
		wantErr bool
	}{
		{
			name: "valid_config",
			cfg: concurrentservice.Config{
				MaxConcurrency: 2,
				SweepInterval:  time.Second,
				ProbeTimeout:   100 * time.Millisecond,
				Probe:          noopProbe,
			},
			wantErr: false,
		},
		{
			name: "zero_concurrency",
			cfg: concurrentservice.Config{
				MaxConcurrency: 0,
				SweepInterval:  time.Second,
				ProbeTimeout:   100 * time.Millisecond,
				Probe:          noopProbe,
			},
			wantErr: true,
		},
		{
			name: "zero_interval",
			cfg: concurrentservice.Config{
				MaxConcurrency: 2,
				SweepInterval:  0,
				ProbeTimeout:   100 * time.Millisecond,
				Probe:          noopProbe,
			},
			wantErr: true,
		},
		{
			name: "zero_timeout",
			cfg: concurrentservice.Config{
				MaxConcurrency: 2,
				SweepInterval:  time.Second,
				ProbeTimeout:   0,
				Probe:          noopProbe,
			},
			wantErr: true,
		},
		{
			name: "nil_probe",
			cfg: concurrentservice.Config{
				MaxConcurrency: 2,
				SweepInterval:  time.Second,
				ProbeTimeout:   100 * time.Millisecond,
			},
			wantErr: true,
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			_, err := concurrentservice.NewDispatcher(tc.cfg)
			if gotErr := err != nil; gotErr != tc.wantErr {
				t.Errorf("NewDispatcher() error = %v, wantErr %v", err, tc.wantErr)
			}
		})
	}
}

func TestDispatcherPeriodicAndTimeoutWithSynctest(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		var inFlight atomic.Int32
		var maxObserved atomic.Int32

		targets := []concurrentservice.ProbeTarget{
			{ID: "leaf-01", Endpoint: "10.0.1.1:9100"},
			{ID: "leaf-02", Endpoint: "10.0.1.2:9100"},
			{ID: "leaf-03-slow", Endpoint: "10.0.1.3:9100"},
			{ID: "spine-01", Endpoint: "10.0.0.1:9100"},
		}

		disp, err := concurrentservice.NewDispatcher(concurrentservice.Config{
			MaxConcurrency: 2,
			SweepInterval:  10 * time.Second,
			ProbeTimeout:   2 * time.Second,
			Targets:        targets,
			Probe: func(ctx context.Context, target concurrentservice.ProbeTarget) (int64, error) {
				cur := inFlight.Add(1)
				for {
					prev := maxObserved.Load()
					if cur <= prev || maxObserved.CompareAndSwap(prev, cur) {
						break
					}
				}
				defer inFlight.Add(-1)

				delay := 200 * time.Millisecond
				if target.ID == "leaf-03-slow" {
					delay = 5 * time.Second
				}

				select {
				case <-time.After(delay):
					return delay.Milliseconds(), nil
				case <-ctx.Done():
					return 0, ctx.Err()
				}
			},
		})
		if err != nil {
			t.Fatalf("NewDispatcher() unexpected error: %v", err)
		}

		ctx, cancel := context.WithCancel(t.Context())
		done := make(chan error, 1)
		go func() {
			done <- disp.RunPeriodic(ctx)
		}()

		// Advance virtual bubble clock across initial sweep + 3 periodic intervals (30s)
		// without spending real wall-clock seconds.
		time.Sleep(35 * time.Second)
		synctest.Wait()

		if got, want := disp.SweepCount(), uint64(4); got != want {
			t.Errorf("SweepCount() = %d, want %d", got, want)
		}
		if got := maxObserved.Load(); got > 2 {
			t.Errorf("maxObserved concurrent probes = %d, want <= 2", got)
		}

		snapshots := disp.Snapshots()
		if got, want := len(snapshots), 4; got != want {
			t.Fatalf("len(Snapshots()) = %d, want %d", got, want)
		}
		for _, snap := range snapshots {
			wantHealthy := snap.TargetID != "leaf-03-slow"
			if snap.Healthy != wantHealthy {
				t.Errorf("target %q Healthy = %v, want %v (err=%q)", snap.TargetID, snap.Healthy, wantHealthy, snap.Error)
			}
		}

		cancel()
		synctest.Wait()
		if runErr := <-done; runErr != nil {
			t.Errorf("RunPeriodic() error = %v, want nil", runErr)
		}
	})
}

func TestHTTPHandlerWithNewTestServerAndGoroutineLeakProfile(t *testing.T) {
	disp, err := concurrentservice.NewDispatcher(concurrentservice.Config{
		MaxConcurrency: 2,
		SweepInterval:  50 * time.Millisecond,
		ProbeTimeout:   50 * time.Millisecond,
		Targets: []concurrentservice.ProbeTarget{
			{ID: "tor-a", Endpoint: "192.0.2.10:8080"},
			{ID: "tor-b", Endpoint: "192.0.2.11:8080"},
		},
		Probe: func(_ context.Context, target concurrentservice.ProbeTarget) (int64, error) {
			if target.ID == "tor-b" {
				return 0, errors.New("bgp session down")
			}
			return 4, nil
		},
	})
	if err != nil {
		t.Fatalf("NewDispatcher() error: %v", err)
	}

	// httptest.NewTestServer uses an in-memory transport and registers t.Cleanup
	// automatically, avoiding ephemeral port exhaustion.
	srv := httptest.NewTestServer(t, disp.HTTPHandler())
	client := srv.Client()

	postReq, err := http.NewRequestWithContext(t.Context(), http.MethodPost, srv.URL+"/v1/sweep", nil)
	if err != nil {
		t.Fatalf("NewRequestWithContext(POST) error: %v", err)
	}
	postResp, err := client.Do(postReq)
	if err != nil {
		t.Fatalf("POST /v1/sweep error: %v", err)
	}
	defer postResp.Body.Close()
	if got, want := postResp.StatusCode, http.StatusOK; got != want {
		t.Fatalf("POST /v1/sweep status = %d, want %d", got, want)
	}

	getReq, err := http.NewRequestWithContext(t.Context(), http.MethodGet, srv.URL+"/v1/snapshots", nil)
	if err != nil {
		t.Fatalf("NewRequestWithContext(GET) error: %v", err)
	}
	getResp, err := client.Do(getReq)
	if err != nil {
		t.Fatalf("GET /v1/snapshots error: %v", err)
	}
	defer getResp.Body.Close()

	var payload concurrentservice.SnapshotResponse
	if err := json.UnmarshalRead(getResp.Body, &payload); err != nil {
		t.Fatalf("json.UnmarshalRead() error: %v", err)
	}
	if got, want := payload.SweepCount, uint64(1); got != want {
		t.Errorf("payload.SweepCount = %d, want %d", got, want)
	}
	if got, want := len(payload.Results), 2; got != want {
		t.Fatalf("len(payload.Results) = %d, want %d", got, want)
	}
	if !payload.Results[0].Healthy || payload.Results[1].Healthy {
		t.Errorf("unexpected health states: %+v", payload.Results)
	}

	// Start and cancel a periodic worker, then verify Go 1.27 goroutineleak profile
	// reports zero leaked goroutines after shutdown.
	ctx, cancel := context.WithCancel(t.Context())
	runDone := make(chan error, 1)
	go func() {
		runDone <- disp.RunPeriodic(ctx)
	}()
	cancel()
	if err := <-runDone; err != nil {
		t.Fatalf("RunPeriodic() error: %v", err)
	}
	srv.Close()

	assertZeroLeakedGoroutines(t)
}

func BenchmarkDispatcherSweepOnce(b *testing.B) {
	disp, err := concurrentservice.NewDispatcher(concurrentservice.Config{
		MaxConcurrency: 4,
		SweepInterval:  time.Minute,
		ProbeTimeout:   time.Second,
		Targets: []concurrentservice.ProbeTarget{
			{ID: "leaf-01", Endpoint: "10.0.1.1:9100"},
			{ID: "leaf-02", Endpoint: "10.0.1.2:9100"},
			{ID: "leaf-03", Endpoint: "10.0.1.3:9100"},
			{ID: "leaf-04", Endpoint: "10.0.1.4:9100"},
		},
		Probe: func(_ context.Context, _ concurrentservice.ProbeTarget) (int64, error) {
			return 2, nil
		},
	})
	if err != nil {
		b.Fatalf("NewDispatcher() error: %v", err)
	}

	ctx := b.Context()
	b.ReportAllocs()
	for b.Loop() {
		if _, err := disp.SweepOnce(ctx); err != nil {
			b.Fatalf("SweepOnce() error: %v", err)
		}
	}
}
