// Package modernapi demonstrates Go 1.26 through 1.27.4 language and standard
// library capabilities for signed configuration manifests and typed catalogs.
package modernapi

import (
	"crypto/mldsa"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"errors"
	"fmt"
	"io"
	"os"
	"sync"
	"uuid"
)

// ManifestSignatureContext binds ML-DSA-65 signatures to manifest verification.
const ManifestSignatureContext = "mimir-manifest-v1"

// ErrEntryNotFound reports that a requested key is absent from a Catalog.
var ErrEntryNotFound = errors.New("modernapi: catalog entry not found")

// Combinable is a self-referential generic type constraint (Go 1.26+) requiring
// concrete types to combine deterministically with values of their own type.
type Combinable[T Combinable[T]] interface {
	Combine(other T) T
}

// MergeAll reduces a base value with zero or more overlays using the
// self-referential Combinable constraint.
func MergeAll[T Combinable[T]](base T, overlays ...T) T {
	acc := base
	for _, overlay := range overlays {
		acc = acc.Combine(overlay)
	}
	return acc
}

// ResourceQuota describes compute and fabric bandwidth allocations for a
// workload slice and satisfies Combinable[ResourceQuota].
type ResourceQuota struct {
	GPUs          int `json:"gpus"`
	MemoryGiB     int `json:"memoryGiB"`
	BandwidthGbps int `json:"bandwidthGbps"`
}

// Combine sums two ResourceQuota values into a merged allocation.
func (q ResourceQuota) Combine(other ResourceQuota) ResourceQuota {
	return ResourceQuota{
		GPUs:          q.GPUs + other.GPUs,
		MemoryGiB:     q.MemoryGiB + other.MemoryGiB,
		BandwidthGbps: q.BandwidthGbps + other.BandwidthGbps,
	}
}

// ValidationError reports structured input validation failures for manifest
// fields and supports typed extraction via errors.AsType.
type ValidationError struct {
	Field  string
	Reason string
	Err    error
}

// Error formats the validation failure following Google Go error conventions.
func (e *ValidationError) Error() string {
	if e.Err != nil {
		return fmt.Sprintf("modernapi: invalid %s: %s: %v", e.Field, e.Reason, e.Err)
	}
	return fmt.Sprintf("modernapi: invalid %s: %s", e.Field, e.Reason)
}

// Unwrap returns the underlying cause when present.
func (e *ValidationError) Unwrap() error {
	return e.Err
}

// ExtractValidationError extracts a *ValidationError from err's chain using
// Go 1.26+ generic errors.AsType without pre-declaring a target variable.
func ExtractValidationError(err error) (*ValidationError, bool) {
	return errors.AsType[*ValidationError](err)
}

// ArtifactManifest represents a versioned deployment artifact configuration
// serialized with encoding/json/v2 and identified by an RFC 9562 UUID.
type ArtifactManifest struct {
	ID          uuid.UUID         `json:"id"`
	ServiceName string            `json:"serviceName"`
	Version     string            `json:"version"`
	Quota       ResourceQuota     `json:"quota"`
	MaxRetries  *int              `json:"maxRetries,omitzero"`
	TTLSeconds  *int64            `json:"ttlSeconds,omitzero"`
	EnforceFIPS *bool             `json:"enforceFIPS,omitzero"`
	Labels      map[string]string `json:"labels,omitzero"`
}

// NewDefaultManifest constructs an ArtifactManifest stamped with a time-ordered
// UUIDv7 and initializes optional pointer fields inline via Go 1.26+ new(expr).
func NewDefaultManifest(serviceName, version string, quota ResourceQuota) (ArtifactManifest, error) {
	if serviceName == "" {
		return ArtifactManifest{}, &ValidationError{
			Field:  "serviceName",
			Reason: "must not be empty",
		}
	}
	if version == "" {
		return ArtifactManifest{}, &ValidationError{
			Field:  "version",
			Reason: "must not be empty",
		}
	}
	return ArtifactManifest{
		ID:          uuid.NewV7(),
		ServiceName: serviceName,
		Version:     version,
		Quota:       quota,
		MaxRetries:  new(3),
		TTLSeconds:  new(int64(3600)),
		EnforceFIPS: new(true),
	}, nil
}

// ParseManifestUUID parses an RFC 9562 UUID string and rejects the nil UUID
// with a typed *ValidationError.
func ParseManifestUUID(raw string) (uuid.UUID, error) {
	parsed, err := uuid.Parse(raw)
	if err != nil {
		return uuid.Nil(), &ValidationError{
			Field:  "id",
			Reason: "malformed RFC 9562 UUID",
			Err:    err,
		}
	}
	if parsed == uuid.Nil() {
		return uuid.Nil(), &ValidationError{
			Field:  "id",
			Reason: "nil UUID is not permitted",
		}
	}
	return parsed, nil
}

