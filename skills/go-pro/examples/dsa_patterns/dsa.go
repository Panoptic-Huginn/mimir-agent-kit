// Package dsa provides generic data structures and graph algorithms written in
// idiomatic Go 1.27.4 without interface boxing or backing-slice retention leaks.
package dsa

import (
	"cmp"
	"errors"
	"fmt"
	"iter"
	"slices"
)

// ErrCycleDetected reports that a directed graph contains at least one cycle.
var ErrCycleDetected = errors.New("dsa: cycle detected in directed graph")

// ErrNegativeWeight reports that Dijkstra encountered an edge with a negative weight.
var ErrNegativeWeight = errors.New("dsa: negative edge weight is not permitted")

// ErrOutOfBounds reports an element index outside the DisjointSet domain.
var ErrOutOfBounds = errors.New("dsa: element index out of bounds")

// MinHeap is a generic binary min-heap parameterized by a custom comparison
// function. Unlike container/heap, MinHeap stores values contiguously in a typed
// slice and avoids any interface-boxing allocations on Push and Pop.
type MinHeap[T any] struct {
	items []T
	cmp   func(a, b T) int
}

// NewMinHeap returns an empty MinHeap ordered by cmpFn, which must follow the
// cmp.Compare contract (negative when a < b, zero when equal, positive when a > b).
// It panics if cmpFn is nil.
func NewMinHeap[T any](cmpFn func(a, b T) int) *MinHeap[T] {
	if cmpFn == nil {
		panic("dsa: nil MinHeap comparison function")
	}
	return &MinHeap[T]{cmp: cmpFn}
}

// NewMinHeapWithCapacity returns an empty MinHeap with preallocated backing
// capacity for at least capacity elements. It panics if cmpFn is nil.
func NewMinHeapWithCapacity[T any](capacity int, cmpFn func(a, b T) int) *MinHeap[T] {
	if cmpFn == nil {
		panic("dsa: nil MinHeap comparison function")
	}
	var items []T
	if capacity > 0 {
		items = make([]T, 0, capacity)
	}
	return &MinHeap[T]{
		items: items,
		cmp:   cmpFn,
	}
}

// NewMinHeapFromSlice constructs a MinHeap from a cloned copy of items in O(n)
// comparisons using Floyd bottom-up heapification. It panics if cmpFn is nil.
func NewMinHeapFromSlice[T any](items []T, cmpFn func(a, b T) int) *MinHeap[T] {
	if cmpFn == nil {
		panic("dsa: nil MinHeap comparison function")
	}
	h := &MinHeap[T]{
		items: slices.Clone(items),
		cmp:   cmpFn,
	}
	for i := len(h.items)/2 - 1; i >= 0; i-- {
		h.siftDown(i)
	}
	return h
}

// Len returns the number of elements currently stored in the heap.
func (h *MinHeap[T]) Len() int {
	return len(h.items)
}

// Peek returns the minimum element without removing it, or the zero value of T
// and false when the heap is empty.
func (h *MinHeap[T]) Peek() (T, bool) {
	if len(h.items) == 0 {
		var zero T
		return zero, false
	}
	return h.items[0], true
}

// Push inserts v into the heap while preserving the heap invariant in O(log n) time.
func (h *MinHeap[T]) Push(v T) {
	h.items = append(h.items, v)
	h.siftUp(len(h.items) - 1)
}

// Pop removes and returns the minimum element in O(log n) time, or the zero
// value of T and false when the heap is empty. Vacated slice slots are zeroed
// immediately so pointer-bearing values can be reclaimed by the garbage collector.
func (h *MinHeap[T]) Pop() (T, bool) {
	n := len(h.items)
	if n == 0 {
		var zero T
		return zero, false
	}
	minVal := h.items[0]
	last := n - 1
	h.items[0] = h.items[last]
	var zero T
	h.items[last] = zero
	h.items = h.items[:last]
	if last > 0 {
		h.siftDown(0)
	}
	return minVal, true
}

// DrainSorted removes all elements from the heap in non-decreasing order and
// returns them as a newly allocated slice.
func (h *MinHeap[T]) DrainSorted() []T {
	if len(h.items) == 0 {
		return nil
	}
	out := make([]T, 0, len(h.items))
	for h.Len() > 0 {
		v, _ := h.Pop()
		out = append(out, v)
	}
	return out
}

