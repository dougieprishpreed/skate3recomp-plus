"""Ryan Smith's AI route for Elementary S.K.A.T.E. (School DLC t_1x_02), authored from Skate 2's own recordings.

Round 414 (user: restore the broken goal; "a flat ground trick", the scoring marker on the flat at the bottom of
the bowl in front of his spawn). Skate 2 named no SkateChallengePaths for this game and no package shipped a
t_1x_02 route, so Ryan never set a trick. Skate 2's other S.K.A.T.E. routes are a handful of one-trick paths that
start at the game's spawn (1-3 m away) and run to the trick, ending still rolling or after a powerslide; the AI
copying the player (AI.FollowTrickPattern, sub_8284B108 -> sub_82459958) picks any loaded path whose trick
events match the player's last trick (sub_82456D30: event +0x24 = trick index into the shared AI trick table,
0x820862A8, identical to Skate 2's first 269 entries) and spin count (sub_82456EA8, event +0x26), so the route's
tricks are also the tricks Ryan can copy.

Each authored path is a recorded flatground trick from Skate 2's own AI recordings (run-up, pop event, air,
landing, roll-out; SEGMENTS) turned about the vertical and moved onto the bowl's floor, after a run-in from the
spawn locator down the ramp built on the School stream's collision (node height above the surface, speed, board
and body orientation as the recordings keep them). Node format (44 bytes): position, velocity per 1/30 s frame,
board and body orientation (quaternions x y z w, bytes centred on 128, /127), event offset, D (frames since the
previous node, two interpolated controller bytes, kind 1 = event), E (0x04000000 airborne, 0x01000000 board
reversed). Event (40 bytes): pop position, launch velocity, (0, 0.85, 0), trick index / spin / primary flag.
"""
from __future__ import annotations

import math
import struct

import numpy as np

STEM = 't_1x_02_skate'
SOURCE = 't_1x_02_skate_school_dlc'
STREAM = 'DLC_School'
ROUTE_DIR = 'data/content/aipaths'
TEMPLATE_ROUTE = f'{ROUTE_DIR}/AIPATH_Challenge_t_5b_01_skate.rx2'   # header, type list and export table
AIPATH_TYPE = 0x00EB0014
EXPORTS = 0x00EB000B
# Skate 2 key of the game's paths (05 = S.K.A.T.E., district 1, 'x', 0x11, goal 02, no tag, path index):
# skate2_photo_goals.skate3_route rewrites it to ch_skate_dwtn_NN like every shipped Skate 2 route.
KEY_PREFIX = bytes([0x05, 0x01, ord('x'), 0x11, 0x02])
EXPORT_ID = 0x5D1B6E0A2C47F391          # fresh: no two loaded route files may export the same id
NODE_ABOVE_GROUND = 0.09                # median of the School package's grounded nodes over its collision
RUN_IN_STEP = 0.6                       # metres between run-in nodes
TURN_RADIUS = 6.0
START_SPEED = 2.0                       # m/s at the spawn
MAX_RUN_UP = 7.0                        # metres of recorded run-up kept before the pop
MIN_ROLL_OUT = 2.0