// MarshalManifest encodes m into canonical deterministic JSON using
// encoding/json/v2.
func MarshalManifest(m ArtifactManifest) ([]byte, error) {
	data, err := json.Marshal(
		m,
		json.Deterministic(true),
		json.OmitZeroStructFields(true),
	)
	if err != nil {
		return nil, fmt.Errorf("modernapi: marshal manifest: %v", err)
	}
	return data, nil
}

// UnmarshalManifest decodes JSON bytes into an ArtifactManifest using
// encoding/json/v2 while rejecting unknown object members.
func UnmarshalManifest(data []byte) (ArtifactManifest, error) {
	var m ArtifactManifest
	if err := json.Unmarshal(data, &m, json.RejectUnknownMembers(true)); err != nil {
		return ArtifactManifest{}, &ValidationError{
			Field:  "manifest",
			Reason: "failed strict JSON v2 decode",
			Err:    err,
		}
	}
	if m.ID == uuid.Nil() {
		return ArtifactManifest{}, &ValidationError{
			Field:  "id",
			Reason: "manifest ID must not be nil",
		}
	}
	return m, nil
}

// EncodeManifestStream writes a newline-delimited stream of JSON v2 values
// through a streaming jsontext.Encoder.
func EncodeManifestStream(w io.Writer, manifests []ArtifactManifest) error {
	enc := jsontext.NewEncoder(w)
	for i, m := range manifests {
		if err := json.MarshalEncode(enc, m, json.Deterministic(true)); err != nil {
			return fmt.Errorf("modernapi: encode stream item %d: %v", i, err)
		}
	}
	return nil
}

// DecodeManifestStream reads a sequence of top-level JSON v2 manifests from r
// using a streaming jsontext.Decoder until io.EOF.
func DecodeManifestStream(r io.Reader) ([]ArtifactManifest, error) {
	dec := jsontext.NewDecoder(r)
	var out []ArtifactManifest
	for dec.PeekKind() != 0 {
		var m ArtifactManifest
		if err := json.UnmarshalDecode(dec, &m, json.RejectUnknownMembers(true)); err != nil {
			if errors.Is(err, io.EOF) {
				break
			}
			return nil, &ValidationError{
				Field:  "stream",
				Reason: "invalid streamed manifest",
				Err:    err,
			}
		}
		out = append(out, m)
	}
	return out, nil
}

// ReadTopLevelObjectKeys scans top-level JSON object member names from r via
// jsontext.Decoder without materializing nested values.
func ReadTopLevelObjectKeys(r io.Reader) ([]string, error) {
	dec := jsontext.NewDecoder(r)
	tok, err := dec.ReadToken()
	if err != nil {
		return nil, fmt.Errorf("modernapi: read opening token: %v", err)
	}
	if tok.Kind() != '{' {
		return nil, &ValidationError{
			Field:  "json",
			Reason: "expected top-level JSON object",
		}
	}

	var keys []string
	for dec.PeekKind() != '}' {
		keyTok, err := dec.ReadToken()
		if err != nil {
			return nil, fmt.Errorf("modernapi: read object key: %v", err)
		}
		key := keyTok.String()
		if err := dec.SkipValue(); err != nil {
			return nil, fmt.Errorf("modernapi: skip value for key %q: %v", key, err)
		}
		keys = append(keys, key)
	}
	if _, err := dec.ReadToken(); err != nil {
		return nil, fmt.Errorf("modernapi: read closing token: %v", err)
	}
	return keys, nil
}

// Catalog stores heterogeneous JSON v2 documents in memory and exposes Go 1.27
// generic methods directly on a non-generic struct receiver.
type Catalog struct {
	mu      sync.RWMutex
	entries map[string]jsontext.Value
}

// NewCatalog creates an empty concurrency-safe Catalog.
func NewCatalog() *Catalog {
	return &Catalog{
		entries: make(map[string]jsontext.Value),
	}
}

// Put marshals value using deterministic JSON v2 and stores it under key.
// Put is a Go 1.27 generic method declared on a concrete struct receiver.
func (c *Catalog) Put[T any](key string, value T) error {
	if key == "" {
		return &ValidationError{Field: "key", Reason: "catalog key must not be empty"}
	}
	raw, err := json.Marshal(value, json.Deterministic(true))
	if err != nil {
		return fmt.Errorf("modernapi: marshal catalog key %q: %v", key, err)
	}
	c.mu.Lock()
	c.entries[key] = jsontext.Value(raw)
	c.mu.Unlock()
	return nil
}