// Map projects every element of the heap in non-decreasing order through fn
// without mutating the receiver. It uses a Go 1.27 generic method type parameter
// so callers can transform heap contents into a distinct output type U directly.
func (h *MinHeap[T]) Map[U any](fn func(T) U) []U {
	if len(h.items) == 0 {
		return nil
	}
	clone := &MinHeap[T]{
		items: slices.Clone(h.items),
		cmp:   h.cmp,
	}
	out := make([]U, 0, len(clone.items))
	for clone.Len() > 0 {
		v, _ := clone.Pop()
		out = append(out, fn(v))
	}
	return out
}

func (h *MinHeap[T]) siftUp(idx int) {
	for idx > 0 {
		parent := (idx - 1) / 2
		if h.cmp(h.items[idx], h.items[parent]) >= 0 {
			break
		}
		h.items[idx], h.items[parent] = h.items[parent], h.items[idx]
		idx = parent
	}
}

func (h *MinHeap[T]) siftDown(idx int) {
	n := len(h.items)
	for {
		left := 2*idx + 1
		if left >= n {
			break
		}
		smallest := left
		if right := left + 1; right < n && h.cmp(h.items[right], h.items[left]) < 0 {
			smallest = right
		}
		if h.cmp(h.items[idx], h.items[smallest]) <= 0 {
			break
		}
		h.items[idx], h.items[smallest] = h.items[smallest], h.items[idx]
		idx = smallest
	}
}

// DisjointSet maintains a partition of [0, n) into disjoint sets using iterative
// two-pass path compression and union by rank.
type DisjointSet struct {
	parent     []int
	rank       []uint8
	components int
}

// NewDisjointSet creates a DisjointSet with n singleton components [0, n).
// Negative values of n are clamped to 0.
func NewDisjointSet(n int) *DisjointSet {
	n = max(n, 0)
	parent := make([]int, n)
	for i := range n {
		parent[i] = i
	}
	return &DisjointSet{
		parent:     parent,
		rank:       make([]uint8, n),
		components: n,
	}
}

// Len returns the number of elements managed by the DisjointSet.
func (ds *DisjointSet) Len() int {
	return len(ds.parent)
}

// Components returns the current number of disjoint connected components.
func (ds *DisjointSet) Components() int {
	return ds.components
}

// Find returns the canonical representative for element x and compresses the
// search path iteratively. It panics with ErrOutOfBounds if x is outside [0, Len()).
func (ds *DisjointSet) Find(x int) int {
	ds.mustCheckBounds(x)
	root := x
	for ds.parent[root] != root {
		root = ds.parent[root]
	}
	for x != root {
		next := ds.parent[x]
		ds.parent[x] = root
		x = next
	}
	return root
}

// Union merges the sets containing x and y using union by rank. It returns true
// when two distinct components were merged, or false if x and y were already
// connected. It panics with ErrOutOfBounds if x or y is outside [0, Len()).
func (ds *DisjointSet) Union(x, y int) bool {
	rx := ds.Find(x)
	ry := ds.Find(y)
	if rx == ry {
		return false
	}
	if ds.rank[rx] < ds.rank[ry] {
		rx, ry = ry, rx
	}
	ds.parent[ry] = rx
	if ds.rank[rx] == ds.rank[ry] {
		ds.rank[rx]++
	}
	ds.components--
	return true
}

// Connected reports whether x and y belong to the same connected component.
// It panics with ErrOutOfBounds if x or y is outside [0, Len()).
func (ds *DisjointSet) Connected(x, y int) bool {
	return ds.Find(x) == ds.Find(y)
}

func (ds *DisjointSet) mustCheckBounds(x int) {
	if x < 0 || x >= len(ds.parent) {
		panic(fmt.Errorf("%w: index %d for size %d", ErrOutOfBounds, x, len(ds.parent)))
	}
}

// Edge represents a directed, non-negative weighted edge to a target node.
type Edge[Node comparable] struct {
	To     Node
	Weight int64
}

