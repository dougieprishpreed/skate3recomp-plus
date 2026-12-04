"""Skate 2's no-skate zones: the security guards that patrol New San Van's guarded spots.

Skate 2 keeps its guards in challenges under 'no_skate_zones' (ChallengeType 17, the same enum value in
Skate 3): dt_9_theatre, dt_2, downtown_artdeco, downtown_tiered, dt_madridplaza, mcz_mongocorp_hq,
ot_01_cityhall (and svm_01_top_of_mountain / livingworld_testbed without guards). Each zone names the
patrol waypoint structures of its spot ('DIST_Downtown|DT09_New_waypoint_structure2_Patrol2|0x...';
EB001A interaction payloads, present in the installed New San Van cells) and spawns
livingworld_entities/security_nsz01/02 on them (Sk8::Challenge::tSpawnLivingWorldOnWaypointInfo,
0x30 per element: entity RefSpec, waypoint structure id with its debug name, count). The group sets
IgnorePrereqForLivingWorld and asset load type 2. Skate 3 dropped every zone record but kept the
engine: the challenge manager's living-world pass (sub_82553DD0 -> sub_825543E0 / sub_8254D8E0) reads
the same attribute, and the zone stategraph challenge_stategraph/no_skate_zones still ships.

Goals that happen inside a zone (Hit And Bounce: 'Don't get busted') fail through their own objective
triggers when a guard catches the player; the guards themselves are the zone's.

The guards are prepared by tools/build_skate2_livingworld.py (ZONE_GUARDS, renamed nsv_s2_<name>).
"""
from __future__ import annotations

import struct

import build_skate2_goals as G
from vlt64 import h64

GROUP = 'nsv_no_skate_zones'
S2_PARENT = 'no_skate_zones'
LW_PREFIX = 'nsv_s2_'
A_SPAWN_ON_WAYPOINT = 0x0CBE4B5EE9580E8D
A_SPAWN_CHARACTERS = 0x555C505A36C3353A        # Sk8::Challenge::tGlobalSpawnCharacterInfo
SPAWN_CHAR_STRIDE = 0x28
A_DISABLED = 0xFD40E4A31027C984                # global data bool (true on default: not created)
A_LW_MANAGEMENT = 0x9154A9B65BBAA7B9           # Sk8::Challenge::tLivingWorldManagement (default 63)
A_ASSET_LOAD_TYPE = 0xC410489AC117B97E
A_IGNORE_PREREQ_LW = h64('IgnorePrereqForLivingWorld')
A_ZONE_GD_A279 = 0xA279F685D23709F4            # Skate 2 no_skate_zones global data bool (true)
A_STATE_GRAPH = h64('StateGraph')
ZONE_TYPE = 17                                 # eChallengeTypes: no-skate zone (Skate 2 and Skate 3)
SPAWN_STRIDE = 0x30
LW_ENTITIES = h64('livingworld_entities')
GUARDS = ('security_nsz01', 'security_nsz02')
SKIPPED = ('livingworld_testbed',)              # Skate 2's AI test zone (no New San Van spot)


def s2_zones(s2):
    """[(name, spawn Blob, {type keys})] of Skate 2's guarded zones, in name order."""
    names = {}
    for (cls, coll), r in s2.records.items():
        for e in r.entries:
            if e.key == h64('Name') and e.target is not None:
                names[coll] = s2.string(e.target)
    zones = []
    for (cls, coll), r in sorted(s2.records.items(), key=lambda kv: names.get(kv[0][1], '')):
        if cls != G.CH or r.parent != h64(S2_PARENT) or names.get(coll) in SKIPPED:
            continue
        spawn = next((e for e in r.entries if e.key == A_SPAWN_ON_WAYPOINT), None)
        if spawn is None:
            continue
        kind, blob = s2.entry_value(spawn)
        zones.append((names[coll], blob, spawn.type, spawn.flags))
    return zones


