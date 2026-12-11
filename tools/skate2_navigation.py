"""Bake native NavPower surfaces from instantiated BAM collision.

This module only writes the caller's scratch directory. The map publisher owns
installation. No original game file, native map, or guest navigation code changes.
"""
from __future__ import annotations

import struct
import subprocess
import json
import re
from pathlib import Path

import numpy as np

from inspect_sfil import assets, dictionary
from navpower_resource import write_resource, wrap_resource
from skate2_collision import static_triangles
from skate2_pedestrian_areas import road_footprints
from vlt64 import h64


def collision(stream: Path, with_tags=False):
    parts, tags = [], []
    for path in sorted(p for p in stream.iterdir() if p.name.startswith('cSim_') and p.suffix == '.xsf'):
        for _, _, (arena, _) in assets(path.read_bytes(), include_resource=False):
            for points, ids in static_triangles(arena, list(dictionary(arena)), True):
                parts.append(points.astype(np.float32))
                tags.append(ids)
    if not parts:
        raise ValueError('map has no instantiated static collision')
    triangles = np.concatenate(parts)
    return (triangles, np.concatenate(tags)) if with_tags else triangles


def read_bake(data: bytes):
    if len(data) < 20 or data[:8] not in (b'NSVPOL1\0', b'NSVPOL2\0'):
        raise ValueError('invalid navigation baker output')
    nv, count, nvp = struct.unpack_from('<3I', data, 8)
    version2 = data[:8] == b'NSVPOL2\0'
    arrays_end = 20+nv*12+count*nvp*4
    if not 3 <= nvp <= 6 or len(data) != arrays_end + (count*8 if version2 else 0):
        raise ValueError('invalid navigation baker array sizes')
    vertices = np.frombuffer(data, '<f4', nv*3, 20).reshape(-1, 3)
    if not np.isfinite(vertices).all():
        raise ValueError('non-finite baked vertex')
    raw = np.frombuffer(data, '<u2', count*nvp*2, 20+nv*12).reshape(-1, nvp*2)
    polys, links = [], []
    for row in raw:
        ids = list(map(int, row[:nvp][row[:nvp] != 0xffff]))
        if len(ids) < 3 or any(int(v) != 0xffff for v in row[len(ids):nvp]):
            raise ValueError('invalid polygon sentinel layout')
        edge_links = list(map(int, row[nvp:nvp+len(ids)]))
        # Recast uses 0xffff for a wall and 0x8000..0x8003 for tile
        # portals. Do not silently turn a corrupt neighbor into a wall.
        if any((n >= count if n < 0x8000 else
                n not in (0xffff, 0x8000, 0x8001, 0x8002, 0x8003))
               for n in edge_links):
            raise ValueError('baked neighbor outside polygon table')
        polys.append(ids)
        links.append([n if n < 0x8000 else -1 for n in edge_links])
    # Recast can emit zero projected-area triangles along a vertical seam.
    # NavPower requires a floor plane: remove these and close their incident
    # edges, never turn a vertical wall into a pedestrian connection.
    exact_area = np.frombuffer(data, '<i8', count, arrays_end) if version2 else None
    keep = []
    for index, ids in enumerate(polys):
        if any(i >= len(vertices) for i in ids):
            raise ValueError('baked vertex index outside table')
        if exact_area is not None:
            # Invalid projected slivers cannot form a floor. Discard them
            # and close incident links rather than reversing their winding.
            if exact_area[index] <= 0:
                keep.append(False)
                continue
        v = vertices[ids].astype(np.float64)
        area = float(np.cross(v-v[0], np.roll(v, -1, axis=0)-v[0])[:, 1].sum())
        if area < -1e-8:
            raise ValueError('downward-wound baked polygon')
        keep.append(area > 1e-8)
    remap = {old: new for new, old in enumerate(i for i, yes in enumerate(keep) if yes)}
    return (vertices, [p for i, p in enumerate(polys) if keep[i]],
            [[remap.get(n, -1) for n in links[i]] for i in range(len(polys)) if keep[i]])


