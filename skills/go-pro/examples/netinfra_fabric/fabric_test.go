package fabric_test

import (
	"bytes"
	"context"
	"errors"
	"log/slog"
	"net/netip"
	"slices"
	"strings"
	"sync"
	"testing"
	"testing/synctest"
	"time"
	"uuid"

	"example.com/mimir/gopro/netinfra_fabric"
)

func sampleClusterIntent(t *testing.T) fabric.Intent {
	t.Helper()
	return buildSampleClusterIntent()
}

func buildSampleClusterIntent() fabric.Intent {
	site := fabric.InternLabel("eu-north1-a")
	rack0 := fabric.InternLabel("rack-gpu-00")
	rack1 := fabric.InternLabel("rack-gpu-01")
	rack2 := fabric.InternLabel("rack-gpu-02")

	qos := fabric.RoCEv2QoSProfile{
		Name:              "rocev2-lossless-pfc3",
		PFCPriority:       3,
		CNPDSCP:           48,
		ECNMinThresholdKB: 256,
		ECNMaxThresholdKB: 2048,
		HeadroomBufferKB:  512,
	}

	makeLeaf := func(id string, rack string, canary bool, idx byte) fabric.Switch {
		_ = rack
		rackHandle := rack1
		switch id {
		case "leaf-canary-00":
			rackHandle = rack0
		case "leaf-gpu-02":
			rackHandle = rack2
		}
		v4Loop := netip.AddrFrom4([4]byte{10, 250, 0, idx})
		v6Loop := netip.MustParseAddr("fd00:64:0::" + string('0'+idx))
		v4Sub := netip.PrefixFrom(netip.AddrFrom4([4]byte{10, 251, idx, 0}), 24)
		v6Sub := netip.MustParsePrefix("fd00:64:10" + string('0'+idx) + "::/64")

		return fabric.Switch{
			ID:               id,
			Role:             fabric.RoleLeaf,
			Site:             site,
			Rack:             rackHandle,
			IsCanary:         canary,
			LoopbackIPv4:     v4Loop,
			LoopbackIPv6:     v6Loop,
			UnderlayPrefixes: []netip.Prefix{v4Sub, v6Sub},
			VLANs: []fabric.VLAN{
				{
					ID:         100,
					Name:       "gpu-rdma-east-west",
					SubnetIPv4: v4Sub,
					SubnetIPv6: v6Sub,
				},
			},
			Ports: []fabric.Port{
				{
					Name:           "Ethernet0",
					SpeedGbps:      400,
					MTU:            9100,
					AccessVLAN:     100,
					AdminUp:        true,
					RoCEv2Lossless: true,
					IPv4Prefix:     netip.PrefixFrom(netip.AddrFrom4([4]byte{10, 251, idx, 1}), 31),
				},
				{
					Name:           "Ethernet64",
					SpeedGbps:      800,
					MTU:            9100,
					AdminUp:        true,
					RoCEv2Lossless: true,
					IPv4Prefix:     netip.PrefixFrom(netip.AddrFrom4([4]byte{10, 252, idx, 0}), 31),
				},
			},
			BGP: fabric.BGPConfig{
				LocalASN: 65100 + uint32(idx),
				RouterID: v4Loop,
				Peers: []fabric.BGPPeer{
					{
						PeerIP:      netip.AddrFrom4([4]byte{10, 252, idx, 1}),
						PeerASN:     65000,
						Description: "spine-00-uplink",
						BFDEnabled:  true,
					},
				},
			},
			QoS: qos,
		}
	}

	spineLoopV4 := netip.AddrFrom4([4]byte{10, 250, 255, 1})
	spineLoopV6 := netip.MustParseAddr("fd00:64:ffff::1")
	spine := fabric.Switch{
		ID:           "spine-00",
		Role:         fabric.RoleSpine,
		Site:         site,
		LoopbackIPv4: spineLoopV4,
		LoopbackIPv6: spineLoopV6,
		UnderlayPrefixes: []netip.Prefix{
			netip.MustParsePrefix("10.252.0.0/16"),
			netip.MustParsePrefix("fd00:64:200::/48"),
		},
		Ports: []fabric.Port{
			{
				Name:           "Ethernet0",
				SpeedGbps:      800,
				MTU:            9100,
				AdminUp:        true,
				RoCEv2Lossless: true,
				IPv4Prefix:     netip.MustParsePrefix("10.252.1.1/31"),
			},
		},
		BGP: fabric.BGPConfig{
			LocalASN: 65000,
			RouterID: spineLoopV4,
		},
		QoS: qos,
	}

	return fabric.Intent{
		FabricID: "nebius-h200-pod-a",
		Revision: 1,
		Switches: []fabric.Switch{
			makeLeaf("leaf-canary-00", "rack-gpu-00", true, 1),
			makeLeaf("leaf-gpu-01", "rack-gpu-01", false, 2),
			makeLeaf("leaf-gpu-02", "rack-gpu-02", false, 3),
			spine,
		},
	}
}