def spawn_elements(blob):
    """[(entity key, waypoint id, debug name, count)] of a tSpawnLivingWorldOnWaypointInfo array."""
    n, cap, stride = struct.unpack_from('>HHH', blob.raw, 0)
    if stride != SPAWN_STRIDE or n != cap or len(blob.raw) < 8 + n * stride:
        raise ValueError('unexpected tSpawnLivingWorldOnWaypointInfo layout')
    ptrs = dict(blob.ptrs)
    out = []
    for i in range(n):
        at = 8 + i * stride
        cls, entity = struct.unpack_from('>QQ', blob.raw, at)
        waypoint = struct.unpack_from('>Q', blob.raw, at + 0x20)[0]
        count = struct.unpack_from('>I', blob.raw, at + 0x28)[0]
        if cls != LW_ENTITIES:
            raise ValueError('zone spawn does not name a living-world entity')
        out.append((entity, waypoint, ptrs.get(at + 0x18, ''), count))
    return out


def renamed_spawn(blob):
    """The spawn array with each guard entity renamed to its prepared New San Van record."""
    raw = bytearray(blob.raw)
    known = {h64(g): h64(LW_PREFIX + g) for g in GUARDS}
    for i, (entity, _, _, _) in enumerate(spawn_elements(blob)):
        if entity not in known:
            raise ValueError(f'zone spawns entity {entity:016X}, not one of the prepared guards {GUARDS}')
        struct.pack_into('>Q', raw, 8 + i * SPAWN_STRIDE + 8, known[entity])
    return G.Blob(bytes(raw), list(blob.ptrs))


def entry_type(main, cls, coll, key):
    e = next(e for e in main.record(cls, coll).entries if e.key == key)
    return e.type, e.flags