# The recorded tricks, one path each, in path order: (trick, recording, path, first node, pop node, last node).
# Chosen from every Skate 2 recording (base aipaths.big and the DLC packages) for a level, straight, event-free
# run-up, a pop with a launch, a clean landing on the same level and a level roll-out (round 414 survey).
SEGMENTS = (
    ('kickflip', 'm_7a_02_jam', 18, 47, 51, 60),
    ('heelflip', 'm_7a_02_jam', 21, 160, 164, 172),
    ('popshuvit', 'm_4e_01_follow', 11, 1, 4, 17),
    ('ollie', 'r_1a_02_deathrace', 85, 35, 40, 49),
    ('nollie', 'r_2a_06_deathrace', 125, 53, 55, 62),
    ('varialkickflip', 'm_7a_02_jam', 21, 170, 173, 190),
    ('inwardheelflip', 'm_7a_02_jam', 22, 116, 119, 132),
    ('n_laserflip', 'r_4e_01_follow', 39, 3, 5, 19),
    ('n_360inwardheelflip', 'm_6a_01_follow', 0, 106, 109, 121),
    ('n_360hardflip', 'm_6p_01_demo', 1, 163, 167, 180),
    ('n_fs360popshuvit', 'c_4b_01_besttrick', 106, 1, 6, 16),
    ('n_fspopshuvit', 'r_2a_05_deathrace', 30, 1, 4, 15),
    ('n_hardflip', 'm_7a_02_jam', 18, 96, 99, 111),
    ('n_popshuvit', 'r_2a_05_deathrace', 12, 1, 3, 16),
    ('n_varialheelflip', 'r_2a_05_deathrace', 49, 1, 4, 18),
    ('n_inwardheelflip', 'm_7a_02_jam', 19, 15, 19, 30),
)
# Trick indices (event +0x24) of SEGMENTS' tricks in the shared AI trick table.
TRICK_INDEX = {'ollie': 128, 'nollie': 127, 'kickflip': 96, 'heelflip': 92, 'popshuvit': 124, 'varialkickflip': 126,
               'inwardheelflip': 95, 'n_laserflip': 120, 'n_360inwardheelflip': 108, 'n_360hardflip': 107,
               'n_fs360popshuvit': 110, 'n_fspopshuvit': 111, 'n_hardflip': 112, 'n_popshuvit': 121,
               'n_varialheelflip': 122, 'n_inwardheelflip': 116}

AIRBORNE = 0x04000000
REVERSED = 0x01000000


def path_names():
    return [f'{STEM}_{i}' for i in range(len(SEGMENTS))]


# ---- arena reading -----------------------------------------------------------------------------------------
def aipath_object(data: bytes):
    count, dic = struct.unpack_from('>I', data, 0x20)[0], struct.unpack_from('>I', data, 0x30)[0]
    hits = [struct.unpack_from('>I', data, dic + i * 0x18)[0] for i in range(count)
            if struct.unpack_from('>I', data, dic + i * 0x18 + 20)[0] == AIPATH_TYPE]
    if len(hits) != 1:
        raise ValueError(f'AI route: {len(hits)} path objects')
    return hits[0]


def read_paths(data: bytes):
    """[(record offset, record words, [node dict])] of an AIPATH arena (offsets before the game's fixup)."""
    base = aipath_object(data)
    npaths, first = struct.unpack_from('>II', data, base)
    out = []
    for i in range(npaths):
        rec_at = base + first + i * 0x60
        rec = struct.unpack_from('>24I', data, rec_at)
        nodes = []
        for k in range(rec[13]):
            at = rec_at + rec[12] + k * 44
            f = struct.unpack_from('>6f', data, at)
            a, b, c, d, e = struct.unpack_from('>5I', data, at + 24)
            ev = data[at + c:at + c + 40] if d & 0xFF == 1 else None
            nodes.append(dict(p=np.array(f[:3]), v=np.array(f[3:]), a=a, b=b, d=d, e=e, ev=ev))
        out.append((rec_at, rec, nodes))
    return out


# ---- quaternions (x, y, z, w; Hamilton) ---------------------------------------------------------------------
def q_unpack(word):
    q = np.array([(x - 128) / 127 for x in word.to_bytes(4, 'big')])
    return q / np.linalg.norm(q)


def q_pack(q):
    q = np.asarray(q, dtype=np.float64)
    q = q / np.linalg.norm(q)
    if q[3] < 0:
        q = -q
    return int.from_bytes(bytes(min(255, max(1, int(round(c * 127)) + 128)) for c in q), 'big')


def q_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])


def q_inv(q):
    return np.array([-q[0], -q[1], -q[2], q[3]])


