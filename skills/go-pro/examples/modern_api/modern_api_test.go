package modernapi_test

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"uuid"

	modernapi "example.com/mimir/gopro/modern_api"
)

func assertValidationField(t *testing.T, err error, wantField string) {
	t.Helper()
	if err == nil {
		t.Fatalf("got nil error, want *ValidationError on field %q", wantField)
	}
	valErr, ok := modernapi.ExtractValidationError(err)
	if !ok {
		t.Fatalf("ExtractValidationError(%v) = false, want true", err)
	}
	if got := valErr.Field; got != wantField {
		t.Errorf("ValidationError.Field = %q, want %q", got, wantField)
	}
}

func TestMergeAllSelfReferentialConstraint(t *testing.T) {
	tests := []struct {
		name     string
		base     modernapi.ResourceQuota
		overlays []modernapi.ResourceQuota
		want     modernapi.ResourceQuota
	}{
		{
			name: "no_overlays",
			base: modernapi.ResourceQuota{GPUs: 8, MemoryGiB: 640, BandwidthGbps: 400},
			want: modernapi.ResourceQuota{GPUs: 8, MemoryGiB: 640, BandwidthGbps: 400},
		},
		{
			name: "multiple_overlays",
			base: modernapi.ResourceQuota{GPUs: 8, MemoryGiB: 640, BandwidthGbps: 400},
			overlays: []modernapi.ResourceQuota{
				{GPUs: 8, MemoryGiB: 640, BandwidthGbps: 400},
				{GPUs: 16, MemoryGiB: 1280, BandwidthGbps: 800},
			},
			want: modernapi.ResourceQuota{GPUs: 32, MemoryGiB: 2560, BandwidthGbps: 1600},
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			got := modernapi.MergeAll(tc.base, tc.overlays...)
			if got != tc.want {
				t.Errorf("MergeAll() = %+v, want %+v", got, tc.want)
			}
		})
	}
}

func TestNewDefaultManifestAndUUIDValidation(t *testing.T) {
	manifest, err := modernapi.NewDefaultManifest(
		"fabric-controller",
		"2026.12.1",
		modernapi.ResourceQuota{GPUs: 8, MemoryGiB: 512, BandwidthGbps: 400},
	)
	if err != nil {
		t.Fatalf("NewDefaultManifest() unexpected error: %v", err)
	}
	if manifest.ID == uuid.Nil() {
		t.Fatal("manifest.ID = nil UUID, want generated UUIDv7")
	}
	if manifest.MaxRetries == nil || *manifest.MaxRetries != 3 {
		t.Errorf("manifest.MaxRetries = %v, want 3", manifest.MaxRetries)
	}
	if manifest.TTLSeconds == nil || *manifest.TTLSeconds != 3600 {
		t.Errorf("manifest.TTLSeconds = %v, want 3600", manifest.TTLSeconds)
	}
	if manifest.EnforceFIPS == nil || !*manifest.EnforceFIPS {
		t.Errorf("manifest.EnforceFIPS = %v, want true", manifest.EnforceFIPS)
	}

	validV4 := uuid.NewV4().String()
	uuidTests := []struct {
		name      string
		raw       string
		wantField string
	}{
		{name: "valid_v4", raw: validV4},
		{name: "valid_v7", raw: manifest.ID.String()},
		{name: "malformed", raw: "not-a-uuid", wantField: "id"},
		{name: "nil_uuid_rejected", raw: uuid.Nil().String(), wantField: "id"},
	}

	for _, tc := range uuidTests {
		t.Run(tc.name, func(t *testing.T) {
			got, parseErr := modernapi.ParseManifestUUID(tc.raw)
			if tc.wantField != "" {
				assertValidationField(t, parseErr, tc.wantField)
				return
			}
			if parseErr != nil {
				t.Fatalf("ParseManifestUUID(%q) unexpected error: %v", tc.raw, parseErr)
			}
			if want := tc.raw; got.String() != want {
				t.Errorf("ParseManifestUUID(%q) = %q, want %q", tc.raw, got.String(), want)
			}
		})
	}
}