def build_zone_records(main, framework, s2, locations=None):
    """(bank records, framework records, {zone: local record}, manifest rows)."""
    zones = s2_zones(s2)
    if not zones:
        raise ValueError('no Skate 2 no-skate zones with guard spawns')
    name_t = entry_type(main, 'challenges', 'default', h64('Name'))
    sg_t = entry_type(main, 'challenges', 'gotos', A_STATE_GRAPH)
    type_t = entry_type(main, G.GD, 'gotos', h64('ChallengeType'))
    world_t = entry_type(main, G.GD, 'ots_dwtn_01', h64('World'))
    gref_t = entry_type(main, 'challenges', 'default', G.A_GLOBAL_REF)
    lref_t = entry_type(main, 'challenges', 'default', G.A_LOCAL_REF)
    bool_t = (G.T['EA::Reflection::Bool'], 0x4000)
    spawn_chars_t = entry_type(main, G.GD, 'photo_dwtn_01', A_SPAWN_CHARACTERS)
    lw_t = entry_type(main, G.GD, 'default', A_LW_MANAGEMENT)
    loc_t = entry_type(main, G.GD, 'ots_dwtn_01', h64('Location'))
    bank = [
        G.Rec('challenges', GROUP, h64(G.ROOT), [
            (h64('Name'), *name_t, G.v_str(GROUP)),
            (G.A_GLOBAL_REF, *gref_t, G.refspec('challenge_global_data', GROUP)),
            (G.A_LOCAL_REF, *lref_t, G.vaulted('challenge_local_data', GROUP)),
            (A_STATE_GRAPH, *sg_t, G.vaulted('challenge_stategraph', 'no_skate_zones')),
            (A_IGNORE_PREREQ_LW, *bool_t, G.v_int(G.BOOL_TRUE)),
            (A_ASSET_LOAD_TYPE, h64('Sk8::Challenge::eChallengeAssetLoadType'), 0x4000, G.v_int(2))],
            source="Skate 2 no_skate_zones (group)"),
        G.Rec('challenge_global_data', GROUP, h64(G.ROOT), [
            (h64('ChallengeType'), *type_t, G.v_int(ZONE_TYPE)),
            (A_ZONE_GD_A279, *bool_t, G.v_int(G.BOOL_TRUE)),
            # FD40E4A31027C984 false, as every live Skate 3 group (default sets it true; log 386: zones and
            # Hall of Meat goals, the two kinds that inherited true, were never created).
            (A_DISABLED, *bool_t, G.v_int(0)),
            # Log 383: the living-world pass (sub_82553DD0) queries its challenges by the name
            # 'IgnorePrereqForLivingWorld' (0x822386A0) and ran only for goals with character spawns;
            # Skate 3 reads such prerequisite switches from global data (IgnorePrereqForGlobalStart).
            (A_IGNORE_PREREQ_LW, *bool_t, G.v_int(G.BOOL_TRUE)),
            # Living-world management 0 (Skate 2's c_3a_01_street_gvr): log 384 had no peds at all at
            # City Hall once the zones were live; the default (63) is a running challenge's clean-up.
            (A_LW_MANAGEMENT, *lw_t, G.v_int(0)),
            (h64('World'), *world_t, G.world_ref(G.WORLD_KEY))],
            source="Skate 2 no_skate_zones global data"),
    ]
    fw = [G.Rec('challenge_local_data', GROUP, h64(G.ROOT), [], source='Skate 2 no_skate_zones local data')]
    locals_, rows = {}, []
    for s2_name, blob, spawn_type, spawn_flags in zones:
        n = 'nsv_nsz_' + s2_name
        if len(n) > G.HULL_NAME_MAX:
            raise ValueError(f'{n}: zone names follow the collection naming contract')
        spawn = ('blob', renamed_spawn(blob))
        bank.append(G.Rec('challenges', n, h64(GROUP), [
            (h64('Name'), *name_t, G.v_str(n)),
            (G.A_GLOBAL_REF, *gref_t, G.refspec('challenge_global_data', n)),
            (G.A_LOCAL_REF, *lref_t, G.vaulted('challenge_local_data', n)),
            (A_SPAWN_ON_WAYPOINT, spawn_type, spawn_flags, spawn)],
            source=f'Skate 2 {s2_name}'))
        # The living-world pass may read the spawns from either record: global data carries them too.
        # Log 385: Skate 3 creates only challenges with a Location (no zone was ever offered or queried).
        loc = [(h64('Location'), *loc_t, G.v_str(locations[s2_name]))] if locations else []
        bank.append(G.Rec('challenge_global_data', n, h64(GROUP), loc + [
            (h64('World'), *world_t, G.world_ref(G.WORLD_KEY)),
            (A_SPAWN_ON_WAYPOINT, spawn_type, spawn_flags, spawn),
            # An empty character-spawn array: every challenge the pass ran for in log 383 had one.
            (A_SPAWN_CHARACTERS, *spawn_chars_t, ('blob', G.Blob(struct.pack('>HHHH', 0, 0, SPAWN_CHAR_STRIDE, 0))))],
            source=f'Skate 2 {s2_name} global data'))
        locals_[n] = G.Rec('challenge_local_data', n, h64(GROUP), [], source=f'Skate 2 {s2_name} local data')
        rows.append(dict(name=n, source=s2_name, collection_key=f'{h64(n):016X}',
                         location=(locations or {}).get(s2_name), spawns=[
            dict(guard=LW_PREFIX + next(g for g in GUARDS if h64(g) == entity), waypoint=f'{waypoint:016X}',
                 waypoint_name=debug, count=count)
            for entity, waypoint, debug, count in spawn_elements(blob)]))
    return bank, fw, locals_, rows


