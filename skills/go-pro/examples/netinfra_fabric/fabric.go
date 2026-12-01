// Package fabric models spine-leaf GPU cluster network intent, deterministic
// Day-0 and Day-N change plans, staged canary rollouts with automatic reverse
// rollback, and zero-allocation steady-state drift detection.
package fabric

import (
	"cmp"
	"context"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"errors"
	"fmt"
	"log/slog"
	"net/netip"
	"slices"
	"sync"
	"time"
	"unique"
	"uuid"
)

// ErrRolloutAborted reports that a staged fabric rollout stopped and rolled back.
var ErrRolloutAborted = errors.New("fabric: staged rollout aborted and rolled back")

// SwitchRole classifies a switch tier in a GPU cluster Clos topology.
type SwitchRole string

const (
	// RoleSpine identifies a non-blocking spine transit switch.
	RoleSpine SwitchRole = "spine"
	// RoleLeaf identifies a top-of-rack GPU or storage leaf switch.
	RoleLeaf SwitchRole = "leaf"
)

// WaveStage identifies a blast-radius wave in a staged network rollout.
type WaveStage string

const (
	// WaveCanary targets designated single-rack canary switches first.
	WaveCanary WaveStage = "canary"
	// WaveRack expands leaf changes across remaining top-of-rack switches.
	WaveRack WaveStage = "rack_wave"
	// WaveFullFabric completes rollout across spine transit switches and decommissions.
	WaveFullFabric WaveStage = "full_fabric"
)

// ChangeAction describes the lifecycle transition applied to a switch.
type ChangeAction string

const (
	// ActionCreate provisions a newly added switch on Day-0 or Day-N expansion.
	ActionCreate ChangeAction = "create"
	// ActionUpdate mutates configuration on an existing switch.
	ActionUpdate ChangeAction = "update"
	// ActionDecommission drains and removes a retired switch.
	ActionDecommission ChangeAction = "decommission"
)

// AuditOutcome records the state transition logged in an immutable AuditRecord.
type AuditOutcome string

const (
	// OutcomeApplied indicates that a switch change succeeded during its wave.
	OutcomeApplied AuditOutcome = "applied"
	// OutcomeApplyFailed indicates that pushing configuration to a switch failed.
	OutcomeApplyFailed AuditOutcome = "apply_failed"
	// OutcomeWaveVerified indicates that post-wave health verification passed.
	OutcomeWaveVerified AuditOutcome = "wave_verified"
	// OutcomeWaveAborted indicates that health verification or SLO guardrails failed.
	OutcomeWaveAborted AuditOutcome = "wave_aborted"
	// OutcomeRolledBack indicates that a previously applied switch was reverted.
	OutcomeRolledBack AuditOutcome = "rolled_back"
	// OutcomeRollbackFailed indicates that reverting a switch encountered an error.
	OutcomeRollbackFailed AuditOutcome = "rollback_failed"
)

// DriftCategory classifies an out-of-band discrepancy between desired and observed state.
type DriftCategory string

const (
	// DriftSwitch reports a missing or unexpected switch in observed state.
	DriftSwitch DriftCategory = "switch"
	// DriftPrefix reports a loopback or underlay IP prefix discrepancy.
	DriftPrefix DriftCategory = "prefix"
	// DriftVLAN reports a missing, extra, or altered VLAN definition.
	DriftVLAN DriftCategory = "vlan"
	// DriftPort reports an interface speed, MTU, admin-state, VLAN, or prefix discrepancy.
	DriftPort DriftCategory = "port"
)

// InternLabel canonicalizes site and rack identifiers via stdlib unique.Make so
// repeated label comparisons across thousands of switches execute in O(1) pointer equality.
func InternLabel(label string) unique.Handle[string] {
	if label == "" {
		return unique.Handle[string]{}
	}
	return unique.Make(label)
}

// LabelValue extracts the underlying string from an interned handle, returning
// the empty string for a zero Handle.
func LabelValue(h unique.Handle[string]) string {
	var zero unique.Handle[string]
	if h == zero {
		return ""
	}
	return h.Value()
}

// VLAN defines an L2 broadcast domain and optional dual-stack IRB subnets.
type VLAN struct {
	ID         uint16       `json:"id"`
	Name       string       `json:"name"`
	SubnetIPv4 netip.Prefix `json:"subnet_ipv4,omitzero"`
	SubnetIPv6 netip.Prefix `json:"subnet_ipv6,omitzero"`
}

