"""Offline checks for the New San Van Skate 2 goals package (tools/build_skate2_goals.py).

Run from the repository root after the builder installed into out/build/relwithdebinfo:
  python tools/test_skate2_goals.py [--rebuild]
--rebuild also rebuilds the package from the original data and requires identical files.
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_nsv_dlc as dlc                      # noqa: E402
import build_skate2_goals as goals               # noqa: E402
import skate2_scene_anims as scene_anims         # noqa: E402
from attrib_vault import Vault                   # noqa: E402
from vlt64 import h64                            # noqa: E402

ROOT = HERE.parent / 'out' / 'build' / 'relwithdebinfo'
CONTENT = ROOT / '0000000000000000' / f'{dlc.TITLE_ID:08X}'
PACKAGE = CONTENT / '00000002' / goals.PACKAGE_DIR
ARCHIVE = PACKAGE / f'{goals.PACK}_00000000.big'
HEADER = CONTENT / 'Headers' / '00000002' / f'{goals.PACKAGE_DIR}.header'
STAGE = ROOT / 'mods' / 'skate2' / goals.STAGE
MALOOF = CONTENT / '00000002' / '0165E5B906309F63ACA64BC2DF01667B9930C47D45' / 'maloof_money_cup_00000000.big'


def check_writers():
    pairs = {'ID_A': b'Alpha', 'ID_B': b'', 'ID_LONG_LABEL_NAME': b'x' * 37}
    assert goals.label_table(pairs, dlc.PACK) == dlc.label_table(pairs), 'label table writer drifted'
    assert goals.read_label_table(dlc.label_table(pairs)) == {dlc.label_id(k): v for k, v in pairs.items()}
    assert goals.histogram([b'plain ascii']) == dlc.EMPTY_HISTOGRAM
    files = [('./x.ver', b'1:sk8build'), ('data/db/a.vlt', b'\1' * 70), ('data/db/sub/b.bin', b''),
             ('data/content/missions/m/m_Sim.xsm', bytes(range(200)))]
    assert goals.read_dlc_archive(dlc.eb3_archive(files)) == dict(files), 'DLC archive does not round-trip'


def check_retail_locator_tables():
    """The .loc generator reproduces every retail Maloof .loc file from its arena."""
    if not MALOOF.is_file():
        print('skip: Maloof Money Cup package not installed')
        return 0
    files = goals.read_dlc_archive(MALOOF.read_bytes())
    count = 0
    for path, data in files.items():
        if not path.endswith('.loc') or '_Proc_' in path or not path.startswith(
                ('data/content/global_locators/', 'data/content/missions/')):
            continue
        if '/global_locators/' in path:
            groups = [x for x in goals.eb0009_locators(files[path[:-4] + '.rx2']) if x[0] == 'G']
            assert goals.loc_xml(groups, False) == data, path
        else:
            cell = files[path.rsplit('/', 1)[0] + '/cSim_Global.xsf']
            groups = [x for x in goals.cell_contents(cell)[0] if x[0] == 'G']
            assert goals.loc_xml(groups, True) == data, path
        count += 1
    assert count >= 15, count
    # Character histograms: rebuilt byte for byte from each retail label table.
    for path, data in files.items():
        if '_HISTOGRAM_' in path:
            table = next(p for p in files if p.startswith(path.rsplit('/', 1)[0]) and '_HISTOGRAM_' not in p
                         and p.endswith('.BIN'))
            assert goals.histogram(goals.read_label_table(files[table]).values()) == data, path
            count += 1
    return count


def check_install():
    for path in (ARCHIVE, HEADER, STAGE / goals.MARKER, STAGE / 'manifest.json', STAGE / 'goals.txt'):
        assert path.is_file(), f'missing {path}'
    header = HEADER.read_bytes()
    assert len(header) == 332 and header[0x108:0x108 + 42] == goals.PACKAGE_DIR.encode()
    assert struct.unpack_from('>I', header, 0x140)[0] == dlc.TITLE_ID
    assert goals.PACKAGE_DIR != goals.dlc.PACKAGE_DIR, 'goals package must stay separate from the menu package'
    archive = ARCHIVE.read_bytes()
    files = goals.read_dlc_archive(archive)
    manifest = json.loads((STAGE / 'manifest.json').read_text(encoding='ascii'))
    assert manifest['archive_sha256'] == hashlib.sha256(archive).hexdigest()
    assert {f['path']: f['sha256'] for f in manifest['files']} == \
        {p: hashlib.sha256(d).hexdigest() for p, d in files.items()}, 'archive and manifest disagree'
    for path, data in files.items():
        assert (STAGE / 'loose' / path.lstrip('./')).read_bytes() == data, f'loose copy differs: {path}'
    return files, manifest


def vault(files, stem):
    return Vault(files[stem + '.vlt'], files[stem + '.bin'])


def check_records(files, manifest):
    vaultlist = files[goals.VAULTLIST].decode()
    listed = [line.split('>')[1].split('<')[0] for line in vaultlist.splitlines() if '<VaultFile>' in line]
    assert listed == [f'{goals.FRAMEWORK_VAULT}.vlt', f'challengebanks\\{goals.BANK_VAULT}.vlt'], listed
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    fw = vault(files, f'data/db/{goals.FRAMEWORK_VAULT}')
    records = {(r.cls, r.collection): r for r in list(bank.records()) + list(fw.records())}
    strings = {}

    def entry(rec, key, inherit=True):
        while rec is not None:
            for e in rec.entries:
                if e.key == key:
                    return rec, e
            rec = records.get((rec.cls, rec.parent)) if inherit else None
        return None, None

    def text(v, e):
        return v.string(e.target)

    # Every packaged hull's catalog cells are its own (round 395: the Training Facility teleports shipped the same
    # Skate 2 hull twice, catalog cell 9C04E4AC796106AA in both; Skate 3 tracks loaded collections by cell id).
    cell_owner = {}
    for path, data in files.items():
        if path.startswith('data/content/missions/') and path.endswith('.xsm') and data[:4] == b'CMAP':
            for i in range(struct.unpack_from('>I', data, 16)[0]):
                cell = struct.unpack_from('>Q', data, 32 + 104 * i)[0]
                hull = path.split('/')[3]
                assert cell_owner.setdefault(cell, hull) == hull, (f'{cell:016X}', cell_owner[cell], hull)

    # No record holds an attribute twice (round 394, log 485: the S.K.A.T.E. games' second RequiredChallengeHull
    # was never read; the game streamed the template's skate_dwtn_02 hull instead of the game's own).
    for (cls, coll), r in records.items():
        keys = [e.key for e in r.entries]
        assert len(keys) == len(set(keys)), f'{coll:016X}: attribute(s) held twice'
    for path in files:
        if path.startswith('data/db/challenge_local_data/') and path.endswith('.vlt'):
            for r in vault(files, path[:-4]).records():
                keys = [e.key for e in r.entries]
                assert len(keys) == len(set(keys)), f'{path}: attribute(s) held twice'

    # Naming contract: every collection added by the package starts with nsv_ ('default' is re-exported).
    added = [g['name'] for g in manifest['goals']]
    names = [goals.ROOT, goals.TYPE_GROUP] + [n + s for n in added for s in ('', '_0', '_1')]
    photos = manifest.get('photos', {}).get('goals', [])
    if photos:
        names += [manifest['photos']['group']] + [x['name'] + s for x in photos for s in ('', '_0', '_1', '_2')]
        # Multi-objective photos (round 392): the further objectives of own it (_0) and killed it (_2).
        names += [f"{x['name']}{s}_p{i}" for x in photos for s in ('_0', '_2') for i in range(1, x.get('sequence', 0) + 1)]
    films = manifest.get('films', {}).get('goals', [])
    if films:
        names += [manifest['films']['group']] + [x['name'] + s for x in films for s in ('', '_0', '_1')]
        names += [f"{x['name']}_p{i}" for x in films for i in range(x['parts'])]
    afilms = manifest.get('anywhere_films', {}).get('goals', [])
    if afilms:
        names += [manifest['anywhere_films']['group']] + [x['name'] + s for x in afilms for s in ('', '_0', '_1')]
        names += [f"{x['name']}_p{i}" for x in afilms for i in range(x['parts'])]
    games = manifest.get('skate', {}).get('goals', [])
    if games:
        names += [manifest['skate']['group']] + [x['name'] for x in games]
    homs = manifest.get('hom', {}).get('goals', [])
    if homs:
        names += [manifest['hom']['group']] + [x['name'] for x in homs] +             [f"{x['name']}_{i}" for x in homs for i in range(len(x['objectives']))]
    for section in ('races', 'ftl'):
        rows = manifest.get(section, {}).get('goals', [])
        if rows:
            names += [manifest[section]['group']] + [x['name'] for x in rows]
            for x in rows:
                for i, h in enumerate(x['heats'] if section == 'races' else []):
                    names.append(f"{x['name']}_h{i}")
                    for j, gates in enumerate(h['gates']):
                        names.append(f"{x['name']}_h{i}_l{j}")
                        names += [f"{x['name']}_h{i}_l{j}_g{k}" for k in range(gates)]
    zones = manifest.get('security_zones', {}).get('zones', [])
    if zones:
        names += [manifest['security_zones']['group']] + [z['name'] for z in zones]
    # Contests: their groups, the goals and each goal's rounds (<goal>_r<i>, under the round root <goal>).
    contests = manifest.get('contests', {})
    # nsv_goals_contests: Skate 3's 'contests' group above street and vert (their StateGraph, log 409).
    assert [g['group'] for g in contests.get('parent_groups', [])] == (
        ['nsv_goals_contests'] if any(g['kind'] in ('street', 'vert') for g in contests.get('groups', [])) else [])
    names += [g['group'] for g in contests.get('parent_groups', []) + contests.get('groups', [])]
    for x in contests.get('goals', []):
        names += [x['name']] + [f"{x['name']}_r{i}" for i in range(x['rounds'])]
    assert all(n.startswith('nsv_') for n in names)
    allowed = {h64(n) for n in names + [goals.AUDIO_COLLECTION, goals.TELEPORT_GROUP] +
               [t['name'] for t in goals.TELEPORTS] + [n for n, _, _ in goals.S2_TELEPORTS]} | {h64('default')}
    local_keys = set()
    # Race vaults also carry Skate 3's own course class chain under its retail names (skate2_race_goals.
    # COURSE_DEFAULTS; every Skate 3 race vault has its own copy): 'races' heats/legs/gates, 'default' gates.
    course_chain = {(h64(c), h64(n)) for c, n in (('challenge_race_heats', 'races'), ('challenge_race_legs', 'races'),
                                                  ('challenge_race_gates', 'races'), ('challenge_race_gates', 'default'))}
    # Contest vaults likewise carry Skate 3's round class chain (skate2_contest_goals).
    course_chain |= {(h64('challenge_contest_round'), h64(n)) for n in ('main', 'contests', 'street', 'vert', 'demos')}
    for path in files:
        if path.startswith('data/db/challenge_local_data/') and path.endswith('.vlt'):
            local_keys |= {r.collection for r in vault(files, path[:-4]).records()
                           if (r.cls, r.collection) not in course_chain}
    stray = [f'{c:016X}/{k:016X}' for c, k in records if k not in allowed] + \
        [f'{k:016X}' for k in local_keys if k not in allowed]
    assert not stray, f'collections outside the nsv_ naming contract: {stray}'
    # goals.txt names every challenge the package adds (src/ keeps them off other maps), never the
    # re-exported Skate 3 'default'.
    listed_keys = set()
    intro_lines = {}
    s2scenes = {}
    for line in (STAGE / 'goals.txt').read_text(encoding='ascii').splitlines()[2:]:
        kind, key, name = line.split()[:3]
        if kind == 's2scene':
            s2scenes[key] = name
            continue
        if kind == 'dmo':
            # Mission hull movable objects src/ keeps through a take-out (check_dmo_reset).
            assert len(key) == 16 and name.startswith('nsv_'), line
            continue
        if kind == 'intro':
            # src/ starts each intro's speech and effect line from these (scene id -> speaker, line, effect).
            fields = dict(f.split('=') for f in line.split()[3:])
            intro_lines[name] = (key, int(fields.get('speaker', 0)), int(fields.get('line', 0)),
                                 int(fields.get('effect', 0)))
            continue
        assert int(key, 16) == h64(name) and name.startswith('nsv_'), line
        if kind == 'goal':
            # stream=: DLC map goals only (src/ shows a goal on its own stream; BAM by default).
            stream = [f[7:] for f in line.split()[3:] if f.startswith('stream=')]
            want = next(g['stream'] for g in manifest['goals'] if g['name'] == name)
            assert stream == ([] if want == 'BAM' else [want]), line
        anywhere = {x['name'] for x in manifest.get('anywhere_films', {}).get('goals', [])}
        if kind == 'film' and name in anywhere:
            # Anywhere team films (round 391): filmed where the player is, no locators.
            assert not any(f.startswith('locators=') for f in line.split()[3:]), line
        elif kind in ('goal', 'photo', 'film', 'skate'):
            # locators=: the Challenge Map's Start Challenge teleports to one of them; src/ keeps that
            # hop in the city (no leave-NSV reload) and lists the goal as active in New San Van.
            entries = manifest['goals'] if kind == 'goal' else \
                manifest[{'photo': 'photos', 'film': 'films', 'skate': 'skate'}[kind]]['goals']
            listed = next(x for x in entries if x['name'] == name)
            found = [f[9:].split(',') for f in line.split()[3:] if f.startswith('locators=')]
            assert found == [goals.goal_locators(listed)] and found[0][0], line
        if kind == 'teleport':
            # src/ skips the leave-NSV reload for these destinations (in-city teleport).
            exits = [f[5:] for f in line.split()[3:] if f.startswith('exit=')]
            assert exits == [t['exit_locator'] for t in goals.TELEPORTS if t['name'] == name] + [
                e for x in manifest['teleports'].get('skate2', []) if x['name'] == name for e in x['exits']], line
        listed_keys.add(int(key, 16))
    challenge_keys = {k for c, k in records if c == h64('challenges')} - {h64('default')}
    assert listed_keys == challenge_keys, (sorted(map(hex, listed_keys ^ challenge_keys)))
    # Every intro with a line names its speech and effect (Skate 2 scenes leave Skate 3's audio channels
    # empty, logs 356 and 367, so src/ starts both).
    expected_intros = {}
    for n, i in manifest['intros']['goals'].items():
        speech = [a for a in i['audio'] if a['speaker'] != goals.EFFECT_SPEAKER]
        effect = [a['line'] for a in i['audio'] if a['speaker'] == goals.EFFECT_SPEAKER]
        if speech or effect:
            expected_intros[n] = (i['id'], speech[0]['speaker'] if speech else 0, speech[0]['line'] if speech else 0,
                                  effect[0] if effect else 0)
    assert intro_lines == expected_intros, 'goals.txt intro lines differ from the intro manifest'
    # Every appended Skate 2 scene is named (src/ bridges Skate 2 data inside Skate 3's ICE code).
    assert s2scenes == {i['id']: i['scene'] for i in manifest['intros']['goals'].values()}, 'goals.txt s2scene lines'
    assert all(n.startswith(goals.PREFIX) for n in added) and len(set(added)) == len(added)
    assert all(len(n) <= goals.HULL_NAME_MAX for n in added), 'mission hull names over 30 characters'
    base = [g['name'] for g in manifest['goals'] if not g.get('skate2_dlc_package')]
    dlc_goals = [g for g in manifest['goals'] if g.get('skate2_dlc_package')]
    assert len(base) == 22, f'expected the 22 Skate 2 single-player Own the Spot goals, got {len(base)}'
    # With the Skate 2 DLC (--dlc-source): its 20 single-player Own the Spots, each on its own map.
    assert len(dlc_goals) in (0, 20), len(dlc_goals)
    assert all(g['stream'] in ('DLC_Community_Center', 'DLC_Parkade', 'DLC_School', 'DLC_Rob_Fantasy_Plaza')
               for g in dlc_goals)
    assert all(g['stream'] == 'BAM' for g in manifest['goals'] if not g.get('skate2_dlc_package'))
    tables = {p.split('/')[3]: goals.read_label_table(d) for p, d in files.items()
              if '/fe/languages/' in p and '_HISTOGRAM_' not in p}
    assert len(tables) == 9
    for p, d in files.items():
        if '_HISTOGRAM_' in p:
            assert d == goals.histogram(tables[p.split('/')[3]].values()), p
    for g in manifest['goals']:
        n = g['name']
        ch = records[(goals.CH, h64(n))]
        gd = records[(goals.GD, h64(n))]
        # Inherited from the type group: the Skate 3 OTS state graph and OTS challenge type.
        _, sg = entry(ch, h64('StateGraph'))
        assert struct.unpack_from('>QQ', bank.bin, sg.target) == (goals.SG, h64('ownthespot_shared_mlui'))
        assert entry(gd, h64('ChallengeType'))[1].value == 9
        assert entry(gd, h64('Global'))[1].value == 3
        _, cid = entry(ch, goals.A_CONTENT_ID)
        assert struct.unpack_from('>Q', bank.bin, cid.target)[0] == goals.DLC_CONTENT_ID
        assert text(bank, entry(gd, h64('Title'))[1]) == g['title_label']
        assert text(bank, entry(gd, h64('Description'))[1]) == g['description_label']
        assert text(bank, entry(gd, h64('Location'))[1]) == g['location']['name']
        _, trig = entry(gd, h64('OTSTriggerBoundary'))
        assert f"{struct.unpack_from('>Q', bank.bin, trig.target + 8)[0]:016X}" == g['trigger_boundary']['id']
        _, world = entry(gd, h64('World'))
        assert struct.unpack_from('>Q', bank.bin, world.target)[0] == goals.WORLD_KEY
        _, hull = entry(gd, goals.A_HULLS)
        hulls = [bank.string(bank.pointers[('bin', hull.target + 8 + 4 * i)])
                 for i in range(struct.unpack_from('>H', bank.bin, hull.target)[0])]
        # Parkade and School DLC goals have no hull: their volumes are in the DLC world stream.
        own_hull = [n] if g['skate2_hull'] else []
        assert hulls == own_hull + [p['name'] for p in g['props_hulls']], hulls
        for key, points in ((goals.A_OWN_GROUP, g['own_it_points']), (goals.A_KILL_GROUP, g['killed_it_points'])):
            _, ref = entry(gd, key)
            group = records[(goals.OG, struct.unpack_from('>Q', bank.bin, ref.target + 16)[0])]
            assert entry(group, h64('PointRequirement'))[1].value == points
            _, objectives = entry(group, h64('Objectives'))
            assert struct.unpack_from('>QQ', bank.bin, objectives.target + 8) == (goals.OBJ, h64(n + '_0'))
            assert (goals.OBJ, h64(n + '_0')) in records
        local = vault(files, f'data/db/challenge_local_data/{n}')
        (lr,) = list(local.records())
        assert lr.parent == h64(goals.TYPE_GROUP) and (goals.LD, lr.parent) in records
        by_key = {e.key: e for e in lr.entries}
        assert f"{struct.unpack_from('>Q', local.bin, by_key[h64('OTSScoringBoundary')].target + 8)[0]:016X}" == \
            g['scoring_boundary']['id']
        assert local.string(by_key[h64('StartLocation')].target) == g['start_location']
        for lang, table in tables.items():
            title, desc = table[dlc.label_id(g['title_label'])], table[dlc.label_id(g['description_label'])]
            if lang == 'english':
                assert title.decode('latin1') == g['title'] and desc.decode('latin1') == g['description']
            elif lang == 'labels':
                assert title == g['title_label'].encode()
            elif lang == 'japanese':
                assert title == desc == b''
            else:
                assert title and desc
        assert f'data/stream/{n}.xml' in files and f'data/boundary/{n}.xml' in files
        if g['skate2_hull']:
            locators, volumes = goals.cell_contents(files[f'data/content/missions/{n}/cSim_Global.xsf'])
        else:
            stream_global = ROOT / 'mods' / 'skate2' / 'dlc-maps-v1' / g['stream'] / 'cSim_Global.xsf'
            assert f"data/content/missions/{n}/cSim_Global.xsf" not in files and stream_global.is_file(), n
            locators, volumes = goals.cell_contents(stream_global.read_bytes())
        assert {f'{v:016X}' for v in volumes} >= {g['trigger_boundary']['id'], g['scoring_boundary']['id']}
        # Own-it condition (log 360: the cloned ots_dwtn_01_0 text checked Downtown's spot volume, so no
        # Skate 2 line ever counted): the goal's own Skate 2 condition, IDs quoted, volumes in its hull.
        _, definition = entry(records[(goals.OBJ, h64(n + '_0'))], goals.A_OBJ_DEF)
        at = bank.pointers[('bin', definition.target)]
        lua = bank.bin[at:bank.bin.index(b'\0', at)].decode('latin1')   # multi-line text
        ids = [int(v) for v in re.findall(r'EnteredVolume\("(\d+)"', lua)]
        assert ids and 'ots_dwtn' not in lua and not re.search(r'Volume\(\s*\d', lua), lua
        assert set(ids) <= set(volumes), (n, lua)
        # Log 361: a spot volume the skater never leaves between lines still counts (IsInVolume).
        assert [int(v) for v in re.findall(r'IsInVolume\("(\d+)"', lua)] == ids, lua
        arena = files[f"{goals.LOCATOR_DIR}/{g['location']['arena']}"]
        # (One Rob DLC goal's indicator is its arena challenge locator.)
        names = {x[1] for x in locators} | {x[1] for x in goals.eb0009_locators(arena)}
        assert all(v['name'] in names for v in g['visual_indicators'])
        assert any(k == 'G' and nm == g['location']['name'] for k, nm, _, _ in goals.eb0009_locators(arena))
    return len(manifest['goals'])


def resident_in_data_order(data):
    """[(name, bytes)] of a retail resident archive in data order (the order its writer used)."""
    import mmap
    from world_archive import entries
    with mmap.mmap(-1, len(data)) as m:
        m.write(data)
        listing = sorted(entries(m), key=lambda e: e.offset)
        return [(e.name if e.name.startswith('./') else './' + e.name, bytes(m[e.offset:e.offset + e.size]))
                for e in listing]


def check_intros(files, manifest):
    """Intro cutscenes: retail-identical resident writer, superset scene/ICE files, records, audio, text."""
    intros = goals.intros
    reproduced = 0
    nis = ROOT / 'game' / 'data' / 'audio' / 'english' / 'nis.big'
    retail = []
    if MALOOF.is_file():
        retail.append(goals.read_dlc_archive(MALOOF.read_bytes(), lambda n: n.endswith('_resident.big'))
                      ['data/audio/english/dlc_mmc_resident.big'])
    if nis.is_file():
        retail.append(goals.read_archive(nis, lambda n: n.endswith('nisresident.big'))['./nisresident.big'])
        retail.append(nis.read_bytes())          # the bank itself: same EB3 0x00100400 family
    for data in retail:
        assert intros.resident_archive(resident_in_data_order(data)) == data, 'resident writer drifted'
        reproduced += 1
    native_scene, native_ice = goals.newest_scene_files(ROOT / 'game' / 'data', ROOT)
    scene, ice = files[goals.SCENE_FILE], files[goals.ICE_FILE]
    # Every goal's intro is appended: a Skate 2 scene, or (a scene Skate 3 still ships with stub
    # animations: the No Mugshots Please photo tutorial, log 366 crash) Skate 3's copy renamed nsv_*.
    intro_goals = manifest['intros']['goals']
    recipes = goals.native_recipes(ROOT / 'game' / 'data')
    photos = manifest.get('photos', {}).get('goals', [])
    films = manifest.get('films', {}).get('goals', [])
    games = manifest.get('skate', {}).get('goals', [])
    races_ftl = manifest.get('races', {}).get('goals', []) + manifest.get('ftl', {}).get('goals', [])
    contest_rounds = {n for x in manifest.get('contests', {}).get('goals', []) for n in x['intro_entries']}
    photo_extras = {n for x in photos for n in x['intro_extras']}
    # A S.K.A.T.E. game Skate 2 gives no intro (round 392: the School DLC game) has none here either.
    assert set(intro_goals) == {g['name'] for g in manifest['goals']} | {x['name'] for x in photos + films} | {
        x['name'] for x in races_ftl + games if x.get('intro')} | contest_rounds | photo_extras
    assert not any(x.get('native') for x in intro_goals.values()), 'an intro plays a scene Skate 3 owns'
    added = len({x['scene'] for x in intro_goals.values()})   # shared scenes merge once
    intros.verify_superset(native_scene[2], native_ice[2], scene, ice, added)
    assert manifest['intros']['native_scene']['number'] == native_scene[0] < goals.SCENE_NUMBER
    scene_records, scene_assets = intros.read_scene_table(scene)
    by_name = {intros.scene_name(r): r for r in scene_records}
    ids = {intros.object_id(o) for _, objs in intros.read_ice(ice) for o in objs}
    # Every appended scene object reads right against Skate 3's channel table (sub_828EECC8 walks it to hand
    # each channel its data): Skate 2's objects carry zeroed blocks for LENS_USE_DYNAMIC and
    # RAWFOCUS_RELATIVE, the two channels Skate 3 added (user, log 423: round 2 of c_2a_01 held).
    appended = {int(x['id'], 16) for x in intro_goals.values()}
    for _, objs in intros.read_ice(ice):
        for o in objs:
            if intros.object_id(o) in appended and len(o) >= intros.ICE_OBJECT_AT + 168:
                assert intros.ice_object_size(o) == len(o), f'ICE object {intros.object_id(o):08X} off Skate 3 channels'
    assert [c[0] for c in intros.ICE_CHANNELS[100:108]] == ['CUBIC_LENS', 'LENS_OVERRIDE', 'LENS_USE_DYNAMIC',
                                                          'CUBIC_FOCUS', 'CUBIC_RAWFOCUS', 'RAWFOCUS_OVERRIDE',
                                                          'RAWFOCUS_RELATIVE', 'SHAKE_TYPE']
    # Each appended scene: its id is its name's hash (the cutscene player looks intros up by it; log 367
    # played TestFlythrough1 for a CRC-32 id); its animations ship as real files under nsv_ names (Skate
    # 3's scene.big is searched first and holds stubs and same-named files), a female skater's copy of
    # the player's included; no car is typed 'livingworld' (Skate 3 keeps cars as 'vehicle' recipes).
    native_count = len(intros.read_scene_table(native_scene[2])[0])
    native_paths = set()
    for r in scene_records[:native_count]:
        count, first = struct.unpack_from('>HH', r, 0x24)
        native_paths |= {intros.asset_field(a, intros.ASSET_PATH_AT, intros.ASSET_PATH_SIZE).lower()
                         for a in scene_assets[first:first + count]}
    # Animations left outside scene/anim/ as Skate 2 ships them (files Skate 2 never had; the build refuses
    # one it has): 11a_ProChallenge_Navarette's Reda.
    odd = {p for x in intro_goals.values() for p in x.get('odd_anims', [])}
    for r in scene_records[native_count:]:
        assert intros.scene_id(r) == intros.scene_name_id(intros.scene_name(r)), intros.scene_name(r)
        count, first = struct.unpack_from('>HH', r, 0x24)
        for a in scene_assets[first:first + count]:
            path = intros.asset_field(a, intros.ASSET_PATH_AT, intros.ASSET_PATH_SIZE)
            if path.endswith('.abin') and path not in odd:
                assert path.startswith('scene/anim/' + intros.RENAMED_PREFIX), (intros.scene_name(r), path)
                assert path.lower() not in native_paths, (intros.scene_name(r), path)
                assert len(files.get('data/' + path, b'')) > 64, (intros.scene_name(r), path)
                if intros.asset_field(a, 0, intros.ASSET_KIND_AT) == intros.PLAYER_ACTOR and intros.female_path(path):
                    # The female copy: the same clip data under the female clip name (log 397), on Skate 3's
                    # female rig where the male copy is on cac_male (314), else the same skeleton.
                    female = scene_anims.Abin(files['data/' + intros.female_path(path)])
                    male = scene_anims.Abin(files['data/' + path])
                    fc, mc = female.chunk(scene_anims.CLIP), male.chunk(scene_anims.CLIP)
                    assert fc[:16] + fc[36:] == mc[:16] + mc[36:], path
                    assert scene_anims.chunk_name(fc) == scene_anims.female_clip_name(scene_anims.chunk_name(mc)), path
                    fs = scene_anims.Skeleton(female.chunk(scene_anims.SKELETON))
                    ms = scene_anims.Skeleton(male.chunk(scene_anims.SKELETON))
                    assert (ms.name, fs.name) in (('cac_male', 'cac_female'),) or fs.chunk == ms.chunk, \
                        (path, ms.name, fs.name)
            who = intros.asset_field(a, 0, intros.ASSET_KIND_AT)
            kind = intros.asset_field(a, intros.ASSET_KIND_AT, intros.ASSET_KIND_SIZE)
            assert who == intros.PLAYER_ACTOR or f'{kind}/{who}'.lower() in recipes, (intros.scene_name(r), who, kind)
    for x in intro_goals.values():
        if x.get('renamed_from'):
            assert x['scene'] == intros.RENAMED_PREFIX + x['renamed_from'] and x['anim_sources'], x['scene']
    resident = intros.read_resident(files[f'{goals.AUDIO_DIR}/{goals.RESIDENT}'])
    tables = {p.split('/')[3]: goals.read_label_table(d) for p, d in files.items()
              if '/fe/languages/' in p and '_HISTOGRAM_' not in p}
    for g in manifest['goals']:
        intro = manifest['intros']['goals'][g['name']]
        r = by_name[intro['scene']]
        assert intros.scene_type(r) == intros.SPOT_INTRO and intros.scene_id(r) in ids
        local = vault(files, f"data/db/challenge_local_data/{g['name']}")
        (lr,) = list(local.records())
        e = next(e for e in lr.entries if e.key == h64('IntroPresentationEvents'))
        assert local.string(local.pointers[('bin', e.target + 12)]) == intro['scene']
        assert struct.unpack_from('>I', local.bin, e.target + 8)[0] == 5
        speakers = sorted(x['speaker'] for x in intro['audio'])
        assert speakers == ([99] if g.get('skate2_dlc_package') else [goals.REDA, 99]), (g['name'], speakers)
        for x in intro['audio']:
            folder, name = x['file'].rsplit('/', 1)
            assert folder == goals.AUDIO_DIR and x['file'] in files
            assert name.endswith('.sns') and name[:-4] == name[:-4].upper()
            assert len(resident['./' + name[:-4] + '.snr']) == intros.SNR_SIZE
            if x['speaker'] == goals.REDA:
                label = intros.subtitle_label(name)
                assert x['subtitle_label'] == label
                assert tables['english'][dlc.label_id(label)] and tables['japanese'][dlc.label_id(label)] == b''
    # Maloof's layout: loose upper-case streams plus one resident archive of their headers, no
    # archive inside the package (log 348: base-style banks open from the disc and crashed).
    audio_files = [p for p in files if p.startswith(goals.AUDIO_DIR + '/')]
    streams = [p for p in audio_files if p.endswith('.sns')]
    assert len(streams) == len(resident) >= 44 and len(audio_files) == len(streams) + 1
    assert {'./' + p.rsplit('/', 1)[1][:-4] + '.snr' for p in streams} == set(resident)
    assert [p for p in files if p.endswith('.big')] == [f'{goals.AUDIO_DIR}/{goals.RESIDENT}'], \
        'no bank archive inside the package, only the resident headers'
    fw = vault(files, f'data/db/{goals.FRAMEWORK_VAULT}')
    audio = next(r for r in fw.records() if r.cls == h64('aud_bigfiles'))
    assert audio.collection == h64(goals.AUDIO_COLLECTION) and audio.parent == h64('default')
    values = {e.key: (fw.string(e.target) if e.target is not None else e.value) for e in audio.entries}
    assert values[goals.A_AUD_FOLDER] == goals.AUDIO_FOLDER and goals.A_AUD_FRENCH not in values
    assert values[goals.A_AUD_RESIDENT] == values[goals.A_AUD_RESIDENT_B] == values[goals.A_AUD_RESIDENT_C] == \
        goals.RESIDENT
    assert values[goals.A_AUD_SLOT] == goals.AUDIO_SLOT and values[goals.A_AUD_DLC], \
        'DLC-flagged like Maloof: the boot loader opens base banks from the disc'
    for a in manifest['intros']['animations']:
        assert a in files
    return reproduced


def check_scene_anims(files):
    """Shipped cutscene animations: every skater skeleton has Skate 3's helper bones (logs 370/371: the
    helper solver wrote past a Skate 2 skeleton's pose buffer and the scene's end crashed), its clip has
    one block per animated group, its reference pose one block per group, each inside its group."""
    skaters = 0
    for path, data in sorted(files.items()):
        if not (path.startswith('data/scene/anim/' + goals.intros.RENAMED_PREFIX) and path.endswith('.abin')):
            continue
        a = scene_anims.Abin(data)
        assert a.build() == data, path
        sk = scene_anims.Skeleton(a.chunk(scene_anims.SKELETON))
        clip = a.chunk(scene_anims.CLIP)
        # Skater clips (Skate 2 and Skate 3 alike) keep their block count at data +0x36; pedestrian and
        # car clips use another header variant, and so does the skater variant marked 01 14 at +0x34 (Skate
        # 3's own GVR2_Goofy_011 / GVR2_Reg_011 on complete Skate 3 skeletons, 10 animated groups, +0x36 =
        # 0x6A; Skate 2's goto fly-bys, Slappy's follow-the-leader intro).
        assert not sk.skater() or clip[scene_anims.HEADER + 0x34:scene_anims.HEADER + 0x36] == b'\x01\x14' or \
            clip[scene_anims.HEADER + 0x36] == len(sk.animated()), path
        # A female skater's character asks for '<scene>_female' (log 397: Skate 2's '_player' clip name was
        # never found, the intro player stayed unposed); Skate 3's own _Female1 files are named that way.
        if goals.intros.FEMALE_TO + '1.abin' in path:
            assert '_female' in scene_anims.chunk_name(clip), (path, scene_anims.chunk_name(clip))
        pose = scene_anims.pose_blocks(a.chunk(scene_anims.POSE))
        assert len(pose) == sk.m, path
        for (name, bones, _), block in zip(sk.group_keys(), pose):
            assert scene_anims.block_masks_fit(block, len(bones)), path
        if sk.skater():
            assert sk.complete(), f'{path}: skater skeleton {sk.name} without helper bones'
            # Skate 2 skeletons keep every bone where it was; the helpers come as one group at the end
            # (log 373: moving Skate 2's groups to Skate 3's layout contorted faces and crashed).
            if scene_anims.APPENDED_PREFIX + 'headend' in sk.names:
                last = sk.groups[-1]
                assert scene_anims.unpack_name(last[:6]) == scene_anims.APPENDED_GROUP, path
                assert last[7] + last[6] == sk.n and all(h in sk.names[last[7]:] for h in scene_anims.HELPERS), path
            assert len(set(sk.names)) == sk.n, path
            assert all(0 <= q < i for i, q in enumerate(sk.parents) if q >= 0), path
            skaters += 1
    return skaters


def check_objectives(files, manifest):
    """Photo and film objectives show Skate 2's own text (user, log 371: every goal read 'Manual Across
    the Fountain Ribbon'); a film's groups hold only its own parts (film_dwtn_01's other objectives are
    Downtown's and could never be met in New San Van)."""
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    records = {(r.cls, r.collection): r for r in bank.records()}
    english = {p.split('/')[3]: goals.read_label_table(d) for p, d in files.items()
               if '/fe/languages/' in p and '_HISTOGRAM_' not in p}['english']
    texts = 0
    for r in records.values():
        if r.cls != goals.OBJ:
            continue
        e = next((e for e in r.entries if e.key == goals.A_OBJ_DEF), None)
        if e is None:
            continue
        t = bank.pointers.get(('bin', e.target + 12))
        label = (bank.string(t) if t is not None else '') or ''
        assert not label.startswith(('ID_CHALLENGE_PHOTO_DWTN', 'ID_CHALLENGE_FILM_DWTN', 'ID_CHALLENGE_FILM_FILM')),             f'{r.collection:016X}: Skate 3 template objective text {label}'
        if label:
            assert english.get(dlc.label_id(label)), label
            texts += 1
    for x in manifest.get('films', {}).get('goals', []):
        parts = {h64(f"{x['name']}_p{i}") for i in range(x['parts'])}
        for sfx in ('_0', '_1'):
            g = records[(h64('challenge_objectives_group'), h64(x['name'] + sfx))]
            e = next(e for e in g.entries if e.key == h64('Objectives'))
            n = struct.unpack_from('>H', bank.bin, e.target)[0]
            keys = {struct.unpack_from('>QQ', bank.bin, e.target + 8 + 24 * i)[1] for i in range(n)}
            assert keys == parts, (x['name'] + sfx, sorted(map(hex, keys - parts)))
    # Round 386 (user: BLAOW's coping grind read '0.0m'): objective texts keep Skate 2's parameter (+16).
    blaow = records.get((goals.OBJ, h64('nsv_flm_4c01_cardiel_p1')))
    if blaow is not None:
        e = next(e for e in blaow.entries if e.key == goals.A_OBJ_DEF)
        t = bank.pointers.get(('bin', e.target + 16))
        assert t is not None and bank.string(t) == '8', 'BLAOW grind objective lost its 8 m parameter'
    # Film spot volumes (local data 00EC6AFD7F8A76D8) = the Skate 2 objectives' scoring boundaries, each a
    # volume of the film's own hull (volumes.txt); film_dwtn_01's Downtown ones never.
    hull_volumes = {}
    for line in ((STAGE / 'volumes.txt').read_text(encoding='ascii') if (STAGE / 'volumes.txt').is_file() else '').splitlines():
        vid, goal = line.split()[:2]
        hull_volumes.setdefault(goal, set()).add(int(vid, 16))
    spots = 0
    for x in manifest.get('films', {}).get('goals', []):
        stem = f"data/db/challenge_local_data/{x['name']}"
        if stem + '.vlt' not in files:
            continue
        local = goals.VaultReader(files[stem + '.vlt'], files[stem + '.bin'])
        for r in local.records():
            for e in r.entries:
                if e.key != 0x00EC6AFD7F8A76D8:
                    continue
                n = struct.unpack_from('>H', local.bin, e.target)[0]
                ids = {struct.unpack_from('>Q', local.bin, e.target + 16 + 16 * i)[0] for i in range(n)}
                # Some films' scoring boundaries are district volumes of the world stream, not of their hull.
                assert n, x['name']
                if x['name'] == 'nsv_flm_4c01_cardiel':
                    assert ids == {0x0005A86A03E38706, 0x0005A87003E38706}, sorted(f'{i:016X}' for i in ids)
                    assert ids <= hull_volumes.get(x['name'], ids), 'BLAOW spot volumes outside its hull'
                spots += 1
    assert spots >= 15, f'only {spots} films have spot volumes (15 of 40 Skate 2 films give scoring boundaries)'
    check_conditions(bank, records)
    return texts


LUA_KEYWORDS = {'and', 'break', 'do', 'else', 'elseif', 'end', 'false', 'for', 'function', 'if', 'in', 'local',
                'nil', 'not', 'or', 'repeat', 'return', 'then', 'true', 'until', 'while'}
XEX_IMAGE = HERE.parent / 'out' / 'research' / 'xex_image_tu' / 'default_82000000_011B0000.bin'


def check_conditions(bank, records):
    """Round 387 (user: BLAOW's transfer completed as soon as the goal started): every objective condition
    compiles the way Skate 3 wraps it (sub_82C76108: 'function %s( vars ) \\n%s\\n end'): one that fails to
    load, or errors, counts as met (sub_82C75EC8 returns the definition's default). The converter had dropped
    only '--' lines, leaving Skate 2's block-commented old code live in 13 film objectives. Every call names
    a Skate 3 function (a name in the XEX image), one the condition defines, or InitVars (the XEX's own Lua)."""
    import skate2_photo_goals as photo
    assert photo.strip_lua_comments('a = "--x" -- c\n--[[\nold ]] b\n--[==[ x ]==]c') == 'a = "--x" \n\n b\nc'
    kept = "t = [[ -- kept ]] .. '\\'--' .. \"--\""
    assert photo.strip_lua_comments(kept) == kept
    conditions = {}
    for r in records.values():
        e = next((e for e in r.entries if e.key == goals.A_OBJ_DEF), None) if r.cls == goals.OBJ else None
        t = bank.pointers.get(('bin', e.target)) if e is not None else None
        if t is not None:
            conditions[r.collection] = bank.bin[t:bank.bin.find(b'\0', t)].decode('latin1')
    assert len(conditions) >= 250, len(conditions)  # 271 since the Hall of Meat left (round 390)
    # Round 389: Skate 3's Lua numbers are 32-bit floats, so a volume id passed as a number is not the id
    # ('EnteredVolumesInOrder ( 1608379418248966, ... )' was left unquoted: a space before the bracket).
    unquoted = [f'{k:016X}' for k, v in conditions.items()
                if photo.UNQUOTED_VOLUME_ID.search(photo.strip_lua_comments(v))]
    assert not unquoted, f'objective conditions pass volume ids as Lua numbers: {unquoted}'
    try:
        import lupa.lua51 as lua51
    except ImportError:
        lua51 = None
        print('skip: lupa (Lua 5.1) not installed, objective conditions not compiled')
    if lua51 is not None:
        load = lua51.LuaRuntime().eval('function(s) local f, e = loadstring(s, "c"); return f and "" or e end')
        bad = {f'{k:016X}': err for k, v in conditions.items()
               if (err := load('function h_test( vars ) \n%s\n end' % v))}
        assert not bad, f'objective conditions that do not compile: {bad}'
    if not XEX_IMAGE.is_file():
        print('skip: no XEX image, objective condition calls not checked')
        return
    img = XEX_IMAGE.read_bytes()
    unknown = {}
    for k, text in conditions.items():
        text = photo.strip_lua_comments(text)
        text = re.sub(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'', '""', text)
        own = set(re.findall(r'function\s+([A-Za-z_]\w*)\s*\(', text)) | {'InitVars'}
        for m in re.finditer(r'(?<![\w.:])([A-Za-z_]\w*)(?:\s*[.:]\s*([A-Za-z_]\w*))?\s*\(', text):
            mod, fn = (m.group(1), m.group(2)) if m.group(2) else ('', m.group(1))
            if not mod and (fn in LUA_KEYWORDS or fn in own):
                continue
            if b'\0' + fn.encode() + b'\0' not in img or (mod and b'\0' + mod.encode() + b'\0' not in img):
                unknown.setdefault(f'{mod}.{fn}' if mod else fn, f'{k:016X}')
    assert not unknown, f'objective conditions call functions Skate 3 does not have: {unknown}'


def check_anywhere_films(files, manifest):
    """Round 391: Skate 2's anywhere team films ride on Skate 3's team film parts (film_anyw_01): type 39 and
    Global 3 through their group (the Challenge Map's Team filter sp_team lists AnywhereFilm), an own-it group
    of every part, a killed-it group with Skate 2's KilledItScore, New San Van's World, a local vault, and a
    goals.txt 'film' line without locators (they are filmed where the player is)."""
    import skate2_anywhere_films as anyw
    part = manifest.get('anywhere_films', {})
    rows = part.get('goals', [])
    assert len(rows) >= 11, f'{len(rows)} anywhere films (Skate 2 has 11 single-player ones)'
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    recs = {(r.cls, r.collection): r for r in bank.records()}

    def value(cls, coll, key):
        while coll:
            r = recs.get((cls, coll))
            if r is None:
                return None
            e = next((e for e in r.entries if e.key == key), None)
            if e is not None:
                return e
            coll = r.parent
        return None

    def refs(e):
        n, _, stride = struct.unpack_from('>HHH', bank.bin, e.target)
        return [struct.unpack_from('>QQ', bank.bin, e.target + 8 + stride * i)[1] for i in range(n)]

    lines = {line.split()[2]: line.split() for line in (STAGE / 'goals.txt').read_text(encoding='ascii').splitlines()
             if len(line.split()) >= 3}
    for x in rows:
        n = x['name']
        key = h64(n)
        assert recs[(goals.GD, key)].parent == h64(anyw.GROUP), n
        assert value(goals.GD, key, h64('ChallengeType')).value == 39, n
        assert value(goals.GD, key, h64('Global')).value == 3, n
        world = value(goals.GD, key, h64('World'))
        assert world is not None and struct.unpack_from('>Q', bank.bin, world.target)[0] == goals.WORLD_KEY, n
        parts = {h64(f'{n}_p{i}') for i in range(x['parts'])}
        own, kill = value(goals.GD, key, goals.A_OWN_GROUP), value(goals.GD, key, goals.A_KILL_GROUP)
        assert refs(own) == [h64(n + '_0')] and refs(kill) == [h64(n + '_1')], n
        for g in (n + '_0', n + '_1'):
            e = next(e for e in recs[(goals.OG, h64(g))].entries if e.key == h64('Objectives'))
            assert set(refs(e)) == parts, g
        points = next(e for e in recs[(goals.OG, h64(n + '_1'))].entries if e.key == h64('PointRequirement'))
        assert points.value == x['killed_it_points'] > 0, n
        assert f'data/db/challenge_local_data/{n}.vlt' in files, n
        assert lines.get(n, [''])[0] == 'film' and not any(o.startswith('locators=') for o in lines[n][4:]), n
        assert x['title'] and x['description'], n
    return len(rows)


def check_photo_sequences(files, manifest):
    """Round 392: Skate 2's multi-objective photos (TM Burnette x4, SBM Braydon): own it (_0) and killed it (_2)
    list every objective (as Skate 3's photo_univ_07); killed-it shots carry the points requirement (own_it()
    wrapper), a counting objective (GetTotalNumCompletedObjectives) stays as it is; only objective 0 keeps the
    shot camera."""
    import skate2_photo_goals as photo
    rows = [x for x in manifest.get('photos', {}).get('goals', []) if x.get('sequence')]
    assert len(rows) >= 5, f'{len(rows)} photo sequences (TM Burnette x4 + SBM Braydon)'
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    recs = {(r.cls, r.collection): r for r in bank.records()}

    def lua(name):
        e = next(e for e in recs[(goals.OBJ, h64(name))].entries if e.key == goals.A_OBJ_DEF)
        t = bank.pointers[('bin', e.target)]
        return bank.bin[t:bank.bin.find(b'\0', t)].decode('latin1')

    for x in rows:
        n, k = x['name'], x['sequence']
        for sfx in ('_0', '_2'):
            e = next(e for e in recs[(goals.OG, h64(n + sfx))].entries if e.key == h64('Objectives'))
            cnt, _, stride = struct.unpack_from('>HHH', bank.bin, e.target)
            keys = [struct.unpack_from('>QQ', bank.bin, e.target + 8 + stride * i)[1] for i in range(cnt)]
            assert keys == [h64(n + sfx)] + [h64(f'{n}{sfx}_p{i}') for i in range(1, k + 1)], (n, sfx)
        for i in range(1, k + 1):
            own, killed = lua(f'{n}_0_p{i}'), lua(f'{n}_2_p{i}')
            assert 'own_it' not in own and ('own_it' in killed) != photo.counts_objectives(own), (n, i)
            assert not any(e.key == photo.A_SHOT_CAMERA for e in recs[(goals.OBJ, h64(f'{n}_0_p{i}'))].entries), n
        if photo.counts_objectives(lua(n + '_0')):
            assert 'own_it' not in lua(n + '_2'), f'{n}: the killed-it counter must count, not need points'
    return len(rows)


def check_unique_trick_groups(files, manifest):
    """Round 404: a photo/film Skate 2 gives a unique-trick group (local data RefSpec 70DB0D8920D16EFE to a
    skatercollections trick group) keeps it in its local data, or ObjectiveInfo.NumUniqueTrickDone stays 0 (Duffy's
    Rail Termination: 'three different grinds' never counted); goals without one carry none."""
    import skate2_photo_goals as photo
    rows = [x for k in ('photos', 'films', 'anywhere_films') for x in manifest.get(k, {}).get('goals', [])]
    carried = {}
    for x in rows:
        stem = f"data/db/challenge_local_data/{x['name']}"
        local = goals.VaultReader(files[stem + '.vlt'], files[stem + '.bin'])
        rec = next(r for r in local.records() if r.collection == h64(x['name']))
        e = next((e for e in rec.entries if e.key == photo.A_UNIQUE_TRICK_GROUP), None)
        noted = any('unique-trick group' in n for n in x.get('notes', []))
        assert (e is not None) == noted, x['name']
        if e is not None:
            cls, coll, ptr = struct.unpack_from('>QQQ', local.bin, e.target)
            assert cls == 0x5B47469D2D895DDE and coll and not ptr, (x['name'], f'{cls:016X} {coll:016X}')
            carried[x['name']] = coll
    assert carried.get('nsv_flm_3a01_duffy') == h64('grinds'), carried
    assert len(carried) >= 12, sorted(carried)
    return len(carried)


def check_objective_rows(files, manifest):
    """Round 405 (user: Duffy's Rail Termination listed three empty rows under 'Do 3 different Grinds', Rail Hopping
    four): Skate 3 lists the objectives of a goal's own-it / killed-it groups (sub_82C6D5E8: Challenge Map sign-up
    and HUD) unless DisplayInHUD is false. Photos, films and team films keep Skate 2's DisplayInHUD and FractionTotal,
    so every objective they list has text, Skate 2's helper objectives are hidden and its counters keep their
    total. Returns (hidden helper objectives, counting objectives)."""
    import skate2_photo_goals as photo
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    recs = {(r.cls, r.collection): r for r in bank.records()}
    english = {p.split('/')[3]: goals.read_label_table(d) for p, d in files.items()
               if '/fe/languages/' in p and '_HISTOGRAM_' not in p}['english']

    def attr(cls, coll, key):
        seen = set()
        while coll and coll not in seen:
            seen.add(coll)
            r = recs.get((cls, coll))
            if r is None:
                return None
            e = next((e for e in r.entries if e.key == key), None)
            if e is not None:
                return e
            coll = r.parent
        return None

    def refs(e):
        n, _, stride = struct.unpack_from('>HHH', bank.bin, e.target)
        return [struct.unpack_from('>QQ', bank.bin, e.target + 8 + stride * i)[1] for i in range(n)]

    def shown(okey):
        e = attr(goals.OBJ, okey, photo.A_DISPLAY_IN_HUD)
        return e is None or e.value != 0

    def fraction(okey):
        e = attr(goals.OBJ, okey, photo.A_FRACTION_TOTAL)
        return (e.value >> 16) & 0xFFFF if e is not None else 0

    empty, hidden, counting = [], set(), {}
    for kind in ('photos', 'films', 'anywhere_films'):
        for x in manifest.get(kind, {}).get('goals', []):
            for gk in (goals.A_OWN_GROUP, goals.A_KILL_GROUP):
                for g in refs(attr(goals.GD, h64(x['name']), gk)):
                    for o in refs(attr(goals.OG, g, h64('Objectives'))):
                        if not shown(o):
                            hidden.add(o)
                            continue
                        d = attr(goals.OBJ, o, goals.A_OBJ_DEF)
                        t = bank.pointers.get(('bin', d.target + 12)) if d is not None else None
                        label = (bank.string(t) if t is not None else '') or ''
                        if not label or not english.get(dlc.label_id(label)):
                            empty.append(f"{x['name']}: {o:016X}")
                        if fraction(o) > 1:
                            counting[o] = fraction(o)
    assert not empty, f'listed objectives without text (empty rows): {empty[:8]} ({len(empty)})'
    duffy = 'nsv_flm_3a01_duffy'
    assert counting.get(h64(duffy + '_p0')) == 3 and all(h64(f'{duffy}_p{i}') in hidden for i in (1, 2, 3)), \
        "Duffy's Rail Termination: 'Do 3 different Grinds' counts to 3, its grind checks hidden"
    rail = 'nsv_flm_1a04'
    assert counting.get(h64(rail + '_p4')) == 4 and all(h64(f'{rail}_p{i}') in hidden for i in range(4)), \
        'Rail Hopping: its 4 unique tricks counted on objective 4, the rest hidden'
    assert len(hidden) >= 90 and len(counting) >= 20, (len(hidden), len(counting))
    return len(hidden), len(counting)


def check_skate_boundaries(files, manifest):
    """Round 392: S.K.A.T.E. games Skate 2 bounds by data/boundary/<name>.xml alone (Alphabet, Classic) carry a
    generated boundary volume in their second hull covering that polygon's x/z extent; a game Skate 2 gives no
    intro (the School DLC game) writes an empty intro list over its group's."""
    import skate2_skate_goals as skate
    rows = manifest.get('skate', {}).get('goals', [])
    boxes = {}
    for line in (STAGE / 'volumes.txt').read_text(encoding='ascii').splitlines():
        vid, goal, role, *box = line.split()
        boxes[(goal, vid)] = (role, [float(v) for v in box])
    polygons = {n.split('/')[-1][:-4]: skate.boundary_polygon(d) for n, d in goals.read_archive(
        goals.REPO.parent / 'Skate 2' / 'data' / 'big/miscload.big',
        lambda n: n.startswith('data/boundary/t_') and n.endswith('.xml')).items()}
    generated = [x for x in rows if len(x['hulls']) == 2 and x['hulls'][1]['skate2_hull'].lower().startswith('ol_')]
    assert {x['source'] for x in generated} >= {'t_1b_01_skate_alphabet', 't_4b_01_skate_classic'}, generated
    for x in generated:
        role, (x0, y0, z0, x1, y1, z1) = boxes[(x['name'], x['boundary'])]
        poly = polygons[x['source']]
        assert role == 'boundary' and y1 - y0 >= 50, (x['name'], role, y0, y1)
        assert abs(x0 - min(p[0] for p in poly)) < 0.1 and abs(x1 - max(p[0] for p in poly)) < 0.1, x['name']
        assert abs(z0 - min(p[1] for p in poly)) < 0.1 and abs(z1 - max(p[1] for p in poly)) < 0.1, x['name']
    introless = [x for x in rows if not x.get('intro')]
    for x in introless:
        local = vault(files, f"data/db/challenge_local_data/{x['name']}")
        rec = next(r for r in local.records() if r.collection == h64(x['name']))
        e = next(e for e in rec.entries if e.key == skate.A_INTRO)
        assert struct.unpack_from('>H', local.bin, e.target)[0] == 0, f"{x['name']}: intro list not empty"
    check_skate_routes(files, rows)
    # Each game streams its own hull(s): RequiredChallengeHull names them, not the template's skate_dwtn_02.
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    gd = {r.collection: r for r in bank.records() if r.cls == goals.GD}
    for x in rows:
        (e,) = [e for e in gd[h64(x['name'])].entries if e.key == goals.A_HULLS]
        count = struct.unpack_from('>H', bank.bin, e.target)[0]
        hulls = [bank.string(bank.pointers[('bin', e.target + 8 + 4 * i)]) for i in range(count)]
        assert hulls == [h['name'] for h in x['hulls']], (x['name'], hulls)
    return len(generated), len(introless)


def check_skate_routes(files, rows):
    """Round 393: a S.K.A.T.E. game with Skate 2 AI paths ships its route as ch_skate_dwtn_NN (every path key
    Skate 3's {1, 'dwtn', 13, NN, tag, n}), names it in its global data's route index and lists the renamed paths
    (SkateChallengePaths, local data) the 'skate' state graph's FilterPaths reads."""
    import skate2_skate_goals as skate
    import skate2_photo_goals as photo
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    gd = {r.collection: r for r in bank.records() if r.cls == goals.GD}
    routed = [x for x in rows if x.get('ai_route')]
    assert len(routed) >= 5, [x['name'] for x in rows]
    # Round 404: a game without Skate 2 AI paths is left out (Elementary S.K.A.T.E.: the pro stood still).
    assert routed == rows, [x['name'] for x in rows if not x.get('ai_route')]
    for x in routed:
        nn = int(x['ai_route'].rsplit('_', 1)[1])
        data = files[f"{photo.ROUTE_DIR}/AIPATH_Challenge_{x['ai_route']}.rx2"]
        count, dictionary = struct.unpack_from('>I', data, 0x20)[0], struct.unpack_from('>I', data, 0x30)[0]
        (base,) = [struct.unpack_from('>I', data, dictionary + i * 0x18)[0] for i in range(count)
                   if struct.unpack_from('>I', data, dictionary + i * 0x18 + 20)[0] == photo.AIPATH_TYPE]
        paths, first = struct.unpack_from('>II', data, base)
        keys = [data[base + first + i * photo.AIPATH_RECORD + photo.AIPATH_KEY_AT:][:16] for i in range(paths)]
        assert all(k[:7] == b'\1dwtn' + bytes([photo.ROUTE_TYPES['skate'], nn]) for k in keys), x['name']
        route = next(e for e in gd[h64(x['name'])].entries if e.key == photo.A_ROUTE_INDEX)
        assert route.value >> 24 == nn, (x['name'], route.value)
        local = vault(files, f"data/db/challenge_local_data/{x['name']}")
        rec = next(r for r in local.records() if r.collection == h64(x['name']))
        e = next(e for e in rec.entries if e.key == skate.A_SKATE_PATHS)
        names = [local.string(t) for (space, o), t in local.pointers.items()
                 if space == 'bin' and e.target <= o < e.target + 8 + 808 and local.string(t)]
        assert len(names) == x['ai_paths'] and all(n.startswith(f"{x['ai_route']}_") for n in names), (x['name'], names)
        assert struct.unpack_from('>HHH', local.bin, e.target) == (1, 1, 808), x['name']


def check_cameras(files, manifest):
    """Photo, film, race, follow-the-leader and contest clones: a fixed camera on the goal's own spot, or its
    flag cleared (log 367: the template's flag with dropped coordinates built the photo camera from zeros;
    log 453: the same for races and contests, whose walk-up sign-up showed the world origin)."""
    import skate2_photo_goals as photo
    bank = vault(files, 'data/db/challengebanks/dlc_nsvgoals')
    gd = {r.collection: r for r in bank.records() if r.cls == h64('challenge_global_data')}
    placed = cleared = 0
    for section in ('photos', 'films', 'races', 'ftl', 'contests'):
        for x in manifest.get(section, {}).get('goals', []):
            entries = {e.key: e for e in gd[h64(x['name'])].entries}
            if x.get('camera'):
                pos = struct.unpack_from('>3f', bank.bin, entries[photo.A_CAMERA_POSITION].target)
                way = struct.unpack_from('>3f', bank.bin, entries[photo.A_CAMERA_DIRECTION].target)
                assert all(abs(a - b) < 0.01 for a, b in zip(pos, x['camera']['position'])), x['name']
                assert abs(sum(c * c for c in way) - 1.0) < 1e-3, x['name']
                placed += 1
            else:
                assert photo.A_CAMERA_POSITION not in entries and photo.A_CAMERA_DIRECTION not in entries
                assert photo.A_CAMERA_FLAG not in entries or entries[photo.A_CAMERA_FLAG].value in (0, None), \
                    x['name']
                cleared += 1
    # Class check: no package goal's fixed camera resolves (through its parent records, the package's then
    # Skate 3's challengebanks/main) to the flag on with the default (0, 0, 0) position.
    native = ROOT / 'game' / 'data' / 'big' / 'db.big'
    if native.is_file():
        s3 = goals.read_archive(native, lambda n: n.startswith('data/db/challengebanks/main.'))
        main = Vault(s3['data/db/challengebanks/main.vlt'], s3['data/db/challengebanks/main.bin'])
        chain = {r.collection: (main, r) for r in main.records() if r.cls == h64('challenge_global_data')}
        chain.update({c: (bank, r) for c, r in gd.items()})
        rows = list(manifest['goals']) + [x for v in manifest.values() if isinstance(v, dict)
                                          for x in (v.get('goals') or []) if isinstance(v.get('goals'), list)]
        names = {h64(x['name']): x['name'] for x in rows if isinstance(x, dict) and 'name' in x}
        origin = []
        for c, name in names.items():
            got, at = {}, c
            while at in chain and len(got) < 2:
                v, r = chain[at]
                for e in r.entries:
                    if e.key == photo.A_CAMERA_FLAG and 'flag' not in got:
                        got['flag'] = e.value
                    elif e.key == photo.A_CAMERA_POSITION and 'pos' not in got and e.target is not None:
                        got['pos'] = struct.unpack_from('>3f', v.bin, e.target)
                at = r.parent
            if got.get('flag') and got.get('pos', (0.0, 0.0, 0.0)) == (0.0, 0.0, 0.0):
                origin.append(name)
        assert not origin, f'fixed camera on at the world origin: {sorted(origin)}'
    # The photo editor's camera (objective attribute, logs 375-380: Downtown's spot) is the goal's own.
    objectives = {r.collection: r for r in bank.records() if r.cls == goals.OBJ}
    shots = 0
    for x in manifest.get('photos', {}).get('goals', []):
        for sfx in ('_0', '_1', '_2'):
            e = next((e for e in objectives[h64(x['name'] + sfx)].entries if e.key == photo.A_SHOT_CAMERA), None)
            if e is None:
                continue
            pos = struct.unpack_from('>3f', bank.bin, e.target + photo.SHOT_CAMERA_POSITION_AT)
            # Skate 2's own shot camera, near the goal's spot (not Downtown's 231.4, 27.7, 33.7).
            # (zeros: Skate 2 sets no shot position there; the game's default framing, as photo_univ_01)
            assert pos == (0.0, 0.0, 0.0) or x.get('camera') and \
                sum((a - b) ** 2 for a, b in zip(pos, x['camera']['position'])) < 60 ** 2, (x['name'] + sfx, pos)
            # Each slot names a replay scene (log 385: without one no shot sequence ran).
            src = goals.Source(files['data/db/challengebanks/dlc_nsvgoals.vlt'],
                               files['data/db/challengebanks/dlc_nsvgoals.bin'], 'pkg')
            hl = next(h for h in src.records[(goals.OBJ, h64(x['name'] + sfx))].entries if h.key == photo.A_SHOT_CAMERA)
            names = dict(src.entry_value(hl)[1].ptrs)
            assert all(names.get(slot) for slot in photo.SHOT_SLOTS), (x['name'] + sfx, names)
            # Skate 3 reads the slot's second vector as a unit direction (or zero), not Skate 2's look-at point.
            for slot in photo.SHOT_SLOTS:
                way = struct.unpack_from('>3f', bank.bin, e.target + slot + 0x20)
                assert way == (0.0, 0.0, 0.0) or abs(sum(c * c for c in way) - 1.0) < 1e-3, (x['name'] + sfx, way)
            shots += 1
    assert shots, 'no photo editor camera written'
    # volumes.txt (src/ goal volume trace): every package goal hull volume, once.
    rows = (STAGE / 'volumes.txt').read_text(encoding='ascii').splitlines()
    ids = [r.split()[0] for r in rows if r]
    assert len(ids) == len(set(ids)) > 0
    return placed, cleared


def check_teleports(files, manifest):
    """Teleport markers: records on Skate 3's base 'teleports' group, trigger hulls, moved locators."""
    import skate2_teleports as tp
    from inspect_sfil import assets, dictionary
    from skate2_collision import clustered_mesh
    # The literal RefPack writer round-trips odd sizes (refpack_literal checks itself).
    for size in (0, 1, 3, 4, 5, 111, 112, 113, 1000):
        tp.refpack_literal(bytes((i * 7) & 255 for i in range(size)))
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    records = {(r.cls, r.collection): r for r in bank.records()}
    group = records[(goals.CH, h64(goals.TELEPORT_GROUP))]
    assert group.parent == h64(goals.ROOT)
    sg = next(e for e in group.entries if e.key == h64('StateGraph'))
    assert struct.unpack_from('>QQ', bank.bin, sg.target) == (goals.SG, h64('teleport'))
    # The group's global data starts its teleports without the career prerequisite
    # check (log 351: the manager filtered the lighthouse teleport out).
    group_gd = records[(goals.GD, h64(goals.TELEPORT_GROUP))]
    prereq = [e for e in group_gd.entries if e.key == goals.A_IGNORE_PREREQ]
    assert len(prereq) == 1 and prereq[0].target is None and prereq[0].value == goals.BOOL_TRUE, prereq
    arena = files[f'{goals.LOCATOR_DIR}/{goals.TELEPORT_ARENA}']
    groups = {n: m for k, n, _, m in goals.eb0009_locators(arena) if k == 'G'}
    markers = manifest['teleports']['markers']
    assert [m['name'] for m in markers] == [t['name'] for t in goals.TELEPORTS]
    for t, m in zip(goals.TELEPORTS, markers):
        n = t['name']
        ch = records[(goals.CH, h64(n))]
        gd = records[(goals.GD, h64(n))]
        assert ch.parent == gd.parent == h64(goals.TELEPORT_GROUP)
        by_key = {e.key: e for e in gd.entries}
        assert bank.string(by_key[h64('Location')].target) == t['start_locator']
        # The shape of Skate 3's own tele_dwtn_to_dwtnskpk (log 348: its hull loads with Downtown);
        # A_FREESKATE_ACTIVE inherits false (true = never registered, round 270).
        assert set(by_key) == {h64('Location'), goals.A_HULLS, h64('Title'), h64('World')}
        assert bank.string(bank.pointers[('bin', by_key[goals.A_HULLS].target + 8)]) == n
        assert struct.unpack_from('>Q', bank.bin, by_key[h64('World')].target)[0] == goals.WORLD_KEY
        records = [(rn, m) for k, rn, _, m in goals.eb0009_locators(arena) if k == 'R']
        for name, pos in ((t['start_locator'], t['start']), (t['exit_locator'], t['exit'])):
            assert max(abs(a - b) for a, b in zip(groups[name][12:15], pos)) < 1e-3, name
            # Child records moved along (Skate 3's own teleport start has ::spawn_01; log 349).
            kids = [m for rn, m in records if rn.startswith(name + '::')]
            assert kids and all(max(abs(a - b) for a, b in zip(m[12:15], pos)) < 1e-3 for m in kids), name
        xsf = files[f'data/content/missions/{n}/cSim_Global.xsf']
        lo, hi = goals.teleport_box(t)
        (_, _, (a, _)), = list(assets(xsf))
        for e in dictionary(a):
            if e['kind'] == 0x80006:
                tris, bounds, _ = clustered_mesh(a[e['pointer']:e['pointer'] + e['size']], True)
                assert abs(tris.reshape(-1, 3).min(0) - lo).max() < 0.01 and abs(tris.reshape(-1, 3).max(0) - hi).max() < 0.01
        assert goals.cell_contents(xsf)[1] == [int(m['volume_id'], 16)]
        local = vault(files, f'data/db/challenge_local_data/{n}')
        (lr,) = list(local.records())
        assert lr.parent == h64(goals.TELEPORT_GROUP)
        ext = next(e for e in lr.entries if e.key == goals.A_TELEPORT_EXIT)
        assert local.string(local.pointers[('bin', ext.target + 32)]) == t['exit_locator']
        assert struct.unpack_from('>Q', local.bin, ext.target + 16)[0] == goals.WORLD_KEY
    # Skate 2's own stadium teleports (round 393): the same shape, Skate 2's trigger (in its renamed hull, or the
    # world's BAM cells when Skate 2 has no hull for it), start locator and every exit (the ramp elevators four),
    # all in arenas the package ships, each group with its child spawn points (log 349: childless groups never
    # stream in).
    rows = manifest['teleports'].get('skate2', [])
    assert [x['name'] for x in rows] == [n for n, _, _ in goals.S2_TELEPORTS], rows
    shipped = {}
    for path, data in files.items():
        if path.startswith(goals.LOCATOR_DIR + '/') and path.endswith('.rx2'):
            for k, n, _, m in goals.eb0009_locators(data):
                shipped.setdefault(n, k)
    lines = {line.split()[2]: line.split() for line in (STAGE / 'goals.txt').read_text(encoding='ascii').splitlines()
             if line.startswith('teleport ')}
    bank_records = {(r.cls, r.collection): r for r in bank.records()}
    for x in rows:
        n = x['name']
        ch, gd = bank_records[(goals.CH, h64(n))], bank_records[(goals.GD, h64(n))]
        assert ch.parent == gd.parent == h64(goals.TELEPORT_GROUP), n
        by_key = {e.key: e for e in gd.entries}
        assert set(by_key) == {h64('Location'), h64('Title'), h64('World')} | ({goals.A_HULLS} if x['hull'] else set()), n
        assert bank.string(by_key[h64('Location')].target) == x['start_locator'], n
        local = vault(files, f'data/db/challenge_local_data/{n}')
        (lr,) = list(local.records())
        ext = next(e for e in lr.entries if e.key == goals.A_TELEPORT_EXIT)
        count = struct.unpack_from('>H', local.bin, ext.target)[0]
        assert count == len(x['exits']) >= 1, n
        for i, name in enumerate(x['exits']):
            assert local.string(local.pointers[('bin', ext.target + 8 + 32 * i + 24)]) == name, (n, i)
            assert struct.unpack_from('>Q', local.bin, ext.target + 8 + 32 * i + 8)[0] == goals.WORLD_KEY, (n, i)
        trig = next(e for e in lr.entries if e.key == goals.A_TELEPORT_TRIGGER)
        assert struct.unpack_from('>Q', local.bin, trig.target + 8)[0] == int(x['volume_id'], 16), n
        if x['hull']:
            assert int(x['volume_id'], 16) in goals.cell_contents(files[f"data/content/missions/{x['hull']}/cSim_Global.xsf"])[1], n
        for loc in [x['start_locator']] + x['exits']:
            assert shipped.get(loc) == 'G' and any(k.startswith(loc + '::') for k in shipped), (n, loc)
        assert sorted(o[5:] for o in lines[n][3:] if o.startswith('exit=')) == sorted(x['exits']), n
        # Round 393: the Location is the locator in the trigger volume (Skate 3 marks and streams a teleport
        # there; Skate 2's Training Facility records name the arrival side).
        if x['trigger_box']:
            lo, hi = x['trigger_box']
            assert goals.box_distance(shipped_matrix(files, x['start_locator'])[12:15], lo, hi) <= goals.TRIGGER_REACH, n
            assert [lo, hi] == [list(v) for v in goals.trigger_volume_box(
                files[f"data/content/missions/{x['hull']}/cSim_Global.xsf"], int(x['volume_id'], 16))], n
        # Several exits: the popup's titles (TeleportExitTitles in the local record, one per exit) and their texts.
        titles = next((e for e in lr.entries if e.key == goals.A_EXIT_TITLES), None)
        assert (titles is not None) == (len(x['exits']) > 1), n
        if titles is not None:
            assert struct.unpack_from('>HH', local.bin, titles.target) == (len(x['exits']),) * 2, n
            got = [local.string(local.pointers[('bin', titles.target + 8 + 4 * i)]) for i in range(len(x['exits']))]
            assert got == x['exit_titles'] and all(t.startswith('ID_TELEPORT_') for t in got), (n, got)
    # Every package teleport line places each exit (place=<exit>@16 floats) at the exit locator's packaged matrix;
    # the Training Facility pair: the enter teleport leads to the installed stream (to=), the exit runs on it.
    import build_skate2_training_facility as tf
    for x in markers + rows:
        n = x['name']
        opts = lines[n][3:]
        exits = [o[5:] for o in opts if o.startswith('exit=')]
        places = {o[6:].split('@')[0]: [float(v) for v in o.split('@')[1].split(',')] for o in opts
                  if o.startswith('place=')}
        assert sorted(places) == sorted(exits), n
        for e, m in places.items():
            assert len(m) == 16 and max(abs(a - b) for a, b in zip(m, shipped_matrix(files, e))) < 1e-3, (n, e)
        streams = {o.split('=', 1)[0]: o.split('=', 1)[1] for o in opts if o.startswith(('stream=', 'to='))}
        want = {'stream': x['stream']} if x.get('stream', 'BAM') != 'BAM' else {}
        if x.get('to'):
            want['to'] = x['to']
        assert streams == want, (n, streams)
        # A teleport running off New San Van's own map names where its exits are (log 484: the Training
        # Facility's exit teleport without to= kept the skater in the facility's stream, in the void).
        assert x.get('stream', 'BAM') == 'BAM' or x.get('to'), n
    tf_rows = {x['name']: x for x in rows if tf.STREAM in (x['stream'], x['to'])}
    assert set(tf_rows) == {'nsv_tp_0801_tf_enter', 'nsv_tp_0801_tf_exit'}, sorted(tf_rows)
    assert tf_rows['nsv_tp_0801_tf_enter']['to'] == tf.STREAM == goals.TF_STREAM
    assert tf_rows['nsv_tp_0801_tf_exit']['stream'] == tf.STREAM and tf_rows['nsv_tp_0801_tf_exit']['to'] == 'BAM'
    # The popup text the state graph names, in every language table.
    check_labels_present(files, [goals.EXIT_POPUP_LABEL] + [t for x in rows for t in x['exit_titles']])
    return len(markers) + len(rows)


def check_labels_present(files, labels):
    """Each label has text in the European tables and an empty Japanese entry (as retail)."""
    tables = {p.split('/')[3]: goals.read_label_table(d) for p, d in files.items()
              if '/fe/languages/' in p and '_HISTOGRAM_' not in p}
    for label in labels:
        for lang, table in tables.items():
            text = table.get(dlc.label_id(label))
            assert text is not None and (text == b'') == (lang == 'japanese'), (label, lang)


def check_goal_placements(files):
    """Round 396: the Challenge Map lists every Skate 2 map's goals and starts one on another map by reloading into
    it at its start locator: each goals.txt goal locator with a place= stands where the location teleport puts the
    skater at that packaged group (round 398: its first spawn record), and every playable goal off New San Van's own
    map (stream=) has one."""
    kinds = ('goal', 'photo', 'film', 'skate', 'race', 'ftl', 'contest')
    placed = 0
    seen = {}
    for line in (STAGE / 'goals.txt').read_text(encoding='ascii').splitlines():
        fields = line.split()
        if not fields or fields[0] not in kinds or len(fields) < 4 or not fields[2].startswith('nsv_'):
            continue
        opts = fields[4:]
        locators = next((o[9:].split(',') for o in opts if o.startswith('locators=')), [])
        places = {o[6:].split('@')[0]: [float(v) for v in o.split('@')[1].split(',')] for o in opts
                  if o.startswith('place=')}
        assert set(places) <= set(locators), (fields[2], sorted(places))
        for name, m in places.items():
            assert len(m) == 16 and max(abs(a - b) for a, b in zip(m, shipped_spawn(files, name))) < 1e-3, name
            seen[name] = m
        if any(o.startswith('stream=') for o in opts):
            assert places, f'{fields[2]}: a goal on another map needs a placed start locator'
        placed += bool(places)
    assert placed >= 150, placed
    # Round 398: the spot Skate 3's location teleport chose in log 490 (Alphabet S.K.A.T.E.: its spawnpoint01, 2.2 m
    # from the group) and Rob's rdfp_04 spawn01 at Skate 2's Fantasy Plaza coordinates (Skate 3's own copy of that
    # arena stands 2443 / -650 / 2705 m away).
    for name, xyz in (('t_1b_01_skate_alphabet_challengelocator01', (1441.492, 85.381, -235.713)),
                      ('m_2x_04_spotfilm_rdfp_04_challengelocator01', (-1698.74, 648.256, -1661.311))):
        assert max(abs(a - b) for a, b in zip(seen[name][12:15], xyz)) < 1e-2, (name, seen[name][12:15])
    return placed


def shipped_matrix(files, locator):
    """The 16 floats of a packaged locator group (the arenas under goals.LOCATOR_DIR)."""
    for path, data in files.items():
        if path.startswith(goals.LOCATOR_DIR + '/') and path.endswith('.rx2'):
            for k, n, _, m in goals.eb0009_locators(data):
                if k == 'G' and n == locator:
                    return [float(v) for v in m]
    raise AssertionError(f'locator {locator} not packaged')


def shipped_spawn(files, locator):
    """Where Skate 3's location teleport puts the skater at a packaged locator group (goals.spawn_points: its first
    spawn record, else the group)."""
    for path, data in files.items():
        if path.startswith(goals.LOCATOR_DIR + '/') and path.endswith('.rx2'):
            points = goals.spawn_points(goals.eb0009_locators(data))
            if locator in points:
                return points[locator]
    raise AssertionError(f'locator {locator} not packaged')


def dmo_positions(xsf):
    """Translations of the movable objects (eb001d instance matrices) in a cSim cell."""
    from inspect_sfil import assets, dictionary
    out = []
    for _, _, (arena, _) in assets(xsf):
        for e in dictionary(arena):
            if e['kind'] != 0xEB001D:
                continue
            blk = arena[e['pointer']:e['pointer'] + e['size']]
            for o in range(64, len(blk) - 16, 4):
                x, y, z, w = struct.unpack_from('>4f', blk, o)
                r = struct.unpack_from('>12f', blk, o - 48)
                if w == 1.0 and r[3] == r[7] == r[11] == 0 and abs(r[5]) > 0.3 and \
                        max(abs(x), abs(z)) < 6000 and abs(y) < 500:
                    out.append((x, y, z))
    return out


def dmo_reset_modes(bank, name):
    """Element modes of a packaged goal's tDMOResetInfo ([] when it has none)."""
    rec = next((r for r in bank.records() if r.cls == h64('challenge_global_data') and r.collection == h64(name)), None)
    e = next((e for e in rec.entries if e.key == goals.A_DMO_RESET), None) if rec else None
    if e is None:
        return []
    count, _, size = struct.unpack_from('>HHH', bank.bin, e.target)
    return [struct.unpack_from('>I', bank.bin, e.target + 8 + size * i)[0] for i in range(count)]


def check_dmo_reset(files, manifest):
    """Skate 2's tDMOResetInfo (the boundaries whose movable objects reset or are taken out) on the goals that have
    it in Skate 2: mode 0 (reset), 1 and 2 (take out; round 402, log 494: Can You Spell Girl's trick area kept the
    world's picnic table inside the mission's kicker, and the AIs ran off on foot). The take-out disables every
    object in its volume (log 412: Projects Picnic's own props went too), so goals.txt lists every movable object
    of the package's mission hulls ('dmo <key> <hull>', the DMO manager's map key at record +96) for src/ to
    keep; none of those keys may be a world movable's."""
    bank = vault(files, 'data/db/challengebanks/dlc_nsvgoals')
    gd = {r.collection: r for r in bank.records() if r.cls == h64('challenge_global_data')}
    have = {c for c, r in gd.items() if any(e.key == goals.A_DMO_RESET for e in r.entries)}
    assert dmo_reset_modes(bank, 'nsv_ftl_6a01_spillway') == [0], "Spillway lost Skate 2's mode-0 DMO reset"
    assert set(dmo_reset_modes(bank, 'nsv_bt_1a01_street')) == {1}, 'Projects Picnic lost its take-out (mode 1)'
    assert set(dmo_reset_modes(bank, 'nsv_skt_4a01_carroll_koston')) == {2}, 'Girl lost its take-out (mode 2)'
    listed = {}
    for line in (STAGE / 'goals.txt').read_text(encoding='ascii').splitlines():
        f = line.split()
        if f and f[0] == 'dmo':
            listed[int(f[1], 16)] = f[2]
    girl = [k for k, h in listed.items() if h == 'nsv_skt_4a01_carroll_koston']        # packaged hull names
    assert len(girl) == 6, f"Girl's six mission props not all listed: {len(girl)}"
    assert sum(h == 'nsv_bt_1a01_street_b' for h in listed.values()) == 5, "Projects Picnic's five quarter pipes"
    world = set()
    for cell in sorted((ROOT / 'mods' / 'skate2' / 'world-support-gvr-v1').glob('cSim_*.xsf')):
        world |= set(dmo_keys(cell.read_bytes()))
    assert world and not (world & set(listed)), f'{len(world & set(listed))} mission DMO keys are world movables'
    return len(have), len(listed)


def dmo_keys(xsf):
    """DMO manager map keys (EB001D record +96) of a cSim cell's movable objects."""
    from inspect_sfil import assets, dictionary
    out = []
    for _, _, (arena, _) in assets(xsf):
        for e in dictionary(arena):
            if e['kind'] == 0xEB001D:
                blk = arena[e['pointer']:e['pointer'] + e['size']]
                count, first = struct.unpack_from('>I', blk, 4)[0], struct.unpack_from('>I', blk, 12)[0]
                out += [struct.unpack_from('>Q', blk, first + i * 0x80 + 96)[0] for i in range(count)]
    return out


def check_no_team_challenges(files):
    """No package goal is a Skate 3 team challenge (Teams; log 413: the jams cloned vert_dwtn_01's Teams = true
    and selecting one in the Challenge Map crashed in GetSelectedTeammates). Skate 2 has no teams."""
    bank = vault(files, 'data/db/challengebanks/dlc_nsvgoals')
    teams = h64('Teams')
    on = [f'{r.collection:016X}' for r in bank.records() if r.cls == h64('challenge_global_data')
          for e in r.entries if e.key == teams and e.value]
    assert not on, f'team challenge flag set on {on}'


def check_intro_line_channels(manifest):
    """Intro lines keyed at later keys are read too (log 414: Monster Open's first-round intro had no announcer;
    its scene sets line 5002, speaker 35, at two keys: 60000000 0000138A 0000138A 23230000). Every contest
    round's intro has its announcer line."""
    two_keys = bytes.fromhex('30000000 60000000 0000138a 0000138a 23230000 80000000 000013fd'.replace(' ', ''))
    found = goals.intros.audio_lines(two_keys)
    assert found == [(5002, 35), (5117, None)], found
    audio = {n: {(a['speaker'], a['line']) for a in i['audio']} for n, i in manifest['intros']['goals'].items()}
    assert (35, 5002) in audio['nsv_jam_7a02_monster_public_pa_r0'], audio['nsv_jam_7a02_monster_public_pa_r0']
    assert (38, 5007) in audio['nsv_pho_2a02'], audio['nsv_pho_2a02']
    # Every contest cutscene of the besttrick_ family (the round intros, and the challenge's own where it is one)
    # has its announcer. The online-event rounds' scenes (besttrick_OL_*: At The Movies, City Hall, Old Spillway,
    # the Slappy, Jungle and New Mega jams) hold no line id in any encoding, so they get none.
    scenes = {n: s for x in manifest['contests']['goals'] for n, s in x['intro_entries'].items()}
    rounds = [n for n, s in scenes.items() if s.startswith('besttrick_')]
    silent = [n for n in rounds if audio[n] and not any(s != goals.EFFECT_SPEAKER for s, _ in audio[n])]
    assert rounds and not silent, f'contest round intros with an effect but no announcer line: {silent}'
    return len(rounds), len([n for n in rounds if not audio[n]])


def event_list(v, e):
    """[(type, string, string)] of a packaged (Skate 3 shape) presentation event list."""
    out = []
    for i in range(struct.unpack_from('>H', v.bin, e.target)[0]):
        at = e.target + 8 + 16 * i
        strings = [(v.string(v.pointers[('bin', at + o)]) if ('bin', at + o) in v.pointers else '') or ''
                   for o in (4, 8)]
        out.append((struct.unpack_from('>I', v.bin, at)[0], *strings))
    return out


def check_intro_lists(files, manifest):
    """Skate 2's intro presentation lists, whole (user, after log 415: 'port Skate 2's separate challenge intro
    system'). Both games' contest_shared play the challenge's own IntroPresentationEvents first, then each round's;
    every round names its list as Skate 2 resolves it. Photo m_2a_01 keeps its three events."""
    key = h64('IntroPresentationEvents')

    def lists(name):
        local = vault(files, f'data/db/challenge_local_data/{name}')
        out = {}
        for r in local.records():
            for e in r.entries:
                if e.key == key:
                    out['challenge' if r.cls == h64('challenge_local_data') else r.collection] = event_list(local, e)
        return out
    rnd = lambda name, i: h64(f'{name}_r{i}')
    mega = lists('nsv_jam_3a01_mega')
    assert mega['challenge'] == [(5, '05b_DWay_VertChallenge', '')], mega.get('challenge')
    assert mega[rnd('nsv_jam_3a01_mega', 0)] == [(5, 'besttrick_c_3a_01_jam_mega_1', '')]
    picnic = lists('nsv_bt_1a01_street')
    assert picnic['challenge'] == [(5, 'besttrick_c_1a_01_besttrick_street_1', '')]
    assert picnic[rnd('nsv_bt_1a01_street', 0)] == [], 'Projects Picnic round one inherits no intro in Skate 2'
    branded = lists('nsv_jam_2a03_branded')
    assert branded[rnd('nsv_jam_2a03_branded', 2)] == [(5, 'besttrick_c_2a_03_jam_branded_3', ''), (4, '1', ''),
                                                        (20, '', 'ID_CHALLENGE_RUN_END')]
    danny = lists('nsv_jam_3a03_danny')
    assert danny['challenge'] == [(5, 'besttrick_m_3a_03_danny_intro', '')]
    assert all(danny[rnd('nsv_jam_3a03_danny', i)] == [(20, '', 'ID_CHALLENGE_RUN_END')] for i in range(3))
    jerks = lists('nsv_pho_2a01')
    assert jerks['challenge'] == [(5, '09_Shut_Down_of_SanVan', ''), (4, '0.5', ''),
                                  (5, 'photo_in_m_2a_01_security_jerks', '')], jerks.get('challenge')
    # Every contest round carries a list and every scene a list names is an appended intro.
    appended = {i['scene'] for i in manifest['intros']['goals'].values()}
    n = 0
    for x in manifest['contests']['goals']:
        got = lists(x['name'])
        assert all(rnd(x['name'], i) in got for i in range(x['rounds'])), x['name']
        for events in got.values():
            n += len(events)
            assert all(s in appended for k, s, _ in events if k == 5), (x['name'], events)
    return n


def check_props(files, manifest):
    """Skate 2 online props hulls: packaged, uniquely named, clear of the world's own movable objects."""
    import math
    names = [p['name'] for g in manifest['goals'] for p in g['props_hulls']]
    sources = [p['skate2_hull'] for g in manifest['goals'] for p in g['props_hulls']]
    assert names and len(set(names)) == len(names) and all(len(n) <= goals.HULL_NAME_MAX for n in names)
    assert 'f_1a_11_ots_wf1_boatpool_props' in sources, 'the Poop Deck sun lounger (log 345)'
    assert not set(sources) & set(goals.PROPS_SKIP)
    world = ROOT / 'mods' / 'skate2' / 'world-support-gvr-v1'
    cells = [dmo_positions(p.read_bytes()) for p in sorted(world.glob('cSim_*.xsf'))]
    placed = [p for c in cells for p in c]
    nearest = math.inf
    for n in names:
        xsf = files[f'data/content/missions/{n}/cSim_Global.xsf']
        assert f'data/content/missions/{n}/cPres_Global.xsf' in files
        for p in dmo_positions(xsf):
            if placed:
                nearest = min(nearest, min(math.dist(p, q) for q in placed))
    if placed:
        assert nearest >= 2.0, f'a props object is {nearest:.2f} m from a world movable object'
    return len(names), (nearest if placed else None)


def check_uninstall(files, manifest):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        goals.install(root, sorted(files.items()), dict(manifest))
        assert (root / 'mods' / 'skate2' / goals.STAGE / goals.MARKER).is_file()
        goals.uninstall(root)
        leftovers = [p for p in root.rglob('*') if p.is_file()]
        assert not leftovers, leftovers


def check_rebuild(files):
    native = ROOT / 'game' / 'data'
    rebuilt, _, _ = goals.build_package(HERE.parent.parent / 'Skate 2' / 'data', native)
    assert dict(rebuilt) == files, 'rebuild differs from the installed package'


def check_routes(files, manifest):
    """Photos and films with Skate 2 pros ask for their own AI skater route (Hit And Bounce's pros stood
    still: the films all asked for the missing ch_film_dwtn_01), shipped under that name, uniquely."""
    import skate2_photo_goals as photo
    bank = vault(files, 'data/db/challengebanks/dlc_nsvgoals')
    gd = {r.collection: r for r in bank.records() if r.cls == h64('challenge_global_data')}
    seen = set()
    for section, kind in (('photos', 'photo'), ('films', 'film')):
        for x in manifest.get(section, {}).get('goals', []):
            route = x.get('ai_route')
            e = next((e for e in gd[h64(x['name'])].entries if e.key == photo.A_ROUTE_INDEX), None)
            if route is None:
                assert e is None or e.value is None or e.value >> 24 < photo.ROUTE_INDEX_FIRST, x['name']
                continue
            assert route.startswith(f'ch_{kind}_dwtn_') and route not in seen, (x['name'], route)
            seen.add(route)
            assert e is not None and e.value == int(route.rsplit('_', 1)[1]) << 24, (x['name'], e and e.value)
            data = files[f'{photo.ROUTE_DIR}/AIPATH_Challenge_{route}.rx2']
            assert data[:8] == bytes.fromhex('8952573478623200'), route
    assert any(r.startswith('ch_film_') for r in seen), 'no film AI route shipped'
    # Every shipped route's path keys are Skate 3's for its own name (log 397: Skate 2 keys never matched the
    # selector sub_82566548 builds, so StartPath found no path and the pros stood still).
    import struct
    checked = 0
    for path, data in files.items():
        name = path.rsplit('/', 1)[-1]
        if not (path.startswith(photo.ROUTE_DIR + '/') and name.startswith('AIPATH_Challenge_ch_')):
            continue
        _, kind, district, index = name[len('AIPATH_Challenge_'):-4].split('_')
        want = bytes([1]) + district.encode() + bytes([photo.ROUTE_TYPES[kind], int(index)])
        count, dictionary = struct.unpack_from('>I', data, 0x20)[0], struct.unpack_from('>I', data, 0x30)[0]
        base = next(struct.unpack_from('>I', data, dictionary + i * 0x18)[0] for i in range(count)
                    if struct.unpack_from('>I', data, dictionary + i * 0x18 + 20)[0] == photo.AIPATH_TYPE)
        paths, first = struct.unpack_from('>II', data, base)
        assert paths > 0, name
        for i in range(paths):
            at = base + first + i * photo.AIPATH_RECORD + photo.AIPATH_KEY_AT
            assert data[at:at + 7] == want, (name, i, data[at:at + 16].hex())
        checked += 1
    assert checked >= len(seen), (checked, len(seen))
    return len(seen)


def check_zones(files, manifest):
    """Skate 2's no-skate zones: type 17 group on the no_skate_zones stategraph, each zone spawning the
    prepared guards (nsv_s2_security_nsz01/02) on its patrol waypoints, as in Skate 2."""
    import skate2_security_zones as zones
    part = manifest.get('security_zones', {})
    rows = part.get('zones', [])
    assert len(rows) == 7, [z['name'] for z in rows]
    bank = vault(files, 'data/db/challengebanks/dlc_nsvgoals')
    recs = {(r.cls, r.collection): r for r in bank.records()}
    gd = recs[(h64('challenge_global_data'), h64(part['group']))]
    assert {e.key: e.value for e in gd.entries}[h64('ChallengeType')] == zones.ZONE_TYPE
    # Created only when this bool (true on Skate 3's default) is false, as on every live group (log 386).
    assert {e.key: e.value for e in gd.entries}[zones.A_DISABLED] == 0
    assert all(z.get('location') for z in rows), 'zones need a Location (log 385)'
    guards = {h64(zones.LW_PREFIX + g) for g in zones.GUARDS}
    spawned = 0
    for z in rows:
        for cls in ('challenges', 'challenge_global_data'):
            e = next(e for e in recs[(h64(cls), h64(z['name']))].entries if e.key == zones.A_SPAWN_ON_WAYPOINT)
            n, _, stride = struct.unpack_from('>HHH', bank.bin, e.target)
            assert n == len(z['spawns']) and stride == zones.SPAWN_STRIDE, z['name']
            for i, sp in enumerate(z['spawns']):
                at = e.target + 8 + i * stride
                assert struct.unpack_from('>Q', bank.bin, at + 8)[0] in guards, z['name']
                assert struct.unpack_from('>Q', bank.bin, at + 0x20)[0] == int(sp['waypoint'], 16), z['name']
        spawned += sum(sp['count'] for sp in z['spawns'])
    return len(rows), spawned


def check_races_hom(files, manifest):
    """Races: every gate volume of the course (local vault) is in the goal's packaged hulls. FTL: the
    finish volume is. Hall of Meat: each goal has its objectives and a title without placeholders."""
    races = manifest.get('races', {}).get('goals', [])
    ftls = manifest.get('ftl', {}).get('goals', [])
    scene_names = {goals.intros.scene_name(r) for r in goals.intros.read_scene_table(files[goals.SCENE_FILE])[0]}
    gates = 0
    for x in races + ftls:
        vols = set()
        for h in x['hulls']:
            vols |= set(goals.cell_contents(files[f"data/content/missions/{h['name']}/cSim_Global.xsf"])[1])
        local = vault(files, f"data/db/challenge_local_data/{x['name']}")
        ids = []
        for r in local.records():
            if r.collection in (h64('races'), h64('default')):
                continue   # Skate 3's course class chain (its default GateVolume is 0)
            for e in r.entries:
                if e.key in (h64('GateVolume'), 0x2C472E95B68241D5):
                    ids.append(struct.unpack_from('>Q', local.bin, e.target + 8)[0])
        assert ids, x['name']
        assert all(i in vols for i in ids), (x['name'], [f'{i:016X}' for i in ids if i not in vols])
        gates += len(ids)
        # race_shared hands each leg's last split trigger to Map.AddRaceCheckPoint / AddRaceFinish (log 399:
        # Cougar Mtn. Massacre exited on an empty list): every race leg has them, all in the goal's hulls.
        chain = {(r.cls, r.collection): r for r in local.records()}
        legs = [r for r in local.records() if r.cls == h64('challenge_race_legs')
                and r.collection not in (h64(x['name']), h64('races'), h64('default'))]
        if x in races:
            # The course class chain Skate 3's race vaults carry (log 401: without it every inherited heat
            # field read nil and run_heat's 'TimeLimitWarning < TimeLimit' ended the game).
            heats_races = chain.get((h64('challenge_race_heats'), h64('races')))
            gates_default = chain.get((h64('challenge_race_gates'), h64('default')))
            assert heats_races is not None and gates_default is not None, (x['name'], 'course defaults missing')
            assert (h64('challenge_race_legs'), h64('races')) in chain, x['name']
            assert (h64('challenge_race_gates'), h64('races')) in chain, x['name']
            assert any(e.key == h64('TimeLimitWarning') for e in heats_races.entries), x['name']
            assert any(e.key == h64('RibbonInstance') for e in gates_default.entries), x['name']
            # Skate 2's timer: the HUD countdown runs the whole time limit (log 402: with Skate 3's 30 s
            # warning phase a gate bonus restarted the countdown at the bonus alone).
            heats = [r for r in local.records() if r.cls == h64('challenge_race_heats')
                     and r.collection not in (h64(x['name']), h64('races'), h64('default'), 0x316A03931530B5E6)]
            assert heats, (x['name'], 'race without heats')
            for r in heats:
                values = {e.key: e.value for e in r.entries}
                limit = values.get(h64('TimeLimit'))
                assert limit and values.get(h64('TimeLimitWarning')) == limit, (x['name'], limit, values.get(
                    h64('TimeLimitWarning')))
                # Skate 2's start cutscene (every race has one) and end cutscene, each a scene the game loads.
                for key, required in ((h64('NISFlythroughDefinition'), True), (h64('NISOutroDefinition'), False)):
                    e = next((e for e in r.entries if e.key == key), None)
                    assert e is not None, (x['name'], f'{key:016X} missing')
                    name = local.string(local.pointers[('bin', e.target)]) if ('bin', e.target) in local.pointers \
                        else ''
                    assert name or not required, (x['name'], 'no race start cutscene')
                    assert not name or name in scene_names, (x['name'], name)
        # FTL: Skate 2's pro challenge intro and 3-2-1 (PrefilmTime 3.0 on the objectives countdown).
        values = {e.key: e for r in local.records() if r.cls == h64('challenge_local_data') for e in r.entries}
        if x.get('intro'):
            e = values.get(h64('IntroPresentationEvents'))
            assert e is not None and local.string(local.pointers[('bin', e.target + 12)]) == x['intro'], x['name']
            assert x['intro'] in scene_names, (x['name'], x['intro'])
        if x in ftls:
            countdown = any(h['include321'] for h in x['heats'])
            e = values.get(h64('PrefilmTime'))
            assert (e is not None and e.value == 0x40400000) == countdown, (x['name'], countdown, e and e.value)
        for r in legs:
            st = next((e for e in r.entries if e.key == h64('SplitTimeTriggers')), None)
            assert st is not None, (x['name'], 'leg without SplitTimeTriggers')
            n, _, size = struct.unpack_from('>HHH', local.bin, st.target)
            assert n and size == 16, (x['name'], n, size)
            split_ids = [struct.unpack_from('>Q', local.bin, st.target + 8 + 16 * i + 8)[0] for i in range(n)]
            assert all(i in vols for i in split_ids), (x['name'], [f'{i:016X}' for i in split_ids if i not in vols])
        if x in races:
            assert legs, (x['name'], 'race without legs')
    # Round 390 (user): Skate 2's career Hall of Meat is left out (background goals in Skate 2, Global 2):
    # no goal, group or marker of ours, all 60 listed as left out.
    homs = manifest.get('hom', {}).get('goals', [])
    left = manifest.get('hom', {}).get('left_out', {})
    assert not homs and sum('background' in why for why in left.values()) >= 60, (len(homs), len(left))
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    import skate2_hom_goals as hom_mod
    assert not any(r.collection == h64(hom_mod.GROUP) or r.parent == h64(hom_mod.GROUP) for r in bank.records()), \
        'Hall of Meat records still packaged'
    assert not any(line.startswith('hom ') for line in (STAGE / 'goals.txt').read_text(encoding='ascii').splitlines())
    return len(races), len(ftls), gates, len(homs)


def main():
    check_writers()
    loc = check_retail_locator_tables()
    files, manifest = check_install()
    count = check_records(files, manifest)
    residents = check_intros(files, manifest)
    placed, cleared = check_cameras(files, manifest)
    routes = check_routes(files, manifest)
    zone_count, guards = check_zones(files, manifest)
    n_races, n_ftl, n_gates, n_hom = check_races_hom(files, manifest)
    skaters = check_scene_anims(files)
    texts = check_objectives(files, manifest)
    n_afilms = check_anywhere_films(files, manifest)
    print(f'{n_afilms} anywhere team films (Skate 3 team film parts, Team filter)')
    print(f'{check_photo_sequences(files, manifest)} multi-objective photos (each objective in own it and killed it)')
    print(f'{check_unique_trick_groups(files, manifest)} photos/films carry their Skate 2 unique-trick group')
    n_hidden, n_counting = check_objective_rows(files, manifest)
    print(f'{n_hidden} Skate 2 helper objectives hidden (DisplayInHUD), {n_counting} counting objectives keep their '
          'FractionTotal; every listed photo/film objective has text')
    n_gen, n_introless = check_skate_boundaries(files, manifest)
    print(f'{n_gen} S.K.A.T.E. boundaries generated from Skate 2 boundary files, {n_introless} game(s) without an intro')
    markers = check_teleports(files, manifest)
    placed = check_goal_placements(files)
    props, clearance = check_props(files, manifest)
    dmo_resets, mission_dmos = check_dmo_reset(files, manifest)
    check_no_team_challenges(files)
    contest_rounds, unvoiced = check_intro_line_channels(manifest)
    intro_events = check_intro_lists(files, manifest)
    print(f'{intro_events} contest intro presentation events (challenge and round lists)')
    print(f'{dmo_resets} goals reset or take out their movable objects (Skate 2 tDMOResetInfo), '
          f'{mission_dmos} mission-hull movable objects kept through a take-out; '
          f'{contest_rounds} contest round intros, each with its announcer line but the {unvoiced} '
          f'online-event rounds (no line in their scenes)')
    check_uninstall(files, manifest)
    if '--rebuild' in sys.argv:
        check_rebuild(files)
    print(f'skate2 goals ok: {count} goals, {len(files)} files, {loc} retail .loc/histogram files reproduced, '
          f'{count} intro cutscenes, {residents} retail resident archives reproduced, {markers} teleport markers, '
          f'{placed} fixed cameras (photos, films, races, FTL, contests; {cleared} without one), {routes} AI skater routes, {zone_count} no-skate zones ({guards} guards), {n_races} races + {n_ftl} follow-the-leader ({n_gates} gates in their hulls), {n_hom} Hall of Meat, {skaters} skater animations with Skate 3 '
          f'helper bones, {texts} objective texts, '
          f'{props} props hulls' + (f' ({clearance:.1f} m from the nearest world object)' if clearance else
                                    ' (no installed map to check clearance)')
          + (', rebuild identical' if '--rebuild' in sys.argv else ''))


if __name__ == '__main__':
    main()