def prepared_guards(root):
    """{(class key, collection key)} of the New San Van living-world records the zones spawn; they ship
    in the NSV records package (tools/build_skate2_livingworld.py, then tools/build_nsv_dlc.py)."""
    import json
    from pathlib import Path
    path = Path(root) / 'mods' / 'skate2' / 'livingworld-v1' / 'vault_records.json'
    if not path.is_file():
        raise ValueError(f'{path} missing: run tools/build_skate2_livingworld.py first (zone guards)')
    records = json.loads(path.read_text(encoding='ascii'))['records']
    have = {(h64(r['class']), h64(r['collection'])) for r in records}
    for g in GUARDS:
        if (LW_ENTITIES, h64(LW_PREFIX + g)) not in have:
            raise ValueError(f'{LW_PREFIX + g} not prepared: rerun tools/build_skate2_livingworld.py '
                             'and tools/build_nsv_dlc.py')
    return {k for k in have if k[0] == LW_ENTITIES}


POINT_SIZE = 0x60                               # EB001A interaction payload point; its structure id at +0x38
POINT_ID_AT = 0x38


def waypoint_positions(root, ids):
    """{waypoint structure id: (x, y, z)} from the installed New San Van cells (EB001A payloads:
    +0 point count, +12 first point; a point's centre first, its structure id at +0x38)."""
    import glob
    from pathlib import Path
    from inspect_sfil import assets, dictionary
    want, found = set(ids), {}
    cells = sorted(glob.glob(str(Path(root) / 'mods' / 'skate2' / 'world-support-gvr-v1' / 'cSim_*.xsf')))
    if not cells:
        raise ValueError('New San Van cells (world-support-gvr-v1) are required for the zone locations')
    for cell in cells:
        for _, _, (arena, _) in assets(Path(cell).read_bytes(), include_resource=False):
            for o in dictionary(arena):
                if o['kind'] != 0xEB001A:
                    continue
                data = arena[o['pointer']:o['pointer'] + o['size']]
                points, _, _, first, _ = struct.unpack_from('>5I', data)
                for i in range(points):
                    at = first + POINT_SIZE * i
                    key = struct.unpack_from('>Q', data, at + POINT_ID_AT)[0]
                    if key in want and key not in found:
                        found[key] = struct.unpack_from('>3f', data, at)
    return found


LAYER_SECURITY = 6                    # Skate 2 eLayerID: no-skate / high-alert paint
AREA_CODES = {39: 1, 48: 2, 147: 3, 148: 4}   # NoSkateZone_Area, _Buffer, HighAlert_Area, _Buffer
RASTER_MAGIC = b'NSVNOSKATE1\0'
# Child order candidates for EB0010 nodes (dx, dz signs of children 0..3); the one that puts the most zone
# patrol waypoints inside no-skate paint is used (build-time proof, reported in the manifest).
CHILD_ORDERS = {'x_then_z': ((-1, -1), (1, -1), (-1, 1), (1, 1)), 'z_then_x': ((-1, -1), (-1, 1), (1, -1), (1, 1)),
                'x_then_z_flip': ((-1, 1), (1, 1), (-1, -1), (1, -1)), 'z_then_x_flip': ((-1, 1), (-1, -1), (1, 1), (1, -1))}


def security_tiles(root):
    """[(centre x, centre z, half size, nodes, values)] of New San Van's layer-6 paint (EB000F/EB0010/EB0011:
    tile centre and half size, then 10-byte nodes: 4 u16 children (0xFFFF none) + u16 dictionary index)."""
    import glob
    from pathlib import Path
    from inspect_sfil import assets, dictionary
    out = []
    for cell in sorted(glob.glob(str(Path(root) / 'mods' / 'skate2' / 'world-support-gvr-v1' / 'cSim_*.xsf'))):
        for _, _, (arena, _) in assets(Path(cell).read_bytes()):
            objs = list(dictionary(arena))
            for o in objs:
                if o['kind'] != 0xEB000F:
                    continue
                tree, dic, key = struct.unpack_from('>IIQ', arena, o['pointer'])
                if key >> 32 != LAYER_SECURITY or key & 0xFFFFFFFF != 0x03E387C2:
                    continue
                t, d = objs[tree], objs[dic]
                tb = arena[t['pointer']:t['pointer'] + t['size']]
                db = arena[d['pointer']:d['pointer'] + d['size']]
                count = struct.unpack_from('>I', db, 4)[0]
                values = [struct.unpack_from('>I', db, struct.unpack_from('>I', db, 0x14 + 8 * i)[0])[0]
                          for i in range(count)]
                if not any(v in AREA_CODES for v in values):
                    continue
                cx, cz = struct.unpack_from('>2f', tb, 0)
                half = struct.unpack_from('>f', tb, 16)[0]
                n, first = struct.unpack_from('>2I', tb, 32)
                nodes = [struct.unpack_from('>5H', tb, first + 10 * k) for k in range(n)]
                out.append((cx, cz, half, nodes, values))
    return out