// Port defines a physical high-radix switch interface serving GPU NICs or uplinks.
type Port struct {
	Name           string       `json:"name"`
	SpeedGbps      uint32       `json:"speed_gbps"`
	MTU            uint16       `json:"mtu"`
	AccessVLAN     uint16       `json:"access_vlan,omitzero"`
	AdminUp        bool         `json:"admin_up"`
	RoCEv2Lossless bool         `json:"rocev2_lossless,omitzero"`
	IPv4Prefix     netip.Prefix `json:"ipv4_prefix,omitzero"`
	IPv6Prefix     netip.Prefix `json:"ipv6_prefix,omitzero"`
}

// BGPPeer defines an eBGP underlay neighbor session.
type BGPPeer struct {
	PeerIP      netip.Addr `json:"peer_ip"`
	PeerASN     uint32     `json:"peer_asn"`
	Description string     `json:"description,omitzero"`
	BFDEnabled  bool       `json:"bfd_enabled,omitzero"`
}

// BGPConfig defines switch-level autonomous system and underlay session parameters.
type BGPConfig struct {
	LocalASN uint32     `json:"local_asn"`
	RouterID netip.Addr `json:"router_id"`
	Peers    []BGPPeer  `json:"peers,omitzero"`
}

// RoCEv2QoSProfile defines lossless RDMA over Converged Ethernet v2 PFC and ECN watermarks.
type RoCEv2QoSProfile struct {
	Name              string `json:"name"`
	PFCPriority       uint8  `json:"pfc_priority"`
	CNPDSCP           uint8  `json:"cnp_dscp"`
	ECNMinThresholdKB uint32 `json:"ecn_min_threshold_kb"`
	ECNMaxThresholdKB uint32 `json:"ecn_max_threshold_kb"`
	HeadroomBufferKB  uint32 `json:"headroom_buffer_kb"`
}

// Switch models desired or observed configuration for a single spine or leaf device.
type Switch struct {
	ID               string                `json:"id"`
	Role             SwitchRole            `json:"role"`
	Site             unique.Handle[string] `json:"site"`
	Rack             unique.Handle[string] `json:"rack,omitzero"`
	IsCanary         bool                  `json:"is_canary,omitzero"`
	LoopbackIPv4     netip.Addr            `json:"loopback_ipv4"`
	LoopbackIPv6     netip.Addr            `json:"loopback_ipv6"`
	UnderlayPrefixes []netip.Prefix        `json:"underlay_prefixes,omitzero"`
	VLANs            []VLAN                `json:"vlans,omitzero"`
	Ports            []Port                `json:"ports,omitzero"`
	BGP              BGPConfig             `json:"bgp"`
	QoS              RoCEv2QoSProfile      `json:"qos"`
}

// Clone returns a deep copy of the Switch value so callers cannot alias internal slices.
func (s Switch) Clone() Switch {
	out := s
	out.UnderlayPrefixes = slices.Clone(s.UnderlayPrefixes)
	out.VLANs = slices.Clone(s.VLANs)
	out.Ports = slices.Clone(s.Ports)
	out.BGP.Peers = slices.Clone(s.BGP.Peers)
	return out
}

// Intent represents the declarative source-of-truth state for a GPU cluster fabric.
type Intent struct {
	FabricID string   `json:"fabric_id"`
	Revision uint64   `json:"revision"`
	Switches []Switch `json:"switches,omitzero"`
}

// SwitchChange describes a single deterministic operation inside a ChangePlan.
type SwitchChange struct {
	SwitchID string       `json:"switch_id"`
	Action   ChangeAction `json:"action"`
	Wave     WaveStage    `json:"wave"`
	Summary  string       `json:"summary"`
	Before   *Switch      `json:"before,omitzero"`
	After    *Switch      `json:"after,omitzero"`
}

// ChangePlan contains the ordered, idempotent sequence of switch mutations
// required to converge from a current Intent to a desired Intent.
type ChangePlan struct {
	FabricID     string         `json:"fabric_id"`
	FromRevision uint64         `json:"from_revision"`
	ToRevision   uint64         `json:"to_revision"`
	Operations   []SwitchChange `json:"operations,omitzero"`
}

// IsEmpty reports whether no switch changes are required.
func (p ChangePlan) IsEmpty() bool {
	return len(p.Operations) == 0
}

// MarshalJSONV2 encodes the ChangePlan deterministically using encoding/json/v2,
// serializing interned unique.Handle[string] labels as plain JSON strings.
func (p ChangePlan) MarshalJSONV2() ([]byte, error) {
	handleMarshaler := json.MarshalToFunc(func(enc *jsontext.Encoder, h unique.Handle[string]) error {
		return json.MarshalEncode(enc, LabelValue(h))
	})
	return json.Marshal(
		p,
		json.Deterministic(true),
		json.OmitZeroStructFields(true),
		json.WithMarshalers(handleMarshaler),
	)
}

