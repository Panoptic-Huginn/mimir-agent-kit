package dsa_test

import (
	"cmp"
	"encoding/binary"
	"errors"
	"fmt"
	"slices"
	"testing"

	"example.com/mimir/gopro/dsa_patterns"
)

func assertValidTopoOrder[Node comparable](t *testing.T, order []Node, nodes []Node, edges map[Node][]Node) {
	t.Helper()

	pos := make(map[Node]int, len(order))
	for i, n := range order {
		if _, dup := pos[n]; dup {
			t.Fatalf("duplicate node %v in topological order %v", n, order)
		}
		pos[n] = i
	}

	for _, n := range nodes {
		if _, ok := pos[n]; !ok {
			t.Fatalf("missing node %v from topological order %v", n, order)
		}
	}

	for u, targets := range edges {
		uIdx, ok := pos[u]
		if !ok {
			t.Fatalf("missing source node %v from topological order %v", u, order)
		}
		for _, v := range targets {
			vIdx, ok := pos[v]
			if !ok {
				t.Fatalf("missing target node %v from topological order %v", v, order)
			}
			if uIdx >= vIdx {
				t.Errorf("invalid topological order %v: edge %v (idx %d) -> %v (idx %d)", order, u, uIdx, v, vIdx)
			}
		}
	}
}

func TestMinHeap(t *testing.T) {
	t.Parallel()

	tests := []struct {
		name  string
		input []int
		want  []int
	}{
		{
			name:  "empty",
			input: nil,
			want:  nil,
		},
		{
			name:  "single_element",
			input: []int{42},
			want:  []int{42},
		},
		{
			name:  "duplicates_and_negatives",
			input: []int{7, -3, 0, 7, -10, 4, -3, 2},
			want:  []int{-10, -3, -3, 0, 2, 4, 7, 7},
		},
		{
			name:  "reverse_sorted",
			input: []int{9, 8, 7, 6, 5, 4, 3, 2, 1},
			want:  []int{1, 2, 3, 4, 5, 6, 7, 8, 9},
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()

			h := dsa.NewMinHeapWithCapacity(len(tc.input), cmp.Compare[int])
			if got, ok := h.Peek(); ok || got != 0 {
				t.Fatalf("empty Peek() = (%d, %v), want (0, false)", got, ok)
			}
			if got, ok := h.Pop(); ok || got != 0 {
				t.Fatalf("empty Pop() = (%d, %v), want (0, false)", got, ok)
			}

			for _, v := range tc.input {
				h.Push(v)
			}
			if got, want := h.Len(), len(tc.want); got != want {
				t.Fatalf("Len() = %d, want %d", got, want)
			}

			// Verify Go 1.27 generic method Map[U] leaves the receiver intact.
			mapped := h.Map(func(v int) string {
				return fmt.Sprintf("v=%d", v)
			})
			if got, want := h.Len(), len(tc.want); got != want {
				t.Fatalf("Len() after Map = %d, want %d", got, want)
			}
			var wantMapped []string
			if len(tc.want) > 0 {
				wantMapped = make([]string, len(tc.want))
				for i, v := range tc.want {
					wantMapped[i] = fmt.Sprintf("v=%d", v)
				}
			}
			if !slices.Equal(mapped, wantMapped) {
				t.Errorf("Map() = %v, want %v", mapped, wantMapped)
			}

			if got := h.DrainSorted(); !slices.Equal(got, tc.want) {
				t.Errorf("DrainSorted() = %v, want %v", got, tc.want)
			}

			fromSlice := dsa.NewMinHeapFromSlice(tc.input, cmp.Compare[int])
			if got := fromSlice.DrainSorted(); !slices.Equal(got, tc.want) {
				t.Errorf("NewMinHeapFromSlice().DrainSorted() = %v, want %v", got, tc.want)
			}
		})
	}
}