def exclude_water_polygons(vertices, polys, links, water):
    """Reject exported polygon shortcuts through water, including tile seams.

    Recast's border/contour simplification can span a masked shoreline. Clip
    each floor triangle against the actual water triangles in XZ, interpolating
    both heights. A linear height difference reaches its minimum at an
    intersection vertex, so this also catches partial overlap, not just centers.
    Close incident links when removing a polygon; decks and dry low ground
    outside the water remain valid. This is an export invariant for every cell.
    """
    water=np.asarray(water if water is not None else [],dtype=np.float64).reshape(-1,3,3)
    if not len(water):
        return polys,links,0
    low,high=water.min(1),water.max(1)
    keep=[]
    for ids in polys:
        p=vertices[ids].astype(np.float64)
        lo,hi=p.min(0),p.max(0)
        nearby=water[(low[:,0]<=hi[0])&(high[:,0]>=lo[0])&(low[:,2]<=hi[2])&(high[:,2]>=lo[2])&
                     (high[:,1]+.05>=lo[1])]
        forbidden=False
        for wet in nearby:
            a,b,c=wet
            det=(b[2]-c[2])*(a[0]-c[0])+(c[0]-b[0])*(a[2]-c[2])
            if abs(det)<1e-6:
                continue
            orientation=1 if det>0 else -1
            for i in range(1,len(p)-1):
                clipped=[p[0],p[i],p[i+1]]
                for edge,next_edge in zip(wet,np.roll(wet,-1,axis=0)):
                    if not clipped:
                        break
                    delta=next_edge-edge
                    def distance(v):
                        return orientation*(delta[0]*(v[2]-edge[2])-delta[2]*(v[0]-edge[0]))
                    output=[]
                    for start,end in zip(clipped,clipped[1:]+clipped[:1]):
                        ds,de=distance(start),distance(end)
                        if ds>=-1e-8:
                            output.append(start)
                        if (ds>=0)!=(de>=0):
                            output.append(start+(end-start)*(ds/(ds-de)))
                    clipped=output
                if len(clipped)<3:
                    continue
                v=np.array(clipped)
                area=abs(np.cross(v-v[0],np.roll(v,-1,axis=0)-v[0])[:,1].sum())
                if area<1e-8:
                    continue  # Touching the water edge is not an overlap.
                u=((b[2]-c[2])*(v[:,0]-c[0])+(c[0]-b[0])*(v[:,2]-c[2]))/det
                vv=((c[2]-a[2])*(v[:,0]-c[0])+(a[0]-c[0])*(v[:,2]-c[2]))/det
                y=u*a[1]+vv*b[1]+(1-u-vv)*c[1]
                if np.any(v[:,1]<=y+.05):
                    forbidden=True
                    break
            if forbidden:
                break
        keep.append(not forbidden)
    remap={old:new for new,old in enumerate(i for i,yes in enumerate(keep) if yes)}
    return ([p for i,p in enumerate(polys) if keep[i]],
            [[remap.get(n,-1) for n in links[i]] for i in range(len(polys)) if keep[i]],
            len(polys)-len(remap))


# Interaction point types whose plugin walks the pedestrian onto the waypoint
# (template/moveontowaypoint.xml, 0.025-0.05 m): the prop must not stop the walk mesh.
# Trash bins are thrown at from where the pedestrian stands; patrols are routes.
REACH_WAYPOINT_TYPES = frozenset(h64('waypoint_'+name) for name in
                                 ('sit', 'atm', 'vendingmachine', 'waterfountain', 'newspaperbox'))
# Points pedestrians go to or use: the reach types, trash bins, guard patrols, conversations. The other
# EB001A points (waypoint_particle_leaves, 626 in New San Van: wind-blown leaf emitters) are no destination;
# their eroded floor is not given back and they do not keep a walk-mesh piece.
PED_WAYPOINT_TYPES = REACH_WAYPOINT_TYPES | frozenset(h64('waypoint_'+name) for name in
                                                      ('usetrashbin', 'patrol', 'conversation', 'conversation_global'))


def interaction_waypoints(stream: Path, ped_only=False):
    """Every EB001A interaction waypoint of a map as rows (x, y, z, reach); with ped_only, only the
    pedestrian destinations (PED_WAYPOINT_TYPES).

    EB001A: +0 point count, +4 link count, +12 points offset, +16 links offset.
    Points are 0x60 bytes (+0x48 type: livingworld collection key waypoint_<plugin>);
    links 0x30 bytes, the waypoint position first, +0x24 its point's offset
    (big-endian). reach = 1 when the plugin walks the pedestrian onto it.
    """
    found = []
    for path in sorted(p for p in stream.iterdir() if p.name.startswith('cSim_') and p.suffix == '.xsf'):
        for _, _, (arena, _) in assets(path.read_bytes(), include_resource=False):
            for o in dictionary(arena):
                if o['kind'] != 0xeb001a:
                    continue
                data = arena[o['pointer']:o['pointer']+o['size']]
                points, count, _, first, links = struct.unpack_from('>5I', data)
                if links + count*0x30 > len(data) or first + points*0x60 > len(data):
                    raise ValueError('interaction payload records outside its object')
                for i in range(count):
                    at = links + 0x30*i
                    point = struct.unpack_from('>I', data, at + 0x24)[0]
                    if point < first or point >= first + points*0x60 or (point - first) % 0x60:
                        raise ValueError('interaction waypoint names no point of its payload')
                    kind = struct.unpack_from('>Q', data, point + 0x48)[0]
                    if ped_only and kind not in PED_WAYPOINT_TYPES:
                        continue
                    found.append((*struct.unpack_from('>3f', data, at), float(kind in REACH_WAYPOINT_TYPES)))
    result = np.asarray(found, dtype=np.float32).reshape(-1, 4)
    if not np.isfinite(result).all():
        raise ValueError('non-finite interaction waypoint')
    return result


_GRID = 4.0


def _grid_key(gx, gz):
    return gx * 1000003 + gz