// UnmarshalChangePlanJSONV2 decodes a JSON v2 ChangePlan while rejecting unknown
// fields and re-interning Site and Rack handles via unique.Make.
func UnmarshalChangePlanJSONV2(data []byte) (ChangePlan, error) {
	handleUnmarshaler := json.UnmarshalFromFunc(func(dec *jsontext.Decoder, hp *unique.Handle[string]) error {
		var raw string
		if err := json.UnmarshalDecode(dec, &raw); err != nil {
			return err
		}
		*hp = InternLabel(raw)
		return nil
	})
	var plan ChangePlan
	if err := json.Unmarshal(
		data,
		&plan,
		json.RejectUnknownMembers(true),
		json.WithUnmarshalers(handleUnmarshaler),
	); err != nil {
		return ChangePlan{}, fmt.Errorf("fabric: unmarshal change plan: %w", err)
	}
	return plan, nil
}

// DiffFabricIntent computes a deterministic, idempotent ChangePlan transitioning
// current to desired. Operations are ordered by blast-radius wave (canary leaves,
// rack leaves, full-fabric spines and decommissions) and then by SwitchID.
func DiffFabricIntent(current, desired Intent) ChangePlan {
	curByID := make(map[string]Switch, len(current.Switches))
	for _, sw := range current.Switches {
		curByID[sw.ID] = canonicalizeSwitch(sw)
	}
	desByID := make(map[string]Switch, len(desired.Switches))
	for _, sw := range desired.Switches {
		desByID[sw.ID] = canonicalizeSwitch(sw)
	}

	var ops []SwitchChange
	for id, target := range desByID {
		prev, exists := curByID[id]
		if !exists {
			after := target.Clone()
			ops = append(ops, SwitchChange{
				SwitchID: id,
				Action:   ActionCreate,
				Wave:     classifyWave(target, ActionCreate),
				Summary:  fmt.Sprintf("provision %s switch %s", target.Role, id),
				After:    &after,
			})
			continue
		}
		if !switchesEqual(&prev, &target) {
			before := prev.Clone()
			after := target.Clone()
			ops = append(ops, SwitchChange{
				SwitchID: id,
				Action:   ActionUpdate,
				Wave:     classifyWave(target, ActionUpdate),
				Summary:  fmt.Sprintf("update %s switch %s configuration", target.Role, id),
				Before:   &before,
				After:    &after,
			})
		}
	}

	for id, prev := range curByID {
		if _, stillDesired := desByID[id]; !stillDesired {
			before := prev.Clone()
			ops = append(ops, SwitchChange{
				SwitchID: id,
				Action:   ActionDecommission,
				Wave:     WaveFullFabric,
				Summary:  fmt.Sprintf("decommission %s switch %s", prev.Role, id),
				Before:   &before,
			})
		}
	}

	slices.SortFunc(ops, func(a, b SwitchChange) int {
		if c := cmp.Compare(waveRank(a.Wave), waveRank(b.Wave)); c != 0 {
			return c
		}
		if c := cmp.Compare(actionRank(a.Action), actionRank(b.Action)); c != 0 {
			return c
		}
		return cmp.Compare(a.SwitchID, b.SwitchID)
	})

	return ChangePlan{
		FabricID:     desired.FabricID,
		FromRevision: current.Revision,
		ToRevision:   desired.Revision,
		Operations:   ops,
	}
}

func classifyWave(sw Switch, action ChangeAction) WaveStage {
	if action == ActionDecommission || sw.Role == RoleSpine {
		return WaveFullFabric
	}
	if sw.IsCanary {
		return WaveCanary
	}
	return WaveRack
}

func waveRank(w WaveStage) int {
	switch w {
	case WaveCanary:
		return 0
	case WaveRack:
		return 1
	case WaveFullFabric:
		return 2
	default:
		return 3
	}
}

func actionRank(a ChangeAction) int {
	switch a {
	case ActionCreate:
		return 0
	case ActionUpdate:
		return 1
	case ActionDecommission:
		return 2
	default:
		return 3
	}
}

func canonicalizeSwitch(sw Switch) Switch {
	out := sw.Clone()
	slices.SortFunc(out.UnderlayPrefixes, comparePrefixes)
	slices.SortFunc(out.VLANs, func(a, b VLAN) int {
		return cmp.Compare(a.ID, b.ID)
	})
	slices.SortFunc(out.Ports, func(a, b Port) int {
		return cmp.Compare(a.Name, b.Name)
	})
	slices.SortFunc(out.BGP.Peers, func(a, b BGPPeer) int {
		return a.PeerIP.Compare(b.PeerIP)
	})
	return out
}