func TestDisjointSet(t *testing.T) {
	t.Parallel()

	ds := dsa.NewDisjointSet(7)
	if got, want := ds.Len(), 7; got != want {
		t.Fatalf("Len() = %d, want %d", got, want)
	}
	if got, want := ds.Components(), 7; got != want {
		t.Fatalf("Components() = %d, want %d", got, want)
	}

	// Build two chains to exercise union-by-rank and iterative path compression.
	edges := [][2]int{{0, 1}, {1, 2}, {2, 3}, {4, 5}}
	for _, e := range edges {
		if !ds.Union(e[0], e[1]) {
			t.Fatalf("Union(%d, %d) = false, want true", e[0], e[1])
		}
	}
	if ds.Union(0, 3) {
		t.Fatalf("idempotent Union(0, 3) = true, want false")
	}
	if got, want := ds.Components(), 3; got != want {
		t.Errorf("Components() = %d, want %d", got, want)
	}

	connTests := []struct {
		x, y int
		want bool
	}{
		{x: 0, y: 3, want: true},
		{x: 1, y: 2, want: true},
		{x: 4, y: 5, want: true},
		{x: 0, y: 4, want: false},
		{x: 5, y: 6, want: false},
	}
	for _, tc := range connTests {
		if got := ds.Connected(tc.x, tc.y); got != tc.want {
			t.Errorf("Connected(%d, %d) = %v, want %v", tc.x, tc.y, got, tc.want)
		}
	}

	t.Run("out_of_bounds_panics", func(t *testing.T) {
		t.Parallel()
		defer func() {
			rec := recover()
			if rec == nil {
				t.Fatal("Find(-1) did not panic, want ErrOutOfBounds panic")
			}
			err, ok := rec.(error)
			if !ok || !errors.Is(err, dsa.ErrOutOfBounds) {
				t.Fatalf("panic value = %v, want error wrapping ErrOutOfBounds", rec)
			}
		}()
		_ = ds.Find(-1)
	})
}

func TestDijkstra(t *testing.T) {
	t.Parallel()

	adj := map[string][]dsa.Edge[string]{
		"spine0": {
			{To: "leaf0", Weight: 10},
			{To: "leaf1", Weight: 2},
		},
		"leaf1": {
			{To: "leaf0", Weight: 0}, // Zero-weight ECMP shortcut.
			{To: "gpu0", Weight: 5},
		},
		"leaf0": {
			{To: "gpu0", Weight: 4},
		},
		"island": {
			{To: "island2", Weight: 1},
		},
	}

	sp, err := dsa.Dijkstra("spine0", dsa.AdjacencyNeighbors(adj))
	if err != nil {
		t.Fatalf("Dijkstra() unexpected error: %v", err)
	}

	tests := []struct {
		target   string
		wantDist int64
		wantOK   bool
		wantPath []string
	}{
		{
			target:   "spine0",
			wantDist: 0,
			wantOK:   true,
			wantPath: []string{"spine0"},
		},
		{
			target:   "leaf0",
			wantDist: 2,
			wantOK:   true,
			wantPath: []string{"spine0", "leaf1", "leaf0"},
		},
		{
			target:   "gpu0",
			wantDist: 6,
			wantOK:   true,
			wantPath: []string{"spine0", "leaf1", "leaf0", "gpu0"},
		},
		{
			target:   "island",
			wantDist: 0,
			wantOK:   false,
			wantPath: nil,
		},
	}

	for _, tc := range tests {
		t.Run(tc.target, func(t *testing.T) {
			t.Parallel()

			gotDist, gotOK := sp.Distance(tc.target)
			if gotOK != tc.wantOK || gotDist != tc.wantDist {
				t.Errorf("Distance(%q) = (%d, %v), want (%d, %v)", tc.target, gotDist, gotOK, tc.wantDist, tc.wantOK)
			}
			gotPath, pathOK := sp.Path(tc.target)
			if pathOK != tc.wantOK || !slices.Equal(gotPath, tc.wantPath) {
				t.Errorf("Path(%q) = (%v, %v), want (%v, %v)", tc.target, gotPath, pathOK, tc.wantPath, tc.wantOK)
			}
		})
	}

	t.Run("negative_weight_rejected", func(t *testing.T) {
		t.Parallel()
		bad := map[string][]dsa.Edge[string]{
			"a": {{To: "b", Weight: -1}},
		}
		_, err := dsa.Dijkstra("a", dsa.AdjacencyNeighbors(bad))
		if !errors.Is(err, dsa.ErrNegativeWeight) {
			t.Fatalf("Dijkstra() error = %v, want ErrNegativeWeight", err)
		}
	})
}