// Get decodes the stored JSON v2 payload for key into target type T.
// Get is a Go 1.27 generic method declared on a concrete struct receiver.
func (c *Catalog) Get[T any](key string) (T, error) {
	var zero T
	c.mu.RLock()
	raw, ok := c.entries[key]
	c.mu.RUnlock()
	if !ok {
		return zero, fmt.Errorf("%w: %s", ErrEntryNotFound, key)
	}

	var out T
	if err := json.Unmarshal(raw, &out, json.RejectUnknownMembers(true)); err != nil {
		return zero, &ValidationError{
			Field:  key,
			Reason: "type mismatch during catalog decode",
			Err:    err,
		}
	}
	return out, nil
}

// Transform decodes srcKey as In, applies fn, and stores the result under dstKey.
// Transform demonstrates multi-parameter Go 1.27 generic methods on *Catalog.
func (c *Catalog) Transform[In, Out any](srcKey, dstKey string, fn func(In) (Out, error)) error {
	input, err := c.Get[In](srcKey)
	if err != nil {
		return err
	}
	output, err := fn(input)
	if err != nil {
		return err
	}
	return c.Put(dstKey, output)
}

// SaveManifestToRoot writes a manifest inside rootDir using os.Root so path
// traversal sequences such as "../" or escaping symlinks are kernel-rejected.
func SaveManifestToRoot(rootDir, relPath string, m ArtifactManifest) error {
	data, err := MarshalManifest(m)
	if err != nil {
		return err
	}
	root, err := os.OpenRoot(rootDir)
	if err != nil {
		return fmt.Errorf("modernapi: open root: %w", err)
	}
	defer root.Close()

	if err := root.WriteFile(relPath, data, 0o600); err != nil {
		return &ValidationError{
			Field:  "relPath",
			Reason: "confined root write rejected path",
			Err:    err,
		}
	}
	return nil
}

// LoadManifestFromRoot reads and validates a manifest confined to rootDir via
// os.OpenRoot, preventing directory traversal outside rootDir.
func LoadManifestFromRoot(rootDir, relPath string) (ArtifactManifest, error) {
	root, err := os.OpenRoot(rootDir)
	if err != nil {
		return ArtifactManifest{}, fmt.Errorf("modernapi: open root: %w", err)
	}
	defer root.Close()

	data, err := root.ReadFile(relPath)
	if err != nil {
		return ArtifactManifest{}, &ValidationError{
			Field:  "relPath",
			Reason: "confined root read rejected path",
			Err:    err,
		}
	}
	return UnmarshalManifest(data)
}

// SignedManifest pairs an ArtifactManifest with an ML-DSA-65 post-quantum
// signature and encoded public key.
type SignedManifest struct {
	Manifest  ArtifactManifest `json:"manifest"`
	PublicKey []byte           `json:"publicKey"`
	Signature []byte           `json:"signature"`
}

// GenerateSigningKey generates a fresh FIPS 204 ML-DSA-65 private key.
func GenerateSigningKey() (*mldsa.PrivateKey, error) {
	sk, err := mldsa.GenerateKey(mldsa.MLDSA65())
	if err != nil {
		return nil, fmt.Errorf("modernapi: generate ML-DSA-65 key: %v", err)
	}
	return sk, nil
}

// SignManifest canonicalizes m with deterministic JSON v2 and signs it with sk
// using FIPS 204 ML-DSA-65 and domain separation context ManifestSignatureContext.
func SignManifest(sk *mldsa.PrivateKey, m ArtifactManifest) (SignedManifest, error) {
	if sk == nil {
		return SignedManifest{}, &ValidationError{
			Field:  "privateKey",
			Reason: "signing key must not be nil",
		}
	}
	payload, err := MarshalManifest(m)
	if err != nil {
		return SignedManifest{}, err
	}
	sig, err := sk.Sign(nil, payload, &mldsa.Options{Context: ManifestSignatureContext})
	if err != nil {
		return SignedManifest{}, fmt.Errorf("modernapi: sign manifest: %v", err)
	}
	return SignedManifest{
		Manifest:  m,
		PublicKey: sk.PublicKey().Bytes(),
		Signature: sig,
	}, nil
}

// VerifySignedManifest verifies the embedded ML-DSA-65 post-quantum signature
// against the canonical JSON v2 encoding of sm.Manifest.
func VerifySignedManifest(sm SignedManifest) error {
	pk, err := mldsa.NewPublicKey(mldsa.MLDSA65(), sm.PublicKey)
	if err != nil {
		return &ValidationError{
			Field:  "publicKey",
			Reason: "invalid ML-DSA-65 public key encoding",
			Err:    err,
		}
	}
	payload, err := MarshalManifest(sm.Manifest)
	if err != nil {
		return err
	}
	if err := mldsa.Verify(pk, payload, sm.Signature, &mldsa.Options{Context: ManifestSignatureContext}); err != nil {
		return &ValidationError{
			Field:  "signature",
			Reason: "ML-DSA-65 signature verification failed",
			Err:    err,
		}
	}
	return nil
}