func comparePrefixes(a, b netip.Prefix) int {
	if c := a.Addr().Compare(b.Addr()); c != 0 {
		return c
	}
	return cmp.Compare(a.Bits(), b.Bits())
}

func switchesEqual(a, b *Switch) bool {
	return a.ID == b.ID &&
		a.Role == b.Role &&
		a.Site == b.Site &&
		a.Rack == b.Rack &&
		a.IsCanary == b.IsCanary &&
		a.LoopbackIPv4 == b.LoopbackIPv4 &&
		a.LoopbackIPv6 == b.LoopbackIPv6 &&
		a.BGP.LocalASN == b.BGP.LocalASN &&
		a.BGP.RouterID == b.BGP.RouterID &&
		a.QoS == b.QoS &&
		slices.Equal(a.UnderlayPrefixes, b.UnderlayPrefixes) &&
		slices.Equal(a.VLANs, b.VLANs) &&
		slices.Equal(a.Ports, b.Ports) &&
		slices.Equal(a.BGP.Peers, b.BGP.Peers)
}

// HealthMetrics captures post-wave RoCEv2 and BGP telemetry returned by HealthVerifier.
type HealthMetrics struct {
	P99RTTMicros     float64
	PacketDropRatio  float64
	BGPFlapCount     int
	PFCStormDetected bool
}

// Guardrails configures upper-bound SLO thresholds and soak time for each wave.
type Guardrails struct {
	MaxP99RTTMicros    float64
	MaxPacketDropRatio float64
	MaxBGPFlaps        int
	SoakDuration       time.Duration
}

// GuardrailBreachError describes why a rollout wave failed post-apply health gates.
// Callers can extract structured breach fields via errors.AsType[*GuardrailBreachError].
type GuardrailBreachError struct {
	Wave    WaveStage
	Reason  string
	Metrics HealthMetrics
	Cause   error
}

// Error implements the error interface.
func (e *GuardrailBreachError) Error() string {
	if e.Cause != nil {
		return fmt.Sprintf("%s on wave %s: %s: %v", ErrRolloutAborted.Error(), e.Wave, e.Reason, e.Cause)
	}
	return fmt.Sprintf("%s on wave %s: %s", ErrRolloutAborted.Error(), e.Wave, e.Reason)
}

// Unwrap exposes ErrRolloutAborted and any underlying verifier or apply error.
func (e *GuardrailBreachError) Unwrap() []error {
	if e.Cause != nil {
		return []error{ErrRolloutAborted, e.Cause}
	}
	return []error{ErrRolloutAborted}
}

// DeviceApplier applies forward switch changes and restores prior switch snapshots on rollback.
type DeviceApplier interface {
	ApplySwitch(ctx context.Context, op SwitchChange) error
	RestoreSwitch(ctx context.Context, sw Switch, removeCreated bool) error
}

// HealthVerifier evaluates fabric telemetry after a rollout wave completes its soak period.
type HealthVerifier interface {
	VerifyWave(ctx context.Context, fabricID string, wave WaveStage, switchIDs []string) (HealthMetrics, error)
}

// AuditRecord is an immutable event stamped with an RFC 9562 UUIDv7 identifier.
type AuditRecord struct {
	RecordID      uuid.UUID    `json:"record_id"`
	RolloutID     uuid.UUID    `json:"rollout_id"`
	Timestamp     time.Time    `json:"timestamp"`
	FabricID      string       `json:"fabric_id"`
	Wave          WaveStage    `json:"wave"`
	SwitchID      string       `json:"switch_id,omitzero"`
	Outcome       AuditOutcome `json:"outcome"`
	Detail        string       `json:"detail"`
	P99RTTMicros  float64      `json:"p99_rtt_micros,omitzero"`
	PacketDropPct float64      `json:"packet_drop_pct,omitzero"`
}

// RolloutResult summarizes the outcome and immutable audit trail of an Execute call.
type RolloutResult struct {
	RolloutID      uuid.UUID
	CompletedWaves []WaveStage
	RolledBackIDs  []string
	AuditRecords   []AuditRecord
}

// RolloutEngine orchestrates staged Canary -> RackWave -> FullFabric rollouts
// with per-wave structured concurrency, health verification, and reverse rollback.
type RolloutEngine struct {
	applier    DeviceApplier
	verifier   HealthVerifier
	guardrails Guardrails
	logger     *slog.Logger

	mu      sync.Mutex
	history []AuditRecord
}