func TestDiffFabricIntentAndJSONV2(t *testing.T) {
	t.Parallel()

	base := sampleClusterIntent(t)

	// Verify idempotence even when slice orders are permuted.
	permuted := fabric.Intent{
		FabricID: base.FabricID,
		Revision: base.Revision,
		Switches: slices.Clone(base.Switches),
	}
	slices.Reverse(permuted.Switches)
	permuted.Switches[0] = permuted.Switches[0].Clone()
	slices.Reverse(permuted.Switches[0].Ports)
	slices.Reverse(permuted.Switches[0].UnderlayPrefixes)

	if idempotent := fabric.DiffFabricIntent(base, permuted); !idempotent.IsEmpty() {
		t.Fatalf("DiffFabricIntent(base, permuted) = %d ops, want empty plan", len(idempotent.Operations))
	}

	tests := []struct {
		name      string
		current   fabric.Intent
		mutate    func(next *fabric.Intent)
		wantOrder []string
		wantWaves []fabric.WaveStage
	}{
		{
			name:    "day0_greenfield_orders_canary_then_rack_then_spine",
			current: fabric.Intent{FabricID: base.FabricID, Revision: 0},
			mutate:  func(*fabric.Intent) {},
			wantOrder: []string{
				"create:leaf-canary-00",
				"create:leaf-gpu-01",
				"create:leaf-gpu-02",
				"create:spine-00",
			},
			wantWaves: []fabric.WaveStage{
				fabric.WaveCanary,
				fabric.WaveRack,
				fabric.WaveRack,
				fabric.WaveFullFabric,
			},
		},
		{
			name:    "dayN_qos_update_and_switch_decommission",
			current: base,
			mutate: func(next *fabric.Intent) {
				next.Revision = 2
				// Update canary ECN threshold and spine BGP ASN; decommission leaf-gpu-02.
				next.Switches[0].QoS.ECNMinThresholdKB = 128
				next.Switches[3].BGP.LocalASN = 65001
				next.Switches = slices.Delete(next.Switches, 2, 3)
			},
			wantOrder: []string{
				"update:leaf-canary-00",
				"update:spine-00",
				"decommission:leaf-gpu-02",
			},
			wantWaves: []fabric.WaveStage{
				fabric.WaveCanary,
				fabric.WaveFullFabric,
				fabric.WaveFullFabric,
			},
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()

			desired := fabric.Intent{
				FabricID: base.FabricID,
				Revision: base.Revision,
				Switches: make([]fabric.Switch, len(base.Switches)),
			}
			for i, sw := range base.Switches {
				desired.Switches[i] = sw.Clone()
			}
			tc.mutate(&desired)

			plan := fabric.DiffFabricIntent(tc.current, desired)
			gotOrder := make([]string, len(plan.Operations))
			gotWaves := make([]fabric.WaveStage, len(plan.Operations))
			for i, op := range plan.Operations {
				gotOrder[i] = string(op.Action) + ":" + op.SwitchID
				gotWaves[i] = op.Wave
			}

			if !slices.Equal(gotOrder, tc.wantOrder) {
				t.Errorf("plan operations = %v, want %v", gotOrder, tc.wantOrder)
			}
			if !slices.Equal(gotWaves, tc.wantWaves) {
				t.Errorf("plan waves = %v, want %v", gotWaves, tc.wantWaves)
			}

			// Verify encoding/json/v2 deterministic round-trip and handle re-interning.
			encodedA, err := plan.MarshalJSONV2()
			if err != nil {
				t.Fatalf("MarshalJSONV2() unexpected error: %v", err)
			}
			encodedB, err := plan.MarshalJSONV2()
			if err != nil {
				t.Fatalf("second MarshalJSONV2() unexpected error: %v", err)
			}
			if !bytes.Equal(encodedA, encodedB) {
				t.Errorf("MarshalJSONV2() output is non-deterministic")
			}

			decoded, err := fabric.UnmarshalChangePlanJSONV2(encodedA)
			if err != nil {
				t.Fatalf("UnmarshalChangePlanJSONV2() unexpected error: %v", err)
			}
			if got, want := len(decoded.Operations), len(plan.Operations); got != want {
				t.Fatalf("decoded operations len = %d, want %d", got, want)
			}
			if len(decoded.Operations) > 0 && decoded.Operations[0].After != nil {
				if got, want := decoded.Operations[0].After.Site, fabric.InternLabel("eu-north1-a"); got != want {
					t.Errorf("decoded interned Site handle = %v, want pointer-equal %v", got, want)
				}
			}
		})
	}

	t.Run("rejects_unknown_json_v2_fields", func(t *testing.T) {
		t.Parallel()
		_, err := fabric.UnmarshalChangePlanJSONV2([]byte(`{"fabric_id":"x","unknown_field":true}`))
		if err == nil {
			t.Fatal("UnmarshalChangePlanJSONV2() accepted unknown member, want error")
		}
	})
}

