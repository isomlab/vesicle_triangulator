# Copyright (c) 2026 Daniel G. Isom
# Released under the MIT License; see LICENSE at the repository root.
zero = 1e-12

from vesicle_triangulator._vendor.compGeometry import geom_tol, Vertex, Edge, Triangle, gp2D, gp3D, planeCoefficients3D, distance
import vesicle_triangulator._vendor.compGeometry as cg
from collections import deque
import math

class triangulation2D:
	"""
	2D triangulation derived from the lower faces of a 3D convex hull.

	- Initializes from lower-hull edges.
	- Tracks active lower-hull (bottom) triangles.
	- Classifies edges as bottom / visible / surface.
	- Supports circumradius-based trimming with pinch-aware rollback.
	"""

	def __init__(self, bottom_edges, convex_hull):
		"""
		bottom_edges : dict
			key -> Edge, each Edge is a lower-hull edge (e.bottom == True).

		convex_hull : convexHull3D
			The convex hull instance that produced these edges.
		"""
		self.convex_hull = convex_hull

		# All bottom edges of the lower hull
		self.triangulation = bottom_edges              # dict[key] -> Edge
		self.triangulation_work = dict(bottom_edges)   # mutable working copy

		# Initialize edge flags: bottom / visible / surface
		for e in self.triangulation_work.values():
			e.bottom = True      # in 2D triangulation
			e.visible = True     # currently active
			e.surface = False    # will be computed

		self.all_edges = {}
		self.edges_same_labels = {}
		self.edges_different_labels = {}

		self.minArea = self.convex_hull.minArea

		# Deduplicate triangle objects so edges share the same instances
		self._deduplicate_triangles()

	# ------------------------------------------------------------------
	# Deduplicate triangle objects so edges share the same instances
	# ------------------------------------------------------------------
	def _deduplicate_triangles(self):
		tri_by_key = {}
		for e in self.triangulation_work.values():
			for side in ("lf", "rf"):
				tri = getattr(e, side)
				if tri is None:
					continue
				key = tuple(sorted((tri.v1.id, tri.v2.id, tri.v3.id)))
				if key in tri_by_key:
					canon = tri_by_key[key]
					setattr(e, side, canon)
				else:
					tri_by_key[key] = tri

	def debug_triangle_sharing(self):
		tris_by_id = {}
		for e in self.triangulation_work.values():
			for tri in (e.lf, e.rf):
				if tri is None:
					continue
				entry = tris_by_id.setdefault(tri.id, set())
				entry.add(id(tri))
		for tri_id, obj_ids in tris_by_id.items():
			if len(obj_ids) > 1:
				print("WARNING: triangle id", tri_id, "has multiple objects:", obj_ids)

	# ------------------------------------------------------------------
	# Collect all visible edges
	# ------------------------------------------------------------------
	def get_all_edges(self, d_cutoff=None):
		"""
		Populate self.all_edges with all currently visible edges.

		d_cutoff (optional):
			If provided and truthy, only keep edges with length <= d_cutoff.
		"""
		self.all_edges, return_edges = {}, {}
		for e in self.triangulation_work.values():
			if not getattr(e, "visible", True):
				continue
			self.all_edges[e.id] = e
			if d_cutoff and e.length() > d_cutoff:
				print(e.length(), d_cutoff)
				continue
			return_edges[e.id] = e
		return return_edges

	def get_all_edges(self, d_cutoff=None):
		"""
		Populate self.all_edges with all bottom edges, optionally
		filtered by a maximum Euclidean length in 2D (x,y).
		"""
		self.all_edges, return_edges = {}, {}
		for e in self.triangulation_work.values():
			if not getattr(e, "visible", True):
				continue
			self.all_edges[e.id] = e
			if d_cutoff:
				x1, y1 = e.origin_vertex.x, e.origin_vertex.y
				x2, y2 = e.destination_vertex.x, e.destination_vertex.y
				d = math.hypot(x1 - x2, y1 - y2)
				if d < d_cutoff:
					return_edges[e.id] = e
		return return_edges

	def get_all_edges_clustered(self, d_cutoff=None, min_cluster_size=1):
		"""
		Return visible triangulation edges as {edge_id: edge}, optionally
		filtered by a maximum Euclidean length in 2D (x,y), then reduced
		to only those connected edge clusters having at least
		min_cluster_size edges.

		This method does not modify any class variables.
		"""
		candidate_edges = {}

		for e in self.triangulation_work.values():
			if not getattr(e, "visible", True):
				continue

			if d_cutoff is not None:
				x1, y1 = e.origin_vertex.x, e.origin_vertex.y
				x2, y2 = e.destination_vertex.x, e.destination_vertex.y
				d = math.hypot(x1 - x2, y1 - y2)
				if d >= d_cutoff:
					continue

			candidate_edges[e.id] = e

		if min_cluster_size is None or min_cluster_size <= 1:
			return candidate_edges

		edges_by_vertex = {}
		for e in candidate_edges.values():
			edges_by_vertex.setdefault(e.origin_vertex.id, []).append(e)
			edges_by_vertex.setdefault(e.destination_vertex.id, []).append(e)

		neighbors = {e.id:set() for e in candidate_edges.values()}
		for vertex_id, edges_at_vertex in edges_by_vertex.items():
			n_edges = len(edges_at_vertex)
			for i in range(n_edges):
				e_i = edges_at_vertex[i]
				for j in range(i + 1, n_edges):
					e_j = edges_at_vertex[j]
					neighbors[e_i.id].add(e_j.id)
					neighbors[e_j.id].add(e_i.id)

		visited = set()
		return_edges = {}

		for edge_id in candidate_edges:
			if edge_id in visited:
				continue

			component_edge_ids = []
			stack = [edge_id]
			visited.add(edge_id)

			while stack:
				current_edge_id = stack.pop()
				component_edge_ids.append(current_edge_id)

				for neighbor_edge_id in neighbors[current_edge_id]:
					if neighbor_edge_id not in visited:
						visited.add(neighbor_edge_id)
						stack.append(neighbor_edge_id)

			if len(component_edge_ids) >= min_cluster_size:
				for component_edge_id in component_edge_ids:
					return_edges[component_edge_id] = candidate_edges[component_edge_id]

		return return_edges

	def get_visible_edges(self):
		self.visible_edges = get_all_edges()
		return self.visible_edges

	def get_surface_edges(self):
		"""
		Populate self.all_edges with all currently surface edges.
		"""
		self.find_surface_edges()
		self.surface_edges = {}
		for e in self.triangulation_work.values():
			if not getattr(e, "surface", True):
				continue
			self.surface_edges[e.id] = e
		return self.surface_edges

	# ------------------------------------------------------------------
	# Find exposed edges
	# ------------------------------------------------------------------
	def find_surface_edges(self):
		"""
		Set e.surface = True for edges with exactly one visible triangle.
		If neither side is visible, mark edge as not visible.
		"""
		for e in self.triangulation_work.values():
			lf = e.lf
			rf = e.rf

			lf_vis = getattr(lf, "visible", False) if lf is not None else False
			rf_vis = getattr(rf, "visible", False) if rf is not None else False

			if lf_vis != rf_vis:
				e.surface = True
				e.visible = True
			elif not lf_vis and not rf_vis:
				e.visible = False
				e.surface = False
			else:
				# both sides visible: interior edge
				e.surface = False
				e.visible = True

	# ------------------------------------------------------------------
	# Circumcircles for surface edges
	# ------------------------------------------------------------------
	def get_surface_edge_circles(self):
		"""
		For each edge with e.surface == True, find the single visible
		incident triangle and compute its circumcircle in 2D.

		Returns
		-------
		dict : Edge -> (tri, origin, radius)
		"""
		circles = {}

		for e in self.triangulation_work.values():
			if not getattr(e, "surface", False):
				continue

			lf = e.lf
			rf = e.rf
			lf_vis = getattr(lf, "visible", False) if lf is not None else False
			rf_vis = getattr(rf, "visible", False) if rf is not None else False

			if lf_vis and not rf_vis:
				tri = lf
			elif rf_vis and not lf_vis:
				tri = rf
			else:
				continue  # should not happen if find_surface_edges is correct

			origin, radius = self.circumcircle_2d(tri)
			circles[e] = (tri, origin, radius)

		return circles

	# ------------------------------------------------------------------
	# Circumcircle helper (2D projection)
	# ------------------------------------------------------------------
	def circumcircle_2d(self, tri):
		"""
		Compute circumcircle of the triangle projected to 2D (x,y).

		Returns
		-------
		(origin, radius) : ((cx, cy), r)
		"""
		import math

		x1, y1 = tri.v1.x, tri.v1.y
		x2, y2 = tri.v2.x, tri.v2.y
		x3, y3 = tri.v3.x, tri.v3.y

		d = 2 * (
			x1 * (y2 - y3)
			+ x2 * (y3 - y1)
			+ x3 * (y1 - y2)
		)
		if d == 0:
			return ((0.0, 0.0), float("inf"))

		ux = (
			(x1 * x1 + y1 * y1) * (y2 - y3)
			+ (x2 * x2 + y2 * y2) * (y3 - y1)
			+ (x3 * x3 + y3 * y3) * (y1 - y2)
		) / d
		uy = (
			(x1 * x1 + y1 * y1) * (x3 - x2)
			+ (x2 * x2 + y2 * y2) * (x1 - x3)
			+ (x3 * x3 + y3 * y3) * (x2 - x1)
		) / d

		r = math.sqrt((ux - x1) ** 2 + (uy - y1) ** 2)
		return ((ux, uy), r)

	# ------------------------------------------------------------------
	# Cull surface edges by circumradius
	# ------------------------------------------------------------------
	def cull_surface_edges_by_radius(self, circles, r_cutoff):
		"""
		Given circles: Edge -> (tri, origin, radius),
		mark tri.visible = False for any UNGUARDED triangle whose
		circumradius exceeds r_cutoff. Return True if any such triangle
		was changed.
		"""
		changed = False
		for e, (tri, origin, radius) in circles.items():
			if radius <= r_cutoff:
				continue
			if getattr(tri, "guarded", False):
				continue
			if tri.visible:
				tri.visible = False
				changed = True
		return changed

	# ------------------------------------------------------------------
	# Helpers for pinch regions
	# ------------------------------------------------------------------
	def _current_pinch_vertex_ids(self):
		"""
		Return set of vertex ids that are incident to >2 surface edges
		in the current visibility state.
		"""
		surface_edges = [
			e for e in self.triangulation_work.values()
			if e.visible and getattr(e, "surface", False)
		]
		by_vertex = {}
		for e in surface_edges:
			for v in (e.origin_vertex, e.destination_vertex):
				by_vertex.setdefault(v.id, []).append(e)
		return {
			vid for vid, edges_at_v in by_vertex.items()
			if len(edges_at_v) > 2
		}

	def _apply_vertex_guards(self, vertex_id_iterable):
		"""
		Mark triangles incident to the given vertex ids as guarded.
		"""
		vids = set(vertex_id_iterable)
		for e in self.triangulation_work.values():
			for tri in (e.lf, e.rf):
				if tri is None:
					continue
				if getattr(tri, "guarded", False):
					continue
				if (
					tri.v1.id in vids
					or tri.v2.id in vids
					or tri.v3.id in vids
				):
					tri.guarded = True

	# ------------------------------------------------------------------
	# Count and list visible surface components with pinches
	# ------------------------------------------------------------------
	def count_visible_surfaces_with_pinches(self):
		"""
		Return the number of connected visible surface-edge components, treating
		pinch vertices (vertices incident to >2 surface edges) as breakpoints.
		Edges are adjacent if they share a non‑pinch vertex.
		"""
		return len(self.get_visible_surface_components_with_pinches())

	def get_visible_surface_components_with_pinches(self):
		"""
		Return a list of components, each a list of visible surface edges,
		teating pinch vertices as breakpoints.
		"""
		surface_edges = [
			e for e in self.triangulation_work.values()
			if e.visible and getattr(e, "surface", False)
		]

		by_vertex = {}
		for e in surface_edges:
			for v in (e.origin_vertex, e.destination_vertex):
				by_vertex.setdefault(v.id, []).append(e)

		pinch_vertices = {
			vid for vid, edges_at_v in by_vertex.items()
			if len(edges_at_v) > 2
		}

		neighbors = {e: set() for e in surface_edges}
		for vid, edges_at_v in by_vertex.items():
			if vid in pinch_vertices:
				continue
			edges_at_v = list(edges_at_v)
			n = len(edges_at_v)
			for i in range(n):
				ei = edges_at_v[i]
				for j in range(i + 1, n):
					ej = edges_at_v[j]
					neighbors[ei].add(ej)
					neighbors[ej].add(ei)

		visited = set()
		components = []
		for e in surface_edges:
			if e in visited:
				continue
			comp = []
			stack = [e]
			visited.add(e)
			while stack:
				cur = stack.pop()
				comp.append(cur)
				for nb in neighbors[cur]:
					if nb not in visited:
						visited.add(nb)
						stack.append(nb)
			components.append(comp)

		return components

	# ------------------------------------------------------------------
	# Iterative surface trimming with optional rollback on split
	# ------------------------------------------------------------------
	def trim_surface_triangles(
		self,
		r_cutoff,
		max_iters=1000,
		rollback_on_split=False,  # kept for API compatibility, now ignored
	):
		"""
		Iteratively trim ALL visible triangles by circumradius.

		Any triangle that is incident to a surface edge and has a
		circumradius > r_cutoff (and is not guarded) will be marked
		tri.visible = False. This applies equally to outer surfaces
		and cavity surfaces; no rollback or pinch guarding is used.
		"""
		for _ in range(max_iters):
			# update which edges are currently surface edges
			self.find_surface_edges()

			# circles: Edge -> (tri, origin, radius) for current surface edges
			circles = self.get_surface_edge_circles()
			if not circles:
				break

			# Try to cull; if nothing changes, we are done
			changed = self.cull_surface_edges_by_radius(circles, r_cutoff)
			if not changed:
				break

		# final surface classification after trimming
		self.find_surface_edges()

	# ------------------------------------------------------------------
	# Labeling helpers
	# ------------------------------------------------------------------

	def get_edges_by_labels(self, labels=None, d_cutoff=0, get_edge_clusters=False, min_cluster_size=1):
		"""
		Mark vertices whose incident bottom edges connect different labels.
		Uses original e.bottom but does not affect trimming.
		"""
		if labels is None:
			labels = []

		if not self.all_edges:
			self.get_all_edges(d_cutoff=d_cutoff)

		edges = None
		if get_edge_clusters:
			edges = self.get_all_edges_clustered(d_cutoff=d_cutoff, min_cluster_size=min_cluster_size)
		else:
			edges = self.all_edges

		for key in edges:
			e = edges[key]
			if not getattr(e, "bottom", False):
				continue

			origin = e.origin_vertex
			destination = e.destination_vertex
			origin_label = origin.data.label
			destination_label = destination.data.label

			if origin_label in labels and destination_label in labels:
				if origin_label != destination_label:
					if d_cutoff:
						x1, y1 = origin.x, origin.y
						x2, y2 = destination.x, destination.y
						d = math.hypot(x1 - x2, y1 - y2)
						if d < d_cutoff:
							origin.data.mixed = True
							destination.data.mixed = True
					else:
						origin.data.mixed = True
						destination.data.mixed = True