// AdjacencyNeighbors adapts a slice-backed adjacency map into an iter.Seq2
// neighbor function suitable for Dijkstra.
func AdjacencyNeighbors[Node comparable](adj map[Node][]Edge[Node]) func(Node) iter.Seq2[Node, int64] {
	return func(u Node) iter.Seq2[Node, int64] {
		return func(yield func(Node, int64) bool) {
			for _, edge := range adj[u] {
				if !yield(edge.To, edge.Weight) {
					return
				}
			}
		}
	}
}

// ShortestPaths holds single-source shortest distances and predecessor links
// computed by Dijkstra.
type ShortestPaths[Node comparable] struct {
	Source Node
	Dist   map[Node]int64
	Prev   map[Node]Node
}

// Distance returns the minimum path weight from Source to target, or (0, false)
// when target is unreachable.
func (sp ShortestPaths[Node]) Distance(target Node) (int64, bool) {
	d, ok := sp.Dist[target]
	return d, ok
}

// Path reconstructs a minimum-weight node sequence from Source to target.
// It returns (nil, false) when target is unreachable from Source.
func (sp ShortestPaths[Node]) Path(target Node) ([]Node, bool) {
	if _, ok := sp.Dist[target]; !ok {
		return nil, false
	}
	var path []Node
	for cur := target; ; {
		path = append(path, cur)
		if cur == sp.Source {
			break
		}
		prev, ok := sp.Prev[cur]
		if !ok {
			return nil, false
		}
		cur = prev
	}
	slices.Reverse(path)
	return path, true
}

type dijkstraEntry[Node comparable] struct {
	node Node
	dist int64
}

// Dijkstra computes single-source shortest paths from source over a weighted
// directed graph exposed via neighbors. It returns ErrNegativeWeight if any
// traversed edge has a weight less than zero.
func Dijkstra[Node comparable](
	source Node,
	neighbors func(Node) iter.Seq2[Node, int64],
) (ShortestPaths[Node], error) {
	dist := map[Node]int64{source: 0}
	prev := make(map[Node]Node)
	pq := NewMinHeap(func(a, b dijkstraEntry[Node]) int {
		return cmp.Compare(a.dist, b.dist)
	})
	pq.Push(dijkstraEntry[Node]{node: source, dist: 0})

	for pq.Len() > 0 {
		cur, _ := pq.Pop()
		if best, ok := dist[cur.node]; ok && cur.dist > best {
			continue
		}
		if neighbors == nil {
			continue
		}
		var negErr error
		neighbors(cur.node)(func(next Node, weight int64) bool {
			if weight < 0 {
				negErr = fmt.Errorf("%w: %v -> %v has weight %d", ErrNegativeWeight, cur.node, next, weight)
				return false
			}
			cand := cur.dist + weight
			if prevBest, seen := dist[next]; !seen || cand < prevBest {
				dist[next] = cand
				prev[next] = cur.node
				pq.Push(dijkstraEntry[Node]{node: next, dist: cand})
			}
			return true
		})
		if negErr != nil {
			return ShortestPaths[Node]{}, negErr
		}
	}

	return ShortestPaths[Node]{
		Source: source,
		Dist:   dist,
		Prev:   prev,
	}, nil
}

// CycleError reports the subset of nodes whose in-degrees never reached zero
// during Kahn topological sorting because they belong to or depend on a cycle.
// Callers can inspect it via errors.AsType[*CycleError[Node]] or errors.Is with
// ErrCycleDetected.
type CycleError[Node comparable] struct {
	Unresolved []Node
}

// Error implements the error interface.
func (e *CycleError[Node]) Error() string {
	return fmt.Sprintf("%s: %d unresolved nodes", ErrCycleDetected.Error(), len(e.Unresolved))
}

// Unwrap exposes ErrCycleDetected for errors.Is compatibility.
func (e *CycleError[Node]) Unwrap() error {
	return ErrCycleDetected
}