func TestDetectDriftAndContainment(t *testing.T) {
	t.Parallel()

	desired := sampleClusterIntent(t)
	supernetV4 := netip.MustParsePrefix("10.248.0.0/13")
	supernetV6 := netip.MustParsePrefix("fd00:64::/32")
	for i := range desired.Switches {
		if !fabric.ValidateUnderlayContainment(supernetV4, supernetV6, &desired.Switches[i]) {
			t.Fatalf("ValidateUnderlayContainment(%s) = false, want true", desired.Switches[i].ID)
		}
	}

	badSwitch := desired.Switches[0].Clone()
	badSwitch.UnderlayPrefixes = append(badSwitch.UnderlayPrefixes, netip.MustParsePrefix("192.168.1.0/24"))
	if fabric.ValidateUnderlayContainment(supernetV4, supernetV6, &badSwitch) {
		t.Fatal("ValidateUnderlayContainment() = true for out-of-supernet prefix, want false")
	}

	tests := []struct {
		name          string
		mutate        func(obs *fabric.Intent)
		wantDrift     bool
		wantResources []string
	}{
		{
			name:      "clean_observed_state_has_zero_drift",
			mutate:    func(*fabric.Intent) {},
			wantDrift: false,
		},
		{
			name: "detects_vlan_port_and_prefix_out_of_band_drift",
			mutate: func(obs *fabric.Intent) {
				obs.Switches[0].VLANs[0].Name = "manual-hotfix-vlan"
				obs.Switches[1].Ports[0].MTU = 1500
				obs.Switches[2].LoopbackIPv4 = netip.MustParseAddr("10.250.99.99")
			},
			wantDrift: true,
			wantResources: []string{
				"leaf-canary-00:vlan:vlan:100",
				"leaf-gpu-01:port:port:Ethernet0",
				"leaf-gpu-02:prefix:loopback_ipv4",
			},
		},
		{
			name: "detects_missing_and_unexpected_switches",
			mutate: func(obs *fabric.Intent) {
				obs.Switches = slices.Delete(obs.Switches, 3, 4) // drop spine-00
				rogue := obs.Switches[0].Clone()
				rogue.ID = "leaf-rogue-99"
				obs.Switches = append(obs.Switches, rogue)
			},
			wantDrift: true,
			wantResources: []string{
				"leaf-rogue-99:switch:switch",
				"spine-00:switch:switch",
			},
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()

			observed := fabric.Intent{
				FabricID: desired.FabricID,
				Revision: desired.Revision,
				Switches: make([]fabric.Switch, len(desired.Switches)),
			}
			for i, sw := range desired.Switches {
				observed.Switches[i] = sw.Clone()
			}
			tc.mutate(&observed)

			report := fabric.DetectDrift(desired, observed)
			if got := report.HasDrift(); got != tc.wantDrift {
				t.Fatalf("HasDrift() = %v, want %v (items=%v)", got, tc.wantDrift, report.Items)
			}

			var gotResources []string
			for _, item := range report.Items {
				gotResources = append(gotResources, item.SwitchID+":"+string(item.Category)+":"+item.Resource)
			}
			if !slices.Equal(gotResources, tc.wantResources) {
				t.Errorf("drift resources = %v, want %v", gotResources, tc.wantResources)
			}
		})
	}
}