func TestTopologicalSort(t *testing.T) {
	t.Parallel()

	t.Run("valid_dag_with_isolated_nodes", func(t *testing.T) {
		t.Parallel()
		nodes := []string{"preflight", "canary", "rack-wave", "full-fabric", "isolated-observer"}
		edges := map[string][]string{
			"preflight": {"canary"},
			"canary":    {"rack-wave"},
			"rack-wave": {"full-fabric"},
		}
		got, err := dsa.TopologicalSort(nodes, edges)
		if err != nil {
			t.Fatalf("TopologicalSort() unexpected error: %v", err)
		}
		assertValidTopoOrder(t, got, nodes, edges)
	})

	t.Run("empty_graph", func(t *testing.T) {
		t.Parallel()
		got, err := dsa.TopologicalSort[string](nil, nil)
		if err != nil {
			t.Fatalf("TopologicalSort(nil, nil) unexpected error: %v", err)
		}
		if len(got) != 0 {
			t.Errorf("TopologicalSort(nil, nil) = %v, want empty", got)
		}
	})

	cycleCases := []struct {
		name           string
		nodes          []string
		edges          map[string][]string
		wantUnresolved []string
	}{
		{
			name:  "self_loop",
			nodes: []string{"init", "self"},
			edges: map[string][]string{
				"init": {"self"},
				"self": {"self"},
			},
			wantUnresolved: []string{"self"},
		},
		{
			name:  "three_node_cycle_with_downstream",
			nodes: []string{"root", "a", "b", "c", "tail"},
			edges: map[string][]string{
				"root": {"a"},
				"a":    {"b"},
				"b":    {"c"},
				"c":    {"a", "tail"},
			},
			wantUnresolved: []string{"a", "b", "c", "tail"},
		},
	}

	for _, tc := range cycleCases {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()
			got, err := dsa.TopologicalSort(tc.nodes, tc.edges)
			if got != nil {
				t.Errorf("TopologicalSort() = %v, want nil slice on cycle", got)
			}
			if !errors.Is(err, dsa.ErrCycleDetected) {
				t.Fatalf("errors.Is(%v, ErrCycleDetected) = false, want true", err)
			}
			cycleErr, ok := errors.AsType[*dsa.CycleError[string]](err)
			if !ok {
				t.Fatalf("errors.AsType[*CycleError[string]](%v) = false, want true", err)
			}
			if !slices.Equal(cycleErr.Unresolved, tc.wantUnresolved) {
				t.Errorf("CycleError.Unresolved = %v, want %v", cycleErr.Unresolved, tc.wantUnresolved)
			}
		})
	}
}

func TestRingQueue(t *testing.T) {
	t.Parallel()

	q := dsa.NewRingQueue[*int](4)
	if got, ok := q.Pop(); ok || got != nil {
		t.Fatalf("empty Pop() = (%v, %v), want (nil, false)", got, ok)
	}
	if got, ok := q.Peek(); ok || got != nil {
		t.Fatalf("empty Peek() = (%v, %v), want (nil, false)", got, ok)
	}

	// Push 3 items and pop 2 so head advances before wraparound + dynamic resize.
	for i := range 3 {
		q.Push(new(i))
	}
	for want := range 2 {
		got, ok := q.Pop()
		if !ok || *got != want {
			t.Fatalf("Pop() = (%v, %v), want (%d, true)", got, ok, want)
		}
	}

	// Push 6 more values (2..8 total queued = 7 elements), forcing wraparound and growth.
	for i := 3; i < 9; i++ {
		q.Push(new(i))
	}
	if got, want := q.Len(), 7; got != want {
		t.Fatalf("Len() = %d, want %d", got, want)
	}

	// Test iter.Seq early termination without mutating queue state.
	var prefix []int
	for ptr := range q.All() {
		prefix = append(prefix, *ptr)
		if len(prefix) == 3 {
			break
		}
	}
	if want := []int{2, 3, 4}; !slices.Equal(prefix, want) {
		t.Errorf("All() early-break prefix = %v, want %v", prefix, want)
	}
	if got, want := q.Len(), 7; got != want {
		t.Errorf("Len() after All() = %d, want %d", got, want)
	}

	// Verify steady-state wraparound never grows capacity unboundedly like q = q[1:].
	steadyCap := q.Cap()
	for i := 9; i < 5_000; i++ {
		_, _ = q.Pop()
		q.Push(new(i))
	}
	if got := q.Cap(); got != steadyCap {
		t.Errorf("steady-state Cap() = %d, want constant %d", got, steadyCap)
	}

	// Drain remaining elements and verify exact FIFO sequence.
	var drained []int
	for q.Len() > 0 {
		ptr, ok := q.Pop()
		if !ok {
			t.Fatal("Pop() = false while Len() > 0")
		}
		drained = append(drained, *ptr)
	}
	wantTail := make([]int, 7)
	for i := range 7 {
		wantTail[i] = 5_000 - 7 + i
	}
	if !slices.Equal(drained, wantTail) {
		t.Errorf("drained = %v, want %v", drained, wantTail)
	}
}