class TriangleGrid:
    """XZ bucket index (4 m) of triangles for vectorized point queries."""

    def __init__(self, triangles):
        self.t = np.asarray(triangles, np.float64).reshape(-1, 3, 3)
        if not len(self.t):
            self.keys = np.empty(0, np.int64)
            self.tri = np.empty(0, np.int64)
            return
        lo, hi = self.t.min(1), self.t.max(1)
        ix0, ix1 = np.floor(lo[:, 0]/_GRID).astype(np.int64), np.floor(hi[:, 0]/_GRID).astype(np.int64)
        iz0, iz1 = np.floor(lo[:, 2]/_GRID).astype(np.int64), np.floor(hi[:, 2]/_GRID).astype(np.int64)
        nx, nz = ix1-ix0+1, iz1-iz0+1
        reps = nx*nz
        tri = np.repeat(np.arange(len(self.t)), reps)
        k = np.arange(reps.sum()) - np.repeat(np.cumsum(reps)-reps, reps)
        key = _grid_key(np.repeat(ix0, reps) + k % np.repeat(nx, reps), np.repeat(iz0, reps) + k // np.repeat(nx, reps))
        order = np.argsort(key, kind='stable')
        self.keys, self.tri = key[order], tri[order]

    def occupied(self, px, pz):
        key = _grid_key(np.floor(px/_GRID).astype(np.int64), np.floor(pz/_GRID).astype(np.int64))
        return np.isin(key, self.keys)

    def query(self, px, pz):
        """Per occupied bucket: (point indices, inside[point, triangle], height[point, triangle]) for the
        triangles under each point in XZ (heights interpolated on the triangle plane)."""
        key = _grid_key(np.floor(px/_GRID).astype(np.int64), np.floor(pz/_GRID).astype(np.int64))
        order = np.argsort(key, kind='stable')
        unique, starts = np.unique(key[order], return_index=True)
        ends = np.append(starts[1:], len(order))
        first, last = np.searchsorted(self.keys, unique), np.searchsorted(self.keys, unique, side='right')
        for s, e, a, b in zip(starts, ends, first, last):
            if a == b:
                continue
            points = order[s:e]
            t = self.t[self.tri[a:b]]
            A, B, C = t[:, 0], t[:, 1], t[:, 2]
            det = (B[:, 2]-C[:, 2])*(A[:, 0]-C[:, 0]) + (C[:, 0]-B[:, 0])*(A[:, 2]-C[:, 2])
            good = np.abs(det) > 1e-12
            det = np.where(good, det, 1.)
            x, z = px[points][:, None], pz[points][:, None]
            u = ((B[:, 2]-C[:, 2])*(x-C[:, 0]) + (C[:, 0]-B[:, 0])*(z-C[:, 2]))/det
            v = ((C[:, 2]-A[:, 2])*(x-C[:, 0]) + (A[:, 0]-C[:, 0])*(z-C[:, 2]))/det
            w = 1-u-v
            yield points, (u >= -1e-6) & (v >= -1e-6) & (w >= -1e-6) & good, u*A[:, 1] + v*B[:, 1] + w*C[:, 1]

    def floor(self, px, pz, top, bottom=None):
        """Highest triangle height under each point within [bottom, top], else -inf."""
        out = np.full(len(px), -np.inf)
        for points, inside, y in self.query(px, pz):
            ok = inside & (y <= top[points][:, None])
            if bottom is not None:
                ok &= y >= bottom[points][:, None]
            out[points] = np.where(ok, y, -np.inf).max(1)
        return out


# A forbidden rendered surface lies on the collision floor it covers within this height; skate park and pool
# finishes count where steeper than FORBIDDEN_SLOPE (banks, transitions). Recast's walkable slope is 45 degrees.
FORBIDDEN_TOLERANCE = .3
FORBIDDEN_SLOPE = 15.
WALKABLE_SLOPE = 45.


def forbidden_floors(triangles, forbidden, forbidden_slope=None, tolerance=FORBIDDEN_TOLERANCE,
                     slope=FORBIDDEN_SLOPE):
    """Pedestrian floor classification of collision triangles (1 walkable, 0 forbidden).

    A walkable-slope collision triangle is forbidden when at least 3 of 4 samples (its centroid and the
    points halfway from it to each corner) lie on a forbidden rendered surface (skate2_pedestrian_areas:
    pool bottoms, skate ramps, sails, containers, roofs ...) within `tolerance` in height. A large floor
    carrying a small forbidden patch (ramp plates at a curb) stays walkable. The helper keeps forbidden
    floors solid, so pedestrians keep their clearance from them.
    """
    tris = np.asarray(triangles, np.float64).reshape(-1, 3, 3)
    floors = np.ones(len(tris), np.uint8)
    parts = [np.asarray(forbidden if forbidden is not None else [], np.float64).reshape(-1, 3, 3)]
    sloped = np.asarray(forbidden_slope if forbidden_slope is not None else [], np.float64).reshape(-1, 3, 3)
    if len(sloped):
        n = np.cross(sloped[:, 1]-sloped[:, 0], sloped[:, 2]-sloped[:, 0])
        length = np.linalg.norm(n, axis=1)
        parts.append(sloped[(length > 1e-9) & (np.abs(n[:, 1]) < np.cos(np.radians(slope))*length)])
    surfaces = np.concatenate(parts)
    if not np.isfinite(surfaces).all():
        raise ValueError('non-finite forbidden surface triangle')
    if not len(surfaces) or not len(tris):
        return floors
    grid = TriangleGrid(surfaces)
    n = np.cross(tris[:, 1]-tris[:, 0], tris[:, 2]-tris[:, 0])
    length = np.linalg.norm(n, axis=1)
    walkable = (length > 1e-9) & (np.abs(n[:, 1]) >= np.cos(np.radians(WALKABLE_SLOPE + 1))*length)
    centre = tris.mean(1)
    candidates = np.where(walkable & grid.occupied(centre[:, 0], centre[:, 2]))[0]
    if not len(candidates):
        return floors
    c = centre[candidates]
    samples = np.concatenate([c] + [(c + tris[candidates, i])/2 for i in range(3)])
    hit = np.zeros(len(samples), bool)
    for points, inside, y in grid.query(samples[:, 0], samples[:, 2]):
        hit[points] = (inside & (np.abs(y - samples[points, 1][:, None]) <= tolerance)).any(1)
    floors[candidates[hit.reshape(4, -1).sum(0) >= 3]] = 0
    return floors


# Walk-mesh islands: a piece (polygons joined by links and across cell seams) whose border continues as
# level physical floor along less than ISLAND_SHARE of its length stands on top of something: a container,
# a lily pad, a planter, a roof, a pipe. The walking probe steps ISLAND_STEP outward from each border sample
# ISLAND_STEPS times, following the collision floor within ISLAND_CLIMB per step (stairs and curbs pass; a
# drop or a wall stops it). It walks pedestrian floor only: no forbidden surface (a deck that skate banks or
# pool walls alone lead off is an island) and nothing steeper than WALKABLE_SLOPE. Pieces of
# ISLAND_GROUND_AREA or more are the street network and are not probed.
ISLAND_SHARE = .1
ISLAND_STEP, ISLAND_STEPS, ISLAND_CLIMB = .2, 15, .3
ISLAND_SAMPLE = 1.5
ISLAND_GROUND_AREA = 60000.
# Raised pieces: a roof or a structure top whose border runs on into more roof passes the walking probe. A
# piece under RAISED_GROUND_AREA that stands RAISED_HEIGHT or more above the walk mesh of the pieces of
# RAISED_GROUND_AREA or more within RAISED_REACH (median over its vertices of the height above the highest
# such walk mesh at most 1 m above the vertex, measured where at least half its vertices have one) and is
# flat (its height span under half of that) is a roof too. A grass hillside above a road spans its height.
RAISED_GROUND_AREA, RAISED_REACH, RAISED_HEIGHT, RAISED_LATTICE = 5000., 8., 6., 2.
# A piece holding a pedestrian destination is kept (a waypoint within this XZ distance of one of its
# polygons and within the height band of the bake's waypoint search).
ISLAND_WAYPOINT_REACH, ISLAND_WAYPOINT_HEIGHT = 1.0, 1.8
CELL_HALF = 100.


def _area_xz(v):
    return abs(float(np.cross(v-v[0], np.roll(v, -1, axis=0)-v[0])[:, 1].sum()))/2


def nav_pieces(cells):
    """cells: [(center (x, z), vertices, polys, links)] of baked 200 m cells. Returns (owner, roots): per
    global polygon its (cell, polygon) and its piece root. Pieces join through links and across cell seams:
    open edges on the same cell border line from different cells, overlapping > 0.05 m, heights within 0.6 m."""
    owner = [(ci, pi) for ci, cell in enumerate(cells) for pi in range(len(cell[2]))]
    base = np.cumsum([0] + [len(cell[2]) for cell in cells])
    parent = list(range(len(owner)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    seams = {}
    for ci, ((cx, cz), vertices, polys, links) in enumerate(cells):
        for pi, (ids, ns) in enumerate(zip(polys, links)):
            g = int(base[ci] + pi)
            v = vertices[ids]
            for j, n in enumerate(ns):
                if n >= 0:
                    a, b = find(g), find(int(base[ci] + n))
                    parent[a] = b
                    continue
                a, b = v[j], v[(j+1) % len(v)]
                for axis, other, lines in ((0, 2, (cx-CELL_HALF, cx+CELL_HALF)), (2, 0, (cz-CELL_HALF, cz+CELL_HALF))):
                    for line in lines:
                        if abs(a[axis]-line) < .02 and abs(b[axis]-line) < .02:
                            t0, t1 = sorted((float(a[other]), float(b[other])))
                            seams.setdefault((axis, round(line, 3)), []).append((t0, t1, float(a[1]+b[1])/2, g, ci))
    for edges in seams.values():
        edges.sort()
        for i, (t0, t1, y, g, c) in enumerate(edges):
            for u0, u1, y2, g2, c2 in edges[i+1:]:
                if u0 > t1 - .05:
                    break
                if c2 != c and min(t1, u1) - max(t0, u0) > .05 and abs(y-y2) < .6:
                    a, b = find(g), find(g2)
                    parent[a] = b
    return owner, [find(i) for i in range(len(owner))]


def _border_probes(cells, roots):
    """(piece root, length share, x, y, z, outward x, outward z) per sample of every open, non-seam edge."""
    rows = []
    g = 0
    for (cx, cz), vertices, polys, links in cells:
        for ids, ns in zip(polys, links):
            v = vertices[ids].astype(np.float64)
            centre = v.mean(0)
            for j, n in enumerate(ns):
                if n >= 0:
                    continue
                a, b = v[j], v[(j+1) % len(v)]
                if any(abs(a[axis]-line) < .02 and abs(b[axis]-line) < .02
                       for axis, lines in ((0, (cx-CELL_HALF, cx+CELL_HALF)), (2, (cz-CELL_HALF, cz+CELL_HALF)))
                       for line in lines):
                    continue
                d = b - a
                length = float(np.hypot(d[0], d[2]))
                if length < 1e-3:
                    continue
                o = np.array([d[2], -d[0]])/length
                if np.dot(o, ((a+b)/2 - centre)[[0, 2]]) < 0:
                    o = -o
                k = max(1, int(round(length/ISLAND_SAMPLE)))
                for t in (np.arange(k)+.5)/k:
                    p = a + d*t
                    rows.append((roots[g], length/k, p[0], p[1], p[2], o[0], o[1]))
            g += 1
    return np.asarray(rows, np.float64).reshape(-1, 7)


def _raised_pieces(polygons, piece_of, piece_area, island):
    """Per piece: a small flat piece standing RAISED_HEIGHT or more above the large pieces' walk mesh nearby
    (see RAISED_GROUND_AREA). polygons: vertex arrays; piece_of: piece index per polygon."""
    raised = np.zeros(len(piece_area), bool)
    ground = (piece_area >= RAISED_GROUND_AREA) & ~island
    small = (piece_area < RAISED_GROUND_AREA) & ~island
    if not ground.any() or not small.any():
        return raised
    # Heights of the large pieces' walk mesh: polygon vertices and centroids, and a RAISED_LATTICE grid inside
    # every polygon on its plane (Recast polygons are convex).
    samples = []
    for v, p in zip(polygons, piece_of):
        if not ground[p]:
            continue
        c = v.mean(0)
        samples.append(v)
        samples.append(c[None])
        lo, hi = v.min(0), v.max(0)
        if max(hi[0]-lo[0], hi[2]-lo[2]) <= RAISED_LATTICE:
            continue
        n = np.cross(v[1]-v[0], v[2]-v[0])
        if abs(n[1]) < 1e-9:
            continue
        xs = np.arange(lo[0], hi[0], RAISED_LATTICE) + RAISED_LATTICE/2
        zs = np.arange(lo[2], hi[2], RAISED_LATTICE) + RAISED_LATTICE/2
        gx, gz = (a.ravel() for a in np.meshgrid(xs, zs))
        edges = np.roll(v, -1, axis=0) - v
        cross = edges[:, 0][None]*(gz[:, None]-v[:, 2][None]) - edges[:, 2][None]*(gx[:, None]-v[:, 0][None])
        inside = (cross >= -1e-6).all(1) | (cross <= 1e-6).all(1)
        if inside.any():
            gx, gz = gx[inside], gz[inside]
            samples.append(np.c_[gx, c[1] - (n[0]*(gx-c[0]) + n[2]*(gz-c[2]))/n[1], gz])
    samples = np.concatenate(samples)
    cell = RAISED_REACH
    keys = _grid_key(np.floor(samples[:, 0]/cell).astype(np.int64), np.floor(samples[:, 2]/cell).astype(np.int64))
    order = np.argsort(keys, kind='stable')
    keys, samples = keys[order], samples[order]
    # Vertices of the small pieces, bucketed the same way; each bucket looks at its 3 x 3 neighbourhood.
    which = [i for i, p in enumerate(piece_of) if small[p]]
    vertices = np.concatenate([polygons[i] for i in which])
    owner = np.repeat(piece_of[which], [len(polygons[i]) for i in which])
    vx, vz = np.floor(vertices[:, 0]/cell).astype(np.int64), np.floor(vertices[:, 2]/cell).astype(np.int64)
    vkeys = _grid_key(vx, vz)
    floor = np.full(len(vertices), -np.inf)
    vorder = np.argsort(vkeys, kind='stable')
    unique, starts = np.unique(vkeys[vorder], return_index=True)
    ends = np.append(starts[1:], len(vorder))
    for s, e in zip(starts, ends):
        ids = vorder[s:e]
        bx, bz = vx[ids[0]], vz[ids[0]]
        parts = []
        for dx in (-1, 0, 1):
            k = _grid_key(np.int64(bx+dx), np.arange(bz-1, bz+2, dtype=np.int64))
            a, b = np.searchsorted(keys, k), np.searchsorted(keys, k, side='right')
            parts += [samples[i:j] for i, j in zip(a, b) if j > i]
        if not parts:
            continue
        g = np.concatenate(parts)
        p = vertices[ids]
        close = ((p[:, 0][:, None]-g[:, 0][None])**2 + (p[:, 2][:, None]-g[:, 2][None])**2 <= RAISED_REACH**2) & \
                (g[:, 1][None] <= p[:, 1][:, None] + 1.)
        floor[ids] = np.where(close, g[:, 1][None], -np.inf).max(1)
    seen = np.isfinite(floor)
    order = np.argsort(owner, kind='stable')
    pieces, starts = np.unique(owner[order], return_index=True)
    for piece, ids in zip(pieces, np.split(order, starts[1:])):
        heights = vertices[ids, 1]
        found = seen[ids]
        if found.sum() < .5*len(ids):
            continue
        above = float(np.median(heights[found] - floor[ids][found]))
        if above >= RAISED_HEIGHT and float(heights.max() - heights.min()) < .5*above:
            raised[piece] = True
    return raised


def remove_islands(cells, triangles, waypoints=None, floors=None):
    """Drop walk-mesh islands (see ISLAND_SHARE) from baked cells [(center, vertices, polys, links)] in place,
    closing links into removed polygons. Pieces holding a pedestrian waypoint stay. floors: the
    forbidden_floors classification of triangles (the border walk avoids forbidden floor). Returns statistics."""
    owner, roots = nav_pieces(cells)
    roots = np.asarray(roots)
    areas = np.array([_area_xz(cells[ci][1][cells[ci][2][pi]].astype(np.float64)) for ci, pi in owner])
    unique, inverse = np.unique(roots, return_inverse=True)
    piece_area = np.bincount(inverse, areas, len(unique))
    probes = _border_probes(cells, roots)
    probe_piece = np.searchsorted(unique, probes[:, 0].astype(np.int64)) if len(probes) else np.empty(0, np.int64)
    border = np.bincount(probe_piece, probes[:, 1], len(unique))
    level = np.ones(len(probes), bool)
    walk = np.where(piece_area[probe_piece] < ISLAND_GROUND_AREA)[0]
    if len(walk):
        tris = np.asarray(triangles, np.float64).reshape(-1, 3, 3)
        n = np.cross(tris[:, 1]-tris[:, 0], tris[:, 2]-tris[:, 0])
        length = np.linalg.norm(n, axis=1)
        floor = (length > 1e-9) & (np.abs(n[:, 1]) >= np.cos(np.radians(WALKABLE_SLOPE + 1))*length)
        if floors is not None:
            if len(floors) != len(tris):
                raise ValueError('floor classification does not match the collision triangles')
            floor &= np.asarray(floors) == 1
        floors = TriangleGrid(tris[floor])
        y = probes[walk, 3].copy()
        alive = np.ones(len(walk), bool)
        for step in range(1, ISLAND_STEPS+1):
            px = probes[walk, 2] + probes[walk, 5]*ISLAND_STEP*step
            pz = probes[walk, 4] + probes[walk, 6]*ISLAND_STEP*step
            f = floors.floor(px, pz, y+ISLAND_CLIMB, y-ISLAND_CLIMB)
            alive &= np.isfinite(f)
            y = np.where(alive, f, y)
        level[walk] = alive
    flat = np.bincount(probe_piece, probes[:, 1]*level, len(unique))
    share = np.where(border > 0, flat/np.maximum(border, 1e-9), 1.)
    island = share < ISLAND_SHARE
    polygons = [cells[ci][1][cells[ci][2][pi]].astype(np.float64) for ci, pi in owner]
    piece_of = np.searchsorted(unique, roots)
    raised = _raised_pieces(polygons, piece_of, piece_area, island)
    # Pedestrian destinations keep their piece.
    kept = set()
    points = np.empty((0, 3)) if waypoints is None or not np.size(waypoints) else np.asarray(waypoints, np.float64)
    if len(points) and (island | raised).any():
        lo = np.array([v.min(0) for v in polygons])
        hi = np.array([v.max(0) for v in polygons])
        mean_y = np.array([v[:, 1].mean() for v in polygons])
        r = ISLAND_WAYPOINT_REACH
        for w in points:
            near = np.where((lo[:, 0]-r <= w[0]) & (hi[:, 0]+r >= w[0]) & (lo[:, 2]-r <= w[2]) & (hi[:, 2]+r >= w[2]) &
                            (np.abs(mean_y-w[1]) <= ISLAND_WAYPOINT_HEIGHT) & (island | raised)[piece_of])[0]
            for i in near:
                xz = polygons[i][:, [0, 2]]
                p = np.array([w[0], w[2]])
                edges = np.roll(xz, -1, axis=0) - xz
                cross = edges[:, 0]*(p[1]-xz[:, 1]) - edges[:, 1]*(p[0]-xz[:, 0])
                if (cross >= -1e-9).all() or (cross <= 1e-9).all():
                    distance = 0.
                else:
                    t = np.clip(((p-xz)*edges).sum(1)/np.maximum((edges*edges).sum(1), 1e-12), 0, 1)
                    distance = float(np.min(np.hypot(*(xz + edges*t[:, None] - p).T)))
                if distance <= r:
                    kept.add(int(piece_of[i]))
                    break
    remove = island | raised
    remove[list(kept)] = False
    gone = remove[piece_of]
    removed_polygons = 0
    g = 0
    for ci, (center, vertices, polys, links) in enumerate(cells):
        keep = [not gone[g+i] for i in range(len(polys))]
        g += len(polys)
        remap = {old: new for new, old in enumerate(i for i, yes in enumerate(keep) if yes)}
        removed_polygons += len(polys) - len(remap)
        cells[ci] = (center, vertices, [p for i, p in enumerate(polys) if keep[i]],
                     [[remap.get(n, -1) for n in links[i]] for i in range(len(polys)) if keep[i]])
    removed_area = float(piece_area[remove].sum())
    return dict(pieces=len(unique), islands=int(island.sum()), island_area=round(float(piece_area[island].sum()), 1),
                raised=int(raised.sum()), raised_area=round(float(piece_area[raised].sum()), 1),
                removed_pieces=int(remove.sum()), removed_polygons=removed_polygons,
                removed_area=round(removed_area, 1), kept_for_waypoints=len(kept),
                kept_for_waypoints_area=round(float(piece_area[sorted(kept)].sum()), 1) if kept else 0.,
                border_probes=len(probes), walked_probes=len(walk))


def bake_cell(triangles, low, high, center, helper: Path, scratch: Path,
              floors=None, roads=None, crossings=None, water=None, pavement=None, vehicle=False,
              waypoints=None, raw=False):
    """200 m BAM cell, rasterized with a one-meter neighbor border.

    The helper removes the border after clearance erosion. This preserves open
    seams for the native resource loader's tile connection pass. Interaction
    waypoints get their eroded floor back (pedestrians must stand on them).
    raw: return the polygons (vertices, polys, links) instead of the wrapped resource.
    """
    x, z = center
    extent = 102.2 if vehicle else 101
    selected = ((high[:, 0] >= x-extent) & (low[:, 0] <= x+extent) &
                (high[:, 2] >= z-extent) & (low[:, 2] <= z+extent))
    mesh = triangles[selected]
    if not len(mesh):
        return None, dict(triangles=0, polygons=0)
    bounds = (x-extent, float(mesh[:, :, 1].min())-1, z-extent,
              x+extent, float(mesh[:, :, 1].max())+2, z+extent)
    scratch.mkdir(parents=True, exist_ok=True)
    source, target = scratch/'collision.bin', scratch/'polygons.bin'
    encoded = b'NSVCOL1\0' + struct.pack('<I6f', len(mesh), *bounds) + mesh.astype('<f4', copy=False).tobytes()
    road_count = forbidden = 0
    if floors is not None:
        if len(floors) != len(triangles) or not np.isin(floors, (0,1)).all():
            raise ValueError('invalid pedestrian floor classification')
        area_mask = np.asarray(floors, dtype=np.uint8)[selected]
        quads = np.asarray(roads if roads is not None else [], dtype=np.float32).reshape(-1,4,3)
        if not np.isfinite(quads).all():
            raise ValueError('non-finite road footprint')
        qlow, qhigh = quads.min(1), quads.max(1)
        quads = quads[(qhigh[:,0]>=x-extent)&(qlow[:,0]<=x+extent)&
                      (qhigh[:,2]>=z-extent)&(qlow[:,2]<=z+extent)]
        encoded = b'NSVCOL2\0' + encoded[8:] + area_mask.tobytes() + struct.pack('<I',len(quads)) + quads.astype('<f4').tobytes()
        forbidden, road_count = int((area_mask == 0).sum()), len(quads)
    authored_counts = {}
    if crossings is not None or water is not None or pavement is not None:
        if floors is None:
            raise ValueError('authored areas require classified input')
        encoded = (b'NSVCOL4\0' if pavement is not None else b'NSVCOL3\0')+encoded[8:]
        areas = [('crosswalk_triangles',crossings),('water_triangles',water)]
        if pavement is not None:
            areas.append(('pavement_triangles',pavement))
        for kind, parts in areas:
            parts = np.asarray(parts if parts is not None else [],dtype=np.float32).reshape(-1,3,3)
            if not np.isfinite(parts).all():
                raise ValueError('non-finite authored area triangle')
            qlow,qhigh = parts.min(1),parts.max(1)
            parts = parts[(qhigh[:,0]>=x-extent)&(qlow[:,0]<=x+extent)&
                          (qhigh[:,2]>=z-extent)&(qlow[:,2]<=z+extent)]
            encoded += struct.pack('<I',len(parts))+parts.astype('<f4').tobytes()
            authored_counts[kind] = len(parts)
    if waypoints is not None:
        if pavement is None or vehicle:
            raise ValueError('interaction waypoints require pedestrian pavement input')
        points = np.asarray(waypoints, dtype=np.float32)
        if points.ndim != 2 or points.shape[1] not in (3, 4) or not np.isfinite(points).all():
            raise ValueError('interaction waypoints must be finite (x, y, z[, reach]) rows')
        if points.shape[1] == 3:
            points = np.hstack([points, np.zeros((len(points), 1), np.float32)])
        if not np.isin(points[:,3], (0, 1)).all():
            raise ValueError('interaction waypoint reach flag must be 0 or 1')
        points = points[(points[:,0]>=x-extent)&(points[:,0]<=x+extent)&
                        (points[:,2]>=z-extent)&(points[:,2]<=z+extent)]
        encoded = (b'NSVCOL5\0'+encoded[8:]+struct.pack('<I',len(points))+points[:,:3].astype('<f4').tobytes()+
                   points[:,3].astype(np.uint8).tobytes())
        authored_counts['waypoints'] = len(points)
        authored_counts['reach_waypoints'] = int(points[:,3].sum())
    source.write_bytes(encoded)
    target.unlink(missing_ok=True)
    process = subprocess.run([str(helper), str(source), str(target)]+(['--vehicle'] if vehicle else []), capture_output=True)
    if process.returncode:
        raise ValueError('navigation bake failed: ' + process.stderr.decode('utf-8', errors='replace').strip())
    if waypoints is not None:
        match = re.search(rb'clearance restored at (\d+) .* no floor (\d+) no route (\d+) prop spans carved (\d+)',
                          process.stdout)
        if not match:
            raise ValueError('navigation bake did not report its interaction waypoints')
        for key, value in zip(('waypoints_restored', 'waypoints_without_floor', 'waypoints_without_route',
                               'prop_spans_carved'), match.groups()):
            authored_counts[key] = int(value)
    vertices, polys, links = read_bake(target.read_bytes())
    polys,links,water_rejected=exclude_water_polygons(vertices,polys,links,water)
    authored_counts['water_export_rejected_polygons']=water_rejected
    if not polys:
        return None, dict(triangles=len(mesh), polygons=0, forbidden_triangles=forbidden, road_quads=road_count, **authored_counts)
    if raw:
        return (vertices, polys, links), dict(triangles=len(mesh), polygons=len(polys), vertices=len(vertices),
                                              forbidden_triangles=forbidden, road_quads=road_count, **authored_counts)
    result = wrap_resource(write_resource(vertices, polys, links))
    return result, dict(triangles=len(mesh), polygons=len(polys), vertices=len(vertices),
                        bytes=len(result), forbidden_triangles=forbidden, road_quads=road_count, **authored_counts)


def prepare_navigation(stream: Path, native_data: Path, helper: Path, scratch: Path,
                       ocean_model: Path | None = None, stream_name='BAM', classic=False):
    """Prepare navigation in a new, unpublished map; scratch is disposable.

    The caller must publish the completed map transactionally. Baking all cells
    before appending ensures a bad collision/resource never enables census.
    """
    from navpower_stream import native_template, append_navigation
    from skate2_pedestrian_areas import (pedestrian_surface_triangles, FORBIDDEN_SURFACES, WALKABLE_SURFACES,
                                         FORBIDDEN_SLOPES)
    if not helper.is_file():
        raise ValueError('navigation preparation helper is missing')
    marker = stream/'NAVIGATION_COMPLETE_V5'
    if any((stream/f'NAVIGATION_COMPLETE_V{i}').exists() for i in (1,2,3,4,5)):
        raise ValueError('navigation must be prepared from a fresh map stage')
    template = native_template(native_data)
    triangles = collision(stream)
    roads = road_footprints(stream,allow_empty=classic)
    areas = pedestrian_surface_triangles(stream,ocean_model or stream.parent/'sky-water-v1/S2_DIST_Water.rx2',classic)
    water,crossings,pavement = (areas[k] for k in ('water','crosswalk','pavement'))
    scratch.mkdir(parents=True,exist_ok=True)
    for k,v in areas.items():
        np.save(scratch/(k+'.npy'),v)
    # Pool bottoms, skate ramps, sails, containers, roofs ...: their collision floors are not walk floor.
    floors = forbidden_floors(triangles,areas['forbidden'],areas['forbidden_slope'])
    print(f'navigation: {int((floors == 0).sum())} of {len(triangles)} collision triangles on forbidden surfaces', flush=True)
    all_points = interaction_waypoints(stream)
    waypoints = interaction_waypoints(stream,ped_only=True)
    low, high = triangles.min(axis=1), triangles.max(axis=1)
    navigation, stats, baked = {}, {}, []
    for path in sorted(p for p in stream.iterdir() if p.name.startswith('cSim_') and p.name.endswith('_high.xsf')):
        match = re.fullmatch(r'cSim_(-?\d+)_(-?\d+)_high.xsf', path.name)
        if not match:
            raise ValueError('unrecognized streaming cell name')
        center = tuple(map(int,match.groups()))
        polygons, counts = bake_cell(triangles,low,high,center,helper,scratch,
                                     floors,roads,crossings,water,pavement,waypoints=waypoints,raw=True)
        if polygons:
            baked.append((path, center, polygons))
        stats[path.name] = counts
        print(f"navigation: {path.name} polygons={counts['polygons']} forbidden={counts.get('forbidden_triangles',0)} roads={counts.get('road_quads',0)} waypoints={counts.get('waypoints_restored',0)}/{counts.get('waypoints',0)}", flush=True)
    if not baked:
        raise ValueError('navigation bake produced no walkable cells')
    # Walk-mesh islands on top of things (containers, lily pads, planters, roofs) go, across all cells.
    cells = [(center, *polygons) for _, center, polygons in baked]
    islands = remove_islands(cells, triangles, waypoints, floors)
    print('navigation: islands ' + ' '.join(f'{k}={v}' for k, v in islands.items()), flush=True)
    for (path, _, _), (_, vertices, polys, links) in zip(baked, cells):
        counts = stats[path.name]
        counts['island_polygons'] = counts['polygons'] - len(polys)
        counts['polygons'] = len(polys)
        if polys:
            navigation[path.stem] = wrap_resource(write_resource(vertices, polys, links))
            counts['bytes'] = len(navigation[path.stem])
    if not navigation:
        raise ValueError('navigation bake produced no walkable cells')
    append_navigation(stream,navigation,template,stream_name)
    result = dict(version=5,interaction_waypoints=len(waypoints),
                  reach_waypoints=int(waypoints[:,3].sum()),other_waypoints=len(all_points)-len(waypoints),
                  prop_carve_radius=.45,policy='water-roadways-crosswalks-v4' if classic else 'water-pavement-crosswalks-v4',
                  surface_policy=dict(forbidden=list(FORBIDDEN_SURFACES),walkable=list(WALKABLE_SURFACES),
                                      forbidden_slopes=list(FORBIDDEN_SLOPES),slope_degrees=FORBIDDEN_SLOPE,
                                      height_tolerance=FORBIDDEN_TOLERANCE,samples='3 of 4'),
                  forbidden_surface_triangles=dict(always=len(areas['forbidden']),sloped=len(areas['forbidden_slope'])),
                  island_policy=dict(share=ISLAND_SHARE,step=ISLAND_STEP,steps=ISLAND_STEPS,climb=ISLAND_CLIMB,
                                     ground_area=ISLAND_GROUND_AREA,waypoint_reach=ISLAND_WAYPOINT_REACH,
                                     walk='pedestrian floor',walk_slope=WALKABLE_SLOPE,
                                     raised=dict(ground_area=RAISED_GROUND_AREA,reach=RAISED_REACH,
                                                 height=RAISED_HEIGHT)),
                  islands=islands,cells=stats,
                  polygons=sum(s['polygons'] for s in stats.values()),
                  collision_triangles=len(triangles), forbidden_triangles=int((floors == 0).sum()),
                  road_quads=len(roads), crosswalk_triangles=len(crossings),water_triangles=len(water),
                  pavement_triangles=len(pavement),sidewalk_shoulder_triangles=len(areas['sidewalk_shoulders']),
                  terrain_physical_type_filter=False,road_height_tolerance=.5,
                  sidewalk_join_tolerance=.75,pavement_sidewalk_distance=8.,
                  water_export_polygon_guard=True,
                  water_export_rejected_polygons=sum(s.get('water_export_rejected_polygons',0) for s in stats.values()))
    (stream/'navigation.json').write_bytes((json.dumps(result,indent=2)+'\n').encode('ascii'))
    marker.write_bytes(f"NSV_NAVIGATION_V5\n{len(navigation)} {result['polygons']}\n".encode('ascii'))
    return result