type fakeFleet struct {
	mu           sync.Mutex
	devices      map[string]fabric.Switch
	applyHistory []string
	restores     []string
	waveMetrics  map[fabric.WaveStage]fabric.HealthMetrics
}

func newFakeFleet(initial fabric.Intent, metrics map[fabric.WaveStage]fabric.HealthMetrics) *fakeFleet {
	devs := make(map[string]fabric.Switch, len(initial.Switches))
	for _, sw := range initial.Switches {
		devs[sw.ID] = sw.Clone()
	}
	return &fakeFleet{
		devices:     devs,
		waveMetrics: metrics,
	}
}

func (f *fakeFleet) ApplySwitch(_ context.Context, op fabric.SwitchChange) error {
	// Simulate concurrent device RPC latency inside synctest virtual clock.
	time.Sleep(25 * time.Millisecond)

	f.mu.Lock()
	defer f.mu.Unlock()
	f.applyHistory = append(f.applyHistory, op.SwitchID)
	switch op.Action {
	case fabric.ActionCreate, fabric.ActionUpdate:
		if op.After != nil {
			f.devices[op.SwitchID] = op.After.Clone()
		}
	case fabric.ActionDecommission:
		delete(f.devices, op.SwitchID)
	}
	return nil
}

func (f *fakeFleet) RestoreSwitch(_ context.Context, sw fabric.Switch, removeCreated bool) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.restores = append(f.restores, sw.ID)
	if removeCreated {
		delete(f.devices, sw.ID)
		return nil
	}
	f.devices[sw.ID] = sw.Clone()
	return nil
}

func (f *fakeFleet) VerifyWave(_ context.Context, _ string, wave fabric.WaveStage, _ []string) (fabric.HealthMetrics, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	if m, ok := f.waveMetrics[wave]; ok {
		return m, nil
	}
	return fabric.HealthMetrics{P99RTTMicros: 8.5, PacketDropRatio: 0}, nil
}

