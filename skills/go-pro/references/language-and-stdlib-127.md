# Go 1.26 to 1.27.4 Language and Standard Library Reference

This reference specifies the Go 1.26 through Go 1.27.4 language mechanics and standard library APIs required for modern systems, API, and security-critical Go services. See [SKILL.md](../SKILL.md) for skill routing and [modern_api.go](../examples/modern_api/modern_api.go) for runnable reference code.

## Go 1.26 to 1.27.4 Language Features

### Generic Methods on Concrete Types (Go 1.27)

Go 1.27 lifts the historical restriction prohibiting method-level type parameters on defined concrete types. A method bound to a non-interface defined base type (or a generic base type) may declare its own type parameter list after the method name:

```go
package transform

// Registry stores codec metadata and exposes generic transformation methods.
type Registry struct {
	namespace string
}

// Map transforms a slice of T into U while tagging metrics under r.namespace.
func (r *Registry) Map[T, U any](items []T, fn func(T) U) []U {
	out := make([]U, len(items))
	for i, item := range items {
		out[i] = fn(item)
	}
	return out
}

// List demonstrates combining receiver type parameters [E] with method type parameters [F].
type List[E any] []E

// Apply projects each element of List[E] into a new List[F].
func (l List[E]) Apply[F any](fn func(E) F) List[F] {
	out := make(List[F], len(l))
	for i, v := range l {
		out[i] = fn(v)
	}
	return out
}
```

Compiler rules and architectural constraints:

- **Interface boundary**: Interface method elements (`InterfaceElem`) still cannot declare method-level type parameters; interface methods may only reference type parameters declared on the enclosing `interface` type itself. Design narrow behavioral interfaces at consumer boundaries and keep generic methods on concrete domain types.
- **Alias restriction**: Receiver base types denoted via an alias must not be generic aliases (`type Alias[P any] = Base`) and must not denote an instantiated generic type (`type IntList = List[int]`).
- **Distinct type parameter identifiers**: All non-blank type parameter names across both the receiver specification and the method declaration must be unique.

### Value Allocation with `new(expr)` (Go 1.26+)

