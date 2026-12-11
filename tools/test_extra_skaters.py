#!/usr/bin/env python3
"""Check the playable extras tools/build_nsv_dlc.py adds (EXTRA_SKATERS) against Skate 3's data and the
native filter list (needs local game data; skipped without it).

Each extra must: have a marquee skater recipe (data/content/recipe/marquee/<model>.recipe in marquee.big) and
model folder, or one the package derives (DERIVED_MARQUEE: every kept model file present, the dropped comps
gone); have its name label in LANGUAGE_English_Global; not already be a characters_marquee record; sit under
the 'ip' group like Cuz; build a record of Cuz's shape (20-byte layout: model, label, Bool 1); and be in
src/skate3_nsv_menu.cpp kExtraSkaters (the unlock filter), which must hold nothing else. Every retail marquee
recipe must rebuild byte for byte through tools/marquee_recipe.py.
Usage (repository root): python tools/test_extra_skaters.py
"""
from __future__ import annotations

import re
import struct
import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_nsv_dlc as dlc  # noqa: E402
import build_skate2_goals as goals  # noqa: E402
import marquee_recipe  # noqa: E402
import rx2_bones  # noqa: E402
import rx2_texture  # noqa: E402
import skate2_goal_intros  # noqa: E402
import skate2_scene_anims as anims  # noqa: E402
import world_archive  # noqa: E402
from world_archive import decode_archive_payload  # noqa: E402
from vlt64 import h64  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get('SKATE3_DEV_ROOT') or REPO / 'out' / 'build' / 'relwithdebinfo') / 'game' / 'data'
CLASS = h64('characters_marquee')


def decode_archive_payload_any(raw):
    return skate2_goal_intros.decode_payload(raw)


def skin_normal_alpha(texture):
    """Mean alpha (0..1) of a DXT5 texture's texel blocks (the X a skin normal map keeps there: ~0.5)."""
    import numpy as np
    res = struct.unpack_from('>I', texture, 0x44)[0]
    size = [x for x in rx2_bones.sections(texture) if x[5] == 0x00010031][0][2]
    blocks = rx2_texture._swap16(np.frombuffer(texture, dtype=np.uint8)[res:res + size].reshape(-1, 16).copy())
    used = blocks[np.any(blocks != 0, axis=1)]
    return float((used[:, 0].astype(float) + used[:, 1]).mean() / 510)


def rx2_bones_selftest():
    """rx2_bones.remap on a synthetic model: merge into a later bone, rename with a rig matrix, palette moves."""
    import struct as st
    names = ['Hips', 'Eyelids', 'Head', 'LeftHandThumb']
    mats = [bytes([i]) * 64 for i in range(4)]
    base, msz = 0x100, 0x40
    matrices, block = 0x40, 0x40 + 64 * 4
    name_offsets = block + 8
    strings = name_offsets + 16
    text = b''.join(n.encode() + b'\0' for n in names)
    size = strings + len(text) + 16
    mesh = base + size + 0x10
    data = bytearray(mesh + 0x80)
    st.pack_into('>I', data, 0x20, 2)
    st.pack_into('>I', data, 0x30, 0x40)
    st.pack_into('>6I', data, 0x40, base, 0, size, 0, 16, rx2_bones.MODEL)
    st.pack_into('>6I', data, 0x58, mesh, 0, 0x80, 0, 16, rx2_bones.MESH)
    st.pack_into('>4I4H', data, base + 0x20, matrices, block, name_offsets, strings, 3, 1, 4, 1)
    data[base + matrices:base + matrices + 256] = b''.join(mats)
    at = strings
    for i, n in enumerate(names):
        st.pack_into('>I', data, base + name_offsets + 4 * i, at)
        at += len(n) + 1
    data[base + strings:base + strings + len(text)] = text
    st.pack_into('>2I', data, mesh + 0x48, 4, 0x70)
    st.pack_into('>4H', data, mesh + 0x70, 0, 1, 2, 3)
    rig = {'lefthandthumb1': b'\x77' * 64}
    out = rx2_bones.remap(bytes(data), {'eyelids': 'Head', 'lefthandthumb': 'LeftHandThumb1'}, rig)
    got = rx2_bones.bones(out)
    want = [('Hips', mats[0]), ('Head', mats[2]), ('LeftHandThumb1', rig['lefthandthumb1'])]
    if got != want or rx2_bones.palettes(out) != [[0, 1, 1, 2]] or len(out) != len(data):
        return f'rx2_bones.remap self-test: {[(n, m[:1]) for n, m in got]}, palettes {rx2_bones.palettes(out)}'
    return None