def q_yaw(theta):
    return np.array([0.0, math.sin(theta / 2), 0.0, math.cos(theta / 2)])


def q_basis(right, up, fwd):
    """Quaternion of the rotation taking local x, y, z to right, up, fwd."""
    m = np.column_stack([right, up, fwd])
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        return np.array([(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s])
    i = int(np.argmax([m[0, 0], m[1, 1], m[2, 2]]))
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(1.0 + m[i, i] - m[j, j] - m[k, k]) * 2
    q = np.zeros(4)
    q[i] = 0.25 * s
    q[j] = (m[j, i] + m[i, j]) / s
    q[k] = (m[k, i] + m[i, k]) / s
    q[3] = (m[k, j] - m[j, k]) / s
    return q


def yaw_of(q):
    x, y, z, w = q
    return math.atan2(2 * (x * z + w * y), 1 - 2 * (x * x + y * y))


def heading(v):
    return math.atan2(v[0], v[2])


def ang(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def rot_xz(v, theta):
    """Turn a vector about the vertical so that heading h becomes h + theta."""
    c, s = math.cos(theta), math.sin(theta)
    return np.array([v[0] * c + v[2] * s, v[1], v[2] * c - v[0] * s])


# ---- ground ------------------------------------------------------------------------------------------------
class Ground:
    """Upward-facing collision surfaces of the area, queried under a point."""
    CELL = 2.0

    def __init__(self, triangles):
        t = np.asarray(triangles, dtype=np.float64)
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        ln = np.linalg.norm(n, axis=1)
        keep = ln > 1e-9
        t, n, ln = t[keep], n[keep], ln[keep]
        n = n / ln[:, None]
        n[n[:, 1] < 0] *= -1
        keep = n[:, 1] > 0.3
        self.t, self.n = t[keep], n[keep]
        self.grid = {}
        lo, hi = self.t[:, :, [0, 2]].min(1), self.t[:, :, [0, 2]].max(1)
        for i in range(len(self.t)):
            for gx in range(int(math.floor(lo[i, 0] / self.CELL)), int(math.floor(hi[i, 0] / self.CELL)) + 1):
                for gz in range(int(math.floor(lo[i, 1] / self.CELL)), int(math.floor(hi[i, 1] / self.CELL)) + 1):
                    self.grid.setdefault((gx, gz), []).append(i)

    def under(self, x, z, ceiling):
        """(height, normal) of the highest surface at x, z not above the ceiling, or None."""
        best = None
        for i in self.grid.get((int(math.floor(x / self.CELL)), int(math.floor(z / self.CELL))), ()):
            a, b, c = self.t[i]
            v0, v1 = c - a, b - a
            d = v0[0] * v1[2] - v1[0] * v0[2]
            if abs(d) < 1e-12:
                continue
            wx, wz = x - a[0], z - a[2]
            u = (wx * v1[2] - v1[0] * wz) / d
            v = (v0[0] * wz - wx * v0[2]) / d
            if u < -1e-6 or v < -1e-6 or u + v > 1 + 1e-6:
                continue
            y = a[1] + u * v0[1] + v * v1[1]
            if y <= ceiling and (best is None or y > best[0]):
                best = (y, self.n[i])
        return best


# ---- the run-in --------------------------------------------------------------------------------------------
def run_in_lane(ground, spawn, spawn_fwd, marker):
    """The lane from the spawn: straight along the spawn's facing down to the floor, a turn of TURN_RADIUS toward
    the marker, then straight. Returns (point(s) -> (x, z, heading), length to the turn's end, lane heading,
    the turn's end, floor height)."""
    h0 = math.atan2(spawn_fwd[0], spawn_fwd[2])
    d0 = np.array([math.sin(h0), math.cos(h0)])
    ceiling = spawn[1] + 1.0
    floor = ground.under(marker[0], marker[2], ceiling)[0]
    top = ground.under(spawn[0], spawn[2], ceiling)[0]
    s, foot = 0.0, None
    while s < 40.0:
        x, z = spawn[0] + d0[0] * s, spawn[2] + d0[1] * s
        g = ground.under(x, z, ceiling)
        if g is None:
            raise ValueError(f'authored route: no ground under the run-in at ({x:.2f}, {z:.2f})')
        if top - g[0] > 1.0 and g[0] < floor + 0.05:
            ahead = [ground.under(spawn[0] + d0[0] * (s + k * 0.25), spawn[2] + d0[1] * (s + k * 0.25), ceiling)
                     for k in range(1, 5)]
            if all(a is not None and abs(a[0] - floor) < 0.05 for a in ahead):
                foot = s
                break
        s += 0.25
    if foot is None:
        raise ValueError('authored route: the spawn\'s facing never reaches the floor')
    l1 = foot + 0.5
    e1 = np.array([spawn[0], spawn[2]]) + d0 * l1
    m = np.array([marker[0], marker[2]])
    target = math.atan2(*(m - e1))
    for _ in range(8):
        delta = ang(target - h0)
        sgn = 1.0 if delta >= 0 else -1.0
        centre = e1 + TURN_RADIUS * sgn * np.array([math.cos(h0), -math.sin(h0)])
        end = centre - TURN_RADIUS * sgn * np.array([math.cos(h0 + delta), -math.sin(h0 + delta)])
        target = math.atan2(*(m - end))
    delta = ang(target - h0)
    sgn = 1.0 if delta >= 0 else -1.0
    centre = e1 + TURN_RADIUS * sgn * np.array([math.cos(h0), -math.sin(h0)])
    end = centre - TURN_RADIUS * sgn * np.array([math.cos(target), -math.sin(target)])
    l2 = l1 + TURN_RADIUS * abs(delta)
    u = np.array([math.sin(target), math.cos(target)])

    def point(s):
        if s <= l1:
            p, h = np.array([spawn[0], spawn[2]]) + d0 * s, h0
        elif s <= l2:
            h = h0 + sgn * (s - l1) / TURN_RADIUS
            p = centre - TURN_RADIUS * sgn * np.array([math.cos(h), -math.sin(h)])
        else:
            p, h = end + u * (s - l2), target
        return p[0], p[1], h
    return point, l1, foot, l2, target, end, floor, ceiling


# ---- one path ----------------------------------------------------------------------------------------------
def segment(recordings, trick, rec_name, path, first, pop, last):
    """The recorded nodes first..last (checked: the pop node's primary event is the trick)."""
    data = recordings.get(f'{ROUTE_DIR}/AIPATH_Challenge_{rec_name}.rx2')
    if data is None:
        raise ValueError(f'authored route: recording {rec_name} missing')
    nodes = read_paths(data)[path][2]
    ev = nodes[pop]['ev']
    if ev is None:
        raise ValueError(f'authored route: {rec_name} path {path} node {pop} has no event')
    tid, spin, flag = struct.unpack_from('>hbB', ev, 0x24)
    if tid != TRICK_INDEX[trick] or not flag & 1:
        raise ValueError(f'authored route: {rec_name} path {path} node {pop} is trick {tid}, not {trick}')
    seg = [dict(n) for n in nodes[first:last + 1]]
    k = pop - first
    # Keep at most MAX_RUN_UP metres of recorded run-up.
    while k > 1 and np.linalg.norm(seg[0]['p'] - seg[k]['p']) > MAX_RUN_UP:
        seg.pop(0)
        k -= 1
    if any(n['ev'] is not None for n in seg[:k]) or any(n['e'] & AIRBORNE for n in seg[:k + 1]):
        raise ValueError(f'authored route: {rec_name} path {path} run-up is not plain rolling')
    return seg, k


def build_path(index, seg, k, ground, lane, spot):
    point, l1, foot, l2, lane_h, lane_end, floor, ceiling = lane
    p_first, p_pop = seg[0]['p'], seg[k]['p']
    chord = p_pop - p_first
    theta = ang(lane_h - math.atan2(chord[0], chord[2]))
    u = np.array([math.sin(lane_h), 0.0, math.cos(lane_h)])
    land = next(i for i in range(k + 1, len(seg)) if seg[i - 1]['e'] & AIRBORNE and not seg[i]['e'] & AIRBORNE)
    w = rot_xz(seg[land]['p'] - p_first, theta)
    marker = spot['marker']
    d_j = float(np.dot(np.array([marker[0] - lane_end[0] - w[0], 0.0, marker[2] - lane_end[1] - w[2]]), u))
    d_j = max(d_j, 1.5)
    s_j = l2 + d_j
    jx, jz, _ = point(s_j)
    dy = floor + NODE_ABOVE_GROUND - p_pop[1]
    yaw = q_yaw(theta)

    def place(p):
        r = rot_xz(p - p_first, theta)
        return np.array([jx + r[0], p[1] + dy, jz + r[2]])

    out = []                                # (pos, vel, A, B, D bytes 1-2, kind, E, event bytes, frames)
    # Recorded part.
    placed = []
    for n in seg:
        ev = None
        if n['ev'] is not None:
            ev = bytearray(n['ev'])
            vals = struct.unpack_from('>9f', ev, 0)
            pos, vel, extra = np.array(vals[:3]), np.array(vals[3:6]), np.array(vals[6:9])
            if np.any(pos):
                pos = place(pos)
            struct.pack_into('>9f', ev, 0, *pos, *rot_xz(vel, theta), *rot_xz(extra, theta))
            ev = bytes(ev)
        placed.append(dict(p=place(n['p']), v=rot_xz(n['v'], theta), a=q_mul(yaw, q_unpack(n['a'])),
                           b=q_mul(yaw, q_unpack(n['b'])), d=n['d'], e=n['e'], ev=ev))
    # Check the recorded part against the floor; trailing roll-out nodes that leave it are dropped.
    for i, n in enumerate(placed):
        g = ground.under(n['p'][0], n['p'][2], ceiling)
        if g is None:
            bad = f'no ground under node {i}'
        elif n['e'] & AIRBORNE or k < i < land:     # the nodes just after the pop rise before E says airborne
            bad = None if n['p'][1] > g[0] + 0.05 else f'airborne node {i} under the ground'
        else:
            bad = None if abs(n['p'][1] - g[0] - NODE_ABOVE_GROUND) < 0.15 else \
                f'node {i} {n["p"][1] - g[0]:+.2f} m off the ground'
        if bad:
            if i > land and np.linalg.norm(placed[i - 1]['p'] - placed[land]['p']) >= MIN_ROLL_OUT:
                placed = placed[:i]
                break
            raise ValueError(f'authored route: path {index}: {bad}')
    lo, hi = spot['box']
    for i in (k, land):
        p = placed[i]['p']
        if not (lo[0] <= p[0] <= hi[0] and lo[2] <= p[2] <= hi[2] and lo[1] <= p[1] <= hi[1]):
            raise ValueError(f'authored route: path {index}: {"pop" if i == k else "landing"} outside the spot volume')
    if np.linalg.norm(placed[-1]['p'] - placed[land]['p']) < MIN_ROLL_OUT:
        raise ValueError(f'authored route: path {index}: roll-out under {MIN_ROLL_OUT} m')

    # Run-in from the spawn to the recorded part's first node.
    first = placed[0]
    v_seg = float(np.linalg.norm(first['v'][[0, 2]]) * 30)
    rel = q_mul(q_inv(q_unpack(seg[0]['a'])), q_unpack(seg[0]['b']))
    reversed_board = abs(ang(yaw_of(q_unpack(seg[0]['a'])) - heading(seg[0]['v']))) > math.pi / 2
    e_run = seg[0]['e'] & REVERSED
    b12 = seg[0]['d'] & 0x00FFFF00
    top = ground.under(point(0)[0], point(0)[1], ceiling)[0]
    drop = top - floor
    v_foot = v_seg + 0.4
    eta = min(0.9, max(0.25, (v_foot ** 2 - START_SPEED ** 2) / (2 * 9.81 * max(drop, 0.1))))
    samples = list(np.arange(0.0, s_j - 0.3, RUN_IN_STEP))

    def ground_at(s):
        x, z, h = point(s)
        g = ground.under(x, z, ceiling)
        if g is None:
            raise ValueError(f'authored route: no ground under the run-in at ({x:.2f}, {z:.2f})')
        return x, z, h, g

    def speed_at(s, y):
        if s <= foot:
            return math.sqrt(START_SPEED ** 2 + 2 * 9.81 * eta * max(0.0, top - y))
        v0 = math.sqrt(START_SPEED ** 2 + 2 * 9.81 * eta * max(0.0, top - floor))
        return v0 + (v_seg - v0) * min(1.0, (s - foot) / max(s_j - foot, 1e-3))

    run = []
    for s in samples:
        x, z, h, (gy, normal) = ground_at(s)
        xa, za, _, (ya, _) = ground_at(max(0.0, s - 0.25))
        xb, zb, _, (yb, _) = ground_at(s + 0.25)
        t = np.array([xb - xa, yb - ya, zb - za])
        t /= np.linalg.norm(t)
        v = speed_at(s, gy)
        fwd = -t if reversed_board else t
        up = normal - np.dot(normal, fwd) * fwd
        up /= np.linalg.norm(up)
        right = np.cross(up, fwd)
        a = q_basis(right, up, fwd)
        run.append(dict(s=s, p=np.array([x, gy + NODE_ABOVE_GROUND, z]), v=t * v / 30, a=a, b=q_mul(a, rel),
                        speed=v))
    # Times: trapezoid over the run-in, then on to the recorded part's first node.
    t_acc, times = 0.0, [0.0]
    for i in range(1, len(run)):
        ds = np.linalg.norm(run[i]['p'] - run[i - 1]['p'])
        t_acc += ds / ((run[i]['speed'] + run[i - 1]['speed']) / 2)
        times.append(t_acc)
    ds = np.linalg.norm(first['p'] - run[-1]['p'])
    t_first = t_acc + ds / ((run[-1]['speed'] + v_seg) / 2)
    frames = [round(t * 30) for t in times]
    nodes = []
    for i, r in enumerate(run):
        f = 0 if i == 0 else max(1, frames[i] - frames[i - 1])
        nodes.append((r['p'], r['v'], q_pack(r['a']), q_pack(r['b']), (f << 24) | b12, e_run, None))
    f_first = max(1, round(t_first * 30) - frames[-1])
    for i, n in enumerate(placed):
        d = n['d'] if i else ((f_first << 24) | (n['d'] & 0x00FFFFFF))
        nodes.append((n['p'], n['v'], q_pack(n['a']), q_pack(n['b']), d, n['e'], n['ev']))
    return nodes


# ---- arena writing -----------------------------------------------------------------------------------------
def _pad(buf: bytearray, align=16):
    while len(buf) % align:
        buf.append(0xDE)


def aipath_body(paths):
    """The AIPATH object: {count, 0x10, DEDEDEDE x2}, the 0x60 records, then each path's nodes and events."""
    head = bytearray(struct.pack('>II', len(paths), 0x10) + b'\xde' * 8)
    recs_at = len(head)
    body = bytearray(head + bytes(0x60 * len(paths)))
    for i, nodes in enumerate(paths):
        rec_at = recs_at + i * 0x60
        _pad(body)
        nodes_at = len(body)
        events = [n[6] for n in nodes if n[6] is not None]
        events_at = nodes_at + 44 * len(nodes)
        events_at += (-events_at) % 16
        ev_i = 0
        for j, (p, v, a, b, d, e, ev) in enumerate(nodes):
            at = nodes_at + 44 * j
            c = 0
            if ev is not None:
                c = events_at + 40 * ev_i - at
                ev_i += 1
                d = (d & ~0xFF) | 1
            elif d & 0xFF == 1:
                raise ValueError('authored route: kind-1 node without an event')
            body += struct.pack('>6f5I', *(float(x) for x in p), *(float(x) for x in v), a, b, c, d, e)
        _pad(body)
        assert len(body) == events_at
        for ev in events:
            body += ev
        pos = np.array([n[0] for n in nodes])
        lo, hi = pos.min(0), pos.max(0)
        key = KEY_PREFIX + bytes(10) + bytes([i])
        struct.pack_into('>4f4f', body, rec_at, *lo, 1.0, *hi, 1.0)
        body[rec_at + 0x20:rec_at + 0x30] = key
        struct.pack_into('>8I', body, rec_at + 0x30, nodes_at - rec_at, len(nodes), events_at - rec_at, 0, 0, 7,
                         0x3FFFFFFF, 0xFFFFFFFF)
    _pad(body)
    return bytes(body)


def arena(template: bytes, body: bytes) -> bytes:
    """template (a Skate 2 route arena: header, 0x00EB0008, AIPATH, export table, dictionary) with its AIPATH object
    replaced by body and a fresh export id."""
    count, dic = struct.unpack_from('>I', template, 0x20)[0], struct.unpack_from('>I', template, 0x30)[0]
    objs = [list(struct.unpack_from('>6I', template, dic + i * 0x18)) for i in range(count)]
    if [o[5] for o in objs] != [0x00EB0008, AIPATH_TYPE, EXPORTS] or dic != objs[2][0] + objs[2][2] or \
            len(template) != dic + 0x18 * count:
        raise ValueError('authored route: unexpected template arena layout')
    a_at = objs[1][0]
    exports = bytearray(template[objs[2][0]:objs[2][0] + objs[2][2]])
    if struct.unpack_from('>I', exports, 0)[0] != 1 or struct.unpack_from('>I', exports, 0x24)[0] != AIPATH_TYPE:
        raise ValueError('authored route: unexpected export table')
    struct.pack_into('>Q', exports, 0x1C, EXPORT_ID)
    out = bytearray(template[:a_at]) + body
    objs[1][2] = len(body)
    objs[2][0] = len(out)
    out += exports
    new_dic = len(out)
    for o in objs:
        out += struct.pack('>6I', *o)
    old_size = len(template)
    for at in range(0, a_at, 4):
        w = struct.unpack_from('>I', out, at)[0]
        if w == dic and at == 0x30:
            struct.pack_into('>I', out, at, new_dic)
        elif w == old_size:
            struct.pack_into('>I', out, at, len(out))
    return bytes(out)


def authored_route(recordings, triangles, spawn, spawn_fwd, marker, spot_box):
    """The route file (Skate 2 key form) for Elementary S.K.A.T.E.: one path per SEGMENTS entry."""
    ground = Ground(triangles)
    lane = run_in_lane(ground, spawn, spawn_fwd, marker)
    spot = dict(marker=marker, box=spot_box)
    paths = []
    for i, (trick, rec_name, path, first, pop, last) in enumerate(SEGMENTS):
        seg, k = segment(recordings, trick, rec_name, path, first, pop, last)
        paths.append(build_path(i, seg, k, ground, lane, spot))
    return arena(recordings[TEMPLATE_ROUTE], aipath_body(paths))


def game_site(game):
    """(spawn position, spawn facing, marker position, spot volume box, boundary box) of a Skate 2 S.K.A.T.E. game
    (skate2_skate_goals.Skate) from its hull: TurnBasedAttemptSpawnPoint, its first VisualIndicators locator, the
    SpotVolumes volume holding the marker, the challenge boundary."""
    import build_skate2_goals as G
    from vlt64 import h64
    locs, boxes = {}, {}
    for h in game.hull_sources:
        xsf = game.missions.get(f'data/content/missions/{h}/cSim_Global.xsf')
        if xsf is None:
            continue
        for _, name, _, m in G.cell_contents(xsf)[0]:
            locs[name] = m
            locs.setdefault(name.split('::')[-1], m)
        for _, _, (arena_, _) in G.assets(xsf):
            boxes.update(G.eb0019_boxes(arena_))
    kind, spawn_name = game.local[h64('TurnBasedAttemptSpawnPoint')]
    if kind != 'str' or spawn_name not in locs:
        raise ValueError(f'authored route: spawn locator {spawn_name!r} not in the hull')
    m = locs[spawn_name]
    spawn, fwd = (m[12], m[13], m[14]), (m[8], m[9], m[10])
    if not game.indicators or game.indicators[0] not in locs:
        raise ValueError('authored route: no marker locator')
    m = locs[game.indicators[0]]
    marker = (m[12], m[13], m[14])
    kind, blob = game.local[h64('SpotVolumes')]
    raw = blob.raw
    if raw[:2] == b'\0\0':
        ids = [struct.unpack_from('>Q', raw, 8)[0]]
    else:
        n, _, stride = struct.unpack_from('>HHH', raw, 0)
        ids = [struct.unpack_from('>Q', raw, 8 + stride * i + 8)[0] for i in range(n)]
    spots = [boxes[i] for i in ids if i in boxes and boxes[i][0][0] <= marker[0] <= boxes[i][1][0] and
             boxes[i][0][2] <= marker[2] <= boxes[i][1][2]]
    if len(spots) != 1:
        raise ValueError(f'authored route: {len(spots)} spot volumes hold the marker')
    spot = (np.array(spots[0][0]), np.array(spots[0][1]))
    boundary = boxes[game.boundary[0]]
    return spawn, fwd, marker, spot, boundary


def route_for_game(game, routes, dlc_source):
    """The authored route file (Skate 2 key form) for game, read from its DLC package's world stream collision."""
    import build_skate2_goals as G
    if game.source != SOURCE:
        raise ValueError(f'authored route: none for {game.source}')
    spawn, fwd, marker, spot, boundary = game_site(game)
    files = G.read_archive(G.find_dlc_package(dlc_source, game.package),
                           lambda n: n.startswith(f'data/content/world/stream/{STREAM}/') and '/cSim_' in n and
                           n.endswith('.xsf'))
    triangles = stream_triangles(files, boundary[0], boundary[1])
    return authored_route(routes, triangles, spawn, fwd, marker, spot)


def stream_triangles(stream_files, lo, hi, margin=10.0):
    """Static collision triangles of a DLC world stream (its cSim_*.xsf files) overlapping the x/z box."""
    from inspect_sfil import assets, dictionary
    from skate2_collision import static_triangles
    out = []
    for name, data in sorted(stream_files.items()):
        for _, _, (arena_, _) in assets(data, include_resource=False):
            try:
                tri = static_triangles(arena_, list(dictionary(arena_)), True)
            except ValueError:
                continue
            for points, _ in tri:
                p = np.asarray(points, dtype=np.float64)
                keep = ((p[:, :, 0].max(1) >= lo[0] - margin) & (p[:, :, 0].min(1) <= hi[0] + margin) &
                        (p[:, :, 2].max(1) >= lo[2] - margin) & (p[:, :, 2].min(1) <= hi[2] + margin))
                if keep.any():
                    out.append(p[keep])
    if not out:
        raise ValueError('authored route: no collision in the area')
    return np.concatenate(out)