// NewRolloutEngine constructs a RolloutEngine with the supplied applier, health
// verifier, SLO guardrails, and structured logger. If logger is nil, slog.Default() is used.
func NewRolloutEngine(
	applier DeviceApplier,
	verifier HealthVerifier,
	guardrails Guardrails,
	logger *slog.Logger,
) *RolloutEngine {
	if logger == nil {
		logger = slog.Default()
	}
	return &RolloutEngine{
		applier:    applier,
		verifier:   verifier,
		guardrails: guardrails,
		logger:     logger,
	}
}

// AuditTrail returns a defensive copy of all AuditRecord entries emitted across rollouts.
func (e *RolloutEngine) AuditTrail() []AuditRecord {
	e.mu.Lock()
	defer e.mu.Unlock()
	return slices.Clone(e.history)
}

// Execute runs plan across Canary, RackWave, and FullFabric waves. Switches
// within a single wave are configured concurrently via sync.WaitGroup.Go. If any
// device apply, context deadline, health probe, or SLO guardrail fails, Execute
// rolls back every already-applied switch in reverse order before returning.
func (e *RolloutEngine) Execute(ctx context.Context, plan ChangePlan) (RolloutResult, error) {
	rolloutID := uuid.NewV7()
	if plan.IsEmpty() {
		return RolloutResult{RolloutID: rolloutID}, nil
	}

	var (
		appliedOps     []SwitchChange
		completedWaves []WaveStage
		runRecords     []AuditRecord
	)
	record := func(rec AuditRecord) {
		rec.RecordID = uuid.NewV7()
		rec.RolloutID = rolloutID
		rec.Timestamp = time.Now().UTC()
		rec.FabricID = plan.FabricID
		runRecords = append(runRecords, rec)
		e.mu.Lock()
		e.history = append(e.history, rec)
		e.mu.Unlock()
	}

	orderedWaves := []WaveStage{WaveCanary, WaveRack, WaveFullFabric}
	for _, wave := range orderedWaves {
		waveOps := filterWaveOps(plan.Operations, wave)
		if len(waveOps) == 0 {
			continue
		}

		e.logger.InfoContext(ctx, "starting fabric rollout wave",
			slog.String("fabric_id", plan.FabricID),
			slog.String("rollout_id", rolloutID.String()),
			slog.String("wave", string(wave)),
			slog.Int("switch_count", len(waveOps)),
		)

		type opOutcome struct {
			op  SwitchChange
			err error
		}
		outcomes := make([]opOutcome, len(waveOps))
		var wg sync.WaitGroup
		for i, op := range waveOps {
			wg.Go(func() {
				outcomes[i] = opOutcome{
					op:  op,
					err: e.applier.ApplySwitch(ctx, op),
				}
			})
		}
		wg.Wait()

		var applyErr error
		switchIDs := make([]string, 0, len(waveOps))
		for _, out := range outcomes {
			if out.err != nil {
				record(AuditRecord{
					Wave:     wave,
					SwitchID: out.op.SwitchID,
					Outcome:  OutcomeApplyFailed,
					Detail:   out.err.Error(),
				})
				if applyErr == nil {
					applyErr = out.err
				}
				continue
			}
			appliedOps = append(appliedOps, out.op)
			switchIDs = append(switchIDs, out.op.SwitchID)
			record(AuditRecord{
				Wave:     wave,
				SwitchID: out.op.SwitchID,
				Outcome:  OutcomeApplied,
				Detail:   out.op.Summary,
			})
		}

		if applyErr != nil {
			breach := &GuardrailBreachError{
				Wave:   wave,
				Reason: "device configuration apply failed",
				Cause:  applyErr,
			}
			rolledBack := e.rollbackReverse(ctx, wave, appliedOps, record)
			return RolloutResult{
				RolloutID:      rolloutID,
				CompletedWaves: completedWaves,
				RolledBackIDs:  rolledBack,
				AuditRecords:   slices.Clone(runRecords),
			}, breach
		}

		if err := waitSoak(ctx, e.guardrails.SoakDuration); err != nil {
			breach := &GuardrailBreachError{
				Wave:   wave,
				Reason: "context canceled during post-wave soak",
				Cause:  err,
			}
			rolledBack := e.rollbackReverse(ctx, wave, appliedOps, record)
			return RolloutResult{
				RolloutID:      rolloutID,
				CompletedWaves: completedWaves,
				RolledBackIDs:  rolledBack,
				AuditRecords:   slices.Clone(runRecords),
			}, breach
		}

		metrics, verifyErr := e.verifier.VerifyWave(ctx, plan.FabricID, wave, switchIDs)
		if breach := e.evaluateHealth(wave, metrics, verifyErr); breach != nil {
			e.logger.WarnContext(ctx, "rollout wave failed health gate; initiating reverse rollback",
				slog.String("fabric_id", plan.FabricID),
				slog.String("rollout_id", rolloutID.String()),
				slog.String("wave", string(wave)),
				slog.String("reason", breach.Reason),
				slog.Float64("p99_rtt_micros", metrics.P99RTTMicros),
				slog.Float64("packet_drop_ratio", metrics.PacketDropRatio),
			)
			record(AuditRecord{
				Wave:          wave,
				Outcome:       OutcomeWaveAborted,
				Detail:        breach.Reason,
				P99RTTMicros:  metrics.P99RTTMicros,
				PacketDropPct: metrics.PacketDropRatio * 100.0,
			})
			rolledBack := e.rollbackReverse(ctx, wave, appliedOps, record)
			return RolloutResult{
				RolloutID:      rolloutID,
				CompletedWaves: completedWaves,
				RolledBackIDs:  rolledBack,
				AuditRecords:   slices.Clone(runRecords),
			}, breach
		}

		record(AuditRecord{
			Wave:          wave,
			Outcome:       OutcomeWaveVerified,
			Detail:        fmt.Sprintf("verified %d switches", len(switchIDs)),
			P99RTTMicros:  metrics.P99RTTMicros,
			PacketDropPct: metrics.PacketDropRatio * 100.0,
		})
		completedWaves = append(completedWaves, wave)
		e.logger.InfoContext(ctx, "completed fabric rollout wave",
			slog.String("fabric_id", plan.FabricID),
			slog.String("rollout_id", rolloutID.String()),
			slog.String("wave", string(wave)),
			slog.Float64("p99_rtt_micros", metrics.P99RTTMicros),
		)
	}

	return RolloutResult{
		RolloutID:      rolloutID,
		CompletedWaves: completedWaves,
		AuditRecords:   slices.Clone(runRecords),
	}, nil
}

