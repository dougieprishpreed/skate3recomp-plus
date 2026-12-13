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
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_nsv_dlc as dlc                      # noqa: E402
import build_skate2_goals as goals               # noqa: E402
import skate2_scene_anims as scene_anims         # noqa: E402
from attrib_vault import Vault                   # noqa: E402
from vlt64 import h64                            # noqa: E402

ROOT = Path(os.environ.get('SKATE3_DEV_ROOT') or HERE.parent / 'out' / 'build' / 'relwithdebinfo')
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
        names += [x['name'] + '_kt' for x in photos]      # round 420: the 'Killed it: <points> pts' line
    films = manifest.get('films', {}).get('goals', [])
    if films:
        names += [manifest['films']['group']] + [x['name'] + s for x in films for s in ('', '_0', '_1', '_kt')]
        names += [f"{x['name']}_p{i}" for x in films for i in range(x['parts'])]
    afilms = manifest.get('anywhere_films', {}).get('goals', [])
    if afilms:
        names += [manifest['anywhere_films']['group']] + [x['name'] + s for x in afilms for s in ('', '_0', '_1', '_kt')]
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
            # Round 432: each FTL goal's own objective and objectives group <goal>_0 (check_ftl_objectives).
            names += [x['name'] + '_0' for x in rows] if section == 'ftl' else []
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
    # Round 440: Skate 2's movable-object bank and the world record listing it (check_dmo_banks).
    allowed = {h64(n) for n in names + [goals.AUDIO_COLLECTION, goals.TELEPORT_GROUP, goals.DMO_BANK, goals.DMO_WORLD] +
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
        if kind == 'dmobanks':
            # The world record whose DMO banks a Skate 2 map loads (check_dmo_banks).
            assert int(key, 16) == h64(name) == h64(goals.DMO_WORLD), line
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
    # Photo reel scenes (log 516): Skate 2's appended after the intros, Skate 3's own copies used as they are.
    reels = manifest['intros']['reels']
    added += sum(r['source'] in ('skate2', 'skate3_single_shots') for r in reels.values())
    assert reels, 'no photo reel scene'
    intros.verify_superset(native_scene[2], native_ice[2], scene, ice, added)
    assert manifest['intros']['native_scene']['number'] == native_scene[0] < goals.SCENE_NUMBER
    scene_records, scene_assets = intros.read_scene_table(scene)
    by_name = {intros.scene_name(r): r for r in scene_records}
    ids = {intros.object_id(o) for _, objs in intros.read_ice(ice) for o in objs}
    # Every appended scene object reads right against Skate 3's channel table (sub_828EECC8 walks it to hand
    # each channel its data): Skate 2's objects carry zeroed blocks for LENS_USE_DYNAMIC and
    # RAWFOCUS_RELATIVE, the two channels Skate 3 added (user, log 423: round 2 of c_2a_01 held).
    appended = {int(x['id'], 16) for x in intro_goals.values()}
    # Round 436 (user's call, log 531): every photo reel plays single shots only; the sequence-shot ones have their
    # 8 flashes as 8 shots: Skate 2's appended copies, and No Mugshots Please's photo_out_ / photo_killed_m_1a_05_
    # photo_rail (scenes Skate 3 ships with sequence shots) appended again as nsv_ copies the photo names.
    reel_objects = {intros.object_id(o): o for _, objs in intros.read_ice(ice) for o in objs}
    reel_records = {intros.scene_name(r): r for r in intros.read_scene_table(scene)[0]}
    converted = 0
    for name, r in reels.items():
        sid = int(r['id'], 16) if 'id' in r else intros.scene_id(reel_records[name])
        cmds = intros.freeze_commands(reel_objects[sid])
        assert intros.FREEZE_SEQUENCE_SHOT not in cmds, (name, cmds)
        converted += r.get('single_shots', 0) > 0
    for name in ('nsv_photo_out_m_1a_05_photo_rail', 'nsv_photo_killed_m_1a_05_photo_rail'):
        r = reels[name]
        cmds = intros.freeze_commands(reel_objects[int(r['id'], 16)])
        assert r['source'] == 'skate3_single_shots' and r['single_shots'] == 8 and \
            cmds.count(intros.FREEZE_SINGLE_SHOT) == 8, (name, r, cmds)
    assert converted >= 7, f'{converted} sequence-shot reels converted'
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
        if label in ('ID_CHALLENGE_SIGNUP_KILLEDIT', 'ID_CHALLENGE_FTL_FAILURE'):
            continue        # the Kill It target line / an FTL goal's 'Stay within {0:distance.1}' (round 432): Skate
            #                 3's own Global labels (every language), not the package's
        if label:
            assert english.get(dlc.label_id(label)), label
            texts += 1
    def group_keys(name):
        g = records[(h64('challenge_objectives_group'), h64(name))]
        e = next(e for e in g.entries if e.key == h64('Objectives'))
        n = struct.unpack_from('>H', bank.bin, e.target)[0]
        return [struct.unpack_from('>QQ', bank.bin, e.target + 8 + 24 * i)[1] for i in range(n)]

    def gd_refs(goal, key):
        e = next(e for e in records[(goals.GD, h64(goal))].entries if e.key == key)
        n = struct.unpack_from('>H', bank.bin, e.target)[0]
        return [struct.unpack_from('>QQ', bank.bin, e.target + 8 + 24 * i)[1] for i in range(n)]

    for x in manifest.get('films', {}).get('goals', []):
        parts = {h64(f"{x['name']}_p{i}") for i in range(x['parts'])}
        assert set(group_keys(x['name'] + '_0')) == parts, x['name']
        # Round 420: KilledItScore 0 is Skate 2's "no Kill It" (Win only): an empty Kill It list, no killed-it group.
        if int(x['killed_it_points']) <= 0:
            assert gd_refs(x['name'], goals.A_KILL_GROUP) == [], f"{x['name']}: Kill It without a Skate 2 score"
            assert (h64('challenge_objectives_group'), h64(x['name'] + '_1')) not in records, x['name']
            continue
        assert gd_refs(x['name'], goals.A_KILL_GROUP) == [h64(x['name'] + '_1')], x['name']
        keys = group_keys(x['name'] + '_1')
        # The Kill It line first (round 421: the sign-up lists 4 objective rows; Boot Camp's 4 parts cut it).
        assert keys[0] == h64(x['name'] + '_kt') and set(keys[1:]) == parts, x['name'] + '_1'
    # Round 420 (user: show the Kill It target on sign-up, every goal type): each killed-it group with Skate 2's
    # KilledItScore as PointRequirement ends with the 'Killed it: {0:points} pts' line (both games' sign-up text,
    # Skate 3's global_points_objective condition) whose text parameter is that score.
    killed_lines = 0
    for section, kill_sfx in (('films', '_1'), ('anywhere_films', '_1'), ('photos', '_2')):
        for x in manifest.get(section, {}).get('goals', []):
            score = int(x['killed_it_points'])
            if score <= 0:
                continue
            g = records[(h64('challenge_objectives_group'), h64(x['name'] + kill_sfx))]
            points = next(e for e in g.entries if e.key == h64('PointRequirement'))
            assert points.value == score, (x['name'], points.value, score)
            assert group_keys(x['name'] + kill_sfx)[0] == h64(x['name'] + '_kt'), x['name']     # first (round 421)
            line = records[(goals.OBJ, h64(x['name'] + '_kt'))]
            e = next(e for e in line.entries if e.key == goals.A_OBJ_DEF)
            at = bank.pointers[('bin', e.target)]
            lua = bank.bin[at:bank.bin.index(b'\0', at)].decode('latin1')   # multi-line text
            assert 'GetGroupAccumulatedPoints() >= ObjectivePoints.GetGroupPointsRequirement()' in lua, x['name']
            assert bank.string(bank.pointers[('bin', e.target + 12)]) == 'ID_CHALLENGE_SIGNUP_KILLEDIT', x['name']
            assert bank.string(bank.pointers[('bin', e.target + 16)]) == str(score), x['name']
            assert line.parent == h64(x['name']), x['name']
            # Round 430 (No Mugshots Please, killed it: one live shot, no cover): the line completes after the Kill It
            # objective and photo_skate2 takes the completing objective's highlight; like the engine's own points
            # objective it asks for none (the group chain says true).
            rh = next((e for e in line.entries if e.key == h64('RequiresHighlight')), None)
            assert rh is not None and rh.value == 0, (x['name'], rh and rh.value)
            killed_lines += 1
    assert killed_lines >= 70, f'{killed_lines} Kill It target lines (28 photos, 39 films, 11 anywhere films)'
    # Round 421 (user: Boot Camp's ~440-point grind line gave 2856): each part keeps Skate 2's PointsValid (which
    # awarded points the objective keeps); the film template's chain gave Skate 3's 'return true' (every line).
    A_POINTS_VALID = 0x41CBF3F0889DE6B3
    kinds = {}

    def points_valid(name):
        e = next((e for e in records[(goals.OBJ, h64(name))].entries if e.key == A_POINTS_VALID), None)
        assert e is not None, f'{name}: no PointsValid of its own'
        at = bank.pointers[('bin', e.target)]
        text = bank.bin[at:bank.bin.index(b'\0', at)].decode('latin1')
        found = re.findall(r'^\s*return ([^;\n]*)', text, re.M)
        kind = found[-1].strip() if found else text
        kinds[kind] = kinds.get(kind, 0) + 1
        return text
    # Round 423 (user: Boot Camp's 3,500-point Kill It passed after the first trick): film and team film parts count
    # only the line that completes them, Skate 2's Parkade template (P.one_line_points): PointsValid
    # IsSequenceNewlyCompletePoints and a condition that awards the sequence's points when it is met.
    # Round 431 (log 524: a part completed in the landing message's own pass also took the line-end award, twice
    # the line): PointsValid false, the immediate award alone; a counter (Skate 2's 'x / 3' line) awards nothing
    # and completes on its count; every count leaves out the Kill It group's 'Killed it' line.
    awarding = counters = held_parts = 0
    for section in ('films', 'anywhere_films'):
        for x in manifest.get(section, {}).get('goals', []):
            for i in range(x['parts']):
                points_valid(f"{x['name']}_p{i}")
                e = next(e for e in records[(goals.OBJ, h64(f"{x['name']}_p{i}"))].entries
                         if e.key == goals.A_OBJ_DEF)
                at = bank.pointers[('bin', e.target)]
                cond = bank.bin[at:bank.bin.index(b'\0', at)].decode('latin1')
                calls = len(re.findall(r'ObjectiveInfo\.GetTotalNumCompletedObjectives\s*\(', cond))
                assert calls == len(re.findall(r'parts_completed\( ObjectiveInfo\.GetTotalNumCompletedObjectives\s*\(',
                                               cond)), f"{x['name']}_p{i}: a count that takes the Killed it line"
                if '\tif( met )then\n\t\treturn true\n\tend\n' in cond:
                    assert calls and 'AwardSequencePointsImmediately' not in cond, f"{x['name']}_p{i}: counter awards"
                    counters += 1
                    continue
                assert 'ObjectivePoints.AwardSequencePointsImmediately( true )' in cond and \
                    not re.search(r'ObjectivePoints\s*\.\s*AwardSequencePointsImmediately\s*\((?! true )', cond), \
                    f"{x['name']}_p{i}: condition does not award its line when it lands"
                # Round 434 (log 529): a part evaluated every frame holds a line end for a landing into a manual;
                # one on Skate 2's own events completes when its line lands.
                trig = next(e for e in records[(goals.OBJ, h64(f"{x['name']}_p{i}"))].entries
                            if e.key == 0xD4965ED3BD43EC44)
                if bank.bin[trig.target + 12]:
                    assert 'vars.OneLineMet and ( line_end or (ObjectiveLocomotion.SequenceCompleted() and ' \
                        'vars.MannyLinkWait == 0) )' in cond and 'vars.MannyLinkWait = 1' in cond, \
                        f"{x['name']}_p{i}: every-frame part does not hold its line end"
                    held_parts += 1
                else:
                    assert 'vars.OneLineMet and ObjectiveLocomotion.SequenceCompleted()' in cond and \
                        'MannyLinkWait' not in cond, f"{x['name']}_p{i}: own-events part holds a line end"
                awarding += 1
    film_kinds, kinds = kinds, {}
    assert set(film_kinds) == {'false'} and awarding >= 150 and counters >= 10, (film_kinds, awarding, counters)
    assert held_parts >= 20 and awarding - held_parts >= 80, (held_parts, awarding)
    print(f'film / team film parts: {awarding} award their line once when it lands ({held_parts} every frame hold '
          f'a line end for a manual), {counters} counters award nothing')
    # Round 432 (user, log 525: Air Blaow credited '540 Tweaked Grab' after a 360 or a 180): a part Skate 2 did not
    # evaluate every frame runs on Skate 2's own events (Air Blaow's three: only when the line lands), so its spin is
    # that of the line's last air (skate2_film_goals part_triggers); Alien Manual Shop's (every frame, volumes in
    # vars) forgets its volumes when the skater is moved (log 526; skate2_photo_goals reposition_reset).
    own, blaow = 0, 0
    for section in ('films', 'anywhere_films'):
        for x in manifest.get(section, {}).get('goals', []):
            for i in range(x['parts']):
                rec = records[(goals.OBJ, h64(f"{x['name']}_p{i}"))]
                e = next(e for e in rec.entries if e.key == 0xD4965ED3BD43EC44)
                ev = [k for k in range(16) if bank.bin[e.target + k]]
                # Film parts: line lands in every case (the film template's union); anywhere team film parts that
                # Skate 2 evaluates every frame keep Skate 3's team film part events (every frame only).
                assert 1 in ev or (section == 'anywhere_films' and 12 in ev), \
                    f"{x['name']}_p{i}: not evaluated when its line lands ({ev})"
                own += 12 not in ev
                if x['name'] == 'nsv_afm_8a03_team_ender_3':
                    assert ev == [1], (x['name'], i, ev)
                    blaow += 1
    assert blaow == 3 and own >= 100, (blaow, own)
    dill = records[(goals.OBJ, h64('nsv_flm_4d01_dill_dyrdek_p0'))]
    e = next(e for e in dill.entries if e.key == 0xD4965ED3BD43EC44)
    assert bank.bin[e.target + 12], 'Alien Manual Shop part 1 no longer evaluated every frame'
    e = next(e for e in dill.entries if e.key == goals.A_OBJ_DEF)
    at = bank.pointers[('bin', e.target)]
    cond = bank.bin[at:bank.bin.index(b'\0', at)].decode('latin1')
    assert re.search(r'if\( ObjectiveSessionMarker\.JustUsedSessionMarker\(\) \)then\n(\t\t\tvars\.\w+ = \w+\n)*'
                     r'\t\t\tvars\.Launch2 = false\n', cond), 'Alien Manual Shop keeps its volumes over a teleport'
    assert 'and vars.Land2 and not vars.BadVol2 and not vars.DidGrind2' in cond, 'Alien Manual Shop way 2 ignores its bad volumes'
    print(f"film / team film parts: {own} on Skate 2's own events (not every frame); Alien Manual Shop forgets its "
          'volumes when the skater is moved')
    for x in manifest.get('photos', {}).get('goals', []):
        for sfx in ('_0', '_2'):
            points_valid(x['name'] + sfx)
    assert kinds.get('ObjectivePoints.IsSequenceNewlyCompletePoints()', 0) >= 40, kinds
    # Round 424 (user, log 514: Boot Camp's box stayed at the first objective's points; its mid-line parts banked 0):
    # a part met mid-line completes when its line lands, awarding that line once; a bail before then drops it; the
    # Skate 2 condition's own award call waits too.
    try:
        import lupa.lua51 as lua51
    except ImportError:
        lua51 = None
        print('skip: lupa (Lua 5.1) not installed, one-line wrapper not run')
    if lua51 is not None:
        import skate2_photo_goals as photo
        src = ('do\n\tif( S.met )then\n\t\tObjectivePoints.AwardSequencePointsImmediately(true);'
               '\n\tend\n\treturn S.met == true;\nend;\n\treturn false')
        cond, _ = photo.one_line_points(src, {}, 'test', every_frame=False)
        held, _ = photo.one_line_points(src, {}, 'test')
        rt = lua51.LuaRuntime()
        rt.execute(r"""
function _G.InitVars( t, n, v ) if( t[ n ] == nil ) then t[ n ] = v; end end
S = {}
awards = 0
Wipeout = { IsWipingOut = function() return S.bail == true end }
ObjectiveSessionMarker = { JustUsedSessionMarker = function() return false end }
ObjectiveLocomotion = { SequenceCompleted = function() return S.done == true end,
                        IsInSequence = function() return S.seq == true end }
-- Round 439 (log 534): the award reads the skater's line score, set on the line-end frame only (a held part
-- that awarded when its hold passed banked 0): 'paid' counts the awards made on a line-end frame.
ObjectivePoints = { AwardSequencePointsImmediately = function()
    awards = awards + 1
    if( S.done )then paid = paid + 1 end
end }
Manual = { IsManualing = function() return S.manny == true end,
           IsNoseManualing = function() return false end, IsTailManualing = function() return false end }
function one_line_run(src, frames)
    local f, e = loadstring('function h_test( vars ) \n' .. src .. '\n end', 'c')
    if not f then return 'compile: ' .. e end
    f()
    awards = 0
    paid = 0
    local vars, out = {}, {}
    for i = 1, #frames do
        S = frames[i]
        out[#out + 1] = tostring(h_test(vars)) .. ':' .. awards
    end
    return table.concat(out, ' ') .. ' paid:' .. paid
end
function with_tail(frames, n)
    for i = 1, n do frames[#frames + 1] = {} end
    return frames
end
""")
        hold = photo.MANNY_LINK_FRAMES
        rt.execute(f'TAIL = {2 * hold}')

        def done_at(got, index, awards=1):
            """the part completed once, at frame index (0-based) and never before, with every award (awards in all)
            made on a line-end frame (round 439: a held part's award at the line end that started the hold)"""
            got = got.split()
            paid = got.pop()
            assert paid == f'paid:{awards}', (index, paid, got)
            assert [k for k, x in enumerate(got) if x.startswith('true:')] == [index] and \
                got[index] == f'true:{awards}' and \
                all(x.startswith('false:') and int(x[6:]) <= awards for x in got[:index]), (index, got)

        def never(got):
            """the part never completed and never awarded"""
            got = got.split()
            assert got.pop() == 'paid:0' and all(x == 'false:0' for x in got), got

        scenario = rt.eval('function(src, which, tail) local s = { mid = { {met = true}, {}, {done = true} }, '
                           'bail = { {met = true}, {bail = true}, {done = true} }, '
                           'landing = { {met = true, done = true} } }; '
                           'return one_line_run(src, with_tail(s[which], tail)) end')
        assert scenario(cond, 'mid', 0) == 'false:0 false:0 true:1 paid:1', scenario(cond, 'mid', 0)
        never(scenario(cond, 'bail', 0))
        assert scenario(cond, 'landing', 0) == 'true:1 paid:1', scenario(cond, 'landing', 0)
        # Every frame (round 434): met earlier in its line -> completes at the touchdown, as before; met at the line
        # end itself -> completes when the hold passes without a manual.
        assert scenario(held, 'mid', 0) == 'false:0 false:0 true:1 paid:1', scenario(held, 'mid', 0)
        never(scenario(held, 'bail', 2 * hold))
        done_at(scenario(held, 'landing', 2 * hold), hold)
        # Round 439: its award is taken at the landing itself, the completion follows when the hold passes.
        assert scenario(held, 'landing', 2 * hold).split()[0] == 'false:1', scenario(held, 'landing', 2 * hold)
        # Round 425 (log 515): a landing into a manual continues the line (Skate 3 ends the line at the touchdown
        # and engages the manual 7 frames later); a later manual does not.
        pads, _ = photo.one_line_points(
            'do\n\tInitVars(vars,"A",false)\n\tInitVars(vars,"B",false)\n\tlocal manny = Manual.IsManualing()\n'
            '\tif( S.vol1 and manny )then vars.A = true end\n\tif( S.vol2 and manny )then vars.B = true end\n'
            '\tvars.IsComplete = ObjectiveLocomotion.SequenceCompleted() and vars.A and vars.B\n'
            '\tif( not vars.IsComplete and ObjectiveLocomotion.SequenceCompleted() )then\n'
            '\t\tvars.A = false\n\t\tvars.B = false\n\tend\n\treturn vars.IsComplete\nend', {}, 'test')
        assert 'MannyLink_A' in pads and 'MannyLinkWait' in held and 'MannyLinkWait' not in cond, \
            'line-end hold only on every-frame parts'
        link = rt.eval('function(src, gap) local f = { {vol1 = true, manny = true}, {done = true} } '
                       'for i = 1, gap do f[#f + 1] = {} end '
                       'f[#f + 1] = {vol2 = true, manny = true}; f[#f + 1] = {manny = true}; f[#f + 1] = {done = true} '
                       'return one_line_run(src, with_tail(f, TAIL)) end')
        done_at(link(pads, 6), 2 + 6 + 2 + hold)
        never(link(pads, 2 * hold))
        # Round 434 (user, log 529: Alien Manual Shop completed at the touchdown of the manual-to-manual hop): a
        # launch area -> land area condition that checks no manual itself. The hop's touchdown into a manual is not
        # its line end: it completes when the second manual's line ends (and the hold passes), once; without the
        # second manual, the touchdown's line end stands after the hold.
        hop, _ = photo.one_line_points(
            'do\n\tInitVars(vars,"Launch",false)\n\tInitVars(vars,"Land",false)\n'
            '\tif( S.launch )then vars.Launch = true end\n'
            '\tif( vars.Launch and S.land )then vars.Land = true end\n'
            '\tvars.IsComplete = ObjectiveLocomotion.SequenceCompleted() and vars.Land\n'
            '\tif( not vars.IsComplete and (ObjectiveLocomotion.SequenceCompleted() or Wipeout.IsWipingOut()) )then\n'
            '\t\tvars.Launch = false\n\t\tvars.Land = false\n\tend\n\treturn vars.IsComplete\nend', {}, 'test')
        manual_hop = rt.eval('function(src, second) local f = { {launch = true, manny = true}, {land = true}, '
                             '{land = true, done = true} } '
                             'if second then for i = 1, 6 do f[#f + 1] = {land = true} end '
                             'for i = 1, 3 do f[#f + 1] = {land = true, manny = true} end f[#f + 1] = {done = true} end '
                             'return one_line_run(src, with_tail(f, TAIL)) end')
        # Met at the hop's touchdown, then continued by the manual: both Skate 3 lines (Skate 2's one line).
        done_at(manual_hop(hop, True), 3 + 6 + 3 + hold, awards=2)
        done_at(manual_hop(hop, False), 2 + hold)
        # Round 435 (user, log 530: Alien Manual Shop's second part never completed over the gap): popping out of a
        # manual ends the line on Skate 3's engine (SequenceComplete with the manual's end, SequenceBegin 1-2 frames
        # later). A new line within MANNY_POP_FRAMES evaluations of a line end out of a manual continues the line:
        # manual in the launch area, pop, 20 frames of air in the new line, touchdown in the land area (a line end),
        # 7 frames, manual, then the manual's line end; the part completes once, when that hold passes. A new line
        # MANNY_POP_FRAMES evaluations after the pop starts afresh (never completes); a landing in the land area
        # followed by an ollie with no manual still ends its line (completes when the hold passes).
        pop = photo.MANNY_POP_FRAMES
        manual_pop = rt.eval('function(src, delay) local f = { {launch = true, manny = true}, {launch = true, '
                             'manny = true}, {done = true} } '
                             'for i = 1, delay do f[#f + 1] = {} end '
                             'for i = 1, 20 do f[#f + 1] = {seq = true} end '
                             'f[#f + 1] = {land = true, done = true} '
                             'for i = 1, 7 do f[#f + 1] = {land = true} end '
                             'for i = 1, 3 do f[#f + 1] = {land = true, manny = true} end f[#f + 1] = {done = true} '
                             'return one_line_run(src, with_tail(f, TAIL)) end')
        done_at(manual_pop(hop, 1), 3 + 1 + 20 + 1 + 7 + 3 + hold, awards=2)
        done_at(manual_pop(hop, pop - 1), 3 + (pop - 1) + 20 + 1 + 7 + 3 + hold, awards=2)
        never(manual_pop(hop, pop))
        land_ollie = rt.eval('function(src) local f = { {launch = true, manny = true}, {land = true}, '
                             '{land = true, done = true}, {} } '
                             'for i = 1, 20 do f[#f + 1] = {seq = true} end '
                             'return one_line_run(src, with_tail(f, TAIL)) end')
        done_at(land_ollie(hop), 2 + hold)
        # Round 432 (log 526): a condition that follows the skater through volumes in vars forgets them when the game
        # reports a reposition (JustUsedSessionMarker; true for 0.5 s after a teleport in New San Van): after lying
        # in the land volume and a respawn into the launch volume, the next line does not finish the way back.
        moved, _ = photo.one_line_points(
            'do\n\tInitVars(vars,"Launch2",false)\n\tInitVars(vars,"Land2",false)\n'
            '\tif( ObjectiveTrigger.IsInVolume("2", "land" ) )then vars.Launch2 = true end\n'
            '\tif( vars.Launch2 and ObjectiveTrigger.IsInVolume("1", "launch" ) )then vars.Land2 = true end\n'
            '\treturn ObjectiveLocomotion.SequenceCompleted() and vars.Land2\nend', {}, 'test')
        assert 'vars.Land2 = false' in moved and 'vars.Land2 = false' not in cond, 'reposition reset placement'
        rt.execute(r"""
ObjectiveSessionMarker = { JustUsedSessionMarker = function() return S.marker == true end }
ObjectiveTrigger = { IsInVolume = function(id) return S.vol == id end }
""")
        respawn = rt.eval('function(src, marker) return one_line_run(src, with_tail({ {vol = "2"}, '
                          '{vol = "1", marker = marker}, {vol = "1"}, {vol = "1", done = true} }, TAIL)) end')
        done_at(respawn(moved, False), 3 + hold)
        never(respawn(moved, True))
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
    # Round 456 (log 544.1: Just Get Up There completed on the push-off): Skate 3's DMOs calls take a uint64 guid
    # (DMOs.CreateGuid("<decimal>")) and a quoted volume id; Skate 2's bare numbers made AddDMOVolumeTester error,
    # which counts as met.
    assert photo.dmo_guid_args('x = DMOs.AddDMOVolumeTester(11020444654411825821);\n'
                               'DMOs.IsDMOInVolume(vars.T, 2051882036201222, "A|b")') == \
        'x = DMOs.AddDMOVolumeTester(DMOs.CreateGuid("11020444654411825821"));\nDMOs.IsDMOInVolume(vars.T, ' \
        '"2051882036201222", "A|b")'
    bare_dmo = [f'{k:016X}' for k, v in conditions.items() if photo.UNQUOTED_DMO_ID.search(photo.strip_lua_comments(v))]
    assert not bare_dmo, f'objective conditions pass DMO guids or volume ids as Lua numbers: {bare_dmo}'
    # Round 412: 'not X >= k' is '(not X) >= k' in Lua, an error counted as met (Gonz Gap's three parts completed
    # together); the converters read it as 'not (X >= k)', and no packaged condition keeps one.
    assert photo.fix_not_precedence('if( not O.N() >= 3 )then x = not a == b end') == \
        'if( not (O.N() >= 3) )then x = not a == b end'
    misparsed = {f'{k:016X}': m for k, v in conditions.items() if (m := photo.misparsed_not(photo.strip_lua_comments(v)))}
    assert not misparsed, f'objective conditions apply not to one operand of a comparison: {misparsed}'
    # Round 432 (log 526): a two-way condition completes each way on that way's own vars (Alien Manual Shop's first
    # part read BadVol on its land -> launch way); the converters read it that way and no packaged condition keeps one.
    two_way = ('\tvars.BadVol2 = true\n\tvars.IsComplete2 = ObjectiveLocomotion.SequenceCompleted() and vars.Land2 and '
               'not vars.BadVol and vars.Ground == vars.Spot2\n')
    assert photo.crossed_directions(two_way) == [(two_way.split('\n')[1].strip(), 'BadVol')], \
        photo.crossed_directions(two_way)
    assert photo.fix_crossed_directions(two_way) == two_way.replace('not vars.BadVol ', 'not vars.BadVol2 ')
    crossed = {f'{k:016X}': c for k, v in conditions.items() if (c := photo.crossed_directions(photo.strip_lua_comments(v)))}
    assert not crossed, f'objective conditions complete one way on the other way\'s vars: {crossed}'
    # Round 418: Skate 2 matched condition volume ids as single floats; Boot Camp's launch gap names
    # 0007FD4003E3AE16, which its hull holds only as 0007FD4003E38706 (the same single float).
    assert photo.single_float(0x0007FD4003E3AE16) == photo.single_float(0x0007FD4003E38706)
    assert photo.single_float(0x0007FD4003E38706) != photo.single_float(0x0007FD4103E38706)
    every = '\n'.join(conditions.values())
    if 'm_1x_42_spotfilm_comm_ledge' in every:      # Boot Camp packaged (the DLC source was given)
        assert '"2248776221961750"' not in every, 'Boot Camp launch gap still names 0007FD4003E3AE16'
        assert '"2248776221951750"' in every, 'Boot Camp launch gap lost its first strip 0007FD4003E38706'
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
        for g, extra in ((n + '_0', set()), (n + '_1', {h64(n + '_kt')})):   # _kt: the Kill It target line
            e = next(e for e in recs[(goals.OG, h64(g))].entries if e.key == h64('Objectives'))
            assert set(refs(e)) == parts | extra, g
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
            line = [h64(n + '_kt')] if sfx == '_2' else []      # round 420: the Kill It target line (421: first)
            assert keys == line + [h64(n + sfx)] + [h64(f'{n}{sfx}_p{i}') for i in range(1, k + 1)], (n, sfx)
        # Round 453 (user: Remember This Pool? owned on two one-foot airs past 1750 together): Skate 2 kills a photo
        # on the group's accumulated points, so the killed-it objectives keep Skate 2's conditions (no per-line
        # points check) and a counter there leaves out the 'Killed it' line (parts_completed).
        for name0, name2 in [(n + '_0', n + '_2')] + [(f'{n}_0_p{i}', f'{n}_2_p{i}') for i in range(1, k + 1)]:
            own, killed = lua(name0), lua(name2)
            assert 'own_it' not in own and 'own_it' not in killed and 'GetSequencePoints' not in killed, name2
            want = photo.count_parts(own, n) if photo.counts_objectives(own) else own
            assert killed == want, f'{name2}: not Skate 2\'s condition'
        for i in range(1, k + 1):
            assert not any(e.key == photo.A_SHOT_CAMERA for e in recs[(goals.OBJ, h64(f'{n}_0_p{i}'))].entries), n
    return len(rows)


def check_photo_kill_points(files, manifest):
    """Round 453 (user: Remember This Pool? ended Owned It on two one-foot airs that passed its 1750 together; an
    owned replay never ticked either air): its built objectives (own it [_0 counter, p1, p2]; killed it [kt, _2
    counter, p1, p2], PointRequirement 1750) and their events and PointsValid run through the game's passes under
    Lua 5.1 (ONE_AWARD_LUA): two lines of 1000 and 900 kill it with the second; 2000 then 300 tick the 'Killed it'
    line with the first and the counter only with the second air; 600 and 700 complete every part but not the
    'Killed it' line (Own It only). Returns the runs, or 0 without lupa."""
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    recs = {(r.cls, r.collection): r for r in bank.records()}
    import skate2_photo_goals as photo
    A_POINTS_VALID = 0x41CBF3F0889DE6B3

    def text(name, key):
        e = next(e for e in recs[(goals.OBJ, h64(name))].entries if e.key == key)
        t = bank.pointers[('bin', e.target)]
        return bank.bin[t:bank.bin.find(b'\0', t)].decode('latin1')

    def events(name):
        e = next(e for e in recs[(goals.OBJ, h64(name))].entries if e.key == photo.A_TRIGGERS)
        return ','.join(str(i) for i in range(16) if bank.bin[e.target + i])

    n = 'nsv_pho_2e03_tm_burnett'
    need = next(x for x in manifest['photos']['goals'] if x['name'] == n)['killed_it_points']
    assert need == 1750, need
    try:
        import lupa.lua51 as lua51
    except ImportError:
        print('skip: lupa (Lua 5.1) not installed, photo Kill It points not run')
        return 0
    runs = 0
    cases = [((1000, 'a'), '1000 p1 | 1000 p1'), ((900, 'b'), '1900 kt,c,p1,p2 | 1900 c,p1,p2')], \
        [((2000, 'a'), '2000 kt,p1 | 2000 p1'), ((300, 'b'), '2300 kt,c,p1,p2 | 2300 c,p1,p2')], \
        [((600, 'a'), '600 p1 | 600 p1'), ((700, 'b'), '1300 c,p1,p2 | 1300 c,p1,p2')]
    for lines in cases:
        rt = lua51.LuaRuntime()
        rt.execute(ONE_AWARD_LUA)
        rt.execute('TAIL = 1\nTricks = { DidSpecificTrickGroup = function() return S.done == true end }\n'
                   'ObjectiveTrigger = { EnteredVolumesInOrder = function() return S.done == true end }\n'
                   'ObjectivePoints.GetSequencePoints = function() return S.line or 0 end')
        g = rt.globals()
        killed, owned = g.new_group(need), g.new_group(0)
        g.add(killed, 'kt', text(n + '_kt', goals.A_OBJ_DEF), text(n + '_kt', A_POINTS_VALID), events(n + '_kt'))
        for group, sfx in ((killed, '_2'), (owned, '_0')):
            for label, name in (('c', n + sfx), ('p1', f'{n}{sfx}_p1'), ('p2', f'{n}{sfx}_p2')):
                g.add(group, label, text(name, goals.A_OBJ_DEF), text(name, A_POINTS_VALID), events(name))
        groups = rt.eval('function(a, b) return {a, b} end')(killed, owned)
        for (line, trick), expect in lines:
            got = g.land(groups, line, trick, False)
            assert got == expect, (n, line, got, expect)
        runs += 1
    return runs


def check_photo_triggers(files, manifest):
    """Round 429 (user, log 520: The Bank Job completed on the nollie flip onto the rail, its box at 0): each photo
    objective (own it _0, killed it _2 and their sequence parts) is evaluated on its Skate 2 objective's own events
    (tObjectiveTriggers: a byte per event, 1 = the line lands, 12 = every frame). Skate 2 runs a photo objective
    every frame only when its condition checks the landing itself (ObjectiveLocomotion.SequenceCompleted) or
    follows the skater through volumes; The Bank Job only when the line lands. Returns (objectives evaluated when
    the line lands, every frame, other events)."""
    import skate2_photo_goals as photo
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    recs = {(r.cls, r.collection): r for r in bank.records()}

    def entry(name, key):
        return next(e for e in recs[(goals.OBJ, h64(name))].entries if e.key == key)

    def lua(name):
        t = bank.pointers[('bin', entry(name, goals.A_OBJ_DEF).target)]
        return bank.bin[t:bank.bin.find(b'\0', t)].decode('latin1')

    rows = manifest.get('photos', {}).get('goals', [])
    assert len(rows) >= 28, f'{len(rows)} photos'
    counts = [0, 0, 0]
    for x in rows:
        n, k = x['name'], x.get('sequence', 0)
        for sfx in ('_0', '_2'):
            for name in [n + sfx] + [f'{n}{sfx}_p{i}' for i in range(1, k + 1)]:
                e = entry(name, photo.A_TRIGGERS)
                events = [i for i in range(16) if bank.bin[e.target + i]]
                assert events, f'{name}: no event evaluates it'
                if photo.EV_UPDATE in events:
                    # Skate 2's every-frame photo objectives check the landing themselves, or follow the skater
                    # through volumes (Braydon's Ball Blaster's exit check).
                    text = lua(name)
                    assert 'SequenceCompleted' in text or 'IsInVolume' in text, \
                        f'{name} runs every frame without a landing or volume check'
                    counts[1] += 1
                elif photo.EV_SEQUENCE_COMPLETE in events:
                    counts[0] += 1
                else:
                    counts[2] += 1
    bank_job = next(x['name'] for x in rows if x['source'] == 'm_5b_04_photo_sbm_appleyard')
    for sfx in ('_0', '_2'):
        e = entry(bank_job + sfx, photo.A_TRIGGERS)
        events = [i for i in range(16) if bank.bin[e.target + i]]
        assert events == [photo.EV_SEQUENCE_COMPLETE], f'The Bank Job{sfx}: events {events}'
    return tuple(counts)


def check_photo_activation(files, manifest):
    """Round 456 (user, log 544: Train Hopping never completed; Bowels Of MongoCorp completed late with a reel of
    the landing alone; The Poop Deck Pool owned on 66 points): each photo objective (own it _0, killed it _2 and
    their parts) carries its Skate 2 objective's activation in Skate 3's numbering (Skate 2 1-4 = Skate 3 2-5) and,
    for the boundary modes, its ScoringBoundary; the own-it group carries Skate 2's PointRequirement where set.
    Returns {Skate 3 mode: photos whose objective 0 uses it}."""
    import skate2_photo_goals as photo
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    recs = {(r.cls, r.collection): r for r in bank.records()}

    def entry(cls, name, key):
        return next((e for e in recs[(cls, h64(name))].entries if e.key == key), None)

    assert photo.S2_ACTIVATION_TO_S3 == {0: 0, 1: 2, 2: 3, 3: 4, 4: 5}
    rows = manifest.get('photos', {}).get('goals', [])
    modes = {}
    for x in rows:
        n, k = x['name'], x.get('sequence', 0)
        acts, sbs = x['activation'], x['scoring_boundaries']
        assert len(acts) == k + 1 == len(sbs), (n, acts, k)
        modes.setdefault(acts[0], []).append(n)
        for sfx in ('_0', '_2'):
            for i, name in enumerate([n + sfx] + [f'{n}{sfx}_p{j}' for j in range(1, k + 1)]):
                e = entry(goals.OBJ, name, photo.A_ACTIVATION)
                assert e is not None and e.value == acts[i], f'{name}: activation {e and e.value}, Skate 2 {acts[i]}'
                b = entry(goals.OBJ, name, photo.A_SCORING_BOUNDARY)
                if acts[i] in photo.BOUNDARY_MODES:
                    assert b is not None and f'{struct.unpack_from(">Q", bank.bin, b.target + 8)[0]:016X}' == sbs[i], \
                        f'{name}: ScoringBoundary for activation {acts[i]}'
        req = entry(goals.OG, n + '_0', h64('PointRequirement'))
        own = x.get('own_it_points', 0)
        if own:
            assert req is not None and req.value == own, f'{n}: own it PointRequirement {req and req.value}, Skate 2 {own}'
        else:
            assert req is None or req.value == 0, f'{n}: own it PointRequirement {req.value} without Skate 2 one'
    by_source = {x['source']: x for x in rows}
    for source, want in (('m_6p_03_photo_pool_thrasher_3', 2), ('m_7c_03_photo_cover_sm_3', 0),
                         ('m_1a_06_photo_puzzle', 0), ('m_5b_04_photo_sbm_appleyard', 5)):
        assert by_source[source]['activation'][0] == want, (source, by_source[source]['activation'])
    assert by_source['m_2e_06_photo_tm_burnette']['own_it_points'] == 750
    # Round 457 (user, log 545: Train Hopping completed on one gap, its other volumes left from tries ended by a
    # session-marker return): each photo's local data carries Skate 2's 'the session marker restarts the
    # objectives' flag (objectives_shared: every photo), which Skate 3's photos leave off.
    for x in rows:
        assert x['marker_resets'] == 16777216, (x['name'], x['marker_resets'])
        lv = vault(files, f'data/db/challenge_local_data/{x["name"]}')
        rec = next(r for r in lv.records() if r.cls == goals.LD)
        e = next((e for e in rec.entries if e.key == photo.A_MARKER_RESETS), None)
        assert e is not None and e.value == 16777216, f'{x["name"]}: local data marker flag {e and e.value}'
    # Round 458 (user): Trees Are Your Friend's Kill It at 1500 (Skate 2 3000; the rewards keep Skate 2's tier) and
    # its Own It objective text naming the 700 (label _OWN_0, the requirement as its text parameter); its Kill It
    # objective keeps Skate 2's text. No other photo changes its score.
    trees = by_source['m_1x_25_photo_scho']
    assert (trees['killed_it_points'], trees['skate2_killed_it_points'], trees['own_it_points']) == (1500, 3000, 700)
    assert trees['rewards'] == [3125, 12500], trees['rewards']
    for x in rows:
        assert x['killed_it_points'] == x['skate2_killed_it_points'] or x is trees, x['name']
    tn = trees['name']
    own_def, kill_def = entry(goals.OBJ, tn + '_0', goals.A_OBJ_DEF), entry(goals.OBJ, tn + '_2', goals.A_OBJ_DEF)
    assert bank.string(bank.pointers[('bin', own_def.target + 12)]) == f'ID_CHALLENGE_{tn.upper()}_OWN_0'
    assert bank.string(bank.pointers[('bin', own_def.target + 16)]) == '700'
    assert bank.string(bank.pointers[('bin', kill_def.target + 12)]) == f'ID_CHALLENGE_{tn.upper()}_OBJ_0'
    tables = {p.split('/')[3]: goals.read_label_table(d) for p, d in files.items()
              if p.startswith('data/fe/languages/') and 'HISTOGRAM' not in p and p.endswith('.BIN')}
    texts = {lang: tables[lang.lower()].get(dlc.label_id(f'ID_CHALLENGE_{tn.upper()}_OWN_0')) for lang in photo.G.EUROPEAN}
    assert texts['English'] == b'Grind the Rail past the Tree in a {0:points} pt Line', texts['English']
    assert all(t and b'{0:points}' in t for t in texts.values()), texts
    # Round 457 (user: port the films too): film and team film parts carry their Skate 2 objective's activation.
    film_modes = {}
    for kind in ('films', 'anywhere_films'):
        for x in manifest[kind]['goals']:
            acts, sbs = x['activation'], x['scoring_boundaries']
            assert len(acts) == x['parts'] == len(sbs) == len(x['skate2_activation']), (x['name'], acts)
            # Skate 2's, but parts the one-line rule evaluates past a line end (P.film_part_activation): 5 -> 0
            for i, (m, s2m) in enumerate(zip(acts, x['skate2_activation'])):
                assert m == s2m or (s2m == 5 and m == 0 and any(f'{i}' in n and 'keep activation 0' in n for n in x['notes'])), (x['name'], i)
            for i, m in enumerate(acts):
                name = f'{x["name"]}_p{i}'
                e = entry(goals.OBJ, name, photo.A_ACTIVATION)
                assert e is not None and e.value == m, f'{name}: activation {e and e.value}, Skate 2 {m}'
                b = entry(goals.OBJ, name, photo.A_SCORING_BOUNDARY)
                if m in photo.BOUNDARY_MODES:
                    assert b is not None and f'{struct.unpack_from(">Q", bank.bin, b.target + 8)[0]:016X}' == sbs[i], \
                        f'{name}: ScoringBoundary for activation {m}'
                film_modes[m] = film_modes.get(m, 0) + 1
    haslam = next(x for x in manifest['films']['goals'] if x['source'].startswith('m_4k_01'))
    assert haslam['activation'] == [2, 2, 2], haslam['activation']
    # Around The Outside: its two manual-hold parts stay 0, its line parts 5; Hit And Bounce's counter stays 0
    outside = next(x for x in manifest['films']['goals'] if x['source'].startswith('m_2x_04'))
    assert outside['activation'] == [5, 0, 0, 5] and outside['skate2_activation'] == [5, 5, 5, 5], outside
    bounce = next(x for x in manifest['films']['goals'] if x['source'].startswith('m_4e_01'))
    assert bounce['activation'] == [0, 5, 5, 5], bounce['activation']
    return {m: len(v) for m, v in sorted(modes.items())}, dict(sorted(film_modes.items()))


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


def check_film_markers(files, manifest):
    """Round 411 (user: Gonz Gap showed no marker where its three flips go): a Skate 2 film's challenge-level
    VisualIndicators (on its challenge record, not its parts) go on its local data, which Skate 3's objectives_shared
    draws at 'Group activated' (film_dwtn_01's local data has none), each with Skate 2's type and colour."""
    import skate2_film_goals as film
    marked, colours = {}, {}
    for x in manifest.get('films', {}).get('goals', []):
        stem = f"data/db/challenge_local_data/{x['name']}"
        local = goals.vault_pair(files, stem, stem)
        e = next((e for e in local.record(goals.LD, x['name']).entries if e.key == film.A_VISUAL_INDICATORS), None)
        noted = any(n.startswith('Skate 2 challenge markers') for n in x.get('notes', []))
        assert (e is not None) == noted, x['name']
        if e is None:
            continue
        count, _, stride = struct.unpack_from('>HHH', local.bin, e.target)
        assert count and stride == 0x50, (x['name'], count, stride)
        names, kinds = [], []
        for i in range(count):
            at = e.target + 8 + 80 * i
            el = local.bin[at:at + 80]
            assert el[32:40] == film.VI_TYPE_CLASS and any(el[40:48]) and el[56:64] == film.VI_COLOUR_CLASS and \
                any(el[64:72]), (x['name'], el.hex())
            names.append(local.string(local.v.pointers[('bin', at + 24)]))
            kinds.append(el[40:48].hex().upper())
            # Round 441: Skate 2's 'default' colour is Skate 3's 'orange' (Skate 3's 'default' is the blue marker).
            assert el[64:72] != struct.pack('>Q', h64('default')), (x['name'], el.hex())
            colours.setdefault(x['name'], []).append(el[64:72].hex().upper())
        assert all(names), (x['name'], names)
        marked[x['name']] = (names, kinds)
    # Gonz Gap: one arrow ('arrow' B094183C726DEB4E, as Skate 2) at the gap's vi_01 locator.
    assert marked.get('nsv_flm_2x02_park_02') == (['m_2x_02_spotfilm_park_02_vi_01'], ['B094183C726DEB4E']), \
        marked.get('nsv_flm_2x02_park_02')
    # Still Flaring It (Skate 2 d_1a_03): three drop-in arrows, Skate 2 'arrow' in its default colour -> orange.
    orange = struct.pack('>Q', h64('orange')).hex().upper()
    assert marked.get('nsv_flm_1a03_rob_dyrdek', ([], []))[1] == ['B094183C726DEB4E'] * 3, \
        marked.get('nsv_flm_1a03_rob_dyrdek')
    assert colours.get('nsv_flm_1a03_rob_dyrdek') == [orange] * 3, colours.get('nsv_flm_1a03_rob_dyrdek')
    assert len(marked) >= 15, sorted(marked)
    return len(marked)


def check_marker_colours(files):
    """Round 441 (user, TEST 440: the film parts' scoring arrows and Still Flaring It's drop-ins were Skate 3's blue
    arrow). Skate 3's 'default' colour record names the blue marker background (visual_indicator_bg_blue); Skate 2's
    names the one background all its colours share. No named, typed marker of the package (films, photos, races,
    contest rounds, ...) keeps 'default' or no colour: Skate 2's default is Skate 3's 'orange'."""
    default = struct.pack('>Q', h64('default'))
    marked = 0
    for path in sorted(files):
        if not (path.startswith('data/db/') and path.endswith('.vlt')) or path[:-4] + '.bin' not in files:
            continue
        v = goals.vault_pair(files, path[:-4], path)
        for r in v.records.values():
            for e in r.entries:
                if e.key != h64('VisualIndicators') or e.target is None:
                    continue
                count, _, stride = struct.unpack_from('>HHH', v.bin, e.target)
                if stride != 0x50:                  # Skate 3's trigger indicator (FTL finish): its own layout
                    continue
                for i in range(count):
                    at = e.target + 8 + 80 * i
                    name_at = v.v.pointers.get(('bin', at + 24))
                    if name_at is None or not v.string(name_at) or not any(v.bin[at + 40:at + 48]):
                        continue
                    # Races with no Skate 2 markers keep the race_dwtn_01 template's (Skate 3 Downtown locators,
                    # not in New San Van: nothing to draw).
                    if v.string(name_at).startswith('race_dwtn_01_'):
                        continue
                    colour = bytes(v.bin[at + 64:at + 72])
                    assert colour != default and any(colour), (path, v.string(name_at), colour.hex())
                    marked += 1
    assert marked >= 900, marked
    return marked


GONZ_GAP_LUA = r"""
function _G.InitVars( table, name, value ) if( table[ name ] == nil ) then table[ name ] = value; end end
-- round 434: the held line end asks for a manual in the frames after a landing (none here)
Manual = { IsManualing = function() return false end, IsNoseManualing = function() return false end,
           IsTailManualing = function() return false end }
S = {}
ObjectiveTrigger = { IsInVolume = function(id, name)
    if name:find('_vol_01', 1, true) then return S.launch == true end
    if name:find('_vol_03', 1, true) then return S.land == true end
    if name:find('_fail', 1, true) then return S.gap == true end
    error('unexpected volume ' .. tostring(name)) end }
Tricks = { DidSpecificTrickGroupThisFrame = function(g) return g == 'fliptricks' and S.flip == true end }
ObjectiveLocomotion = { SequenceCompleted = function() return S.done == true end,
                        WentOffBoard = function() return false end, IsInSequence = function() return false end }
Wipeout = { IsWipingOut = function() return false end }
ObjectiveSessionMarker = { JustUsedSessionMarker = function() return false end }
ObjectivePoints = { AwardSequencePointsImmediately = function() end }
ObjectiveInfo = { NumUniqueTrickDone = function() return S.unique or 0 end }
function run_part(src, unique, gap)
    local f, e = loadstring('function h_test( vars ) \n' .. src .. '\n end', 'c')
    if not f then return 'compile: ' .. e end
    f()
    local vars, ok, r = {}
    for _, frame in ipairs({ {launch = true}, {flip = true}, {land = true, done = true, gap = gap, unique = unique} }) do
        S = frame
        ok, r = pcall(h_test, vars)
        if not ok then return 'error: ' .. tostring(r) end
    end
    -- round 434: the frames after the landing (an every-frame part holds a line end until no manual follows)
    for i = 1, TAIL do
        if r == true then return r end
        S = {}
        ok, r = pcall(h_test, vars)
        if not ok then return 'error: ' .. tostring(r) end
    end
    return r
end
"""


def check_gonz_gap_flips(files, manifest):
    """Round 412 (user: 'Fix the broken goal to have the intended behavior'): Gonz Gap's parts 1-3 each need a flip
    launched in vol_01 and landed in vol_03 (not in the gap), and k different flips; Skate 2's text tests that with
    'if( not ObjectiveInfo.NumUniqueTrickDone() >= k )', a Lua error Skate 2 and 3 count as met, so the first clean
    flip met all three. Run under Lua 5.1 with Skate 3's own InitVars and stand-in game calls, each packaged part is
    met by a clean flip once k different flips count (ObjectiveInfo.NumUniqueTrickDone), never in the gap; Skate 2's
    own reading errors."""
    try:
        import lupa.lua51 as lua51
    except ImportError:
        print('skip: lupa (Lua 5.1) not installed, Gonz Gap conditions not run')
        return 0
    row = next(x for x in manifest.get('films', {}).get('goals', []) if x['name'] == 'nsv_flm_2x02_park_02')
    assert any(n.startswith('Skate 2 conditions read as meant') for n in row.get('notes', [])), row.get('notes')
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    recs = {(r.cls, r.collection): r for r in bank.records()}
    import skate2_photo_goals as photo
    rt = lua51.LuaRuntime()
    rt.execute(GONZ_GAP_LUA)
    rt.execute(f'TAIL = {2 * photo.MANNY_LINK_FRAMES}')
    run = rt.globals().run_part
    for k in (1, 2, 3):
        e = next(e for e in recs[(goals.OBJ, h64(f'nsv_flm_2x02_park_02_p{k}'))].entries if e.key == goals.A_OBJ_DEF)
        t = bank.pointers[('bin', e.target)]
        text = bank.bin[t:bank.bin.find(b'\0', t)].decode('latin1')
        assert f'not (ObjectiveInfo.NumUniqueTrickDone() >= {k})' in text, (k, text)
        for unique in range(4):
            assert run(text, unique, False) is (unique >= k), (k, unique, run(text, unique, False))
            assert run(text, unique, True) is False, (k, unique, 'landed in the gap')
        skate2 = text.replace(f'not (ObjectiveInfo.NumUniqueTrickDone() >= {k})',
                              f'not ObjectiveInfo.NumUniqueTrickDone() >= {k}')
        assert str(run(skate2, 0, False)).startswith('error: '), (k, run(skate2, 0, False))
    return 3


RAINBOW_LUA = r"""
function _G.InitVars( table, name, value ) if( table[ name ] == nil ) then table[ name ] = value; end end
-- round 434: the held line end asks for a manual in the frames after a landing (none here)
Manual = { IsManualing = function() return false end, IsNoseManualing = function() return false end,
           IsTailManualing = function() return false end }
S = {}
Committed, Pending = {}, nil
Grind = { IsGrindingGUID = function(id) return S.rail == true end,
          GetMaxGrindLengthInSequence = function() return S.length or 0 end }
ObjectiveLocomotion = { SequenceCompleted = function() return S.done == true end,
                        IsInSequence = function() return false end }
Wipeout = { IsWipingOut = function() return false end }
ObjectiveSessionMarker = { JustUsedSessionMarker = function() return false end }
ObjectivePoints = { AwardSequencePointsImmediately = function() end }
ObjectiveInfo = { NumUniqueTrickDone = function() return #Committed + (Pending and 1 or 0) end }
function make_parts(a, b, c)
    Committed, Pending = {}, nil
    local parts = {}
    for i, src in ipairs({a, b, c}) do
        local f, e = loadstring('return function( vars ) \n' .. src .. '\n end', 'p' .. i)
        if not f then error('compile: ' .. e) end
        parts[i] = { run = f(), vars = {}, done = false }
    end
    return parts
end
local function pass(parts, completed)
    for i, p in ipairs(parts) do
        if not p.done and p.run(p.vars) == true then p.done = true; completed[#completed + 1] = i end
    end
end
local function commit(completed)
    -- the objective-complete handler (queued: after the pass) commits the line's pending trick
    if #completed > 0 and Pending then Committed[#Committed + 1] = Pending; Pending = nil end
end
-- One line: two grind frames (on the goal's rail or not), one in the air, the landing (grind length, the line's
-- grind trick), the frame after. frame_first: the every-frame pass runs before the group's line handler
-- (sub_82C6DB50: the line's first trick not yet counted becomes the pending one) in the landing frame.
function ride(parts, on_rail, length, trick, frame_first)
    local completed = {}
    for _, frame in ipairs({ {rail = on_rail}, {rail = on_rail}, {} }) do S = frame; pass(parts, completed) end
    S = { done = true, length = length }
    if frame_first then pass(parts, completed) end
    local known = false
    for _, t in ipairs(Committed) do if t == trick then known = true end end
    Pending = nil
    if not known then Pending = trick end
    pass(parts, completed)
    commit(completed)
    -- round 434: the frames after the landing (a held line end completes when its window passes)
    for i = 1, TAIL do
        S = {}
        pass(parts, completed)
        commit(completed)
    end
    local out = {}
    for i, n in ipairs(completed) do out[i] = tostring(n) end
    return table.concat(out, ',')
end
"""


def check_rainbow_grinds(files, manifest):
    """Round 430 (user: Over The Rainbow counted one grind, then completed on the second): its three grind parts carry
    Skate 2's one condition (a 10 m grind on the rainbow rail, NumUniqueTrickDone() >= 1), so the first new grind met
    all three in one pass, in Skate 2 too (the trick is committed by the queued objective-complete handler); Skate 2's
    count (objective 0) runs on event 4 and completed on that same line, ours on the next. Now part k needs k
    different grinds, each on the rail (the trick check's latch ends after the landing frame), and objective 0 keeps
    event 4. No other packaged goal has identical new-trick parts. Returns (film / team film parts with event 4,
    goals checked for identical new-trick parts)."""
    import ast
    import skate2_film_goals as film
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    recs = {(r.cls, r.collection): r for r in bank.records()}

    def entry(name, key):
        return next((e for e in recs[(goals.OBJ, h64(name))].entries if e.key == key), None)

    def text(name):
        t = bank.pointers[('bin', entry(name, goals.A_OBJ_DEF).target)]
        return bank.bin[t:bank.bin.find(b'\0', t)].decode('latin1')

    def events(name):
        e = entry(name, film.P.A_TRIGGERS)
        return [i for i in range(16) if bank.bin[e.target + i]]

    n = 'nsv_flm_4m01_rattray_cole_2'
    row = next(x for x in manifest['films']['goals'] if x['name'] == n)
    assert any(s.startswith('Skate 2 parts read as meant') and '(3, 3)' in s for s in row['notes']), row['notes']
    assert any(s.startswith('Skate 2 objective-completed pass (event 4) kept on parts [0]') for s in row['notes'])
    assert events(n + '_p0') == [1, 4, 12], events(n + '_p0')
    texts = []
    for k in (1, 2, 3):
        t = text(f'{n}_p{k}')
        assert f'NumUniqueTrickDone() >= {k}' in t and 'IsGrindingGUID' in t, (k, t)
        assert t.count('vars.GrindedLong = false') == 1, k
        assert events(f'{n}_p{k}') == [1, 12], (k, events(f'{n}_p{k}'))
        texts.append(t)
    duffy = 'nsv_flm_3a01_duffy'
    assert film.EVENT_OBJECTIVE_COMPLETED in events(duffy + '_p0'), events(duffy + '_p0')
    # every film / team film part has event 4 exactly where its Skate 2 objective has it (manifest note)
    with4 = 0
    rows = [(x, 'films') for x in manifest['films']['goals']] + \
        [(x, 'anywhere_films') for x in manifest.get('anywhere_films', {}).get('goals', [])]
    for x, _ in rows:
        note = next((s for s in x.get('notes', []) if s.startswith('Skate 2 objective-completed pass')), None)
        noted = ast.literal_eval(note[note.index('['):]) if note else []
        for i in range(x['parts']):
            ev = events(f"{x['name']}_p{i}")
            assert (film.EVENT_OBJECTIVE_COMPLETED in ev) == (i in noted), (x['name'], i, ev, noted)
            with4 += i in noted
    # identical conditions with a new-trick count complete together: none left in one objective group
    checked = 0
    groups = [[f"{x['name']}_p{i}" for i in range(x['parts'])] for x, _ in rows]
    for x in manifest.get('photos', {}).get('goals', []):
        for sfx in ('_0', '_2'):
            groups.append([x['name'] + sfx] + [f"{x['name']}{sfx}_p{i}" for i in range(1, x.get('sequence', 0) + 1)])
    for names in groups:
        seen = {}
        for name in names:
            t = text(name)
            if 'NumUniqueTrickDone' in t:
                assert t not in seen, (name, seen.get(t))
                seen[t] = name
        checked += 1
    try:
        import lupa.lua51 as lua51
    except ImportError:
        print('skip: lupa (Lua 5.1) not installed, Over The Rainbow grinds not run')
        return with4, checked
    import skate2_photo_goals as photo
    rt = lua51.LuaRuntime()
    rt.execute(RAINBOW_LUA)
    rt.execute(f'TAIL = {2 * photo.MANNY_LINK_FRAMES}')
    g = rt.globals()
    skate2 = [t.replace(f'NumUniqueTrickDone() >= {k}', 'NumUniqueTrickDone() >= 1') for k, t in zip((1, 2, 3), texts)]
    no_latch = [t.replace('\t\tif( not ObjectiveLocomotion.SequenceCompleted() )then\n\t\t\tvars.GrindedLong = false\n'
                          '\t\tend\n', '') for t in texts]
    assert all('GrindedLong = false' not in t for t in no_latch)
    for frame_first in (False, True):
        parts = g.make_parts(*texts)
        # (on the rainbow rail, grind length, the line's grind trick) -> parts completed on that line
        for line, want in (((True, 12, 'fs_50_50'), '1'), ((True, 12, 'fs_50_50'), ''), ((False, 12, 'bs_smith'), ''),
                           ((True, 12, 'bs_smith'), '2'), ((True, 6, 'fs_crooked'), ''), ((True, 12, 'fs_crooked'), '3')):
            got = g.ride(parts, *line, frame_first)
            assert got == want, (frame_first, line, got, want)
        # Skate 2's reading: the first new grind on the rail meets all three
        assert g.ride(g.make_parts(*skate2), True, 12, 'fs_50_50', frame_first) == '1,2,3', frame_first
        # 1 / 2 / 3 without ending the latch: a new grind on another rail counts after a repeated one on the rail
        parts = g.make_parts(*no_latch)
        assert [g.ride(parts, *line, frame_first) for line in (
            (True, 12, 'fs_50_50'), (True, 12, 'fs_50_50'), (False, 12, 'bs_smith'))] == ['1', '', '2'], frame_first
    return with4, checked


ONE_AWARD_LUA = r"""
function _G.InitVars( t, n, v ) if( t[ n ] == nil ) then t[ n ] = v; end end
-- round 434: the held line end asks for a manual in the frames after a landing (none here)
Manual = { IsManualing = function() return false end, IsNoseManualing = function() return false end,
           IsTailManualing = function() return false end }
S, G = {}, nil
Committed, Pending = {}, nil
Grind = { DidSpecificGrind = function(id) return S.grind == true end }
ObjectiveLocomotion = { SequenceCompleted = function() return S.done == true end,
                        IsInSequence = function() return false end }
Wipeout = { IsWipingOut = function() return false end }
ObjectiveSessionMarker = { JustUsedSessionMarker = function() return false end }
ObjectiveGameInfo = { SetFractionValue = function(v) end }
ObjectiveInfo = {
    NumUniqueTrickDone = function() return #Committed + (Pending and 1 or 0) end,
    -- sub_82C6F5A8: the group's completed objectives (no master here)
    GetTotalNumCompletedObjectives = function(a, b)
        local n = 0
        for _, o in ipairs(G.objs) do if o.done then n = n + 1 end end
        return n
    end }
ObjectivePoints = {
    AwardSequencePointsImmediately = function() G.award = true end,
    IsSequenceNewlyCompletePoints = function() return S.newly == true end,
    GetGroupAccumulatedPoints = function() return G.total end,
    GetGroupPointsRequirement = function() return G.need end }
function new_group(need) Committed, Pending = {}, nil; return { need = need, total = 0, objs = {} } end
function add(g, name, src, pv, events)
    local f, e = loadstring('return function( vars ) \n' .. src .. '\n end', name)
    if not f then error('compile ' .. name .. ': ' .. e) end
    local v, e2 = loadstring('return function( vars ) \n' .. pv .. '\n end', name .. ' PointsValid')
    if not v then error('compile ' .. name .. ' PointsValid: ' .. e2) end
    local ev = {}
    for x in string.gmatch(events, '%d+') do ev[tonumber(x)] = true end
    g.objs[#g.objs + 1] = { name = name, run = f(), pv = v(), vars = {}, ev = ev, done = false }
end
-- one group evaluation (sub_82C6E4B0) on event ev: the open objectives in order; a completion's immediate award
-- (sub_82C752A8) adds the landed line
local function pass(g, ev, newly)
    G = g
    local any = false
    for _, o in ipairs(g.objs) do
        if not o.done and o.ev[ev] then
            g.award = false
            if o.run(o.vars) == true then
                o.done, any = true, true
                if newly then newly[#newly + 1] = o end
                if g.award then g.total = g.total + (S.line or 0) end
            end
        end
    end
    return any
end
-- a message handler: its own pass, then (sub_82C6DB50 only) the line-end award (sub_82C6F2B8) to the objectives
-- completed in that pass, then the objective-completed pass (event 4) when anything completed
local function handle(groups, ev, line_end)
    local any = false
    for _, g in ipairs(groups) do
        local newly = {}
        local done = pass(g, ev, newly)
        if line_end then
            S.newly = true
            for _, o in ipairs(newly) do
                G = g
                if o.pv(o.vars) == true then g.total = g.total + S.line end
            end
            S.newly = nil
        end
        if done then pass(g, 4) end
        any = any or done
    end
    return any
end
-- one landed line on the rail: two grind frames, the landing frame (the every-frame pass before or after the
-- landing message, whose handler sets the line's pending trick), the queued objective-complete handler (commits
-- the pending trick), the next frame. Returns each group's total and completed objectives.
function land(groups, line, trick, frame_first)
    local any = false
    S = { grind = true }
    any = handle(groups, 12) or any
    any = handle(groups, 12) or any
    S = { grind = true, done = true, line = line }
    if frame_first then any = handle(groups, 12) or any end
    local known = false
    for _, t in ipairs(Committed) do if t == trick then known = true end end
    Pending = nil
    if not known then Pending = trick end
    any = handle(groups, 1, true) or any
    if not frame_first then any = handle(groups, 12) or any end
    if any and Pending then Committed[#Committed + 1] = Pending; Pending = nil end
    -- round 434: the frames after the landing, the landed line's points still the skater's until the next line;
    -- a held line end completes when its window passes and takes them then
    for i = 1, TAIL do
        S = { line = line }
        if handle(groups, 12) and Pending then Committed[#Committed + 1] = Pending; Pending = nil end
    end
    S = {}
    handle(groups, 12)
    local out = {}
    for _, g in ipairs(groups) do
        local names = {}
        for _, o in ipairs(g.objs) do if o.done then names[#names + 1] = o.name end end
        out[#out + 1] = g.total .. ' ' .. table.concat(names, ',')
    end
    return table.concat(out, ' | ')
end
"""


def check_one_award(files, manifest):
    """Round 431 (user, log 524: Duffy's Rail Termination, Over The Rainbow and Gonz Gap banked most tricks twice and
    Kill It came after two): Duffy's built parts, kt line and their events and PointsValid run through both groups'
    passes (every frame, the landing message with its line-end award, the objective-completed pass) under Lua 5.1:
    each grind line counts once in each group; the counter completes with the third grind in both groups (not with
    the Killed it line in the Kill It group) and awards nothing. Returns the number of runs, or 0 without lupa."""
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    recs = {(r.cls, r.collection): r for r in bank.records()}
    import skate2_film_goals as film
    A_POINTS_VALID = 0x41CBF3F0889DE6B3

    def text(name, key):
        e = next(e for e in recs[(goals.OBJ, h64(name))].entries if e.key == key)
        t = bank.pointers[('bin', e.target)]
        return bank.bin[t:bank.bin.find(b'\0', t)].decode('latin1')

    def events(name):
        e = next(e for e in recs[(goals.OBJ, h64(name))].entries if e.key == film.P.A_TRIGGERS)
        return ','.join(str(i) for i in range(16) if bank.bin[e.target + i])

    n = 'nsv_flm_3a01_duffy'
    kt = next(x for x in manifest['films']['goals'] if x['name'] == n)['killed_it_points']
    try:
        import lupa.lua51 as lua51
    except ImportError:
        print('skip: lupa (Lua 5.1) not installed, one award per part not run')
        return 0
    runs = 0
    for frame_first in (False, True):
        import skate2_photo_goals as photo
        rt = lua51.LuaRuntime()
        rt.execute(ONE_AWARD_LUA)
        rt.execute(f'TAIL = {2 * photo.MANNY_LINK_FRAMES}')
        g = rt.globals()
        need = 1000                                  # met after two lines here (Duffy's own: 2000)
        killed, owned = g.new_group(need), g.new_group(0)
        kt_pv = text(n + '_kt', A_POINTS_VALID)
        g.add(killed, 'kt', text(n + '_kt', goals.A_OBJ_DEF), kt_pv, events(n + '_kt'))
        for group in (killed, owned):
            for i in range(4):
                part = f'{n}_p{i}'
                g.add(group, f'p{i}', text(part, goals.A_OBJ_DEF), text(part, A_POINTS_VALID), events(part))
        groups = rt.eval('function(a, b) return {a, b} end')(killed, owned)
        want = [('fs_50_50', 600, '600 p1 | 600 p1'),
                ('bs_smith', 700, '1300 kt,p1,p2 | 1300 p1,p2'),
                ('bs_smith', 900, '1300 kt,p1,p2 | 1300 p1,p2'),
                ('fs_crooked', 800, '2100 kt,p0,p1,p2,p3 | 2100 p0,p1,p2,p3')]
        for trick, line, expect in want:
            got = g.land(groups, line, trick, frame_first)
            assert got == expect, (frame_first, trick, line, got, expect)
        runs += 1
    assert kt == 2000, kt
    return runs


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
                        if label == 'ID_CHALLENGE_SIGNUP_KILLEDIT':
                            continue        # the Kill It target line: Skate 3's own Global label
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
    authored_paths = check_skate_routes(files, rows)
    # Each game streams its own hull(s): RequiredChallengeHull names them, not the template's skate_dwtn_02.
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    gd = {r.collection: r for r in bank.records() if r.cls == goals.GD}
    for x in rows:
        (e,) = [e for e in gd[h64(x['name'])].entries if e.key == goals.A_HULLS]
        count = struct.unpack_from('>H', bank.bin, e.target)[0]
        hulls = [bank.string(bank.pointers[('bin', e.target + 8 + 4 * i)]) for i in range(count)]
        assert hulls == [h['name'] for h in x['hulls']], (x['name'], hulls)
    return len(generated), len(introless), authored_paths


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
    # Round 404: a game without AI paths is left out (its pro would stand still); round 414 authors Elementary's.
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
    return check_authored_skate_route(files, rows)


def check_authored_skate_route(files, rows):
    """Round 414: Elementary S.K.A.T.E. (School DLC t_1x_02) ships Ryan Smith's authored route: one path per
    recorded flatground trick, in order, each with that trick as its one primary event (what AI.FollowTrickPattern
    matches the player's trick against), every path starting at the same spot (the spawn) with a run-in of plain
    rolling, the landings together (the marker), velocities consistent with node spacing, and an export id no other
    shipped route file uses."""
    import numpy as np
    import skate2_authored_skate_route as A
    import skate2_photo_goals as photo
    (x,) = [x for x in rows if x['source'] == A.SOURCE]
    data = files[f"{photo.ROUTE_DIR}/AIPATH_Challenge_{x['ai_route']}.rx2"]
    paths = A.read_paths(data)
    assert len(paths) == len(A.SEGMENTS) == x['ai_paths'], (len(paths), x['ai_paths'])
    starts, landings = [], []
    for i, ((rec_at, rec, nodes), seg) in enumerate(zip(paths, A.SEGMENTS)):
        assert data[rec_at + 0x2F] == i and rec[16] == 0, i
        primary = [(k, struct.unpack_from('>h', n['ev'], 0x24)[0], n['ev'][0x26]) for k, n in enumerate(nodes)
                   if n['ev'] is not None and n['ev'][0x27] & 1]
        # Spin 0: the Lua passes the setter's completed 180 count (Stored180SpinCount) as the spin to match.
        assert [(t, s) for _, t, s in primary] == [(A.TRICK_INDEX[seg[0]], 0)], (i, primary)
        pop = primary[0][0]
        assert nodes[0]['d'] >> 24 == 0 and all(n['d'] >> 24 for n in nodes[1:]), i
        assert not any(n['e'] & A.AIRBORNE or n['ev'] is not None for n in nodes[:pop]), i
        land = next(k for k in range(pop + 1, len(nodes)) if nodes[k - 1]['e'] & A.AIRBORNE and
                    not nodes[k]['e'] & A.AIRBORNE)
        assert abs(nodes[land]['p'][1] - nodes[pop]['p'][1]) < 0.15, i          # flat ground
        for k in range(1, pop):                                                 # the run-in: steps match velocity
            step = np.linalg.norm(nodes[k]['p'] - nodes[k - 1]['p'])
            expect = (np.linalg.norm(nodes[k]['v']) + np.linalg.norm(nodes[k - 1]['v'])) / 2 * (nodes[k]['d'] >> 24)
            assert abs(step - expect) < 0.5, (i, k, step, expect)
        starts.append(nodes[0]['p'])
        landings.append(nodes[land]['p'])
    assert max(np.linalg.norm(p - starts[0]) for p in starts) < 1e-3
    centre = np.mean(landings, 0)
    assert max(np.linalg.norm(p - centre) for p in landings) < 2.0, landings
    ids = {}
    for path, d in files.items():
        if path.startswith(photo.ROUTE_DIR + '/') and path.endswith('.rx2'):
            count, dic = struct.unpack_from('>I', d, 0x20)[0], struct.unpack_from('>I', d, 0x30)[0]
            for i in range(count):
                off, _, _, _, _, typ = struct.unpack_from('>6I', d, dic + i * 0x18)
                if typ == A.EXPORTS:
                    ids.setdefault(struct.unpack_from('>Q', d, off + 0x1C)[0], []).append(path)
    assert len(ids[A.EXPORT_ID]) == 1, ids[A.EXPORT_ID]
    return len(paths)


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
            # Round 429 (user, log 520: San Van-A-Slamma's sign-up showed a void): no fixed camera stands in an area
            # the sign-up does not load (the stadium interior, reached by teleport from the giver).
            if x['name'] == 'nsv_jam_3a01_mega':
                assert not x.get('camera') and any('reached by teleport' in n for n in x.get('notes', [])), x['notes']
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
    # The photo reel's cameras (objective HighlightDefinition, logs 375-380: Downtown's spot; log 516: Gold Medal
    # Air's 8 shots looked from the world origin, Skate 3's Downtown) are the goal's own. A slot with
    # POSITION_USED stands at its position; one without plays its scene's own eye (Skate 3's photo_generic_*
    # keep theirs at the scene origin). Either way within 60 m of the goal's fixed camera.
    objectives = {r.collection: r for r in bank.records() if r.cls == goals.OBJ}
    src = goals.Source(files['data/db/challengebanks/dlc_nsvgoals.vlt'],
                       files['data/db/challengebanks/dlc_nsvgoals.bin'], 'pkg')
    scene_ids = {goals.intros.scene_name(r): goals.intros.scene_id(r)
                 for r in goals.intros.read_scene_table(files[goals.SCENE_FILE])[0]}
    ice_objects = {goals.intros.object_id(o): o for _, objs in goals.intros.read_ice(files[goals.ICE_FILE]) for o in objs}
    shots = reels = 0
    for x in manifest.get('photos', {}).get('goals', []):
        for sfx in ('_0', '_1', '_2'):
            e = next((e for e in objectives[h64(x['name'] + sfx)].entries if e.key == photo.A_SHOT_CAMERA), None)
            if e is None:
                continue
            hl = next(h for h in src.records[(goals.OBJ, h64(x['name'] + sfx))].entries if h.key == photo.A_SHOT_CAMERA)
            names = dict(src.entry_value(hl)[1].ptrs)
            for slot in photo.SHOT_SLOTS:
                where = (x['name'] + sfx, f'{slot:#x}', names.get(slot))
                # Each slot names a replay scene the game has (log 385: without one no shot sequence ran).
                assert names.get(slot) in scene_ids, where
                flags = struct.unpack_from('>I', bank.bin, e.target + slot + 4)[0]
                if flags & photo.POSITION_USED:
                    pos = struct.unpack_from('>3f', bank.bin, e.target + slot + 0x10)
                else:
                    pos = goals.intros.scene_eye(ice_objects[scene_ids[names[slot]]])
                    reels += 1
                assert pos is not None and x.get('camera') and \
                    sum((a - b) ** 2 for a, b in zip(pos, x['camera']['position'])) < 60 ** 2, (*where, pos)
                # Skate 3 reads the slot's second vector as a unit direction (or zero), not Skate 2's look-at point.
                way = struct.unpack_from('>3f', bank.bin, e.target + slot + 0x20)
                assert way == (0.0, 0.0, 0.0) or abs(sum(c * c for c in way) - 1.0) < 1e-3, (*where, way)
            shots += 1
    assert shots and reels, ('no photo reel camera written', shots, reels)
    # Round 431 (user: No Mugshots Please offered one shot; Skate 3's photo_generic_wide is a single shot): its slots
    # name Skate 2's own photo_out_ / photo_killed_m_1a_05_photo_rail, played from their own eye. Round 436 (user's
    # call): their single-shot copies, nsv_photo_out_ / nsv_photo_killed_m_1a_05_photo_rail.
    for sfx in ('_0', '_2'):
        hl = next(h for h in src.records[(goals.OBJ, h64('nsv_pho_1a05_rail' + sfx))].entries
                  if h.key == photo.A_SHOT_CAMERA)
        names = dict(src.entry_value(hl)[1].ptrs)
        assert (names.get(0x10), names.get(0x50)) == ('nsv_photo_out_m_1a_05_photo_rail',
                                                      'nsv_photo_killed_m_1a_05_photo_rail'), (sfx, names)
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


# Round 440: the movable-object model ids of a stream's definition strings ('<name>_<n>_0x..:0x<model>03e38703:
# 0x<definition>03e38707') and of an EB001D movable's record text (+0x7C).
DMO_MODEL = re.compile(rb':0x([0-9a-f]{8})03e38703:0x([0-9a-f]{8})03e38707')
# Package hull props whose model is in neither Skate 2's set nor DMO_Global (not found yet in Skate 2's
# missions.big / worldmisc.big cPres or the DLC archives): BrokenBench 19AC2, CardBoardBox 19AC3, DumpsterGrunge
# 19AC4, KickerRampMedium 1912E, MetalKeg 19AC5, NewsStack 19AC6, PatioTable 19AC7, Pylon 19AC8,
# QuarterPipeSmall 1463D, Wooden_Palette 19AC9, launchramp_medium 19ACA.
DMO_MODELS_NOT_FOUND = {0x19AC2, 0x19AC3, 0x19AC4, 0x1912E, 0x19AC5, 0x19AC6, 0x19AC7, 0x19AC8, 0x1463D, 0x19AC9,
                        0x19ACA}


def dmo_set_models(xsf):
    from inspect_sfil import assets
    return {int(m.group(1), 16) for _, _, (arena, _) in assets(xsf) for m in DMO_MODEL.finditer(arena)}


def hull_dmo_models(xsf):
    """{model id: count} of a mission cSim cell's movable objects (EB001D records, text pointer +0x7C)."""
    from inspect_sfil import assets, dictionary
    out = {}
    for _, _, (arena, _) in assets(xsf):
        for e in dictionary(arena):
            if e['kind'] != 0xEB001D:
                continue
            blk = arena[e['pointer']:e['pointer'] + e['size']]
            count, first = struct.unpack_from('>I', blk, 4)[0], struct.unpack_from('>I', blk, 12)[0]
            for i in range(count):
                at = struct.unpack_from('>I', blk, first + i * 0x80 + 0x7C)[0]
                m = DMO_MODEL.search(blk[at:blk.index(b'\0', at)])
                if m:
                    model = int(m.group(1), 16)
                    out[model] = out.get(model, 0) + 1
    return out


def check_dmo_banks(files, manifest):
    """Round 440 (user, TEST 439: The Streets Are Calling's picnic table never appeared; log 535 had it spawned,
    enabled, at its spot): a movable object draws with a model from its world's DMO banks, and a Skate 2 map
    borrowed its template district's (DMO_Global + DMO_Downtown: 277 of the package hulls' 557 props without a
    model). The package ships Skate 2's set (data/content/world/dmo/DMO, unchanged) and a world record whose
    DMOBanks lists Skate 3's DMO_Global and that set; goals.txt names it for src/ (sub_828A0AC8)."""
    import build_skate2_goals as builder
    ours = {p: d for p, d in files.items() if p.startswith(builder.DMO_SET_PREFIX)}
    source = dict(builder.skate2_dmo_files(builder.REPO.parent / 'Skate 2' / 'data'))
    assert ours == source, "the package's Skate 2 DMO set differs from Skate 2's worldmisc.big"
    fw = goals.vault_pair(files, f'data/db/{goals.FRAMEWORK_VAULT}', 'package framework')
    bank = fw.record('dmo_banks', goals.DMO_BANK)
    assert fw.entry_value(next(e for e in bank.entries if e.key == goals.A_DMO_BANK_NAME)) == ('str', goals.DMO_SET)
    kind, blob = fw.entry_value(next(e for e in fw.record('world', goals.DMO_WORLD).entries
                                     if e.key == goals.A_DMO_BANKS))
    raw = blob.raw
    assert kind == 'blob' and struct.unpack_from('>HHH', raw) == (2, 2, 24), raw.hex()
    listed = [struct.unpack_from('>QQ', raw, 8 + 24 * i) for i in range(2)]
    assert listed == [(h64('dmo_banks'), 0x316A03931530B5E6), (h64('dmo_banks'), h64(goals.DMO_BANK))], listed
    line = [x.split() for x in (STAGE / 'goals.txt').read_text(encoding='ascii').splitlines()
            if x.startswith('dmobanks ')]
    assert line == [['dmobanks', f'{h64(goals.DMO_WORLD):016X}', goals.DMO_WORLD, goals.DMO_SET]], line
    available = dmo_set_models(ours[builder.DMO_SET_PREFIX + 'cPres_Global.xsf'])
    native = ROOT / 'game' / 'data' / 'content' / 'worlddmo.big'
    global_set = {e.name.replace('\\', '/'): e for e in goals.entries(native.read_bytes())}
    raw_dmo = native.read_bytes()
    g = next(e for n, e in global_set.items() if n.endswith('DMO_Global/cPres_Global.xsf'))
    available |= dmo_set_models(goals.decode_archive_payload(raw_dmo[g.offset:g.offset + g.size]))
    props, missing = 0, {}
    for path, data in files.items():
        parts = path.split('/')
        if path.startswith('data/content/missions/') and len(parts) == 5 and parts[4] == 'cSim_Global.xsf':
            for model, n in hull_dmo_models(data).items():
                props += n
                if model not in available:
                    missing[model] = missing.get(model, 0) + n
    assert props > 500, props
    assert set(missing) == DMO_MODELS_NOT_FOUND, sorted(f'{m:05X}' for m in set(missing) ^ DMO_MODELS_NOT_FOUND)
    assert 0x14641 in available, "The Streets Are Calling's picnic table (model 14641) has no model"
    return props, sum(missing.values())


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


def check_contest_scoring(files, manifest):
    """Skate 2 scores a contest cumulatively when its challenge chain says so (ContestCumulativeScoring: every jam,
    bowl series and demo, and the street GvR); Skate 3's contest_shared reads CumulativeScoring per round
    (UpdateScore: each landed line adds to the round score, else only the best line counts). Round 429 (user):
    San Van-A-Slamma's solo runs counted one trick, so the pros' 10500-17500 could not be beaten."""
    key, cls = h64('CumulativeScoring'), h64('challenge_contest_round')
    on = off = 0
    for x in manifest['contests']['goals']:
        local = vault(files, f'data/db/challenge_local_data/{x["name"]}')
        rounds = {r.collection: r for r in local.records() if r.cls == cls}
        for i in range(x['rounds']):
            e = next((e for e in rounds[h64(f"{x['name']}_r{i}")].entries if e.key == key), None)
            assert e is not None and e.value == (1 << 24 if x['cumulative'] else 0), (x['name'], i)
        on, off = on + x['cumulative'], off + (not x['cumulative'])
    flag = {x['name']: x['cumulative'] for x in manifest['contests']['goals']}
    for n in ('nsv_jam_3a01_mega', 'nsv_jam_7a02_monster_public_pa', 'nsv_jam_1a01_series', 'nsv_demo_6p01_first_job',
              'nsv_bt_3a01_street_gvr'):
        assert flag[n], n
    for n in ('nsv_bt_1a01_street', 'nsv_bt_2a02_street', 'nsv_bt_bt02_ot_cityhall'):
        assert not flag[n], n
    return on, off


def check_kill_targets(manifest):
    """Round 439 (user, TEST 438: Megalo-Manual's 5000, Creativity Rules' 6000 and Pad Hopping's 3000 impossible;
    PJ's Stair Session's 2000 reasonable): a film or team film's Kill It target is Skate 2's KilledItScore capped at
    skate2_film_goals.KILL_IT_PER_LINE a part that banks a line, to the nearest 50 (Skate 2's Parkade films, the
    only ones it scored one line per part, ask at most 833). Returns (films, capped)."""
    import skate2_film_goals as film
    rows = {x['name']: x for s in ('films', 'anywhere_films') for x in manifest.get(s, {}).get('goals', [])}
    capped = 0
    for name, x in rows.items():
        s2, target = x['skate2_killed_it_points'], x['killed_it_points']
        assert target <= s2 and target % 50 == 0 or target == s2, (name, s2, target)
        capped += target < s2
    want = {'nsv_flm_1x21_scho': (5000, 3350), 'nsv_flm_4i01_barbee': (6000, 2500), 'nsv_flm_1x43_comm': (3000, 850),
            'nsv_flm_3a02_ladd': (2000, 2000), 'nsv_flm_2x03_park_03': (2500, 2500),
            'nsv_flm_2x01_park_01': (2500, 2500), 'nsv_flm_1x44_comm': (0, 0)}
    for name, (s2, target) in want.items():
        assert (rows[name]['skate2_killed_it_points'], rows[name]['killed_it_points']) == (s2, target), \
            (name, rows[name]['skate2_killed_it_points'], rows[name]['killed_it_points'])
    assert film.KILL_IT_PER_LINE == 833 and capped >= 15, capped
    return len(rows), capped


def check_photo_selection(files, manifest):
    """Round 437 (user: No Mugshots Please offered one photo after 8 single shots): photo_skate2 opens the photo
    selection with NIS.GetPhotoNISCount of objective 0 of the group whose objective completed last (slot +0x10 of
    its HighlightDefinition, the FREEZE_CMD 4 keys of that scene). Every group of every photo with a reel: its first
    objective resolves, through its own record and the goal's, the reel's single shots, before the photo group's
    generic highlight."""
    import skate2_photo_goals as photo
    src = goals.Source(files['data/db/challengebanks/dlc_nsvgoals.vlt'],
                       files['data/db/challengebanks/dlc_nsvgoals.bin'], 'pkg')
    group_cls = h64('challenge_objectives_group')
    scene_ids = {goals.intros.scene_name(r): goals.intros.scene_id(r)
                 for r in goals.intros.read_scene_table(files[goals.SCENE_FILE])[0]}
    ice_objects = {goals.intros.object_id(o): o for _, objs in goals.intros.read_ice(files[goals.ICE_FILE]) for o in objs}

    def highlight(key):
        while (goals.OBJ, key) in src.records and key != h64(photo.GROUP):
            r = src.records[(goals.OBJ, key)]
            e = next((e for e in r.entries if e.key == photo.A_SHOT_CAMERA and e.target is not None), None)
            if e is not None:
                return dict(src.entry_value(e)[1].ptrs).get(0x10)
            key = r.parent
        return None

    goals_checked = groups = 0
    counts = {}
    for x in manifest.get('photos', {}).get('goals', []):
        n = x['name']
        if highlight(h64(n + '_0')) is None:
            continue
        goals_checked += 1
        for sfx in ('_0', '_1', '_2'):
            g = src.records[(group_cls, h64(n + sfx))]
            e = next(e for e in g.entries if e.key == h64('Objectives'))
            raw = src.entry_value(e)[1].raw
            size = struct.unpack_from('>H', raw, 4)[0]
            first = struct.unpack_from('>Q', raw, 8 + 8)[0]
            assert size == 24 and struct.unpack_from('>H', raw, 0)[0] >= 1, (n + sfx, raw[:8].hex())
            scene = highlight(first)
            assert scene in scene_ids, (n + sfx, f'{first:016X}', scene)
            shots = goals.intros.freeze_commands(ice_objects[scene_ids[scene]]).count(goals.intros.FREEZE_SINGLE_SHOT)
            assert shots > 1, (n + sfx, scene, shots)
            counts[n] = shots
            groups += 1
    assert counts.get('nsv_pho_1a05_rail') == 8, counts.get('nsv_pho_1a05_rail')
    assert goals_checked >= 20, goals_checked
    return goals_checked, groups


def check_online_solo_runs(files, manifest):
    """Round 436 (user, TEST 435: alone in round 1 of Fun Track Jam and the other online-only contests): Skate 2's six
    online-only contests play every round as a solo run (Skate 3's contest_shared: RunType SoloRun / SoloRunCycle in
    single player, each pro a random score from SoloRunAIScoreMin..Max), against pros of a Skate 2 contest."""
    keys = {h64(k): k for k in ('RunType', 'SoloRunNum', 'SoloRunAIScoreMin', 'SoloRunAIScoreMax', 'RoundTime')}
    cls = h64('challenge_contest_round')
    rows = {x['source']: x for x in manifest['contests']['goals']}
    online = {'ol_bt_01_dt_atthemovies', 'ol_bt_02_ot_cityhall', 'ol_bt_03_svm_oldspillway', 'ol_jam_01_pj_jamslappy',
              'ol_jam_02_svm_junglejam', 'ol_jam_03_svm_newmega'}
    rounds = 0
    for source in sorted(online):
        x = rows[source]
        assert len(x['competitors']) >= 3 and len(x['solo_runs']) == x['rounds'], (source, x['competitors'])
        local = vault(files, f'data/db/challenge_local_data/{x["name"]}')
        recs = {r.collection: r for r in local.records() if r.cls == cls}
        for i, run in enumerate(x['solo_runs']):
            v = {keys[e.key]: e.value for e in recs[h64(f"{x['name']}_r{i}")].entries if e.key in keys}
            assert v['RunType'] == run['run_type'] in (1, 2), (source, i, v)
            assert v['SoloRunNum'] >> 16 == run['runs'] >= 1 and v['RoundTime'] >> 16 == run['seconds'] >= 30, (source, i, v)
            assert 0 < v['SoloRunAIScoreMin'] >> 16 == run['score'][0] < run['score'][1] == v['SoloRunAIScoreMax'] >> 16, \
                (source, i, v)
            rounds += 1
    fun = rows['ol_jam_03_svm_newmega']['solo_runs']
    assert [r['run_type'] for r in fun] == [1, 1, 2] and fun[2]['runs'] == 4 and fun[2]['seconds'] == 45, fun
    # Round 438 (user, TEST 437: the pros too easy to beat, 2.5x): Fun Track Jam's 120 s jam rounds 13350-20000, its
    # 45 s runs 5000-12500; At the Movies' best line 3650-5150. Every range fits the int16 fields.
    assert fun[0]['score'] == [13350, 20000] and fun[2]['score'] == [5000, 12500], fun
    assert rows['ol_bt_01_dt_atthemovies']['solo_runs'][0]['score'] == [3650, 5150]
    assert all(r['score'][1] <= 32767 for s in online for r in rows[s]['solo_runs'])
    assert not any(x['solo_runs'] for s, x in rows.items() if s not in online)
    return len(online), rounds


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


# Skate 2's trick-for-time races (RaceType 1) and their trick points per second (RaceTrickForTimeMultiplier, 16-bit
# high half): the skatepark series.
TRICK_FOR_TIME = {'nsv_rce_2_04_sp_series_1': 0x410000, 'nsv_rce_2a_05_skatepark_series': 0x320000,
                  'nsv_rce_2a_06_skatepark_series': 0x320000}


def check_ftl_objectives(files, manifest):
    """Round 432 (user, log 525: Busenitz Blitz had no end marker and could not be completed; every FTL goal
    inherited Skate 3's ftl_dwtn_01_0, whose condition and marker name Downtown's finish): each FTL goal's
    ObjectivesOwned names its own group <goal>_0, which lists its own objective <goal>_0; that objective enters
    the local data's finish volume, fails past Skate 2's FollowMeLimit and marks the finish with a trigger
    indicator (flag 1, the finish volume, no locator); nothing of it names Downtown's FTL."""
    bank = vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}')
    recs = {(r.cls, r.collection): r for r in bank.records()}
    og, obj = h64('challenge_objectives_group'), h64('challenge_objective')

    def entry(rec, key):
        return next((e for e in rec.entries if e.key == key), None)

    def texts(e, size):         # raw: conditions hold tabs and newlines (bank.string reads them as None)
        return {o - e.target: bank.bin[t:bank.bin.index(b'\0', t)].decode('latin1')
                for (where, o), t in bank.pointers.items() if where == 'bin' and e.target <= o < e.target + size}

    def refs(e):
        n = struct.unpack_from('>H', bank.bin, e.target)[0]
        return [struct.unpack_from('>QQ', bank.bin, e.target + 8 + 24 * i) for i in range(n)]

    limits = {}
    for x in manifest.get('ftl', {}).get('goals', []):
        n = x['name']
        local = vault(files, f'data/db/challenge_local_data/{n}')
        ld = next(r for r in local.records() if r.cls == h64('challenge_local_data') and r.collection == h64(n))
        fe = entry(ld, 0x2C472E95B68241D5)
        finish = struct.unpack_from('>Q', local.bin, fe.target + 8)[0]
        limit = x['heats'][0]['follow_limit']
        gd = recs[(h64('challenge_global_data'), h64(n))]
        assert refs(entry(gd, 0xBE84E2494E2FC3AA)) == [(og, h64(n + '_0'))], (n, 'ObjectivesOwned')
        assert refs(entry(recs[(og, h64(n + '_0'))], h64('Objectives'))) == [(obj, h64(n + '_0'))], (n, 'group')
        o = recs[(obj, h64(n + '_0'))]
        cond = texts(entry(o, 0xE13D9C326E4D98D5), 20)
        assert f'ObjectiveTrigger.EnteredVolume("{finish}", ' in cond[0] and 'ftl_dwtn_01' not in cond[0], (n, cond)
        assert cond[12] == 'ID_CHALLENGE_FTL_FAILURE' and cond[16] == str(limit), (n, cond)
        fail = texts(entry(o, 0x40D40861DD9A6CC6), 28)
        assert f'Leader.GetDistanceToNearestAISkater() >= {limit};' in fail[8], (n, fail)
        vi = entry(o, h64('VisualIndicators'))
        count, _, size = struct.unpack_from('>HHH', bank.bin, vi.target)
        flag = struct.unpack_from('>I', bank.bin, vi.target + 8)[0]
        vid = struct.unpack_from('>Q', bank.bin, vi.target + 24)[0]
        assert (count, size, flag, vid) == (1, 80, 1, finish), (n, count, size, flag, f'{vid:016X}')
        assert not any('ftl_dwtn_01' in s for s in texts(vi, 88).values()), (n, texts(vi, 88))
        assert entry(o, 0xE73C9CF0F75A6FCD) is None, (n, 'race_final at the Downtown locator kept')
        ev = entry(o, 0xD404BA3319E2C389)
        assert struct.unpack_from('>HI', bank.bin, ev.target)[0] == 1 and \
            struct.unpack_from('>I', bank.bin, ev.target + 8)[0] == 0x15, (n, 'presentation events')
        limits[n] = limit
    assert limits.get('nsv_ftl_4j01_busenitz') == 50 and limits.get('nsv_ftl_4h01_appleyard') == 30, limits
    assert len(limits) == 6, sorted(limits)
    return limits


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
                # Round 408 (user): Own It only, no Kill It time (race_shared's 'Killed It Time' box and award).
                assert not values.get(h64('KilledItTime')), (x['name'], 'Kill It time', values.get(h64('KilledItTime')))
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
            # Round 407: Skate 2's run_heat reads a gate's Time_Bonus as an attribute, through its parent chain.
            # King of the Mountain 2's gates hold only a volume and inherit 10 s each (were 0); the skatepark
            # series races (Dueling Snakerace) give none on any gate.
            bonus = [e.value for r in local.records() if r.cls == h64('challenge_race_gates')
                     and r.collection not in (h64(x['name']), h64('races'), h64('default'))
                     for e in r.entries if e.key == h64('Time_Bonus')]
            expect = {'nsv_rce_3_2_kotm_2': 10, 'nsv_rce_2_04_sp_series_1': 0}.get(x['name'])
            assert expect is None or (len(bonus) >= 10 and set(bonus) == {expect}), (x['name'], bonus)
            # Round 409: Skate 2's race type on the local data. The skatepark series are trick-for-time
            # (RaceType 1): a trick sequence started in a gate adds floor(points / RaceTrickForTimeMultiplier)
            # seconds and the gates open in order (RaceGateSkipable false). The rest are standard races
            # (0, race_shared's 10, race_based's skippable gates).
            ld = next(r for r in local.records() if r.cls == h64('challenge_local_data')
                      and r.collection == h64(x['name']))
            got = {e.key: e.value for e in ld.entries}
            have = tuple(got.get(h64(k)) for k in ('RaceType', 'RaceTrickForTimeMultiplier', 'RaceGateSkipable'))
            want = (1, TRICK_FOR_TIME[x['name']], 0) if x['name'] in TRICK_FOR_TIME else (0, 0xA0000, 0x1000000)
            assert have == want, (x['name'], 'race type', [hex(v) if v is not None else v for v in have])
    assert TRICK_FOR_TIME.keys() <= {x['name'] for x in races}, 'a trick-for-time race is missing'
    # Round 408 (user: "Own It only, remove the Kill It line too"): the sign-up copy of the Kill It time
    # (challenge_global_data 59D3D4996319A190) is 0.0 on every race, which sub_82641F58's override reads as none
    # (no "Win The Race In Under" line, no Kill It tier); left out it would inherit Skate 3's 'races' 120.
    gd = {r.collection: r for r in vault(files, f'data/db/challengebanks/{goals.BANK_VAULT}').records()
          if r.cls == h64('challenge_global_data')}
    for x in races:
        e = next((e for e in gd[h64(x['name'])].entries if e.key == 0x59D3D4996319A190), None)
        assert e is not None and e.value == 0, (x['name'], 'sign-up Kill It time', e and e.value)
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
    ftl_limits = check_ftl_objectives(files, manifest)
    print(f'{len(ftl_limits)} follow-the-leader objectives on their own finish (fail past '
          f'{sorted(set(ftl_limits.values()))} m, trigger indicator on the finish)')
    skaters = check_scene_anims(files)
    texts = check_objectives(files, manifest)
    n_afilms = check_anywhere_films(files, manifest)
    print(f'{n_afilms} anywhere team films (Skate 3 team film parts, Team filter)')
    print(f'{check_photo_sequences(files, manifest)} multi-objective photos (each objective in own it and killed it, '
          'Skate 2\'s conditions in both)')
    if check_photo_kill_points(files, manifest):
        print('Remember This Pool?: Kill It on the two airs\' lines together (1000 + 900 of 1750), the Killed it '
              'line kept out of the counter (Lua 5.1 run of the built objectives)')
    t_land, t_frame, t_other = check_photo_triggers(files, manifest)
    print(f'photo objectives evaluated on Skate 2\'s own events: {t_land} when the line lands, {t_frame} every frame '
          f'(each checks SequenceCompleted or volumes), {t_other} on other events (The Bank Job: the line lands '
          'only)')
    photo_modes, film_modes = check_photo_activation(files, manifest)
    print(f'photo objectives in Skate 2\'s activation (Skate 3 mode: photos) {photo_modes}; Train Hopping inside its '
          f'boundary, Bowels always, Poop Deck Pool own it at 750 points; session marker restarts every photo\'s '
          f'objectives; film / team film parts by mode {film_modes}')
    print(f'{check_unique_trick_groups(files, manifest)} photos/films carry their Skate 2 unique-trick group')
    print(f'{check_film_markers(files, manifest)} films carry their Skate 2 challenge markers (local data)')
    print(f'{check_marker_colours(files)} named markers in a Skate 2 colour (none in Skate 3\'s blue default)')
    print(f'{check_gonz_gap_flips(files, manifest)} Gonz Gap parts need 1 / 2 / 3 different flips (Lua 5.1 run)')
    with4, unique_groups = check_rainbow_grinds(files, manifest)
    print(f'Over The Rainbow: parts need 1 / 2 / 3 different grinds on the rail (Lua 5.1 run); {with4} film / team '
          f'film parts keep Skate 2\'s objective-completed pass (event 4); {unique_groups} objective groups without '
          'identical new-trick parts')
    if check_one_award(files, manifest):
        print("Duffy's Rail Termination: each grind line counts once in Own It and Kill It (Lua 5.1 run of the built "
              "parts through the game's passes); its counter completes with the third grind and awards nothing")
    n_hidden, n_counting = check_objective_rows(files, manifest)
    print(f'{n_hidden} Skate 2 helper objectives hidden (DisplayInHUD), {n_counting} counting objectives keep their '
          'FractionTotal; every listed photo/film objective has text')
    n_gen, n_introless, n_authored = check_skate_boundaries(files, manifest)
    print(f'{n_gen} S.K.A.T.E. boundaries generated from Skate 2 boundary files, {n_introless} game(s) without an intro')
    print(f'Elementary S.K.A.T.E.: {n_authored} authored AI paths (recorded flatground tricks, one primary trick each, '
          'same start, landings together, unique export id)')
    markers = check_teleports(files, manifest)
    placed = check_goal_placements(files)
    props, clearance = check_props(files, manifest)
    dmo_resets, mission_dmos = check_dmo_reset(files, manifest)
    dmo_props, dmo_props_unfound = check_dmo_banks(files, manifest)
    check_no_team_challenges(files)
    contest_rounds, unvoiced = check_intro_line_channels(manifest)
    intro_events = check_intro_lists(files, manifest)
    print(f'{intro_events} contest intro presentation events (challenge and round lists)')
    cumulative, best_line = check_contest_scoring(files, manifest)
    print(f'contest scoring as Skate 2: {cumulative} contests add every landed line, {best_line} keep the best line')
    solo_contests, solo_rounds = check_online_solo_runs(files, manifest)
    print(f'{solo_contests} online-only contests play their {solo_rounds} rounds as solo runs against pros')
    kill_films, kill_capped = check_kill_targets(manifest)
    print(f'{kill_films} films / team films: Kill It at most {833} a scoring part ({kill_capped} below Skate 2\'s)')
    selection_goals, selection_groups = check_photo_selection(files, manifest)
    print(f'{selection_goals} photos offer their reel\'s single shots from the first objective of all '
          f'{selection_groups} groups')
    print(f'{dmo_resets} goals reset or take out their movable objects (Skate 2 tDMOResetInfo), '
          f'{mission_dmos} mission-hull movable objects kept through a take-out; '
          f'{contest_rounds} contest round intros, each with its announcer line but the {unvoiced} '
          f'online-event rounds (no line in their scenes)')
    print(f'{dmo_props} mission-hull props: Skate 2\'s DMO set + DMO_Global give each a model but '
          f'{dmo_props_unfound} (models not found yet)')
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