func TestJSONV2RoundTripAndJSONTextStreaming(t *testing.T) {
	m1, err := modernapi.NewDefaultManifest(
		"nccl-tuner",
		"1.4.0",
		modernapi.ResourceQuota{GPUs: 16, MemoryGiB: 1280, BandwidthGbps: 800},
	)
	if err != nil {
		t.Fatalf("NewDefaultManifest(m1) error: %v", err)
	}
	m1.Labels = map[string]string{"rack": "r01", "tier": "spine"}

	m2, err := modernapi.NewDefaultManifest(
		"bgp-evpn-agent",
		"3.1.2",
		modernapi.ResourceQuota{GPUs: 0, MemoryGiB: 16, BandwidthGbps: 100},
	)
	if err != nil {
		t.Fatalf("NewDefaultManifest(m2) error: %v", err)
	}

	encoded, err := modernapi.MarshalManifest(m1)
	if err != nil {
		t.Fatalf("MarshalManifest() error: %v", err)
	}

	keys, err := modernapi.ReadTopLevelObjectKeys(bytes.NewReader(encoded))
	if err != nil {
		t.Fatalf("ReadTopLevelObjectKeys() error: %v", err)
	}
	wantKeys := []string{"id", "serviceName", "version", "quota", "maxRetries", "ttlSeconds", "enforceFIPS", "labels"}
	if !slices.Equal(keys, wantKeys) {
		t.Errorf("ReadTopLevelObjectKeys() = %v, want %v", keys, wantKeys)
	}

	// Reject unknown fields under strict JSON v2 policy.
	_, err = modernapi.UnmarshalManifest([]byte(`{"id":"` + m1.ID.String() + `","serviceName":"x","version":"1","unknownField":true}`))
	assertValidationField(t, err, "manifest")

	var stream bytes.Buffer
	if err := modernapi.EncodeManifestStream(&stream, []modernapi.ArtifactManifest{m1, m2}); err != nil {
		t.Fatalf("EncodeManifestStream() error: %v", err)
	}
	decoded, err := modernapi.DecodeManifestStream(&stream)
	if err != nil {
		t.Fatalf("DecodeManifestStream() error: %v", err)
	}
	if got, want := len(decoded), 2; got != want {
		t.Fatalf("len(DecodeManifestStream()) = %d, want %d", got, want)
	}
	if got, want := decoded[0].ServiceName, m1.ServiceName; got != want {
		t.Errorf("decoded[0].ServiceName = %q, want %q", got, want)
	}
	if got, want := decoded[1].ID, m2.ID; got != want {
		t.Errorf("decoded[1].ID = %v, want %v", got, want)
	}
}

func TestCatalogGenericMethods(t *testing.T) {
	catalog := modernapi.NewCatalog()

	quota := modernapi.ResourceQuota{GPUs: 8, MemoryGiB: 640, BandwidthGbps: 400}
	if err := catalog.Put("quota/leaf-01", quota); err != nil {
		t.Fatalf("Catalog.Put() unexpected error: %v", err)
	}

	gotQuota, err := catalog.Get[modernapi.ResourceQuota]("quota/leaf-01")
	if err != nil {
		t.Fatalf("Catalog.Get() unexpected error: %v", err)
	}
	if gotQuota != quota {
		t.Errorf("Catalog.Get() = %+v, want %+v", gotQuota, quota)
	}

	err = catalog.Transform("quota/leaf-01", "summary/leaf-01", func(in modernapi.ResourceQuota) (string, error) {
		return strings.Join([]string{"gpus", string(rune('0' + in.GPUs))}, "="), nil
	})
	if err != nil {
		t.Fatalf("Catalog.Transform() unexpected error: %v", err)
	}

	gotSummary, err := catalog.Get[string]("summary/leaf-01")
	if err != nil {
		t.Fatalf("Catalog.Get(summary) unexpected error: %v", err)
	}
	if want := "gpus=8"; gotSummary != want {
		t.Errorf("Catalog.Get(summary) = %q, want %q", gotSummary, want)
	}

	_, err = catalog.Get[int]("missing-key")
	if !errors.Is(err, modernapi.ErrEntryNotFound) {
		t.Errorf("Catalog.Get(missing) error = %v, want errors.Is(_, ErrEntryNotFound)", err)
	}
}