# ===== Helpers for local general position =====
import itertools
import numpy as np
from collections import deque


def no_three_collinear(points, eps=1e-9):
	"""
	Return False if any triple of points is (numerically) collinear.

	points: list of (x, y)
	eps: tolerance for the signed area test
	"""
	for (x1, y1), (x2, y2), (x3, y3) in itertools.combinations(points, 3):
		# Twice the signed area of triangle (p1, p2, p3)
		area2 = x1*(y2 - y3) + x2*(y3 - y1) + x3*(y1 - y2)
		if abs(area2) <= eps:
			# Three points are collinear
			return False
	return True


def no_four_concyclic(points, eps=1e-9):
	"""
	Return False if any quadruple of points is (numerically) concyclic.

	points: list of (x, y)
	eps: tolerance on the concyclicity determinant
	"""
	for p1, p2, p3, p4 in itertools.combinations(points, 4):
		x1, y1 = p1
		x2, y2 = p2
		x3, y3 = p3
		x4, y4 = p4

		# Standard 4x4 determinant test for concyclicity
		M = np.array([
			[x1, y1, x1*x1 + y1*y1, 1.0],
			[x2, y2, x2*x2 + y2*y2, 1.0],
			[x3, y3, x3*x3 + y3*y3, 1.0],
			[x4, y4, x4*x4 + y4*y4, 1.0],
		], dtype=float)

		if abs(np.linalg.det(M)) <= eps:
			# Found 4 points on a common circle
			return False
	return True