func (e *RolloutEngine) evaluateHealth(wave WaveStage, m HealthMetrics, verifyErr error) *GuardrailBreachError {
	if verifyErr != nil {
		return &GuardrailBreachError{
			Wave:    wave,
			Reason:  "health verifier probe returned error",
			Metrics: m,
			Cause:   verifyErr,
		}
	}
	if m.PFCStormDetected {
		return &GuardrailBreachError{
			Wave:    wave,
			Reason:  "lossless RoCEv2 PFC pause storm detected",
			Metrics: m,
		}
	}
	if e.guardrails.MaxP99RTTMicros > 0 && m.P99RTTMicros > e.guardrails.MaxP99RTTMicros {
		return &GuardrailBreachError{
			Wave:    wave,
			Reason:  fmt.Sprintf("p99 RTT %.2fus exceeded guardrail %.2fus", m.P99RTTMicros, e.guardrails.MaxP99RTTMicros),
			Metrics: m,
		}
	}
	if e.guardrails.MaxPacketDropRatio > 0 && m.PacketDropRatio > e.guardrails.MaxPacketDropRatio {
		return &GuardrailBreachError{
			Wave:    wave,
			Reason:  fmt.Sprintf("packet drop ratio %.6f exceeded guardrail %.6f", m.PacketDropRatio, e.guardrails.MaxPacketDropRatio),
			Metrics: m,
		}
	}
	if m.BGPFlapCount > e.guardrails.MaxBGPFlaps {
		return &GuardrailBreachError{
			Wave:    wave,
			Reason:  fmt.Sprintf("BGP session flaps %d exceeded guardrail %d", m.BGPFlapCount, e.guardrails.MaxBGPFlaps),
			Metrics: m,
		}
	}
	return nil
}

