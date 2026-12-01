// Package concurrentservice implements a bounded concurrent telemetry probe
// dispatcher and JSON v2 HTTP inspection endpoint using Go 1.27.4 primitives.
package concurrentservice

import (
	"context"
	"encoding/json/v2"
	"errors"
	"fmt"
	"maps"
	"net/http"
	"slices"
	"sync"
	"sync/atomic"
	"time"
)

// ProbeTarget identifies a network or service endpoint scheduled for health
// probing.
type ProbeTarget struct {
	ID       string `json:"id"`
	Endpoint string `json:"endpoint"`
}

// ProbeResult captures the outcome and latency of a single probe execution.
type ProbeResult struct {
	TargetID  string    `json:"targetID"`
	Endpoint  string    `json:"endpoint"`
	LatencyMS int64     `json:"latencyMS"`
	Healthy   bool      `json:"healthy"`
	CheckedAt time.Time `json:"checkedAt"`
	Error     string    `json:"error,omitzero"`
}

// ProbeFunc executes a single health check against target within ctx.
type ProbeFunc func(ctx context.Context, target ProbeTarget) (latencyMS int64, err error)

// Config configures concurrency bounds and timing parameters for a Dispatcher.
type Config struct {
	MaxConcurrency int
	SweepInterval  time.Duration
	ProbeTimeout   time.Duration
	Targets        []ProbeTarget
	Probe          ProbeFunc
}

// Dispatcher runs bounded concurrent health sweeps and serves thread-safe
// telemetry snapshots over HTTP.
type Dispatcher struct {
	sem           chan struct{}
	sweepInterval time.Duration
	probeTimeout  time.Duration
	targets       []ProbeTarget
	probe         ProbeFunc

	mu        sync.RWMutex
	snapshots map[string]ProbeResult
	sweeps    atomic.Uint64
}

// NewDispatcher validates cfg and returns an initialized Dispatcher.
func NewDispatcher(cfg Config) (*Dispatcher, error) {
	if cfg.MaxConcurrency <= 0 {
		return nil, errors.New("concurrentservice: max concurrency must be positive")
	}
	if cfg.SweepInterval <= 0 {
		return nil, errors.New("concurrentservice: sweep interval must be positive")
	}
	if cfg.ProbeTimeout <= 0 {
		return nil, errors.New("concurrentservice: probe timeout must be positive")
	}
	if cfg.Probe == nil {
		return nil, errors.New("concurrentservice: probe function must not be nil")
	}

	return &Dispatcher{
		sem:           make(chan struct{}, cfg.MaxConcurrency),
		sweepInterval: cfg.SweepInterval,
		probeTimeout:  cfg.ProbeTimeout,
		targets:       slices.Clone(cfg.Targets),
		probe:         cfg.Probe,
		snapshots:     make(map[string]ProbeResult, len(cfg.Targets)),
	}, nil
}

// SweepCount returns the number of completed probe sweeps.
func (d *Dispatcher) SweepCount() uint64 {
	return d.sweeps.Load()
}

// Snapshots returns a deterministic, target-ID-sorted slice of the latest probe
// results.
func (d *Dispatcher) Snapshots() []ProbeResult {
	d.mu.RLock()
	out := slices.Collect(maps.Values(d.snapshots))
	d.mu.RUnlock()

	slices.SortFunc(out, func(a, b ProbeResult) int {
		if a.TargetID < b.TargetID {
			return -1
		}
		if a.TargetID > b.TargetID {
			return 1
		}
		return 0
	})
	return out
}

// SweepOnce executes one bounded-concurrency probe pass across all configured
// targets using sync.WaitGroup.Go and per-probe timeout contexts.
func (d *Dispatcher) SweepOnce(ctx context.Context) ([]ProbeResult, error) {
	if err := ctx.Err(); err != nil {
		return nil, fmt.Errorf("concurrentservice: sweep canceled before start: %w", err)
	}

	results := make([]ProbeResult, len(d.targets))
	var wg sync.WaitGroup

	for i, target := range d.targets {
		select {
		case d.sem <- struct{}{}:
		case <-ctx.Done():
			wg.Wait()
			return nil, fmt.Errorf("concurrentservice: sweep interrupted waiting for slot: %w", ctx.Err())
		}

		wg.Go(func() {
			defer func() { <-d.sem }()

			probeCtx, cancel := context.WithTimeout(ctx, d.probeTimeout)
			defer cancel()

			latency, err := d.probe(probeCtx, target)
			res := ProbeResult{
				TargetID:  target.ID,
				Endpoint:  target.Endpoint,
				LatencyMS: latency,
				Healthy:   err == nil,
				CheckedAt: time.Now().UTC(),
			}
			if err != nil {
				res.Error = err.Error()
			}
			results[i] = res
		})
	}

	wg.Wait()
	if err := ctx.Err(); err != nil {
		return nil, fmt.Errorf("concurrentservice: sweep canceled: %w", err)
	}

	d.mu.Lock()
	for _, res := range results {
		d.snapshots[res.TargetID] = res
	}
	d.mu.Unlock()
	d.sweeps.Add(1)

	return results, nil
}

// RunPeriodic executes an immediate sweep followed by periodic sweeps on every
// SweepInterval tick until ctx is canceled, guaranteeing all spawned goroutines
// exit before returning.
func (d *Dispatcher) RunPeriodic(ctx context.Context) error {
	var wg sync.WaitGroup
	var runErr error

	wg.Go(func() {
		if _, err := d.SweepOnce(ctx); err != nil && !errors.Is(err, context.Canceled) {
			runErr = err
			return
		}

		ticker := time.NewTicker(d.sweepInterval)
		defer ticker.Stop()

		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				if _, err := d.SweepOnce(ctx); err != nil && !errors.Is(err, context.Canceled) {
					runErr = err
					return
				}
			}
		}
	})

	wg.Wait()
	if runErr != nil {
		return runErr
	}
	return nil
}

// SnapshotResponse represents the JSON v2 payload served by the HTTP endpoint.
type SnapshotResponse struct {
	SweepCount uint64        `json:"sweepCount"`
	Results    []ProbeResult `json:"results"`
}

// HTTPHandler returns an http.Handler exposing health and snapshot routes:
//   - GET /healthz
//   - GET /v1/snapshots
//   - POST /v1/sweep
func (d *Dispatcher) HTTPHandler() http.Handler {
	mux := http.NewServeMux()

	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) {
		writeJSON(w, http.StatusOK, map[string]any{
			"status":     "ok",
			"sweepCount": d.SweepCount(),
		})
	})

	mux.HandleFunc("GET /v1/snapshots", func(w http.ResponseWriter, _ *http.Request) {
		writeJSON(w, http.StatusOK, SnapshotResponse{
			SweepCount: d.SweepCount(),
			Results:    d.Snapshots(),
		})
	})

	mux.HandleFunc("POST /v1/sweep", func(w http.ResponseWriter, r *http.Request) {
		results, err := d.SweepOnce(r.Context())
		if err != nil {
			writeJSON(w, http.StatusServiceUnavailable, map[string]string{
				"error": err.Error(),
			})
			return
		}
		writeJSON(w, http.StatusOK, SnapshotResponse{
			SweepCount: d.SweepCount(),
			Results:    results,
		})
	})

	return mux
}

func writeJSON(w http.ResponseWriter, status int, payload any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.MarshalWrite(w, payload, json.Deterministic(true))
}