func TestOSRootTraversalConfinement(t *testing.T) {
	baseDir := t.TempDir()
	confinedDir := filepath.Join(baseDir, "manifests")
	if err := os.MkdirAll(confinedDir, 0o755); err != nil {
		t.Fatalf("os.MkdirAll() error: %v", err)
	}

	secretPath := filepath.Join(baseDir, "outside.json")
	if err := os.WriteFile(secretPath, []byte(`{"secret":true}`), 0o600); err != nil {
		t.Fatalf("os.WriteFile() error: %v", err)
	}

	manifest, err := modernapi.NewDefaultManifest(
		"roce-qos-daemon",
		"1.0.0",
		modernapi.ResourceQuota{GPUs: 4, MemoryGiB: 256, BandwidthGbps: 200},
	)
	if err != nil {
		t.Fatalf("NewDefaultManifest() error: %v", err)
	}

	if err := modernapi.SaveManifestToRoot(confinedDir, "active.json", manifest); err != nil {
		t.Fatalf("SaveManifestToRoot(valid) error: %v", err)
	}

	loaded, err := modernapi.LoadManifestFromRoot(confinedDir, "active.json")
	if err != nil {
		t.Fatalf("LoadManifestFromRoot(valid) error: %v", err)
	}
	if got, want := loaded.ID, manifest.ID; got != want {
		t.Errorf("loaded.ID = %v, want %v", got, want)
	}

	traversalPaths := []string{
		"../outside.json",
		"../../etc/passwd",
		"subdir/../../outside.json",
	}
	for _, rel := range traversalPaths {
		t.Run("reject_"+rel, func(t *testing.T) {
			_, loadErr := modernapi.LoadManifestFromRoot(confinedDir, rel)
			assertValidationField(t, loadErr, "relPath")

			saveErr := modernapi.SaveManifestToRoot(confinedDir, rel, manifest)
			assertValidationField(t, saveErr, "relPath")
		})
	}
}

func TestMLDSA65PostQuantumSignAndVerify(t *testing.T) {
	sk, err := modernapi.GenerateSigningKey()
	if err != nil {
		t.Fatalf("GenerateSigningKey() error: %v", err)
	}
	manifest, err := modernapi.NewDefaultManifest(
		"pqc-attestation-agent",
		"2.0.0",
		modernapi.ResourceQuota{GPUs: 8, MemoryGiB: 640, BandwidthGbps: 400},
	)
	if err != nil {
		t.Fatalf("NewDefaultManifest() error: %v", err)
	}

	signed, err := modernapi.SignManifest(sk, manifest)
	if err != nil {
		t.Fatalf("SignManifest() error: %v", err)
	}
	if err := modernapi.VerifySignedManifest(signed); err != nil {
		t.Fatalf("VerifySignedManifest(authentic) error: %v", err)
	}

	// Tampering with the manifest payload must fail ML-DSA-65 verification.
	tampered := signed
	tampered.Manifest.Version = "9.9.9-tampered"
	err = modernapi.VerifySignedManifest(tampered)
	assertValidationField(t, err, "signature")
}

func BenchmarkMarshalManifestJSONV2(b *testing.B) {
	manifest, err := modernapi.NewDefaultManifest(
		"bench-fabric-agent",
		"1.27.4",
		modernapi.ResourceQuota{GPUs: 8, MemoryGiB: 640, BandwidthGbps: 400},
	)
	if err != nil {
		b.Fatalf("NewDefaultManifest() error: %v", err)
	}

	b.ReportAllocs()
	for b.Loop() {
		if _, err := modernapi.MarshalManifest(manifest); err != nil {
			b.Fatalf("MarshalManifest() error: %v", err)
		}
	}
}