// TopologicalSort orders a directed graph using Kahn's BFS in-degree algorithm
// backed by RingQueue. Every node listed in nodes or referenced in edges is
// included exactly once. If a cycle exists, it returns nil and a *CycleError[Node]
// wrapping ErrCycleDetected.
func TopologicalSort[Node comparable](nodes []Node, edges map[Node][]Node) ([]Node, error) {
	inDegree := make(map[Node]int, len(nodes)+len(edges))
	var orderedNodes []Node
	register := func(n Node) {
		if _, exists := inDegree[n]; !exists {
			inDegree[n] = 0
			orderedNodes = append(orderedNodes, n)
		}
	}

	for _, n := range nodes {
		register(n)
	}
	for u, targets := range edges {
		register(u)
		for _, v := range targets {
			register(v)
		}
	}

	for _, u := range orderedNodes {
		for _, v := range edges[u] {
			inDegree[v]++
		}
	}

	ready := NewRingQueue[Node](len(orderedNodes))
	for _, n := range orderedNodes {
		if inDegree[n] == 0 {
			ready.Push(n)
		}
	}

	result := make([]Node, 0, len(orderedNodes))
	for ready.Len() > 0 {
		u, _ := ready.Pop()
		result = append(result, u)
		for _, v := range edges[u] {
			inDegree[v]--
			if inDegree[v] == 0 {
				ready.Push(v)
			}
		}
	}

	if len(result) != len(orderedNodes) {
		unresolved := make([]Node, 0, len(orderedNodes)-len(result))
		for _, n := range orderedNodes {
			if inDegree[n] > 0 {
				unresolved = append(unresolved, n)
			}
		}
		return nil, &CycleError[Node]{Unresolved: unresolved}
	}
	return result, nil
}

// RingQueue is a bounded-growth circular FIFO queue backed by a power-of-two
// slice. Unlike naive q = q[1:] slice queues, RingQueue reuses vacated prefix
// capacity in O(1) amortized time and zeroes popped slots immediately so
// references are never pinned in unreachable backing memory.
type RingQueue[T any] struct {
	buf   []T
	head  int
	tail  int
	count int
}

// NewRingQueue returns an empty RingQueue with backing capacity rounded up to a
// power of two at least as large as initialCap when initialCap > 0.
func NewRingQueue[T any](initialCap int) *RingQueue[T] {
	q := &RingQueue[T]{}
	if initialCap > 0 {
		q.buf = make([]T, nextPow2(initialCap))
	}
	return q
}

// Len returns the number of elements currently queued.
func (q *RingQueue[T]) Len() int {
	return q.count
}

// Cap returns the capacity of the underlying circular buffer.
func (q *RingQueue[T]) Cap() int {
	return len(q.buf)
}

// Push appends v to the back of the queue, doubling the circular buffer when full.
func (q *RingQueue[T]) Push(v T) {
	if q.count == len(q.buf) {
		q.grow()
	}
	q.buf[q.tail] = v
	q.tail = (q.tail + 1) & (len(q.buf) - 1)
	q.count++
}

// Pop removes and returns the front element of the queue, or the zero value of
// T and false when empty. The vacated buffer slot is overwritten with the zero
// value of T to prevent memory-retention leaks.
func (q *RingQueue[T]) Pop() (T, bool) {
	if q.count == 0 {
		var zero T
		return zero, false
	}
	v := q.buf[q.head]
	var zero T
	q.buf[q.head] = zero
	q.head = (q.head + 1) & (len(q.buf) - 1)
	q.count--
	return v, true
}

// Peek returns the front element without removing it, or the zero value of T
// and false when empty.
func (q *RingQueue[T]) Peek() (T, bool) {
	if q.count == 0 {
		var zero T
		return zero, false
	}
	return q.buf[q.head], true
}

// All returns a reusable FIFO iterator from front to back without mutating the queue.
func (q *RingQueue[T]) All() iter.Seq[T] {
	return func(yield func(T) bool) {
		if q.count == 0 {
			return
		}
		mask := len(q.buf) - 1
		for i := range q.count {
			idx := (q.head + i) & mask
			if !yield(q.buf[idx]) {
				return
			}
		}
	}
}

func (q *RingQueue[T]) grow() {
	newCap := max(4, len(q.buf)*2)
	next := make([]T, newCap)
	if q.count > 0 {
		mask := len(q.buf) - 1
		for i := range q.count {
			next[i] = q.buf[(q.head+i)&mask]
		}
	}
	q.buf = next
	q.head = 0
	q.tail = q.count
}

func nextPow2(n int) int {
	p := 4
	for p < n {
		p <<= 1
	}
	return p
}