def raster_tile(tile, order, size=128):
    """size x size area codes (row = z, column = x) of one tile, children placed by order."""
    cx, cz, half, nodes, values = tile
    grid = bytearray(size * size)
    cell = 2 * half / size
    stack = [(0, cx, cz, half)]
    while stack:
        i, x, z, h = stack.pop()
        if i >= len(nodes):
            continue
        c0, c1, c2, c3, v = nodes[i]
        kids = (c0, c1, c2, c3)
        if all(k == 0xFFFF for k in kids):
            code = AREA_CODES.get(values[v] if v < len(values) else 0, 0)
            if code:
                x0 = int(round((x - h - (cx - half)) / cell))
                z0 = int(round((z - h - (cz - half)) / cell))
                span = max(1, int(round(2 * h / cell)))
                for zz in range(max(0, z0), min(size, z0 + span)):
                    grid[zz * size + max(0, x0):zz * size + min(size, x0 + span)] = bytes([code]) * (min(size, x0 + span) - max(0, x0))
            continue
        for k, (sx, sz) in zip(kids, order):
            if k != 0xFFFF:
                stack.append((k, x + sx * h / 2, z + sz * h / 2, h / 2))
    return grid


def no_skate_raster(root, patrol_points):
    """(file bytes, order name, patrol points inside no-skate paint, total): New San Van's no-skate and
    high-alert areas at 1 m, for src/ (the zone guards' area query, sub_826B8038)."""
    tiles = security_tiles(root)
    if not tiles:
        raise ValueError('no layer-6 (no-skate) paint in the New San Van cells')

    def code_at(grids, x, z):
        for (cx, cz, half, _, _), g in zip(tiles, grids):
            if cx - half <= x < cx + half and cz - half <= z < cz + half:
                return g[int(z - (cz - half)) * 128 + int(x - (cx - half))]
        return 0
    best = None
    for name, order in CHILD_ORDERS.items():
        grids = [raster_tile(t, order) for t in tiles]
        inside = sum(1 for (x, _, z) in patrol_points if code_at(grids, x, z) in (1, 2))
        if best is None or inside > best[2]:
            best = (name, grids, inside)
    name, grids, inside = best
    out = bytearray(RASTER_MAGIC + struct.pack('<I', len(tiles)))
    for (cx, cz, half, _, _), g in zip(tiles, grids):
        out += struct.pack('<3f', cx, cz, half) + bytes(g)
    return bytes(out), name, inside, len(patrol_points)


def zone_markers(s2, root, markers):
    """{zone: Skate 2 named-place marker nearest its first patrol waypoint}. markers: {name: matrix}."""
    zones = s2_zones(s2)
    firsts = {name: spawn_elements(blob)[0][1] for name, blob, _, _ in zones}
    pos = waypoint_positions(root, firsts.values())
    out = {}
    for name, wid in firsts.items():
        if wid not in pos:
            raise ValueError(f'{name}: patrol waypoint {wid:016X} not in the New San Van cells')
        x, _, z = pos[wid]
        out[name] = min(markers, key=lambda n: (markers[n][12] - x) ** 2 + (markers[n][14] - z) ** 2)
    return out