func (e *RolloutEngine) rollbackReverse(
	ctx context.Context,
	failedWave WaveStage,
	appliedOps []SwitchChange,
	record func(AuditRecord),
) []string {
	rollbackCtx := context.WithoutCancel(ctx)
	rolledBack := make([]string, 0, len(appliedOps))

	for _, op := range slices.Backward(appliedOps) {
		var (
			target        Switch
			removeCreated bool
		)
		if op.Action == ActionCreate && op.After != nil {
			target = *op.After
			removeCreated = true
		} else if op.Before != nil {
			target = *op.Before
		}

		err := e.applier.RestoreSwitch(rollbackCtx, target, removeCreated)
		if err != nil {
			e.logger.ErrorContext(rollbackCtx, "failed to roll back switch",
				slog.String("switch_id", op.SwitchID),
				slog.String("failed_wave", string(failedWave)),
				slog.String("error", err.Error()),
			)
			record(AuditRecord{
				Wave:     failedWave,
				SwitchID: op.SwitchID,
				Outcome:  OutcomeRollbackFailed,
				Detail:   err.Error(),
			})
			continue
		}
		rolledBack = append(rolledBack, op.SwitchID)
		e.logger.InfoContext(rollbackCtx, "rolled back switch configuration",
			slog.String("switch_id", op.SwitchID),
			slog.String("origin_wave", string(op.Wave)),
		)
		record(AuditRecord{
			Wave:     failedWave,
			SwitchID: op.SwitchID,
			Outcome:  OutcomeRolledBack,
			Detail:   fmt.Sprintf("reverted %s change from wave %s", op.Action, op.Wave),
		})
	}
	return rolledBack
}

func filterWaveOps(ops []SwitchChange, wave WaveStage) []SwitchChange {
	var out []SwitchChange
	for _, op := range ops {
		if op.Wave == wave {
			out = append(out, op)
		}
	}
	return out
}

func waitSoak(ctx context.Context, d time.Duration) error {
	if d <= 0 {
		return ctx.Err()
	}
	timer := time.NewTimer(d)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-timer.C:
		return nil
	}
}

// DriftItem describes a single out-of-band configuration discrepancy on a switch.
type DriftItem struct {
	SwitchID string        `json:"switch_id"`
	Category DriftCategory `json:"category"`
	Resource string        `json:"resource"`
	Expected string        `json:"expected"`
	Observed string        `json:"observed"`
}

// DriftReport aggregates all discrepancies discovered between desired and observed state.
type DriftReport struct {
	FabricID string      `json:"fabric_id"`
	Items    []DriftItem `json:"items,omitzero"`
}

// HasDrift reports whether any out-of-band configuration drift was detected.
func (r DriftReport) HasDrift() bool {
	return len(r.Items) > 0
}

// ValidateUnderlayContainment checks in zero heap allocations whether every
// switch loopback and underlay prefix falls within the expected IPv4 or IPv6 fabric supernets.
func ValidateUnderlayContainment(supernetV4, supernetV6 netip.Prefix, sw *Switch) bool {
	if !supernetV4.Contains(sw.LoopbackIPv4) || !supernetV6.Contains(sw.LoopbackIPv6) {
		return false
	}
	for _, pfx := range sw.UnderlayPrefixes {
		if pfx.Addr().Is4() {
			if !supernetV4.Overlaps(pfx) || pfx.Bits() < supernetV4.Bits() {
				return false
			}
		} else {
			if !supernetV6.Overlaps(pfx) || pfx.Bits() < supernetV6.Bits() {
				return false
			}
		}
	}
	return true
}

// DetectDrift reconciles desired and observed fabric state across switches,
// prefixes, VLANs, and ports. When desired and observed switches are aligned and
// free of drift, DetectDrift completes with zero heap allocations.
func DetectDrift(desired, observed Intent) DriftReport {
	var items []DriftItem

	for i := range desired.Switches {
		dsw := &desired.Switches[i]
		osw := findSwitchByID(observed.Switches, dsw.ID)
		if osw == nil {
			items = append(items, DriftItem{
				SwitchID: dsw.ID,
				Category: DriftSwitch,
				Resource: "switch",
				Expected: "present",
				Observed: "missing",
			})
			continue
		}
		items = detectSwitchDrift(items, dsw, osw)
	}

	for i := range observed.Switches {
		osw := &observed.Switches[i]
		if findSwitchByID(desired.Switches, osw.ID) == nil {
			items = append(items, DriftItem{
				SwitchID: osw.ID,
				Category: DriftSwitch,
				Resource: "switch",
				Expected: "absent",
				Observed: "present",
			})
		}
	}

	if len(items) > 1 {
		slices.SortFunc(items, func(a, b DriftItem) int {
			if c := cmp.Compare(a.SwitchID, b.SwitchID); c != 0 {
				return c
			}
			if c := cmp.Compare(a.Category, b.Category); c != 0 {
				return c
			}
			return cmp.Compare(a.Resource, b.Resource)
		})
	}

	return DriftReport{
		FabricID: desired.FabricID,
		Items:    items,
	}
}

func findSwitchByID(switches []Switch, id string) *Switch {
	for i := range switches {
		if switches[i].ID == id {
			return &switches[i]
		}
	}
	return nil
}