def local_general_position(points, eps=1e-9, strong=True):
	"""
	Check local general position for a small point set.

	points: list of (x, y) in a local neighborhood.
	eps: numerical tolerance for collinearity / concyclicity tests.
	strong:
	  - False: enforce only "no three collinear".
	  - True:  enforce "no three collinear" AND "no four concyclic".
	"""
	if len(points) < 3:
		# Fewer than 3 points are always in (this) general position
		return True

	# 3-point (collinearity) condition
	if not no_three_collinear(points, eps=eps):
		return False

	# Optional 4-point (concyclic) condition
	if strong and len(points) >= 4 and not no_four_concyclic(points, eps=eps):
		return False

	return True


def build_knn_graph_from_vertices(vertices, k=8):
	"""
	Build an undirected k-NN geometric graph using only NumPy (no sklearn).

	vertices: list of Vertex
	k:       number of nearest neighbors to connect (per vertex)

	returns:
	  adjacency list graph: list[list[int]],
	  where graph[i] contains indices of neighbors of vertex i.
	"""
	pts = np.array([[v.x, v.y] for v in vertices], dtype=float)
	n = len(pts)
	if n == 0:
		return []

	# Pairwise squared distances (n x n):
	#   D2[i, j] = ||pts[i] - pts[j]||^2
	diff = pts[:, None, :] - pts[None, :, :]   # shape (n, n, 2)
	D2 = np.einsum("ijk,ijk->ij", diff, diff) # squared L2 distance

	graph = [[] for _ in range(n)]
	# Effective k (cannot exceed n-1 neighbors)
	k_eff = min(k, n - 1) if n > 1 else 0

	for i in range(n):
		# Sort neighbors by distance for row i
		order = np.argsort(D2[i])
		# Skip self (distance 0 at position where order == i)
		neighbors = [int(j) for j in order if j != i][:k_eff]

		for j in neighbors:
			graph[i].append(j)
			graph[j].append(i)

	# Deduplicate neighbor lists and sort for consistency
	graph = [sorted(set(neigh)) for neigh in graph]
	return graph

def l_hop_neighborhood(graph, start_idx, L=1):
	"""
	Compute the L-hop neighborhood of a given vertex in the adjacency graph.

	graph: adjacency list (as returned by build_knn_graph_from_vertices)
	start_idx: vertex index from which to start
	L: number of hops (graph layers) to include

	returns:
	  sorted list of vertex indices within L hops of start_idx (including itself)
	"""
	visited = {start_idx}
	dq = deque([(start_idx, 0)])

	while dq:
		v, d = dq.popleft()
		if d == L:
			continue
		for u in graph[v]:
			if u not in visited:
				visited.add(u)
				dq.append((u, d + 1))

	return sorted(visited)

# ===== convexHull3D class with local general position enforcement =====