Built-in `new` accepts either a type `new(T)` (returning `*T` initialized to its zero value) or a value expression `new(expr)` (allocating a variable of `expr`'s type initialized to `expr` and returning a pointer to it). Untyped constants convert implicitly to their default type (`new(42)` yields `*int`, `new(true)` yields `*bool`), whereas `new(nil)` is rejected at compile time.

Use `new(expr)` to initialize optional pointer fields inline without boilerplate `ptr[T](v T) *T` helpers:

```go
type ProbeConfig struct {
	IntervalMS *int64
	MaxRetries *int
	EnforceTLS *bool
}

cfg := ProbeConfig{
	IntervalMS: new(int64(250)),
	MaxRetries: new(3),
	EnforceTLS: new(true),
}
```

Be explicit with slice and map pointers: `&[]int{}` allocates a pointer to a non-nil empty slice (`len == 0, s != nil`), whereas `new([]int)` allocates a pointer to an uninitialized `nil` slice.

### Self-Referential Generic Type Constraints (Go 1.26+)

Generic types and interfaces may reference themselves inside their own type parameter lists (F-bounded polymorphism). Use self-referential constraints to enforce compile-time value algebra, cloning, or comparison contracts without `any` boxing or runtime type assertions:

```go
// Adder constrains types that combine additively with values of their own exact type.
type Adder[A Adder[A]] interface {
	Add(other A) A
}

// Sum folds non-empty homogeneous values using compile-time dispatch.
func Sum[A Adder[A]](head A, tail ...A) A {
	acc := head
	for _, v := range tail {
		acc = acc.Add(v)
	}
	return acc
}
```

### Struct Literal Promoted Selectors and Assignment Type Inference (Go 1.27)

Go 1.27 removes two recurring friction points in composite construction and generic function wiring:

1. **Promoted field keys in struct literals**: Keyed struct composite literals accept any valid field selector targeting promoted fields of value-embedded structs, not only top-level field names. Embedded traversal must not cross pointer-embedded fields, and a literal cannot simultaneously key both an embedded struct and one of its promoted fields:

   ```go
   type Metadata struct {
   	Tenant string
   	Region string
   }

   type EndpointSpec struct {
   	Metadata
   	Port uint16
   }

   // Direct promoted field initialization without repeating Metadata: Metadata{...}.
   spec := EndpointSpec{Tenant: "gpu-prod", Region: "eu-north1", Port: 443}
   ```

2. **Universal function assignment type inference**: Type inference applies across every assignment context involving generic functions (variable initialization, struct field assignment, map/slice composite literals, function arguments, and `return` statements). Assigning a generic function `func DecodeJSON[T any](raw []byte) (T, error)` to `var decodeCfg func([]byte) (Config, error) = DecodeJSON` automatically infers `DecodeJSON[Config]`.

### Range-Over-Func Iterators (`iter.Seq` and `iter.Seq2`)

Standard library sequence iteration standardizes on `iter.Seq[V any]` (`func(yield func(V) bool)`) and `iter.Seq2[K, V any]` (`func(yield func(K, V) bool)`):

- **Yield discipline**: Every iterator implementation must check `if !yield(v) { return }` on every emission. Calling `yield` again after it returns `false` triggers a runtime panic.
- **Naming convention**: Name primary collection iterators `All() iter.Seq[V]` (or `All() iter.Seq2[K, V]`), reverse iterators `Backward()`, and filtered views after the domain noun (`ActivePeers() iter.Seq[Peer]`).
- **Pull conversion**: Prefer push iteration (`for v := range col.All()`) by default. Use `next, stop := iter.Pull(seq)` (with immediate `defer stop()`) only when lockstep co-iteration across two independent sequences is required.

## JSON v2 and Streaming jsontext

Go 1.27 ships `encoding/json/v2` (semantic marshaling/unmarshaling) and `encoding/json/jsontext` (syntactic streaming tokens and raw values) directly in the standard library with no `GOEXPERIMENT` flag required.

### Default Semantic Changes from Legacy `encoding/json`

`encoding/json/v2` fixes security and interoperability footguns present in v1:

| Behavior | Legacy `encoding/json` (v1) | Standard `encoding/json/v2` | Override Option / Tag |
| :--- | :--- | :--- | :--- |
| Field name matching | Case-insensitive fallback | Strict case-sensitive matching | `json.MatchCaseInsensitiveNames(true)` or `` `json:",case:ignore"` `` |
| Duplicate JSON object keys | Last key silently wins | Rejected with syntactic error | `jsontext.AllowDuplicateNames(true)` |
| Invalid UTF-8 bytes | Silently replaced with `U+FFFD` | Rejected with syntactic error | `jsontext.AllowInvalidUTF8(true)` |
| `nil` Go slice | Encoded as `null` | Encoded as `[]` | `json.FormatNilSliceAsNull(true)` |
| `nil` Go map | Encoded as `null` | Encoded as `{}` | `json.FormatNilMapAsNull(true)` |
| Unknown object members | Ignored by default | Ignored by default | `json.RejectUnknownMembers(true)` |
| `[]byte` and `[N]byte` | `[]byte` Base64, `[N]byte` array | Both RFC 4648 Base64 strings | Custom `MarshalToFunc` if numeric array needed |
| `time.Duration` | Integer nanoseconds | `SemanticError` unless configured | Custom `WithMarshalers` or v1 `FormatDurationAsNano` |

### Core `encoding/json/v2` Functions and Struct Tags

Prefer streaming `io.Reader` / `io.Writer` entry points (`MarshalWrite`, `UnmarshalRead`) on HTTP and RPC paths to reuse internal buffers without intermediate full-payload `[]byte` allocations:

- **Buffer APIs**: `json.Marshal(in any, opts ...json.Options) ([]byte, error)` and `json.Unmarshal(in []byte, out any, opts ...json.Options) error` (pass a non-nil pointer `&val` to `Marshal` as well when avoiding value-copy addressability overhead on large structs).
- **Stream I/O APIs**: `json.MarshalWrite(out io.Writer, in any, opts ...json.Options) error` and `json.UnmarshalRead(in io.Reader, out any, opts ...json.Options) error`.
- **Token stream APIs**: `json.MarshalEncode(out *jsontext.Encoder, in any, opts ...json.Options) error` and `json.UnmarshalDecode(in *jsontext.Decoder, out any, opts ...json.Options) error`.
- **Supported struct tag options**:
  - `omitzero`: Omits the field when equal to its Go zero value or when `IsZero() bool` returns `true` (ideal for `time.Time`, `netip.Addr`, `uuid.UUID`, and nil slices/maps).
  - `omitempty`: Omits the field when its encoded JSON value would be `null`, `""`, `{}`, or `[]`.
  - `string`: Quotes top-level numeric fields as JSON strings (`StringifyNumbers`) to preserve 64-bit integer precision across JavaScript consumers.
  - `case:strict` or `case:ignore`: Controls per-field unmarshal name matching.
  - `embed`: Promotes fields of an embedded struct, or captures all unmatched members into a single embedded fallback field of type `jsontext.Value` or `map[string]T` (must stand alone with no field name).

### Custom Marshaling and `jsontext` Token Streaming

Implement `json.MarshalerTo` (`MarshalJSONTo(*jsontext.Encoder) error`) and `json.UnmarshalerFrom` (`UnmarshalJSONFrom(*jsontext.Decoder) error`) rather than byte-slice `Marshaler`/`Unmarshaler`, or inject type-scoped serializers without polluting domain types via `json.WithMarshalers(json.MarshalToFunc(...))` and `json.WithUnmarshalers(json.UnmarshalFromFunc(...))`:

```go
package manifest

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"io"
	"time"
)

// AuditEvent models a newline-delimited control-plane event.
type AuditEvent struct {
	EventID   string          `json:"event_id"`
	CreatedAt time.Time       `json:"created_at,omitzero"`
	Latency   time.Duration   `json:"latency"`
	Tags      []string        `json:"tags"`
	Extra     jsontext.Value  `json:",embed"`
}

func codecOptions() json.Options {
	durMarshal := json.MarshalToFunc(func(enc *jsontext.Encoder, d time.Duration) error {
		return enc.WriteToken(jsontext.String(d.String()))
	})
	durUnmarshal := json.UnmarshalFromFunc(func(dec *jsontext.Decoder, d *time.Duration) error {
		tok, err := dec.ReadToken()
		if err != nil {
			return err
		}
		parsed, err := time.ParseDuration(tok.String())
		if err != nil {
			return err
		}
		*d = parsed
		return nil
	})
	return json.JoinOptions(
		json.Deterministic(true),
		json.WithMarshalers(durMarshal),
		json.WithUnmarshalers(durUnmarshal),
	)
}

// StreamEvents writes deterministic NDJSON records directly to w.
func StreamEvents(w io.Writer, events []AuditEvent) error {
	opts := codecOptions()
	enc := jsontext.NewEncoder(w, jsontext.Multiline(false))
	for i := range events {
		if err := json.MarshalEncode(enc, &events[i], opts); err != nil {
			return err
		}
	}
	return nil
}
```

Note that `jsontext.Encoder` terminates each top-level value with `\n` automatically, making `NewEncoder` + `MarshalEncode` a zero-framing NDJSON pipeline, while `jsontext.Decoder.PeekKind()`, `ReadToken()`, `ReadValue()`, and `SkipValue()` support single-pass streaming inspection.

## Standard UUID, Errors, and OS Root

### RFC 9562 Standard Library `uuid` Package

Go 1.27 includes top-level package `uuid` implementing RFC 9562 as a comparable 16-byte value array (`type UUID [16]byte`), removing external UUID dependencies for standard identifiers:

- **Generation**:
  - `uuid.NewV7() uuid.UUID`: Preferred for database primary keys, audit logs, and rollout wave IDs; embeds a 48-bit millisecond timestamp in the most significant bits followed by CSPRNG entropy so values sort monotonically via `u.Compare(v)`.
  - `uuid.New() uuid.UUID` and `uuid.NewV4() uuid.UUID`: 122-bit CSPRNG random identifiers when timestamp non-disclosure is required.
  - `uuid.Nil() uuid.UUID` and `uuid.Max() uuid.UUID`: Sentinel all-zero and all-one RFC 9562 constants.
- **Parsing and Zero-Alloc Formatting**:
  - `uuid.Parse(s string) (uuid.UUID, error)` (accepts canonical `8-4-4-4-12`, `{...}`, `urn:uuid:...`, and raw 32-hex forms) and `uuid.MustParse(s string) uuid.UUID` (test/init constants only).
  - Implements `encoding.TextAppender` (`AppendText([]byte) ([]byte, error)`), `encoding.TextMarshaler`, and `encoding.TextUnmarshaler`, integrating directly with `encoding/json/v2` and `log/slog`.

### Generic Error Inspection with `errors.AsType`

Replace pointer-to-variable `errors.As(err, &target)` boilerplate with generic `errors.AsType[E error](err error) (E, bool)`. `AsType` traverses `Unwrap() error` and `Unwrap() []error` trees depth-first, eliminating reflection panics from passing non-pointer or nil targets:

```go
if pathErr, ok := errors.AsType[*os.PathError](
	err,
); ok {
	return fmt.Errorf("artifact %q inaccessible (%v): %w", pathErr.Path, pathErr.Op, err)
}
if semErr, ok := errors.AsType[*json.SemanticError](
	err,
); ok {
	return fmt.Errorf("invalid payload at %s: %v", semErr.JSONPointer, semErr.Err)
}
```

### Traversal-Resistant Filesystem Access with `os.Root`

Never sanitize untrusted relative file paths solely with `filepath.Clean` or `filepath.Join`; symlink races (TOCTOU) still escape parent directories. Confine all tenant, artifact, and config-bundle I/O with `os.OpenRoot(dir string) (*os.Root, error)`:

- **Confinement guarantees**: Every `os.Root` method (`Open`, `OpenFile`, `Create`, `ReadFile`, `WriteFile`, `Stat`, `Lstat`, `Mkdir`, `MkdirAll`, `Remove`, `RemoveAll`, `Rename`, `OpenRoot`, and read-only `r.FS()`) resolves paths strictly beneath the opened directory descriptor, rejecting `..` escapes, absolute paths, and symlinks pointing outside the root.
- **Lifecycle**: Always `defer root.Close()` to release the underlying OS directory descriptor. Remember that `os.Root` confines path resolution, not OS mount namespaces or `/proc` bind mounts inside the root.

### Value Interning (`unique`) and Cache Lifecycle (`weak`)

- **`unique.Make[T comparable](v T) unique.Handle[T]`**: Canonicalizes repeated comparable values (datacenter regions, BGP community strings, metric label sets, `netip.AddrPort` tuples) into a single pointer-sized `Handle[T]`. Equality checks (`h1 == h2`) reduce to single-word pointer comparisons instead of string byte scans, and unreferenced interned entries are reclaimed automatically by the GC. Extract the underlying value via `h.Value()`.
- **`weak.Make[T any](ptr *T) weak.Pointer[T]`**: Holds a non-owning reference whose `Value() *T` returns `nil` once the target becomes unreachable. Pair `weak.Pointer[T]` with `runtime.AddCleanup` (never legacy `runtime.SetFinalizer`) when building memory-bounded in-process caches. Avoid relying on weak reclamation for tiny (`<= 16`-byte) pointer-free allocations, which the allocator may batch into shared spans.

## Post-Quantum Cryptography and FIPS 140

### Lattice Signatures (`crypto/mldsa`) and Key Encapsulation (`crypto/mlkem`)

Go 1.27 provides native FIPS 204 Module-Lattice Digital Signatures (`crypto/mldsa`) and FIPS 203 Module-Lattice Key-Encapsulation (`crypto/mlkem`), alongside hybrid HPKE (`crypto/hpke`), generic HKDF (`crypto/hkdf`), and SHA-3/SHAKE (`crypto/sha3`). Note that in Go 1.26+, `GODEBUG=cryptocustomrand=0` is the default, causing standard crypto signing/keygen routines to ignore custom `io.Reader` entropy sources in favor of the OS CSPRNG.

**ML-DSA signing and verification (`crypto/mldsa`)**:

- Parameter sets: `mldsa.MLDSA44()`, `mldsa.MLDSA65()` (recommended general-purpose security level), and `mldsa.MLDSA87()`.
- Key lifecycle: `mldsa.GenerateKey(mldsa.MLDSA65())` produces `*mldsa.PrivateKey` (`sk.Bytes()` exports the 32-byte `mldsa.PrivateKeySize` seed; reconstruct via `mldsa.NewPrivateKey(params, seed)`). Extract `*mldsa.PublicKey` via `sk.PublicKey()`, serialize with `pk.Bytes()`, and parse with `mldsa.NewPublicKey(params, raw)`.
- Signing and verification: `sig, err := sk.Sign(nil, msg, &mldsa.Options{Context: "netinfra-manifest-v1"})` (or `sk.SignDeterministic(msg, opts)`) and `err := mldsa.Verify(pk, msg, sig, &mldsa.Options{Context: "netinfra-manifest-v1"})`. Domain-separate distinct protocol surfaces with `Options.Context` (up to 255 bytes).

**ML-KEM key establishment (`crypto/mlkem`) and Hybrid HPKE (`crypto/hpke`)**:

- `dk, err := mlkem.GenerateKey768()` (or `GenerateKey1024()`), `ek := dk.EncapsulationKey()`.
- Sender encapsulates a 32-byte (`mlkem.SharedKeySize`) shared secret via `sharedKey, ciphertext := ek.Encapsulate()` (note the return order: `sharedKey` first, `ciphertext` second).
- Recipient recovers the secret via `sharedKey, err := dk.Decapsulate(ciphertext)`.
- For full authenticated public-key encryption, prefer `crypto/hpke` (`hpke.Seal` / `hpke.Open` or streaming `hpke.NewSender` / `hpke.NewRecipient`) with post-quantum hybrid KEMs (`hpke.MLKEM768X25519()`, `hpke.MLKEM768P256()`, `hpke.MLKEM1024P384()`), `hpke.HKDFSHA256()`, and `hpke.AES256GCM()`.
- Derive subkeys using generic `hkdf.Key(sha3.New256, secret, salt, "rollout-mac-v1", 32)` rather than manual HMAC chains.

### FIPS 140-3 Runtime Verification (`crypto/fips140`)

Regulated deployments build against a validated frozen module via `GOFIPS140=v1.26.0` (note that `crypto/mldsa` requires `GOFIPS140=v1.26.0` or later because `v1.0.0` predates ML-DSA and returns an error on key generation, signing, and verification) and enforce runtime compliance via `GODEBUG=fips140=on` or strict `GODEBUG=fips140=only` (which panics or errors on non-approved primitives such as ChaCha20-Poly1305):

- Query operational status at service startup using `fips140.Enabled() bool`, `fips140.Enforced() bool`, and `fips140.Version() string` and log them as structured startup attributes.
- When strict `fips140=only` mode is active and a non-security checksum or legacy telemetry digest requires a non-FIPS primitive, isolate that call inside `fips140.WithoutEnforcement(func() { ... })` with an explicit security review comment, bearing in mind that child goroutines spawned inside `WithoutEnforcement` inherit the exemption.