def main():
    db_big, marquee, boot = DATA / 'big' / 'db.big', DATA / 'content' / 'marquee.big', DATA / 'big' / 'miscboot.big'
    if not (db_big.is_file() and marquee.is_file() and boot.is_file()):
        print('SKIP: no local Skate 3 data')
        return 0
    errors = []
    db = goals.read_archive(db_big, lambda n: n.startswith('data/db/skatercollections.'))
    s3 = goals.vault_pair(db, 'data/db/skatercollections', 's3:skatercollections')
    names = set(goals.read_archive_raw(marquee, lambda n: True))
    labels = {}
    for path, data in goals.read_archive(boot, lambda n: 'LANGUAGE_English_Global' in n).items():
        if 'HISTOGRAM' not in path:
            labels.update(goals.read_label_table(data))
    cuz = s3.records[(CLASS, h64('cuz'))]
    if cuz.parent != dlc.PARENT_OTHER_SKATERS or (CLASS, dlc.PARENT_OTHER_SKATERS) not in s3.records:
        errors.append('Cuz is not under the characters_marquee group the extras use')
    if s3.records[(CLASS, h64('rob_dyrdek'))].parent != dlc.PARENT_PRO_SKATERS or \
            not set(dlc.EXTRA_PROS) <= {c for c, _, _ in dlc.EXTRA_SKATERS}:
        errors.append('Rob Dyrdek is not under the pros group the extra pros use, or a pro is not an extra')
    recipes = goals.read_archive_raw(marquee, lambda n: n.startswith('data/content/recipe/marquee/') and
                                     n.endswith('.recipe'))
    for path, raw in recipes.items():
        data = decode_archive_payload(raw)
        try:
            if marquee_recipe.build(marquee_recipe.parse(data)) != data:
                errors.append(f'{path}: recipe does not rebuild byte for byte')
        except ValueError as ex:
            errors.append(f'{path}: {ex}')
    derived = dlc.derived_marquee_files(DATA)
    recipes_tex = goals.read_archive_raw(marquee, lambda n: n.startswith('data/content/marquee/texture/'))
    misc_data = (DATA / 'big' / 'miscload.big').read_bytes()
    cloth_files = {e.name: skate2_goal_intros.decode_payload(misc_data[e.offset:e.offset + e.size])
                   for e in world_archive.entries(misc_data) if e.name.startswith('data/ropa2/')}
    cloth_copies = 0
    for name, (source, drop) in dlc.DERIVED_MARQUEE.items():
        files = dict(derived.get(name, []))
        recipe = files.get(f'data/content/recipe/marquee/{name}.recipe')
        if recipe is None:
            errors.append(f'{name}: not derived from {source}')
            continue
        r = marquee_recipe.parse(recipe)
        if r.name != name or {c.name for c in r.comps} & set(drop):
            errors.append(f'{name}: name {r.name}, comps {[c.name for c in r.comps]}')
        want = {f'data/content/marquee/model/{name}/{c.name}/0x{a:016x}.rx2' for c in r.comps for a in c.arenas}
        if want != {p for p in files if p.startswith('data/content/marquee/model/')}:
            errors.append(f'{name}: model files differ from the recipe')
        # Round 384: fresh ids (no arena shared with the source), skin-encoded Arm normal map for SKIN_NORMAL_FIX,
        # face files (when shipped) named after the recipe.
        src = marquee_recipe.parse(decode_archive_payload(recipes[f'data/content/recipe/marquee/{source}.recipe']))
        if {a for c in r.comps for a in c.arenas} & {a for c in src.comps for a in c.arenas}:
            errors.append(f'{name}: shares model file ids with {source}')
        if name in dlc.SKIN_NORMAL_FIX:
            # Every normal map of the Arm comp reads X from alpha: packaged re-encode / swizzle, or a shared map.
            arm = [c for c in r.comps if c.name == 'Arm']
            for normal in sorted({t for ch, t in marquee_recipe.channels(arm[0]) if ch == 'normal'} if arm else []):
                tex = files.get(f'data/content/marquee/texture/0x{normal:016x}.rx2')
                if tex is None:
                    raw = recipes_tex.get(f'data/content/marquee/texture/0x{normal:016x}.rx2')
                    tex = decode_archive_payload_any(raw) if raw else None
                if tex is None or rx2_texture.rgb_skin_normal(tex):
                    errors.append(f'{name}: Arm normal map 0x{normal:016x} still plain RGB (X not in alpha)')
            if not arm:
                errors.append(f'{name}: no Arm comp')
        for kind in ('facebinds', 'faces'):
            face = files.get(f'data/anim/{kind}/{name}.abin')
            if face is not None and anims.unpack_name(struct.unpack_from('>5I', face, 0x10)) != name:
                errors.append(f'{name}: {kind} not named after the recipe')
        # Round 388 (user: Marc Johnson played as the generic skater): each source LOD with cloth
        # (miscload.big data/ropa2/0x<LOD id>.r2b) has the same file under the derived LOD id, and no other.
        src_comps = {c.name: c for c in src.comps}
        want_cloth = {}
        for c in r.comps:
            for (old, _), (new, _) in zip(marquee_recipe.lod_ids(src_comps[c.name]), marquee_recipe.lod_ids(c)):
                if dlc.cloth_path(old) in cloth_files:
                    want_cloth[dlc.cloth_path(new)] = cloth_files[dlc.cloth_path(old)]
        got_cloth = {p: d for p, d in files.items() if p.startswith('data/ropa2/')}
        if dlc.cloth_path(0x03C4D92BEDDD7265) != 'data/ropa2/0x3c4d92beddd7265.r2b':
            errors.append('cloth file names must match the game request in log 478 (no zero padding)')
        if set(got_cloth) != set(want_cloth) or any(got_cloth[p] != want_cloth[p] for p in want_cloth):
            errors.append(f'{name}: cloth files {sorted(got_cloth)} != {sorted(want_cloth)}')
        cloth_copies += len(got_cloth)
    if cloth_copies < 4:
        errors.append(f'only {cloth_copies} cloth files for the derived recipes (Marc Johnson, Jake Brown, Mike '
                      'Torso and Sammy Hair have cloth)')
    # Peds: every Skate 3 people recipe carried as 'ped_<name>' with all its model files, every texture it names
    # either packaged or in marquee.big, unique display names, all in the unlock list; every model bone named in
    # the marquee rig (round 382: unknown bones stretch), palettes inside the bone tables, one SkateBoard comp.
    misc = (DATA / 'big' / 'miscload.big').read_bytes()
    rig = None
    for e in world_archive.entries(misc):
        if e.name == 'data/anim/MarqueeSkeletonPres.abin':
            abin = anims.Abin(skate2_goal_intros.decode_payload(misc[e.offset:e.offset + e.size]))
            rig = {n.lower() for n in anims.Skeleton(abin.chunk(anims.SKELETON)).names}
    if not rig:
        errors.append('miscload.big: no MarqueeSkeletonPres.abin')
    remap_test = rx2_bones_selftest()
    if remap_test:
        errors.append(remap_test)
    peds = dlc.ped_marquee_files(DATA)
    ped_rows = dlc.ped_skaters(peds)
    packaged = {p for files in peds.values() for p, _ in files}
    mq_textures = {n for n in names if n.startswith('data/content/marquee/texture/')}
    # HoM hands (round 428): the bones and inverse binds the dem_bones_hom pieces' palettes draw with.
    hom_binds = {}
    for path, raw in goals.read_archive_raw(marquee, lambda n: n.startswith(
            'data/content/marquee/model/dem_bones_hom/') and n.endswith('.rx2')).items():
        data = skate2_goal_intros.decode_payload(raw)
        hom = rx2_bones.bones(data)
        for slots in rx2_bones.palettes(data):
            for slot in slots:
                hom_binds.setdefault(hom[slot][0].lower(), struct.unpack('>16f', hom[slot][1]))
    if len(hom_binds) < 58 or 'lefthandmiddle1' not in hom_binds:
        errors.append(f'dem_bones_hom: only {len(hom_binds)} palette bones (58: hands and forearms 40)')
    for collection, model, label in ped_rows:
        files = dict(peds[collection[len(dlc.PED_PREFIX):]])
        r = marquee_recipe.parse(files[f'data/content/recipe/marquee/{model}.recipe'])
        if any(f'data/anim/{kind}/{model}.abin' not in files for kind in ('facebinds', 'faces')):
            errors.append(f'{model}: face rig files missing (the select screen falls back to a default skater)')
        for kind in ('facebinds', 'faces'):
            face = files.get(f'data/anim/{kind}/{model}.abin')
            if face is not None and (anims.unpack_name(struct.unpack_from('>5I', face, 0x10)) != model or any(
                    anims.chunk_name(c) in ('cac_male', 'cac_female') for _, c in anims.Abin(face).chunks)):
                errors.append(f'{model}: {kind} still named after the create-a-character rig (round 384)')
        if r.name != model:
            errors.append(f'{model}: recipe names {r.name}')
        if [c.name for c in r.comps].count('SkateBoard') != 1:
            errors.append(f'{model}: comps {[c.name for c in r.comps]} (one SkateBoard wanted)')
        # The hidden Arm carrier (round 428, PED_ARM_DONOR): every HoM palette bone named by some part of the ped,
        # with the HoM pieces' inverse binds, and the Arm's files draw nothing (every index zero).
        arm = [c for c in r.comps if c.name == 'Arm']
        if len(arm) != 1:
            errors.append(f'{model}: comps {[c.name for c in r.comps]} (one hidden Arm wanted)')
        for c in arm:
            for a in c.arenas:
                data = files.get(f'data/content/marquee/model/{model}/Arm/0x{a:016x}.rx2')
                blobs = rx2_bones.index_blobs(data) if data else []
                if not blobs or any(any(data[at:at + size]) for at, size in blobs):
                    errors.append(f'{model}: Arm 0x{a:016x} has indices left (it must draw nothing)')
        ped_binds = {}
        for path, data in files.items():
            if path.startswith(f'data/content/marquee/model/{model}/'):
                for b, m in rx2_bones.bones(data):
                    ped_binds.setdefault(b.lower(), []).append(struct.unpack('>16f', m))
        unnamed = sorted(set(hom_binds) - set(ped_binds))
        off = sorted(b for b in hom_binds if b in ped_binds and b not in dlc.PED_FOOT_BONES and any(  # soles: 385
            max(abs(x - y) for x, y in zip(m, hom_binds[b])) > 1e-4 for m in ped_binds[b]))
        if unnamed or off:
            errors.append(f'{model}: HoM bones no part names {unnamed}, named with other inverse binds {off}')
        for path, data in files.items():
            if path.startswith(f'data/content/marquee/model/{model}/'):
                bones = rx2_bones.bones(data)
                stray = [b for b, _ in bones if rig and b.lower() not in rig]
                if stray or len({b.lower() for b, _ in bones}) != len(bones) or \
                        any(p >= len(bones) for pal in rx2_bones.palettes(data) for p in pal):
                    errors.append(f'{path}: bones {[b for b, _ in bones]} (outside the marquee rig: {stray})')
        for c in r.comps:
            for a in c.arenas:
                if f'data/content/marquee/model/{model}/{c.name}/0x{a:016x}.rx2' not in files:
                    errors.append(f'{model}: model file {c.name} 0x{a:016x} missing')
            for t in c.textures:
                path = f'data/content/marquee/texture/0x{t:016x}.rx2'
                if path not in packaged and path not in mq_textures:
                    errors.append(f'{model}: texture 0x{t:016x} neither packaged nor in marquee.big')
    # Fresh ids (round 383c, PED_IDS): no two packaged model files, and no packaged and retail file, share an arena
    # id or an exported id; each recipe LOD id is its file's LOD export.
    import rx2_ids
    retail_ids = set()
    for arch in ('marquee', 'livingworld'):
        for path, raw in goals.read_archive_raw(DATA / 'content' / f'{arch}.big',
                                                lambda n: '/model/' in n and n.endswith('.rx2')).items():
            retail_ids.add(int(path.rsplit('/', 1)[1][2:-4], 16))
            retail_ids.update(i for i, _ in rx2_ids.exports(skate2_goal_intros.decode_payload(raw)))
    seen = set()
    for collection, model, label in ped_rows:
        files = dict(peds[collection[len(dlc.PED_PREFIX):]])
        r = marquee_recipe.parse(files[f'data/content/recipe/marquee/{model}.recipe'])
        for c in r.comps:
            for lod, arena in marquee_recipe.lod_ids(c):
                data = files.get(f'data/content/marquee/model/{model}/{c.name}/0x{arena:016x}.rx2')
                if data is None:
                    continue
                ids = [arena] + [i for i, _ in rx2_ids.exports(data)]
                clash = [f'{i:016x}' for i in ids if i in seen or i in retail_ids]
                if clash or [i for i, t in rx2_ids.exports(data) if t == rx2_ids.LOD] != [lod]:
                    errors.append(f'{model}/{c.name} 0x{arena:016x}: shared ids {clash} or LOD id mismatch')
                seen.update(ids)
    # Shoe soles (round 385): the pros' Feet median is PED_SOLE_TARGET, and every packaged ped body's effective sole
    # (its vertex soles moved by its foot bones' shift against the marquee rig) sits within tolerance of it.
    import statistics
    pro_soles = [rx2_bones.sole_level(skate2_goal_intros.decode_payload(raw)) for raw in goals.read_archive_raw(
        marquee, lambda n: '/model/' in n and '/Feet/' in n).values()]
    pro_soles = [x for x in pro_soles if x is not None]
    if len(pro_soles) < 40 or abs(statistics.median(pro_soles) - dlc.PED_SOLE_TARGET) > 0.0005:
        errors.append(f'pros sole median {statistics.median(pro_soles) * 1000:.1f} mm, PED_SOLE_TARGET '
                      f'{dlc.PED_SOLE_TARGET * 1000:.1f} mm')
    rig_foot = {}
    for raw in goals.read_archive_raw(marquee, lambda n: f'/model/{dlc.RIG_SOURCE}/' in n).values():
        for b, m in rx2_bones.bones(skate2_goal_intros.decode_payload(raw)):
            if b.lower() == 'leftfoot':
                rig_foot['m'] = struct.unpack('>16f', m)
    checked_soles = 0
    for collection, model, label in ped_rows:
        for path, data in peds[collection[len(dlc.PED_PREFIX):]]:
            if f'/model/{model}/Rostral/' not in path:
                continue
            sole = rx2_bones.sole_level(data)
            foot = [struct.unpack('>16f', m) for b, m in rx2_bones.bones(data) if b.lower() == 'leftfoot']
            if sole is None or not foot or 'm' not in rig_foot:
                continue
            r, f = rig_foot['m'], foot[0]
            shift = sum((r[12 + c] - f[12 + c]) * r[4 + c] for c in range(3))
            if abs(sole - shift - dlc.PED_SOLE_TARGET) > dlc.PED_SOLE_TOLERANCE + 0.0002:
                errors.append(f'{path}: effective sole {(sole - shift) * 1000:.1f} mm')
            checked_soles += 1
    if checked_soles < 80:
        errors.append(f'only {checked_soles} ped bodies had their soles checked')
    displays = [dlc.ped_display(c[len(dlc.PED_PREFIX):]) for c, _, _ in ped_rows]
    if len(ped_rows) < 40 or len(set(displays)) != len(displays):
        errors.append(f'{len(ped_rows)} peds, display names {displays}')
    listed = dlc.extra_skater_lines(dlc.EXTRA_SKATERS + ped_rows)
    if len(listed) != len(set(listed)) or any(f'{h64(c):016X} {c}' not in listed for c, _, _ in ped_rows):
        errors.append('extra_skaters.txt lines do not cover the peds')
    if dlc.playable_skaters(derived) != dlc.EXTRA_SKATERS:
        errors.append('an extra skater would be left out of the package')
    for collection, model, label in dlc.EXTRA_SKATERS:
        if model not in dlc.DERIVED_MARQUEE:
            if f'data/content/recipe/marquee/{model}.recipe' not in names:
                errors.append(f'{model}: no marquee recipe')
            if not any(n.startswith(f'data/content/marquee/model/{model}/') for n in names):
                errors.append(f'{model}: no marquee model folder')
        if dlc.label_id(label) not in labels:
            errors.append(f'{collection}: label {label} missing from English text')
        if (CLASS, h64(collection)) in s3.records:
            errors.append(f'{collection}: already a characters_marquee record')
    # The built vault: one record per extra, Cuz's layout size and shape.
    vlt, binf = dlc.build_vault([], ())
    v = goals.VaultReader(vlt, binf)
    built = {r.collection: r for r in v.records() if r.cls == CLASS}
    for collection, model, label in dlc.EXTRA_SKATERS:
        r = built.get(h64(collection))
        if r is None:
            errors.append(f'{collection}: not in the built vault')
            continue
        if r.parent != dlc.skater_parent(collection) or r.layout is None:
            errors.append(f'{collection}: wrong parent or no layout')
            continue
        raw = binf[r.layout:r.layout + 20]
        ptrs = {o: t for (space, o), t in v.pointers.items() if space == 'bin'}
        strings = [goals._cstr(binf, ptrs[r.layout + o]) if r.layout + o in ptrs else None for o in (0, 4)]
        if strings != [model, label] or raw[8] != 1 or raw[9] != (collection in dlc.EXTRA_PROS) or \
                struct.unpack_from('>I', raw, 12)[0] != 0:
            errors.append(f'{model}: layout {raw.hex()} strings {strings}')
    # Peds: their own group record, shaped like 'ip' (same parent and types, no attributes, zero layout), and
    # every ped under it (src/skate3_select_peds.cpp lists that group as the Pedestrians section).
    pv, pbin = dlc.build_vault([], (), dlc.EXTRA_SKATERS + ped_rows)
    pbuilt = {r.collection: r for r in goals.VaultReader(pv, pbin).records() if r.cls == CLASS}
    group, ip = pbuilt.get(h64(dlc.PED_GROUP)), s3.records[(CLASS, dlc.PARENT_OTHER_SKATERS)]
    if group is None or group.parent != ip.parent or tuple(group.types) != tuple(ip.types) or group.entries or \
            group.layout is None or any(pbin[group.layout:group.layout + 20]):
        errors.append(f'{dlc.PED_GROUP}: group record missing or not shaped like ip')
    stray = [c for c, _, _ in ped_rows if pbuilt.get(h64(c)) is None or pbuilt[h64(c)].parent != h64(dlc.PED_GROUP)]
    if stray:
        errors.append(f'peds not under {dlc.PED_GROUP}: {stray[:5]}')
    if (CLASS, h64(dlc.PED_GROUP)) in s3.records:
        errors.append(f'{dlc.PED_GROUP} is already a retail characters_marquee record')
    # Goal givers: Busenitz's record shapes, the recipe present, the Skate 2 keys they stand for.
    givers = dlc.giver_characters(Path(os.environ.get('SKATE3_DEV_ROOT') or REPO / 'out' / 'build' / 'relwithdebinfo'))
    if [g[0] for g in givers][:3] != ['jake_brown', 'marc_johnson', 'alex_chalmers']:
        errors.append(f'goal givers available: {[g[0] for g in givers]} (the three pros must be)')
    bus = s3.records[(dlc.LW_ENTITIES, h64('dennis_busenitz'))]
    if bus.parent != dlc.LW_PARENT or s3.records[(dlc.LW_MODELS, h64('dennis_busenitz'))].parent != dlc.LW_PARENT:
        errors.append("Busenitz's living-world records moved parent")
    gv, gbin = dlc.build_vault([], (), [], givers)
    g = goals.VaultReader(gv, gbin)
    gptr = {o: t for (space, o), t in g.pointers.items() if space == 'bin'}
    grecs = {(r.cls, r.collection): r for r in g.records()}
    for name, display, recipe, group in givers:
        e, m = grecs.get((dlc.LW_ENTITIES, h64(name))), grecs.get((dlc.LW_MODELS, h64(name)))
        if e is None or m is None:
            errors.append(f'giver {name}: records missing')
            continue
        if (dlc.LW_ENTITIES, h64(name)) in s3.records:
            errors.append(f'giver {name}: Skate 3 already has it')
        lay = gbin[e.layout:e.layout + 24]
        if struct.unpack_from('>QQ', lay) != (dlc.LW_MODELS, h64(name)) or \
                goals._cstr(gbin, gptr[e.layout + 24]) != display or goals._cstr(gbin, gptr[m.layout]) != recipe:
            errors.append(f'giver {name}: layouts differ from the expected shape')
        if {x.key for x in e.entries} != {dlc.A_LW_MODEL_NAME, dlc.A_LW_REF, dlc.A_LW_GROUP}:
            errors.append(f'giver {name}: attributes {[hex(x.key) for x in e.entries]}')
    if len(built) != len(dlc.EXTRA_SKATERS):
        errors.append(f'built vault has {len(built)} characters_marquee records, expected {len(dlc.EXTRA_SKATERS)}')
    native = (REPO / 'src' / 'skate3_nsv_menu.cpp').read_text(encoding='utf-8')
    block = re.search(r'kExtraSkaters\{(.*?)\};', native, re.S)
    keys = {int(k, 16) for k in re.findall(r'0x([0-9A-Fa-f]{16})ull', block.group(1))} if block else set()
    want = {h64(c) for c, _, _ in dlc.EXTRA_SKATERS}
    if keys != want:
        errors.append(f'kExtraSkaters differs: missing {[hex(k) for k in want - keys]}, extra {[hex(k) for k in keys - want]}')
    for e in errors:
        print('FAIL', e)
    print(f'{len(dlc.EXTRA_SKATERS)} extra skaters, {len(ped_rows)} peds, {len(givers)} goal givers ({", ".join(g[0] for g in givers)}), '
          f'{len(recipes)} marquee recipes rebuilt, {len(dlc.DERIVED_MARQUEE)} derived: '
          + ('ok' if not errors else f'{len(errors)} problems'))
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