func FuzzMinHeapMatchesSlicesSort(f *testing.F) {
	f.Add([]byte{})
	f.Add([]byte{0, 1, 0, 2, 0, 3, 0, 4})
	f.Add([]byte{255, 255, 0, 0, 128, 0, 127, 255, 0, 1, 0, 1})

	f.Fuzz(func(t *testing.T, raw []byte) {
		n := len(raw) / 2
		values := make([]int, n)
		for i := range n {
			v := int16(binary.BigEndian.Uint16(raw[2*i : 2*i+2]))
			values[i] = int(v)
		}

		want := slices.Clone(values)
		slices.Sort(want)

		pushed := dsa.NewMinHeapWithCapacity(len(values), cmp.Compare[int])
		for _, v := range values {
			pushed.Push(v)
		}
		gotPushed := pushed.DrainSorted()
		if len(want) == 0 && len(gotPushed) == 0 {
			return
		}
		if !slices.Equal(gotPushed, want) {
			t.Fatalf("Push+DrainSorted = %v, want %v", gotPushed, want)
		}

		heapified := dsa.NewMinHeapFromSlice(values, cmp.Compare[int])
		if gotHeapified := heapified.DrainSorted(); !slices.Equal(gotHeapified, want) {
			t.Fatalf("NewMinHeapFromSlice+DrainSorted = %v, want %v", gotHeapified, want)
		}
	})
}

func BenchmarkMinHeapPushPop(b *testing.B) {
	b.ReportAllocs()
	h := dsa.NewMinHeapWithCapacity(64, cmp.Compare[int])
	for i := range 32 {
		h.Push(i * 3)
	}
	val := 17
	for b.Loop() {
		h.Push(val)
		out, _ := h.Pop()
		val = (out + 29) & 1023
	}
}

func BenchmarkRingQueueSteadyState(b *testing.B) {
	b.ReportAllocs()
	q := dsa.NewRingQueue[int](64)
	for i := range 32 {
		q.Push(i)
	}
	v := 0
	for b.Loop() {
		q.Push(v)
		out, _ := q.Pop()
		v = out + 1
	}
}

func BenchmarkDijkstra(b *testing.B) {
	b.ReportAllocs()
	adj := map[int][]dsa.Edge[int]{
		0: {{To: 1, Weight: 4}, {To: 2, Weight: 1}},
		1: {{To: 3, Weight: 1}, {To: 4, Weight: 7}},
		2: {{To: 1, Weight: 2}, {To: 3, Weight: 5}},
		3: {{To: 4, Weight: 3}, {To: 5, Weight: 2}},
		4: {{To: 5, Weight: 1}},
	}
	neighbors := dsa.AdjacencyNeighbors(adj)
	for b.Loop() {
		sp, err := dsa.Dijkstra(0, neighbors)
		if err != nil {
			b.Fatal(err)
		}
		if d, ok := sp.Distance(5); !ok || d != 6 {
			b.Fatalf("Distance(5) = (%d, %v), want (6, true)", d, ok)
		}
	}
}
