#!/usr/bin/env python3
"""Skate 2's per-area colour grading for New San Van (mods/skate2/area-looks-v1).

Skate 2 changes the look of the city from area to area (the Financial District, Lake Sherwin, Old Town,
the Waterfront, the mountain ...). It paints five render layers over the world with WorldPainter
(tools/skate2_worldpainter.py LAYERS): 0x13 rendering_colorcube, 0x19 rendering_fog, 0x1A rendering_sky,
0x1B rendering_exposure, 0x1C rendering_bloom. Lake Sherwin (Z_DT10) for instance paints cc_bkup1 /
fog_light / sky_bkup2 / exp_fefreeskate / bloom_exp3 where the Financial District around it paints
cc_financial / fog_financial / sky_financial / exp_lessbright / bloom_financial.

This builds the colour-cube part: the screen colour grade. Skate 2's colour_cube records (skater.vlt)
name a file per cube (cc_waterfront -> data/colourcubes/cc_waterfront.rgb in big/colourcubes.big); a
painted value is the index of a record name in Skate 2's paint-value table (tools/skate2_paint_values.json:
[index, name] in default.xex .rdata order from 0x820882B0; a repeated index keeps its last name). A cube file is a 32^3 RGB8 lookup in the Xbox 360 tiled order;
its axes are those of the postfx uber's 3D LUT (photo_fx.hlsl ps_uber: u = green, v = red flipped, w =
blue). cc_neutral.rgb is the identity cube, so each file offset's texel coordinates are read off it
(round(value * 31 / 255) per channel) and every cube is written in plain texture order.

Unpainted places (value 0) take the colour_cube class default record, which names cc_financial.rgb (an
Attrib lookup of a missing collection falls back to the class default; Skate 3's own colour_cube table
keeps only that default record, the same file).

Output: area_looks.bin
  'NSVLOOKS2\\0\\0\\0', u32 cubes, u32 tile resolution (64), u32 layers (5)
  cubes x (32-byte name, 32*32*32 RGBA8: x = green axis fastest, then y = red flipped, then z = blue)
  u32 tiles, tiles x (f32 centre x, f32 centre z, f32 half size, res*res bytes: cube index + 1, row = z, col = x)
  then fog, sky, exposure, bloom (RENDER_LAYERS) x (u32 eLayerID, u32 records, u32 floats per record, u32 tiles;
  records x (32-byte name, floats); tiles as above, codes = record index + 1)
plus manifest.json and AREA_LOOKS_COMPLETE_V1.

Usage: python tools/build_skate2_area_looks.py [--root out/build/relwithdebinfo] [--source "../Skate 2/data"]
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import struct
import sys
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_skate2_goals as G          # noqa: E402
import skate2_security_zones as Z        # noqa: E402
from attrib_vault import Vault           # noqa: E402
from inspect_sfil import assets, dictionary  # noqa: E402
from vlt64 import h64                    # noqa: E402

REPO = HERE.parent
STAGE = 'area-looks-v1'
MARKER = 'AREA_LOOKS_COMPLETE_V1'
MAGIC = b'NSVLOOKS2\0\0\0'
LAYER_COLOURCUBE = 0x13
LAYER_DISTRICTS = 0x0D
TILE_RES = 64
N = 32
# WorldPainter quadtree child order (dx, dz signs of children 0..3): the order the no-skate raster proves
# against the zone guards' patrol waypoints every goals build (manifest security_zones child_order).
CHILD_ORDER = Z.CHILD_ORDERS['z_then_x']
PLACES = ('Z_DT10', 'Z_DT16', 'Z_DT8_Matrix', 'Z_DT15_Library', 'F_WF_Lighthouse', 'F_OT_LedgePlaza',
          'F_UR_DoDropHotel', 'F_PJ_Plaza2')


def paint_names():
    """{Skate 2 paint value index: name} (skate2_paint_values.json, shipped with the installer's tools)."""
    table = json.loads((HERE / 'skate2_paint_values.json').read_text(encoding='utf-8'))
    return {v[0]: v[1] for v in table}


def cube_records(source):
    """{record name: file name} of Skate 2's colour_cube class (the class default as 'default')."""
    f = G.read_archive(Path(source) / 'db/db.big', lambda n: n.startswith('data/db/skater.'))
    v = Vault(f['data/db/skater.vlt'], f['data/db/skater.bin'])
    cls, fname = h64('colour_cube'), h64('filename')
    by_key = {}
    for r in v.records():
        if r.cls != cls:
            continue
        e = next((e for e in r.entries if e.key == fname), None)
        if e is not None:
            by_key[r.collection] = v.string(e.target)
    return by_key


def neutral_order(neutral):
    """File texel index -> texture index (x + 32 y + 1024 z), from the identity cube."""
    order = []
    seen = set()
    for i in range(N * N * N):
        r, g, b = neutral[3 * i:3 * i + 3]
        x, y, z = round(g * 31 / 255), 31 - round(r * 31 / 255), round(b * 31 / 255)
        t = x + N * y + N * N * z
        if t in seen:
            raise ValueError(f'cc_neutral is not a bijective identity cube (texel {i} repeats {x},{y},{z})')
        seen.add(t)
        order.append(t)
    return order


def decode_cube(data, order):
    out = bytearray(N * N * N * 4)
    for i, t in enumerate(order):
        out[4 * t:4 * t + 3] = data[3 * i:3 * i + 3]
        out[4 * t + 3] = 255
    return bytes(out)


def layer_tiles(root, layer):
    """[(centre x, centre z, half, nodes, values)] of one Skate 2 WorldPainter layer over New San Van."""
    out = []
    for cell in sorted(glob.glob(str(Path(root) / 'mods' / 'skate2' / 'world-support-gvr-v1' / 'cSim_*.xsf'))):
        for _, _, (arena, _) in assets(Path(cell).read_bytes()):
            objs = list(dictionary(arena))
            for o in objs:
                if o['kind'] != 0xEB000F:
                    continue
                tree, dic, key = struct.unpack_from('>IIQ', arena, o['pointer'])
                if key >> 32 != layer or key & 0xFFFFFFFF != 0x03E387C2:
                    continue
                t, d = objs[tree], objs[dic]
                tb = arena[t['pointer']:t['pointer'] + t['size']]
                db = arena[d['pointer']:d['pointer'] + d['size']]
                count = struct.unpack_from('>I', db, 4)[0]
                values = [struct.unpack_from('>I', db, struct.unpack_from('>I', db, 0x14 + 8 * i)[0])[0]
                          for i in range(count)]
                cx, cz = struct.unpack_from('>2f', tb, 0)
                half = struct.unpack_from('>f', tb, 16)[0]
                n, first = struct.unpack_from('>2I', tb, 32)
                nodes = [struct.unpack_from('>5H', tb, first + 10 * k) for k in range(n)]
                out.append((cx, cz, half, nodes, values))
    return out


def value_at(tiles, x, z):
    for cx, cz, half, nodes, values in tiles:
        if not (cx - half <= x < cx + half and cz - half <= z < cz + half):
            continue
        i, nx, nz, h = 0, cx, cz, half
        while i < len(nodes):
            c0, c1, c2, c3, v = nodes[i]
            kids = (c0, c1, c2, c3)
            if all(k == 0xFFFF for k in kids):
                return values[v] if v < len(values) else 0
            nxt = None
            for k, (sx, sz) in zip(kids, CHILD_ORDER):
                ax, az = nx + sx * h / 2, nz + sz * h / 2
                if k != 0xFFFF and abs(x - ax) <= h / 2 and abs(z - az) <= h / 2:
                    nxt = (k, ax, az, h / 2)
                    break
            if nxt is None:
                return 0
            i, nx, nz, h = nxt
    return None


def raster(tile, code_of):
    """TILE_RES x TILE_RES codes of one tile (row = z, column = x), children placed by CHILD_ORDER."""
    cx, cz, half, nodes, values = tile
    grid = bytearray([code_of(0)]) * (TILE_RES * TILE_RES)
    cell = 2 * half / TILE_RES
    stack = [(0, cx, cz, half)]
    while stack:
        i, x, z, h = stack.pop()
        if i >= len(nodes):
            continue
        c0, c1, c2, c3, v = nodes[i]
        kids = (c0, c1, c2, c3)
        if all(k == 0xFFFF for k in kids):
            code = code_of(values[v] if v < len(values) else 0)
            x0 = int(round((x - h - (cx - half)) / cell))
            z0 = int(round((z - h - (cz - half)) / cell))
            span = max(1, int(round(2 * h / cell)))
            for zz in range(max(0, z0), min(TILE_RES, z0 + span)):
                a, b = zz * TILE_RES + max(0, x0), zz * TILE_RES + min(TILE_RES, x0 + span)
                grid[a:b] = bytes([code]) * (b - a)
            continue
        for k, (sx, sz) in zip(kids, CHILD_ORDER):
            if k != 0xFFFF:
                stack.append((k, x + sx * h / 2, z + sz * h / 2, h / 2))
    return grid


# The other four render layers: Skate 2 eLayerID -> (record class, unpainted default record = the
# render_locations 'default' reference, floats kept per record). Fog: the 32-byte material_fog layout (rgba,
# exponent, start, strength, end); Skate 3's environment update turns it into g_FogK1 = (1 / (end - start),
# -start / (end - start), exponent) and g_FogColour = (rgb * strength, -strength) (sub_828012D0). Sky: the
# material_sky layout (tint rgb, saturation = sky_defaultPS m_params[1], pre-tone multiplier = m_params[0].y)
# and the sun glow scale (attribute 0xAE76DD20BF2AB742 = m_params[0].x, inherited). Exposure: the
# auto-exposure tuning block's last four floats (target, min, max, rate; Skate 3's evaluator sub_827F0D00
# clamps to them and src/ pins the maximum). Bloom: the five post_fx bloom floats.
RENDER_LAYERS = (
    (0x19, 'fog', 'material_fog', 'default', 8),
    (0x1A, 'sky', 'material_sky', 'default', 7),
    (0x1B, 'exposure', 'rendering', 'auto_exposure', 4),
    (0x1C, 'bloom', 'post_fx', 'bloom', 5),
)
A_SKY_SUN_SCALE = 0xAE76DD20BF2AB742


def render_record(src, cls, key, layer):
    """The floats one Skate 2 render record contributes (see RENDER_LAYERS), or None."""
    r = src.records.get((h64(cls), key))
    if r is None or r.layout is None:
        return None
    lay = src.bin[r.layout:r.layout + src.span(r.layout)]
    if layer == 'fog':
        return list(struct.unpack_from('>8f', lay, 0))
    if layer == 'sky':
        tint = list(struct.unpack_from('>5f', lay, 0))
        scale, c = None, key
        while c and scale is None:
            rr = src.records.get((h64(cls), c))
            if rr is None:
                break
            e = next((e for e in rr.entries if e.key == A_SKY_SUN_SCALE), None)
            if e is not None:
                scale = struct.unpack('>f', struct.pack('>I', e.value))[0]
            c = rr.parent
        return tint + [scale if scale is not None else 0.75, 0.0]
    if layer == 'exposure':
        return list(struct.unpack_from('>4f', lay, len(lay) - 16))
    return list(struct.unpack_from('>5f', lay, 0))


def build(root, source):
    names = paint_names()
    records = cube_records(source)
    default_file = records[h64('default')]
    cubes_big = G.read_archive(Path(source) / 'big/colourcubes.big')
    order = neutral_order(cubes_big['data/colourcubes/cc_neutral.rgb'])
    tiles = layer_tiles(root, LAYER_COLOURCUBE)
    if not tiles:
        raise ValueError('no colour cube paint (layer 0x13) in the New San Van cells')
    painted = sorted({v for t in tiles for v in t[4] if v})
    files, slots, unknown = [], {}, []

    def slot_of_file(fname):
        if fname not in slots:
            data = cubes_big.get(f'data/colourcubes/{fname}')
            if data is None or len(data) != N * N * N * 3:
                raise ValueError(f'colour cube {fname} missing from colourcubes.big')
            slots[fname] = len(files)
            files.append(fname)
        return slots[fname]
    value_slot = {0: slot_of_file(default_file)}
    for v in painted:
        name = names.get(v)
        fname = records.get(h64(name)) if name else None
        if fname is None:
            unknown.append(v)      # deleted from the project: resolves to no record, i.e. the default
            value_slot[v] = value_slot[0]
            continue
        value_slot[v] = slot_of_file(fname)
    out = bytearray(MAGIC + struct.pack('<3I', len(files), TILE_RES, 1 + len(RENDER_LAYERS)))
    for fname in files:
        out += fname.encode('ascii').ljust(32, b'\0')[:32]
        out += decode_cube(cubes_big[f'data/colourcubes/{fname}'], order)
    out += struct.pack('<I', len(tiles))
    for t in tiles:
        out += struct.pack('<3f', t[0], t[1], t[2]) + bytes(raster(t, lambda v: value_slot.get(v, value_slot[0]) + 1))
    # Fog, sky, exposure, bloom: per layer its records (the painted ones plus the unpainted default) and tiles.
    s2db = G.read_archive(Path(source) / 'db/db.big', lambda n: n.startswith('data/db/skater.'))
    src = G.vault_pair(s2db, 'data/db/skater', 'skate2:skater')
    layers_manifest, layer_tile_sets = {}, {}
    for layer_id, layer, cls, default_name, nf in RENDER_LAYERS:
        ltiles = layer_tiles(root, layer_id)
        lpainted = sorted({v for t in ltiles for v in t[4] if v})
        recs, idx, lunknown = [], {}, []

        def index_of(name):
            if name not in idx:
                vals = render_record(src, cls, h64(name), layer)
                if vals is None:
                    return None
                idx[name] = len(recs)
                recs.append((name, vals))
            return idx[name]
        vslot = {0: index_of(default_name)}
        if vslot[0] is None:
            raise ValueError(f'{layer}: no {cls}/{default_name} record in Skate 2')
        for v in lpainted:
            i = index_of(names[v]) if v in names else None
            if i is None:
                lunknown.append(names.get(v, v))
                i = vslot[0]
            vslot[v] = i
        out += struct.pack('<4I', layer_id, len(recs), nf, len(ltiles))
        for name, vals in recs:
            out += name.encode('ascii').ljust(32, b'\0')[:32] + struct.pack(f'<{nf}f', *vals[:nf])
        for t in ltiles:
            out += struct.pack('<3f', t[0], t[1], t[2]) + bytes(raster(t, lambda v: vslot.get(v, vslot[0]) + 1))
        layers_manifest[layer] = dict(records={n: [round(x, 4) for x in vals] for n, vals in recs},
                                      default=default_name, tiles=len(ltiles), unknown_values=lunknown)
        layer_tile_sets[layer] = ltiles
    # Where the named places sit (the manifest says what each one gets).
    locs = G.read_archive(Path(source) / 'big/globallocators.big')
    places = {}
    for _, data in locs.items():
        for k, n, _, m in G.eb0009_locators(data):
            if k == 'G' and n in PLACES:
                places[n] = (m[12], m[14])
    districts = layer_tiles(root, LAYER_DISTRICTS)
    where = {}
    for n, (x, z) in sorted(places.items()):
        v = value_at(tiles, x, z)
        row = dict(position=[round(x, 1), round(z, 1)], cube=files[value_slot.get(v or 0, value_slot[0])],
                   district=names.get(value_at(districts, x, z) or 0, 'none'))
        for layer, lt in layer_tile_sets.items():
            lv = value_at(lt, x, z)
            row[layer] = names.get(lv, lv) if lv else f"unpainted ({layers_manifest[layer]['default']})"
        where[n] = row
    manifest = dict(format='NSV_AREA_LOOKS_V2', cubes=files, tiles=len(tiles), tile_resolution=TILE_RES,
                    default=default_file, child_order='z_then_x', unknown_values=unknown,
                    painted={names.get(v, str(v)): files[value_slot[v]] for v in painted},
                    layers=layers_manifest, places=where, bytes=len(out), sha256=hashlib.sha256(out).hexdigest())
    return bytes(out), manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', type=Path, default=Path(os.environ.get('SKATE3_DEV_ROOT') or REPO / 'out/build/relwithdebinfo'))
    ap.add_argument('--source', type=Path, default=REPO.parent / 'Skate 2' / 'data')
    # The installation holding the city cells (mods/skate2/world-support-gvr-v1; default --root): the
    # installer's stage holds them only when it rebuilds the city.
    ap.add_argument('--city-root', type=Path)
    args = ap.parse_args()
    data, manifest = build(args.city_root or args.root, args.source)
    stage = args.root / 'mods' / 'skate2' / STAGE
    stage.mkdir(parents=True, exist_ok=True)
    (stage / 'area_looks.bin').write_bytes(data)
    (stage / 'manifest.json').write_text(json.dumps(manifest, indent=1))
    (stage / MARKER).write_text('area-looks-v1\n')
    print(f"area looks: {len(manifest['cubes'])} colour cubes over {manifest['tiles']} tiles, "
          f"{len(data)} bytes -> {stage}")
    for n, w in manifest['places'].items():
        print(f"  {n:16s} {w['district']:19s} {w['cube']:18s} {w['fog']:15s} {w['sky']:15s} {w['exposure']:16s} {w['bloom']}")


if __name__ == '__main__':
    main()