class convexHull3D:

	def __init__(self, list_of_vertices, minArea=zero, sortBy="x",
	             noChangeID=0, for_2d_triangulation=False):

		# Original list of vertices (may be mutated later)
		self.list_of_vertices = list_of_vertices
		self.non_mutated_vertices = list_of_vertices

		# Data structures used by the hull algorithm
		self.edges = {}
		self.horizon_edges = {}
		self.horizon_cone = {}
		self.i = 0
		self.loop_count = 0
		self.number_of_cumulative_search_steps = 0

		# Flag: True if this hull will be used as a 2D triangulation
		self.for_2d_triangulation = for_2d_triangulation

		# Minimum facet area for collinearity testing
		self.minArea = minArea
		self.factor = 1

		self.encountered = {}
		self.euler_v = 0
		self.euler_e = 0
		self.euler_t = 0

		"""
		The class attribute self.start_edge is critical to the
		efficiency of the calculation of the convex hull. It
		ensures that traversals of the edges of the current
		convex hull (the hull changes throughout the calculation)
		begin within and remain within the edges that comprise
		the current convex hull.

		Rather than deleting edges that are not part of the convex
		hull, these edges are simply disconnected in the function
		self.build_cone. As a result, self.edges contains a subset
		of old edges that are not part of the current convex hull,
		and a subset of edges, old and new, that are part of the
		convex hull.

		self.start_edge is an edge that is always in the subset of
		new edges that are part of the current convex hull. For those
		class methods that loop over the edges of the current convex
		hull (e.g., rotation functions), self.start_edge ensures that
		the loop is initialized with an edge that is in the current hull.
		"""
		self.start_edge = None

		# Optional local general-position settings (caller can override)
		self.gp_k_neighbors = 8    # k in k-NN graph
		self.gp_L_hops      = 4    # L-hop neighborhood radius
		self.gp_strong      = False # include 4-point concyclicity test (takes much longer)
		self.gp_max_iter    = 5    # maximum local jostling iterations

		# Build sorted vertices (with jostling) and then the hull
		self.sort_vertices(sortBy=sortBy, noChangeID=noChangeID)
		self.make_simplex_3d()
		self.calculate_the_convex_hull()

		# Post-computation attributes
		self.facets = None
		self.hyperPlanes = None
		self.triangulation = None

	def sort_vertices(self, sortBy="x", noChangeID=0):
		"""
		Sort vertices by x, y, or z, jostling duplicates as needed, and
		then enforce local general position (no 3 collinear, optionally
		no 4 concyclic) using a geometric k-NN graph in the x-y plane.
		"""

		# ----- first pass: count occurrences of xy and xyz in the original data -----
		xy_counts = {}
		xyz_counts = {}

		for v in self.list_of_vertices:
			xy = (v.x, v.y)
			xyz = (v.x, v.y, v.z)
			xy_counts[xy] = xy_counts.get(xy, 0) + 1
			xyz_counts[xyz] = xyz_counts.get(xyz, 0) + 1

		# ----- second pass: create new vertices, jostle only duplicates -----
		temp_vertices = {}
		used_xy = set()   # x-y coordinates actually used so far
		used_xyz = set()  # x-y-z coordinates actually used so far
		i = 1

		for v in self.list_of_vertices:
			nV = Vertex((v.x, v.y, v.z))

			# Assign or keep ID
			if not noChangeID:
				nV.id = i
			else:
				nV.id = v.id
			try:
				nV.data = v.data
			except Exception:
				nV.data = None

			xy = (nV.x, nV.y)
			xyz = (nV.x, nV.y, nV.z)

			# Only jostle if this xy or xyz occurs more than once in the input
			if xy_counts[xy] > 1 or xyz_counts[xyz] > 1:
				while True:
					# Jostle on paraboloid (for 2D triangulation) or in full 3D
					if self.for_2d_triangulation:
						nV.jostle(parabaloid=True)
					else:
						nV.jostle()

					xy_new = (nV.x, nV.y)
					xyz_new = (nV.x, nV.y, nV.z)

					# Accept new coords only if they are:
					#   (a) not part of a duplicate cluster in the original data
					#   (b) not already used for a previous vertex in this pass
					if (xy_counts.get(xy_new, 0) <= 1 and
					    xyz_counts.get(xyz_new, 0) <= 1 and
					    xy_new not in used_xy and
					    xyz_new not in used_xyz):
						xy = xy_new
						xyz = xyz_new
						break

			# Record these coordinates as used
			used_xy.add(xy)
			used_xyz.add(xyz)

			# Choose sort key based on requested axis
			if sortBy == "x":
				key = (nV.x, nV.y, nV.z, i)
			elif sortBy == "y":
				key = (nV.y, nV.x, nV.z, i)
			elif sortBy == "z":
				key = (nV.z, nV.x, nV.y, i)
			else:
				key = (nV.x, nV.y, nV.z, i)

			temp_vertices[key] = nV
			i += 1

		# Sort temporary vertices by key and store back into list_of_vertices
		keys = sorted(temp_vertices)
		self.list_of_vertices = [temp_vertices[k] for k in keys]

		# Scale-dependent tolerance for facet area (existing behavior)
		self.minArea = geom_tol(self.list_of_vertices)

		# ------------------------------------------------------
		# Graph-based local general-position enforcement (2D)
		# ------------------------------------------------------
		if len(self.list_of_vertices) < 3:
			# Nothing to enforce if we have fewer than 3 vertices
			return

		print("Initiate: Attempting to enforce vertex general position.")

		k_neighbors = self.gp_k_neighbors
		L_hops      = self.gp_L_hops
		strong_gpos = self.gp_strong
		max_iter    = self.gp_max_iter

		# Build initial k-NN graph in the x-y plane
		graph = build_knn_graph_from_vertices(self.list_of_vertices, k=k_neighbors)

		# Iterate a few times: jostle vertices that violate local general position
		i = 1
		for _ in range(max_iter):
			any_change = False

			print("iteration", i)
			i += 1

			for idx, v in enumerate(self.list_of_vertices):
				# Get indices in the L-hop neighborhood around vertex idx
				neigh_idx = l_hop_neighborhood(graph, idx, L=L_hops)

				# Collect local (x, y) coordinates for general-position tests
				local_pts = [(self.list_of_vertices[j].x,
				              self.list_of_vertices[j].y)
				             for j in neigh_idx]

				# If the local neighborhood is already in general position, skip
				if local_general_position(local_pts, strong=strong_gpos):
					continue

				# Otherwise, jostle this vertex to try to break degeneracies
				if self.for_2d_triangulation:
					v.jostle(parabaloid=True)
				else:
					v.jostle()
				any_change = True

			if any_change:
				# Vertex positions changed; rebuild the k-NN graph
				graph = build_knn_graph_from_vertices(self.list_of_vertices, k=k_neighbors)
			else:
				# No vertex needed adjustment in this pass; we are done
				break

		print("Complete: Attempting to enforce vertex general position.")

	def make_simplex_3d(self):

		v1, v2, v3, v4 = self.list_of_vertices[0], self.list_of_vertices[1], self.list_of_vertices[2], self.list_of_vertices[3]
		# v5, v6, v7, v8 = self.list_of_vertices[4], self.list_of_vertices[5], self.list_of_vertices[6], self.list_of_vertices[7] 

		# v2.x, v2.y, v2.z = v1.x, v1.y, v1.z
		# v3.x, v3.y, v3.z = v1.x, v1.y, v1.z
		# v4.x, v4.y, v4.z = v1.x, v1.y, v1.z
		# v5.x, v5.y, v5.z = v1.x, v1.y, v1.z
		# v6.x, v6.y, v6.z = v1.x, v1.y, v1.z
		# v7.x, v7.y, v7.z = v1.x, v1.y, v1.z
		# v8.x, v8.y, v8.z = v1.x, v1.y, v1.z

		# self.list_of_vertices = [v1, v2, v3, v4, v5, v6, v7, v8]

		# Ensure v1 and v2 are not identical
		d = distance(v1, v2)
		while not d:
			if self.for_2d_triangulation:
				v2.jostle(parabaloid=True)
			else:
				v2.jostle()		
			d = distance(v1, v2)
			if d:
				v1.no_more_jostling = True
				v2.no_more_jostling = True

		# Ensure v1, v2, and v3 are in general position
		vGp = 0
		while not vGp:
			vGp = gp2D(v1, v2, v3, zero=self.minArea)
			if not vGp:
				if self.for_2d_triangulation:
					v3.jostle(parabaloid=True)
				else:
					v3.jostle()
			if vGp:
				v3.no_more_jostling = True

		# Ensure v1, v2, v3, and v4 are in general position
		vGp = 0
		while not vGp:
			vGp = gp3D(v1, v2, v3, v4, zero=self.minArea)
			if not vGp:
				if self.for_2d_triangulation:
					v4.jostle(parabaloid=True)
				else:
					v4.jostle()
			if vGp:
				v4.no_more_jostling = True

		# Delete used vertices.
		#######################
		for v in [v1,v2,v3,v4]:
			self.list_of_vertices.remove(v)

		# Now that general position has been established,
		# build the initial hull in dimension 4. 
		#################################################

		# General position vertices.
		############################

		"""There are four vertices (0-faces) in the intial simplex:
		   0, 1, 2, 3.
		   There are six edges (1-faces) in the initial simplex:
		   01, 02, 03, 12, 13, 23.
		   There are four facets (d-1-faces) in the initial simplex:
		   012, 013, 023, 123.
		   There is one volume (d-face) in the intial simplex:
		   0123."""

		#Make the facets of the simplex.
		t012 = Triangle(v1, v2 , v3, VertexR=v4, zero=self.minArea, parabaloid=self.for_2d_triangulation)
		t012.make_ltriangle(zero=self.minArea); t012.set_edge_topology()
		self.edges.update(t012.get_edges())

		t023 = Triangle(v1, v3, v4, VertexR=v2, zero=self.minArea, parabaloid=self.for_2d_triangulation)
		t023.make_ltriangle(zero=self.minArea); t023.set_edge_topology()
		self.edges.update(t023.get_edges())

		t031 = Triangle(v1, v4, v2, VertexR=v3, zero=self.minArea, parabaloid=self.for_2d_triangulation)
		t031.make_ltriangle(zero=self.minArea); t031.set_edge_topology()
		self.edges.update(t031.get_edges())

		t123 = Triangle(v2, v3, v4, VertexR=v1, zero=self.minArea, parabaloid=self.for_2d_triangulation)
		t123.make_ltriangle(zero=self.minArea); t123.set_edge_topology()
		self.edges.update(t123.get_edges())

		t130 = Triangle(v2, v4, v1, VertexR=v3, zero=self.minArea, parabaloid=self.for_2d_triangulation)
		t130.make_ltriangle(zero=self.minArea); t130.set_edge_topology()
		self.edges.update(t130.get_edges())

		t231 = Triangle(v3, v4, v2, VertexR=v1, zero=self.minArea, parabaloid=self.for_2d_triangulation)
		t231.make_ltriangle(zero=self.minArea); t231.set_edge_topology()
		self.edges.update(t231.get_edges())

		#Randomly choose an edge from the simplex.
		#This edge is the start point for iterating over the edges
		#of the current convex hull.
		self.start_edge = self.edges[list(self.edges)[0]]
		self.horizon_cone = self.edge_iterator(self.start_edge)

	def calculate_the_convex_hull(self, for_2d_triangulation=False):

		# True of the convex hull is being used for a 2D triangulation
		if not for_2d_triangulation:
			for_2d_triangulation = self.for_2d_triangulation
		
		i_skip_vertices = True
		list_of_vertices = self.list_of_vertices
		print(f"Initiating: convex hull calculation for {len(list_of_vertices)} vertices.")
		additional_round = 0
		while i_skip_vertices:
			i_skip_vertices = False
			i, skipped_vertices = 0, []
			while i < len(list_of_vertices):
				
				# Get the next vertex in the set.
	            #################################
				vT, ivGp = list_of_vertices[i], 0
				
				number_of_search_steps = 0
				#XXXX: Explain what determines a horizon ridge.  Negative
				#volume, the vertex is below the plane of triangle face;
				#therefore, the face is a member of the hull.  Positive volume,
				#the vertex is above the plane of the triangle face; therefore
				#the face is visible and is not a member of the new hull.
				#PPPP: Move through the qes by topology. Start the traversal of
				#of the edges of the hull with a horizon ridge of the previous
				#hull.  Further explanation. Negative: its outside? Vice Versa?
				"""Traverse the set of horizon edges in a counterclockwise
				   direction. Guarantee that the right face of the Edge
				   object is the visible face of the horizon edge. This
				   ensures that traversal of the horizon edges is
				   counterclockwise in its direction, and it ensures that
				   the horizon cone is comprised of the right face of each
				   edge object."""
				# if not self.number_of_cumulative_search_steps:
				# 	print("here A")
				# 	edges = self.edge_iterator(self.start_edge)
				if additional_round:
					edges = self.edge_iterator(self.start_edge)
				else:
					"""The set of vertices is sorted by their x-ccordinate.
					   As a result, at least one edge of the horizon cone
					   built during the last iteration of this while loop
					   will be visible.  Because of this property, the
					   visibility of every edge of the convex hull need not
					   be considered, and the calculation of the hull becomes
					   much more efficient.

					   It is important to note that the horizon cone is
					   comprised of both the subset of horizon edges and the
					   subset of the new horizon cone edges from the last
					   iteration of this while loop.

					   It is also important to note that this added
					   efficiency is based on a key assumption:  if one or
					   more facets are visible from the current vertex, the
					   previous horizon cone contains an edge that is
					   incident upon one of these visible faces.  In other
					   words, it is assumed that the previous horizon cone
					   contains a current horizon edge.  This assumption
					   holds only when the set of vertices has been sorted
					   so that the next vertex is outside of the current
					   hull.
					"""
					edges = {}
					for e in self.horizon_cone:
						e = self.edges[e]
						edges[e.lf.e1.id] = e.lf.e1
						edges[e.lf.e2.id] = self.edges[e.lf.e2.id]
						edges[e.lf.e3.id] = self.edges[e.lf.e3.id]
						edges[e.rf.e1.id] = e.rf.e1
						edges[e.rf.e2.id] = self.edges[e.rf.e2.id]
						edges[e.rf.e3.id] = self.edges[e.rf.e3.id]

				iResults, skip_vertex_because_not_in_gp = {}, False
				for e in edges.values():

					number_of_search_steps += 1

					lfAboveBelow = e.lf.beneath_beyond(vT)
					rfAboveBelow = e.rf.beneath_beyond(vT)

					if ((not lfAboveBelow) or (not rfAboveBelow)):
						skip_vertex_because_not_in_gp = True
						break

					# Save results for classification in case the vertex is in GP.
					##############################################################
					iResults.update({e:((lfAboveBelow,e.lf),(rfAboveBelow,e.rf))})

				if skip_vertex_because_not_in_gp:
					i += 1
					if for_2d_triangulation:
						vT.jostle(parabaloid=True)
					else:
						vT.jostle()
					skipped_vertices.append(vT)
					continue

				# vT is in GP so classify iResults.
				####################################
				horizon_edge_found = False
				for e in iResults:

					# Unpack the result.
					####################
					f1AboveBelow = iResults[e][0][0]
					f1 = iResults[e][0][1]
					f2AboveBelow = iResults[e][1][0]
					f2 = iResults[e][1][1]

					# Classify result.
					# This loop finds the first horizon edge, then efficiently 
					# identifies the remaining horizon edges using a function 
					# call to traverse_the_horizon_edges(). The function returns
					# all of the new horizon edges and then "breaks" the loop.
					# Thus, the behavior of this loop is to progress until the
					# first horizon edge is encountered, then it is terminated.
					############################################################
					l, r = f1AboveBelow, f2AboveBelow
					if l != r:
						print("here...........", l, r)
						if l == 1:
							self.traverse_the_horizon_edges(vT,self.edges[e.flipid])
						else:
							self.traverse_the_horizon_edges(vT,e)
						self.number_of_cumulative_search_steps += number_of_search_steps
						horizon_edge_found = True
						print("done...........")
						break

				# When using the convex hull for a 2D triangulation,
				# This iterative condition make sure each x,y point maps to the convex hull of the parabaloid embedded in 3D
				if for_2d_triangulation:
					if not horizon_edge_found and additional_round:
						i += 1
						vT.jostle(parabaloid=True)
						skipped_vertices.append(vT)
						continue				

				# Iterate to next vertex index.
				###############################
				print("Vertex added: ", i)
				i += 1
				# if not additional_round:
				# 	print("Vertex added: ", i+4, "of", len(list_of_vertices))
				# else:
				# 	print("Jostled Vertex added:", i, "of", len(list_of_vertices))
				#print("breaking here....")
				#raise SystemExit 

			# print(f"Number of vertices skipped because not in general position: {len(skipped_vertices)}")
			list_of_vertices = skipped_vertices
			if list_of_vertices:
				additional_round = 1
				i_skip_vertices = True

			# if list_of_vertices:
			# 	if len(list_of_vertices) <= 2:
			# 		v = list_of_vertices[0]
			# 		print(v.id, v.x, v.y, v.z)

		self.test_eulers_rule()
		print(f"Complete: convex hull calculation.")

	def traverse_the_horizon_edges(self,vertex,start_edge):

		self.horizon_edges = [start_edge,]

		"""Interestingly, counterclockwise rotation over the edges
		   incident on the origin vertex of the current horizon edge
		   to find the next horizon edge is more efficient than
		   clockwise rotation.  In other words, when rotating
		   counterclockwise over the edges incident on the origin
		   vertex, then next horizon edge is almost always
		   encountered in fewer iterations than if the search for
		   the next horizon edge proceeds in the clockwise direction.
		   Ties are not uncommon: the next horizon edge is encountered
		   in the same number of iterations whether the search proceeds
		   in either a counterclockwise or clockwise direction.
		"""
		ccw_origin_edges = self.rotate_ccw_about_the_origin_vertex(start_edge)

		i = 1
		e = ccw_origin_edges[i]
		ePrev = e.id
		while e.id != start_edge.flipid:
			"""This is the general solution for traversing the horizon
			   edges in a counterclockwise direction.  Given a horizon
			   edge (start_edge), rotate over the set of edges that are
			   incident upon the origin vertex of start_edge.  The
			   orientation of these edges is not predictable, i.e., each
			   each edge is a directed line that points back to,
			   or away from the origin vertex.  In this algorithm, it is
			   necessary to select for the edge that is a directed line
			   that points back to the origin vertex.  The direction of
			   line is subsequently reversed.  This ensures that
			   as the algorithm moves from horizon edge to horizon edge
			   it proceeds in a counterclockwise direction.  This also
			   ensures that the right face of each horizon edge is the
			   visible face, which simplifies the process of building
			   the new horizon cone"""
			if e.destination_vertex != self.edges[ePrev].origin_vertex:
				e = self.edges[e.flipid]
			ePrev = e.id

			l = self.edges[e.id].lf.beneath_beyond(vertex)
			r = self.edges[e.id].rf.beneath_beyond(vertex)

			if l != r:
				self.horizon_edges.append(self.edges[e.id])
				ccw_origin_edges =  self.rotate_ccw_about_the_origin_vertex(self.edges[e.id])
				i = 1
				e = ccw_origin_edges[i]
			else:
				i += 1
				e = ccw_origin_edges[i]

		self.build_the_horizon_cone(vertex)
		self.link_the_horizon_cone(vertex)

	def build_the_horizon_cone(self,vertex):
		updated_horizon_edges = [] 
		for e in self.horizon_edges:
			t = Triangle(e.lf.v1, e.lf.v2, e.lf.v3, VertexR=vertex, zero=self.minArea, skip_orientation=1)
			if t.id == "not in general position":
				while t.id == "not in general position":
					if self.for_2d_triangulation:
						vertex.jostle(parabaloid=True)
					else:
						vertex.jostle()
					t = Triangle(e.lf.v1, e.lf.v2, e.lf.v3, VertexR=vertex, zero=self.minArea, skip_orientation=1)
			t.make_ltriangle(zero=self.minArea); t.set_edge_topology()
			updated_edges = t.get_edges()
			updated_edge = updated_edges[e.id]
			updated_sym_edge = updated_edges[e.flipid]
			updated_horizon_edges.append(updated_edge)
			self.edges.update({updated_edge.id:updated_edge})
			self.edges.update({updated_sym_edge.id:updated_sym_edge})
		self.horizon_edges = updated_horizon_edges

	def link_the_horizon_cone(self,vertex):
		"""Copy the first horizon edge in the list self.horizon_edges
		   and append it to the end of the list.  This ensures that
		   the last two faces of the horizon cone are properly linked.
		"""
		self.horizon_edges.append(self.horizon_edges[0])

		i = 0
		#A dictionary of the new cone edges.
		horizon_cone = {}
		while i < len(self.horizon_edges)-1:
			#Update the new horizon cone with the current horizon edges.
			horizon_cone.update({self.horizon_edges[i].id:
                    			 self.horizon_edges[i]})

			#Origin vertex of the current edge.
			o = self.horizon_edges[i].origin_vertex
			#Destination vertex of the current edge.
			d = self.horizon_edges[i].destination_vertex
			#The new vertex of the hull. 
			n = vertex
			#The origin vertex of the next edge in a ccw direction.
			o_ccw = self.horizon_edges[i+1].origin_vertex

			#Orientation is important.
			#From horizon edges identify new directed edge (n,o).
			#Make the right face of this new edge first; therefore,
			#change the direction of the directed edge to (o.n).
			t = Triangle(o, n, o_ccw, VertexR=d, zero=self.minArea, skip_orientation=1)
			if t.id == "not in general position":
				while t.id == "not in general position":
					if self.for_2d_triangulation:
						n.jostle(parabaloid=True)
					else:
						n.jostle()
					t = Triangle(o, n, o_ccw, VertexR=d, zero=self.minArea, skip_orientation=1)
			t.make_ltriangle(zero=self.minArea); t.set_edge_topology()
			self.edges.update(t.get_edges())
			#Update the new horizon cone with the newly built edges of
			#the horizon cone. 
			horizon_cone.update(t.get_edges())
			i += 1

		"""Replace the old horizon cone with the newly built horizon
		   cone.  This update is at the heart of the efficiency of
		   the calculation.  
		"""
		self.horizon_cone = horizon_cone
		"""Relatedly, update the class attribute self.start_edge with
		   the first edge of the horizon edge.  This ensures that the
		   search for an initial horizon edge is limited to the
		   edges of the current hull.  Moreover, this ensures that
		   the search for an intial horizon edge is limited to the
		   edges of the horizon cone.
		"""
		self.start_edge = self.horizon_edges[0]

	def test_eulers_rule(self):
		#Euler's rule for polyhedra (i.e., d=3): V - E + F = 2.
		edges = self.edge_iterator(self.start_edge)

		nVertices = {}
		nEdges = {}
		nTriangles = {}
		for e in edges.values():
			nVertices.update({e.origin_vertex.id:e.origin_vertex})
			nVertices.update({e.destination_vertex.id:e.destination_vertex})
			nEdges.update({e.id:e})
			nTriangles.update({e.lf.id:e.lf})
			nTriangles.update({e.rf.id:e.rf})

		v = self.euler_v =  len(nVertices)
		e = self.euler_e = len(nEdges)/2.
		t = self.euler_t = len(nTriangles)

		# A successful test evaluates to 2.
		euler = v - e + t

		result = ""
		result += "\n%-14.14s% 4s %59.59s\n" % ("TEST OUTCOME:",
                                        		"",
                                    		   "test_eulers_rule")
		result += "%-79.79s\n" % (79*"-")
		result += "%-40.40s%-39.0f\n" % ("NUMBER OF VERTICES OF THE HULL:",v)
		result += "%-40.40s%-39.0f\n" % ("NUMBER OF EDGES OF THE HULL:",e)
		result += "%-40.40s%-39.0f\n" % ("NUMBER OF TRIANGLES OF THE HULL:",t)
		result += "%-40.40s%-39.0f\n" % ("EULER\'S RULE:",v - e + t)
		result += 2*"\n"
		return result

	def get_facets(self):
		"""
		Return a list of unique Triangle objects on the hull.
		"""
		if self.facets is not None:
			return list(self.facets)

		facets = {}
		edges = self.edge_iterator(self.start_edge)
		for e in edges.values():
			for tri in (e.lf, e.rf):
				if tri is None:
					continue
				key = tuple(sorted([tri.v1.id, tri.v2.id, tri.v3.id]))
				if key not in facets:
					facets[key] = tri

		self.facets = list(facets.values())
		return self.facets


	def check_facet_orientation_consistency(self):
		"""
		Check for duplicate facets with the same vertex set but
		opposite orientation (signed volume relative to vR).
		"""

		from vesicle_triangulator._vendor.compGeometry import gp3D

		issues = []

		by_vertex_set = {}
		for tri in self.get_facets():
			key = tuple(sorted([tri.v1.id, tri.v2.id, tri.v3.id]))
			sign = gp3D(tri.v1, tri.v2, tri.v3, tri.vR, returnVolume=1, zero=self.minArea)
			sign = 1 if sign > 0 else (-1 if sign < 0 else 0)
			by_vertex_set.setdefault(key, []).append((tri, sign))

		for key, entries in by_vertex_set.items():
			signs = {s for (_, s) in entries}
			if len(signs) > 1:
				issues.append((key, entries))

		print("Facet orientation conflicts:", len(issues))
		for key, entries in issues:
			print("  facet vertices:", key)
			for tri, s in entries:
				print("\tTriangle obj", id(tri), "sign", s)

		return issues

	def get_triangulation(self):

		"""
		Build the complete 2D triangulation from the lower convex hull
		of the lifted paraboloid, using a single 3D reference point
		below the hull, analogous to the 4D Simplex4 bottomHull test.
		"""

		from vesicle_triangulator._vendor.compGeometry import planeCoefficients3D, Vertex

		# 1) Choose reference point well below the lifted hull in 3D
		verts = self.get_the_vertices_of_the_hull()
		min_z = min(v.z for v in verts)
		max_z = max(v.z for v in verts)
		dz = max_z - min_z if max_z > min_z else 1.0
		z_ref = min_z - 1000.0 * dz		# very far below hull in lifted space
		vR3 = Vertex((0.0, 0.0, z_ref))

		bottom_edges = {}
		edges = self.getEdges()			# iterable of Edge objects

		facet_is_lower = {}

		def facet_key(tri):
			return tuple(sorted((tri.v1.id, tri.v2.id, tri.v3.id)))

		def is_lower_facet(tri):
			if tri is None:
				return False
			key = facet_key(tri)
			if key in facet_is_lower:
				return facet_is_lower[key]

			# plane: a x + b y + c z + d = 0 in lifted 3D
			a, b, c, d = planeCoefficients3D(tri.v1, tri.v2, tri.v3)

			# evaluate plane at reference point vR3
			val = a * vR3.x + b * vR3.y + c * vR3.z + d

			# mirror the 4D convention: > 0 means bottom
			is_lower = (val > 0.0)
			facet_is_lower[key] = is_lower
			return is_lower

		# classify facets and collect all edges touching a lower facet
		for e in edges:
			lf = e.lf
			rf = e.rf

			is_lower = False
			if lf is not None and is_lower_facet(lf):
				is_lower = True
				lf.bottom = True
				lf.visible = True
			if rf is not None and is_lower_facet(rf):
				is_lower = True
				rf.bottom = True
				rf.visible = True

			if is_lower:
				e.bottom = True
				e.visible = True
				bottom_edges[tuple(sorted(e.id))] = e
			else:
				e.bottom = False

		self.triangulation = triangulation2D(bottom_edges, self)
		return self.triangulation

	def rotate_ccw_over_the_right_face(self,start_edge):
		rotate = [start_edge,]
		next_edge = start_edge.Rnext
		n = 0
		while next_edge != start_edge.id:
			if n%2:
				next_edge = self.edges[next_edge].flipid
				rotate.append(self.edges[next_edge])
				next_edge = self.edges[next_edge].Dprev
			else:
				rotate.append(self.edges[next_edge])
				next_edge = self.edges[next_edge].Rnext
			n += 1
		return rotate

	def rotate_ccw_over_the_left_face(self,start_edge):
		rotate = [start_edge,]
		next_edge = start_edge.Lnext
		n = 0
		while next_edge != start_edge.id:
			if n%2:
				next_edge = self.edges[next_edge].flipid
				rotate.append(self.edges[next_edge])
				next_edge = self.edges[next_edge].Oprev
			else:
				rotate.append(self.edges[next_edge])
				next_edge = self.edges[next_edge].Lnext
			n += 1
		return rotate

	def rotate_cw_over_the_right_face(self,start_edge):
		rotate = [start_edge,]
		next_edge = start_edge.Rprev
		n = 0
		while next_edge != start_edge.id:
			if n%2:
				next_edge = self.edges[next_edge].flipid
				rotate.append(self.edges[next_edge])
				next_edge = self.edges[next_edge].Onext
			else:
				rotate.append(self.edges[next_edge])
				next_edge = self.edges[next_edge].Rprev
			n += 1
		return rotate

	def rotate_cw_over_the_left_face(self,start_edge):
		rotate = [start_edge,]
		next_edge = start_edge.Lprev
		n = 0
		while next_edge != start_edge.id:
			if n%2:
				next_edge = self.edges[next_edge].flipid
				rotate.append(self.edges[next_edge])
				next_edge = self.edges[next_edge].Dnext
			else:
				rotate.append(self.edges[next_edge])
				next_edge = self.edges[next_edge].Lprev
			n += 1
		return rotate

	def rotate_ccw_about_the_origin_vertex(self,start_edge):
		#Rotate ccw over the edges that share the same origin vertex.
		rotate = [start_edge,]
		next_edge = start_edge.Onext
		n = 0
		while next_edge != start_edge.id:
			rotate.append(self.edges[next_edge])
			next_edge = self.edges[next_edge].Onext
		rotate.append(start_edge)
		return rotate

	def rotate_ccw_about_the_destination_vertex(self,start_edge):
		#Rotate ccw over the edges that share the same destination vertex.
		rotate = [start_edge,]
		next_edge = start_edge.Dnext
		n = 0
		while next_edge != start_edge.id:
			rotate.append(self.edges[next_edge])
			next_edge = self.edges[next_edge].Dnext
		return rotate

	def rotate_cw_about_the_origin_vertex(self,start_edge):
		#Rotate cw over the edges that share the same origin vertex.
		rotate = [start_edge,]
		next_edge = start_edge.Oprev
		n = 0
		while next_edge != start_edge.id:
			rotate.append(self.edges[next_edge])
			next_edge = self.edges[next_edge].Oprev
		rotate.append(start_edge)
		return rotate

	def rotate_cw_about_the_destination_vertex(self,start_edge):
		#Rotate cw over the edges that share the same destination vertex.
		rotate = [start_edge,]
		next_edge = start_edge.Dprev
		n = 0
		while next_edge != start_edge.id:
			rotate.append(self.edges[next_edge])
			next_edge = self.edges[next_edge].Dprev
		return rotate

	def edge_iterator(self, start_edge):
		"""
		Collect all unique half-edges reachable from `start_edge`.
		Returns a {edge_id: Edge} mapping. Non-recursive, no instance side-effects.
		"""
		seen = set()
		out = {}

		stack = [start_edge.id, start_edge.flipid]
		while stack:
			eid = stack.pop()
			if eid in seen:
				continue
			seen.add(eid)

			e = self.edges[eid]
			out[eid] = e

			# Walk the Rnext ring of this face once, enqueueing unseen edges and twins
			ring_start = eid
			nid = e.Rnext
			n_iter = 0
			while nid not in (ring_start, self.edges[ring_start].flipid):
				if nid not in seen:
					stack.append(nid)
				twin = self.edges[nid].flipid
				if twin not in seen:
					stack.append(twin)
				nid = self.edges[nid].Rnext

				# Responsively adjust zero defintion if needed
				n_iter += 1
				if n_iter > 3:
					self.factor = self.factor/10
					print("Before: Responsively reducing zero definition to:", self.minArea)
					self.minArea = geom_tol(self.list_of_vertices, factor=self.factor)
					# global zero 
					# zero = self.minArea
					print("After: Responsively reducing zero definition to:", self.minArea)
					if self.minArea == 0.0:
						raise SystemExit

		return out

	def _walk_ring_safe(self, start_eid, next_attr="Rnext", cap=64):
	    """
	    Yield a ring by following 'next_attr' pointers, but stop if:
	      - an edge repeats in this ring, or
	      - pointer is missing, or
	      - we exceed 'cap' steps.
	    This prevents infinite loops on malformed rings.
	    """
	    edges_map = self.edges
	    if start_eid not in edges_map:
	        return

	    seen_in_ring = set([start_eid])
	    # include twin to handle older stop conditions gracefully
	    twin = edges_map[start_eid].flipid
	    if twin is not None:
	        seen_in_ring.add(twin)

	    nxt = getattr(edges_map[start_eid], next_attr, None)
	    steps = 0

	    while nxt in edges_map and nxt not in seen_in_ring and steps < cap:
	        yield nxt
	        seen_in_ring.add(nxt)
	        nxt = getattr(edges_map[nxt], next_attr, None)
	        steps += 1
	    # silent stop on loop/missing pointer/exceeded cap

	# 2012.10.09: Legacy function for collecting the edges of the hull.
	#             I will keep for now because of dependencies elsewhere. 
	#             I will eventually replace this call with getEdges.
	def get_the_edges_of_the_hull(self,start_edge): # XXXX
		e = start_edge.Rnext
		while e not in (start_edge.id, start_edge.flipid):
			e     = self.edges[e].Rnext
			esym  = self.edges[e].flipid
			if e not in self.encountered.keys():
				self.encountered.update({e:self.edges[e]})
				self.encountered.update({esym:self.edges[esym]})              
				self.get_the_edges_of_the_hull(self.edges[e])
				self.get_the_edges_of_the_hull(self.edges[esym])

	def get_the_vertices_of_the_hull(self):

		# Map all of the vertices used to calculate the convex hull.
		all_verts = {}
		for v in self.non_mutated_vertices:
			all_verts.update({v.id:v})

		# Map the vertices of the convex hull.
		temp_verts_of_hull = {}
		edges = self.edge_iterator(self.start_edge)
		for e in edges.values():
			ov = e.origin_vertex
			dv = e.destination_vertex
			temp_verts_of_hull.update({ov.id:ov, dv.id:dv})
			if ov.id in all_verts: del all_verts[ov.id]
			if dv.id in all_verts: del all_verts[dv.id]

		keys = sorted(temp_verts_of_hull)
		verts_of_hull = []
		for key in keys:
			verts_of_hull.append(temp_verts_of_hull[key])
		return verts_of_hull 

	def get_the_vertices_inside_of_the_hull(self):

		# hull_verts = self.get_the_vertices_of_the_hull()
		# inside_verts = {}
		# #for v in self.list_of_vertices:
		# for v in self.non_mutated_vertices:
		# 	if v not in hull_verts:
		# 		inside_verts.update({v.id:v})

		inside_verts = {}
		for v in self.list_of_vertices:
			result = self.test_if_this_vertex_is_in_the_hull(v)
			# print(result, v.data)
			if result:
				inside_verts.update({v.id:v})
				# print(v.data)
		# for v in self.non_mutated_vertices:
		# 	if v not in hull_verts:
		# 		inside_verts.update({v.id:v})

		keys = sorted(inside_verts)
		verts_inside_of_hull = []
		for key in keys:
			verts_inside_of_hull.append(inside_verts[key])
		return verts_inside_of_hull

	def empty_hull(self,vertex_list):
		for vertex in vertex_list:
			try:
				if self.test_if_this_vertex_is_in_the_hull(vertex):
					"""Return false if the hull is empty"""
					return 0
			except:
				print("\n1--The test vertex is not in general position",)
				print("relative to the hull. " )
				print("2--Attempt to jostle the point.")
				vertex.jostle()
				#Try to jostle the point.
				#from random import random
				#vertex.x += (random()/5.)
				#vertex.y += (random()/5.)
				#vertex.z += (random()/5.)
				try:
					print("3--Attempt to jostle was a success.")
					if self.test_if_this_vertex_is_in_the_hull(vertex):
						return 0
				except:
					print("3--The test vertex is STILL not in general position",)
					print("relative to the hull." )
					print("4--Returning false.\n")
					return 0
		"""Return true if the hull is empty"""
		return 1

	# 2012.10.09: Legacy function for collecting the facets of the hull.
	#             I will keep for now because of dependencies elsewhere. 
	#             I will eventually replace this call with getFacets.
	def get_the_facets_of_the_hull(self):
		facets = {}
		edges = self.edge_iterator(self.start_edge)
		for e in edges.values():
			leftFacetId = list(e.lf.id)
			leftFacetId.sort()
			rightFacetId = list(e.rf.id)
			rightFacetId.sort()
			facets.update({tuple(leftFacetId):e.lf})
			facets.update({tuple(rightFacetId):e.rf})
		return facets.values()

	# 2012.10.09: New, more concise class method call. 
	def getEdges(self):
		return self.edge_iterator(self.start_edge).values()

	# 2012.10.09: New, more concise class method call.
	def getFacets(self):
		if self.facets:
			return self.facets
		else:
			facets = {}
			edges = self.edge_iterator(self.start_edge)
			for e in edges.values():
				leftFacetId = list(e.lf.id)
				leftFacetId.sort()
				rightFacetId = list(e.rf.id)
				rightFacetId.sort()
				facets.update({tuple(leftFacetId):e.lf})
				facets.update({tuple(rightFacetId):e.rf})
			self.facets = facets.values()
			return self.facets

	def getHullAsString(self):
		facets, facetString = self.getFacets(), ""
		for facet in facets:
			fString = "%8.3f %8.3f %8.3f %8.3f %8.3f %8.3f %8.3f %8.3f %8.3f\n"
			facetString += fString % (facet.v1.x, facet.v1.y, facet.v1.z,facet.v2.x, facet.v2.y, facet.v2.z, facet.v3.x, facet.v3.y, facet.v3.z) 
		return facetString


	def getHyperPlanes(self):
		if self.hyperPlanes:
			return self.hyperPlanes
		else:
			#from vesicle_triangulator._vendor.compGeometry import planeCoefficients3D
			hyperPlanes, facets = {}, self.getFacets()
			for facet in facets:
				c = planeCoefficients3D(facet.v1,facet.v2,facet.v3)
				hyperPlanes.update({facet:c})
			self.hyperPlanes = hyperPlanes
			return self.hyperPlanes

	def test_if_this_vertex_is_in_the_hull(self, v, returnVolume=0):

		# Only need to test beneath_beyond for the left face because all edges (i.e., the e.flipid edges) are accessed in the loop.
		# In other words, in the quad edge, what is left face for e.id is right face for e.flipid, and vice versa. 
		###########################################################################################################################
		minVolume = 100000.
		edges = self.getEdges()
		for e in edges:
			l = e.lf.beneath_beyond(v)
			if l > 0: 
				return 0
			elif l < 0 and returnVolume:
				volume = e.lf.beneath_beyond(v, returnVolume=returnVolume)
				if volume < minVolume:
					minVolume = volume

		if returnVolume: 
			return minVolume
		else:
			return 1

	def modulateHull(self, multiplier=1, swell=1, shrink=0):

		from vesicle_triangulator._vendor.pdbFile import PseudoAtom
		from vesicle_triangulator._vendor.compGeometry import centroid3D, crossProductCoordinates

		edges = self.getEdges()
		swellFacetsString = ""
		vs = {}
		for edge in edges:

			e = edge
			psa = PseudoAtom()
			v1, v2, v3 = e.rf.v1, e.rf.v2, e.rf.v3
			c = centroid3D([v1, v2, v3], psa)

			psa1 = PseudoAtom()
			if swell:
				psaResult = crossProductCoordinates(v2, psa.v, v1, psa1, multiplier=multiplier, norm=1)
				psaResult.atom_serial_number = v2.data.atom_serial
				psaResult.v.id = v2.data.atom_serial
			else:
				psaResult = crossProductCoordinates(v1, psa.v, v2, psa1, multiplier=multiplier, norm=1)
				psaResult.atom_serial_number = v1.data.atom_serial
				psaResult.v.id = v1.data.atom_serial
			vs[psaResult.v.id] = psaResult.v

		# Calculates and returns a new convex hull instance...
		vs = list(vs.values())
		return convexHull3D(vs)

	def get_LO(self):
		edges = self.edge_iterator(self.start_edge)
		result_class = ConvexHull3D_LO(edges)
		result_class.of_hull = self.get_the_vertices_of_the_hull()
		result_class.in_hull = self.get_the_vertices_inside_of_the_hull()
		return result_class

class ConvexHull3D_LO:

    #THE SIMPLEST VERSION OF A CONVEX HULL INSTANCE THAT REDUCES OVERHEAD.
    
    def __init__(self,edges):
        self.edges   = edges
        self.of_hull = None
        self.in_hull = None

    def test_if_this_vertex_is_in_the_hull(self,vertex):
        for e in self.edges.values():
            l = e.lf.beneath_beyond(vertex)
            r = e.rf.beneath_beyond(vertex)
            if l+r != -2 and l+r != 0:
                return 0
        return 1



        