func TestRolloutEngineSynctestAndRollback(t *testing.T) {
	t.Run("successful_staged_rollout_advances_virtual_soak_clock", func(t *testing.T) {
		synctest.Test(t, func(t *testing.T) {
			current := sampleClusterIntent(t)
			desired := sampleClusterIntent(t)
			desired.Revision = 2
			for i := range desired.Switches {
				desired.Switches[i].QoS.HeadroomBufferKB = 1024
			}

			plan := fabric.DiffFabricIntent(current, desired)
			fleet := newFakeFleet(current, map[fabric.WaveStage]fabric.HealthMetrics{
				fabric.WaveCanary:     {P99RTTMicros: 7.2, PacketDropRatio: 0},
				fabric.WaveRack:       {P99RTTMicros: 9.1, PacketDropRatio: 0.00001},
				fabric.WaveFullFabric: {P99RTTMicros: 9.4, PacketDropRatio: 0.00001},
			})

			var logBuf bytes.Buffer
			logger := slog.New(slog.NewJSONHandler(&logBuf, nil))
			engine := fabric.NewRolloutEngine(fleet, fleet, fabric.Guardrails{
				MaxP99RTTMicros:    25.0,
				MaxPacketDropRatio: 0.0001,
				MaxBGPFlaps:        0,
				SoakDuration:       15 * time.Second,
			}, logger)

			start := time.Now()
			res, err := engine.Execute(t.Context(), plan)
			if err != nil {
				t.Fatalf("Execute() unexpected error: %v", err)
			}
			// Three waves * (25ms apply + 15s soak) = 45.075s virtual elapsed time.
			if elapsed := time.Since(start); elapsed < 45*time.Second {
				t.Errorf("virtual elapsed = %v, want >= 45s", elapsed)
			}

			wantWaves := []fabric.WaveStage{fabric.WaveCanary, fabric.WaveRack, fabric.WaveFullFabric}
			if !slices.Equal(res.CompletedWaves, wantWaves) {
				t.Errorf("CompletedWaves = %v, want %v", res.CompletedWaves, wantWaves)
			}
			if res.RolloutID == uuid.Nil() {
				t.Error("RolloutID = uuid.Nil(), want non-nil UUIDv7")
			}
			for _, rec := range res.AuditRecords {
				if rec.RecordID == uuid.Nil() {
					t.Errorf("AuditRecord has nil RecordID: %+v", rec)
				}
			}
			if !strings.Contains(logBuf.String(), `"completed fabric rollout wave"`) {
				t.Errorf("slog output missing wave completion telemetry: %s", logBuf.String())
			}
		})
	})

	t.Run("failed_canary_aborts_before_rack_wave_and_rolls_back", func(t *testing.T) {
		synctest.Test(t, func(t *testing.T) {
			current := sampleClusterIntent(t)
			desired := sampleClusterIntent(t)
			desired.Revision = 2
			for i := range desired.Switches {
				desired.Switches[i].QoS.ECNMaxThresholdKB = 4096
			}

			plan := fabric.DiffFabricIntent(current, desired)
			fleet := newFakeFleet(current, map[fabric.WaveStage]fabric.HealthMetrics{
				fabric.WaveCanary: {
					P99RTTMicros:     140.0,
					PacketDropRatio:  0.02,
					PFCStormDetected: true,
				},
			})

			var logBuf bytes.Buffer
			logger := slog.New(slog.NewJSONHandler(&logBuf, nil))
			engine := fabric.NewRolloutEngine(fleet, fleet, fabric.Guardrails{
				MaxP99RTTMicros:    25.0,
				MaxPacketDropRatio: 0.0001,
				SoakDuration:       10 * time.Second,
			}, logger)

			res, err := engine.Execute(t.Context(), plan)
			if !errors.Is(err, fabric.ErrRolloutAborted) {
				t.Fatalf("errors.Is(%v, ErrRolloutAborted) = false, want true", err)
			}
			breach, ok := errors.AsType[*fabric.GuardrailBreachError](err)
			if !ok {
				t.Fatalf("errors.AsType[*GuardrailBreachError](%v) = false, want true", err)
			}
			if got, want := breach.Wave, fabric.WaveCanary; got != want {
				t.Errorf("breach.Wave = %q, want %q", got, want)
			}

			// Only the canary switch was touched and then rolled back; rack and spine untouched.
			if want := []string{"leaf-canary-00"}; !slices.Equal(fleet.applyHistory, want) {
				t.Errorf("applyHistory = %v, want %v", fleet.applyHistory, want)
			}
			if want := []string{"leaf-canary-00"}; !slices.Equal(res.RolledBackIDs, want) {
				t.Errorf("RolledBackIDs = %v, want %v", res.RolledBackIDs, want)
			}

			// Verify fleet converged back to zero drift against original current intent.
			postRollback := fabric.Intent{
				FabricID: current.FabricID,
				Revision: current.Revision,
				Switches: make([]fabric.Switch, 0, len(current.Switches)),
			}
			for _, sw := range current.Switches {
				postRollback.Switches = append(postRollback.Switches, fleet.devices[sw.ID])
			}
			if drift := fabric.DetectDrift(current, postRollback); drift.HasDrift() {
				t.Errorf("post-rollback fleet has drift: %+v", drift.Items)
			}
		})
	})

	t.Run("failed_rack_wave_rolls_back_rack_and_canary_in_reverse_order", func(t *testing.T) {
		synctest.Test(t, func(t *testing.T) {
			current := sampleClusterIntent(t)
			desired := sampleClusterIntent(t)
			desired.Revision = 3
			for i := range desired.Switches {
				desired.Switches[i].Ports[0].MTU = 9216
			}

			plan := fabric.DiffFabricIntent(current, desired)
			fleet := newFakeFleet(current, map[fabric.WaveStage]fabric.HealthMetrics{
				fabric.WaveCanary: {P99RTTMicros: 8.0, PacketDropRatio: 0},
				fabric.WaveRack:   {P99RTTMicros: 12.0, PacketDropRatio: 0.005}, // Breaches drop guardrail.
			})

			engine := fabric.NewRolloutEngine(fleet, fleet, fabric.Guardrails{
				MaxP99RTTMicros:    25.0,
				MaxPacketDropRatio: 0.0005,
				SoakDuration:       5 * time.Second,
			}, slog.New(slog.NewJSONHandler(&bytes.Buffer{}, nil)))

			res, err := engine.Execute(t.Context(), plan)
			if !errors.Is(err, fabric.ErrRolloutAborted) {
				t.Fatalf("Execute() error = %v, want ErrRolloutAborted", err)
			}
			if want := []fabric.WaveStage{fabric.WaveCanary}; !slices.Equal(res.CompletedWaves, want) {
				t.Errorf("CompletedWaves = %v, want %v", res.CompletedWaves, want)
			}

			// Reverse rollback must revert leaf-gpu-02 -> leaf-gpu-01 -> leaf-canary-00,
			// and spine-00 must never have been applied.
			wantRollback := []string{"leaf-gpu-02", "leaf-gpu-01", "leaf-canary-00"}
			if !slices.Equal(res.RolledBackIDs, wantRollback) {
				t.Errorf("RolledBackIDs = %v, want %v", res.RolledBackIDs, wantRollback)
			}
			if slices.Contains(fleet.applyHistory, "spine-00") {
				t.Errorf("spine-00 was applied despite rack_wave failure: %v", fleet.applyHistory)
			}

			trail := engine.AuditTrail()
			if len(trail) != len(res.AuditRecords) {
				t.Errorf("AuditTrail() len = %d, want %d", len(trail), len(res.AuditRecords))
			}
		})
	})
}

func BenchmarkNetipContainmentAndZeroAllocDrift(b *testing.B) {
	b.ReportAllocs()
	desired := buildSampleClusterIntent()
	observed := buildSampleClusterIntent()
	supernetV4 := netip.MustParsePrefix("10.248.0.0/13")
	supernetV6 := netip.MustParsePrefix("fd00:64::/32")

	for b.Loop() {
		for i := range desired.Switches {
			if !fabric.ValidateUnderlayContainment(supernetV4, supernetV6, &desired.Switches[i]) {
				b.Fatal("unexpected containment failure")
			}
		}
		if report := fabric.DetectDrift(desired, observed); report.HasDrift() {
			b.Fatal("unexpected drift in clean benchmark")
		}
	}
}