func detectSwitchDrift(items []DriftItem, dsw, osw *Switch) []DriftItem {
	if dsw.LoopbackIPv4 != osw.LoopbackIPv4 {
		items = append(items, DriftItem{
			SwitchID: dsw.ID,
			Category: DriftPrefix,
			Resource: "loopback_ipv4",
			Expected: dsw.LoopbackIPv4.String(),
			Observed: osw.LoopbackIPv4.String(),
		})
	}
	if dsw.LoopbackIPv6 != osw.LoopbackIPv6 {
		items = append(items, DriftItem{
			SwitchID: dsw.ID,
			Category: DriftPrefix,
			Resource: "loopback_ipv6",
			Expected: dsw.LoopbackIPv6.String(),
			Observed: osw.LoopbackIPv6.String(),
		})
	}

	for _, pfx := range dsw.UnderlayPrefixes {
		if !slices.Contains(osw.UnderlayPrefixes, pfx) {
			items = append(items, DriftItem{
				SwitchID: dsw.ID,
				Category: DriftPrefix,
				Resource: "underlay_prefix:" + pfx.String(),
				Expected: "advertised",
				Observed: "missing",
			})
		}
	}
	for _, pfx := range osw.UnderlayPrefixes {
		if !slices.Contains(dsw.UnderlayPrefixes, pfx) {
			items = append(items, DriftItem{
				SwitchID: dsw.ID,
				Category: DriftPrefix,
				Resource: "underlay_prefix:" + pfx.String(),
				Expected: "absent",
				Observed: "advertised",
			})
		}
	}

	for i := range dsw.VLANs {
		dv := &dsw.VLANs[i]
		ov := findVLANByID(osw.VLANs, dv.ID)
		if ov == nil {
			items = append(items, DriftItem{
				SwitchID: dsw.ID,
				Category: DriftVLAN,
				Resource: fmt.Sprintf("vlan:%d", dv.ID),
				Expected: dv.Name,
				Observed: "missing",
			})
			continue
		}
		if *dv != *ov {
			items = append(items, DriftItem{
				SwitchID: dsw.ID,
				Category: DriftVLAN,
				Resource: fmt.Sprintf("vlan:%d", dv.ID),
				Expected: formatVLAN(dv),
				Observed: formatVLAN(ov),
			})
		}
	}
	for i := range osw.VLANs {
		ov := &osw.VLANs[i]
		if findVLANByID(dsw.VLANs, ov.ID) == nil {
			items = append(items, DriftItem{
				SwitchID: dsw.ID,
				Category: DriftVLAN,
				Resource: fmt.Sprintf("vlan:%d", ov.ID),
				Expected: "absent",
				Observed: ov.Name,
			})
		}
	}

	for i := range dsw.Ports {
		dp := &dsw.Ports[i]
		op := findPortByName(osw.Ports, dp.Name)
		if op == nil {
			items = append(items, DriftItem{
				SwitchID: dsw.ID,
				Category: DriftPort,
				Resource: "port:" + dp.Name,
				Expected: "present",
				Observed: "missing",
			})
			continue
		}
		if *dp != *op {
			items = append(items, DriftItem{
				SwitchID: dsw.ID,
				Category: DriftPort,
				Resource: "port:" + dp.Name,
				Expected: formatPort(dp),
				Observed: formatPort(op),
			})
		}
	}
	for i := range osw.Ports {
		op := &osw.Ports[i]
		if findPortByName(dsw.Ports, op.Name) == nil {
			items = append(items, DriftItem{
				SwitchID: dsw.ID,
				Category: DriftPort,
				Resource: "port:" + op.Name,
				Expected: "absent",
				Observed: "present",
			})
		}
	}

	return items
}

func findVLANByID(vlans []VLAN, id uint16) *VLAN {
	for i := range vlans {
		if vlans[i].ID == id {
			return &vlans[i]
		}
	}
	return nil
}

func findPortByName(ports []Port, name string) *Port {
	for i := range ports {
		if ports[i].Name == name {
			return &ports[i]
		}
	}
	return nil
}

func formatVLAN(v *VLAN) string {
	return fmt.Sprintf("name=%s,v4=%s,v6=%s", v.Name, v.SubnetIPv4, v.SubnetIPv6)
}

func formatPort(p *Port) string {
	return fmt.Sprintf(
		"up=%t,speed=%dG,mtu=%d,vlan=%d,roce=%t,v4=%s,v6=%s",
		p.AdminUp, p.SpeedGbps, p.MTU, p.AccessVLAN, p.RoCEv2Lossless, p.IPv4Prefix, p.IPv6Prefix,
	)
}
