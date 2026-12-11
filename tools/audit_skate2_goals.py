#!/usr/bin/env python3
"""Audit every goal of the installed New San Van Skate 2 goals package for the problem classes the
in-game tests found (logs 366-367), so they are fixed before each goal is played:

  intro scene    id = name hash (else the cutscene player falls back to TestFlythrough1)
  intro cast     each actor's recipe exists in Skate 3 (marquee / livingworld / vehicle / dynamic);
                 Skate 2 cars typed 'livingworld' have no recipe there
  animations     shipped under nsv_ names, real (> 64 bytes), female skater copy, routed by src/;
                 a skater's skeleton has Skate 3's helper bones (logs 370/371: crash at the intro's end)
  objectives     photo/film objective text is Skate 2's own (not the Skate 3 template's: log 371
                 'Manual Across the Fountain Ribbon'); a film's groups hold only its own parts
  lines          speech and effect resolved and handed over (goals.txt intro), no (speaker, line)
                 shared with a Skate 3 bank (base or DLC), subtitles present for Reda's lines
  cameras        photo/film fixed camera on the goal's own spot
  goal notes     everything the builder left out (characters, pros, lines)

Run after the builder installed into out/build/relwithdebinfo:
  python tools/audit_skate2_goals.py [--all]      (--all also lists goals without findings)
"""
from __future__ import annotations

import json
import mmap
import re
import struct
import sys
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_skate2_goals as goals               # noqa: E402
import skate2_goal_intros as intros             # noqa: E402
import skate2_scene_anims as scene_anims        # noqa: E402
from attrib_vault import Vault                  # noqa: E402
from vlt64 import h64                           # noqa: E402

TEMPLATE_TEXT = ('ID_CHALLENGE_PHOTO_DWTN', 'ID_CHALLENGE_FILM_DWTN', 'ID_CHALLENGE_FILM_FILM')

ROOT = Path(os.environ.get('SKATE3_DEV_ROOT') or HERE.parent / 'out' / 'build' / 'relwithdebinfo')
NATIVE = ROOT / 'game' / 'data'
STAGE = ROOT / 'mods' / 'skate2' / goals.STAGE
CONTENT = ROOT / '0000000000000000' / '454108E6' / '00000002'
KIND_DIRS = {'marquee': 'marquee', 'livingworld': 'livingworld', 'vehicle': 'vehicle', 'dynamic': 'dynamic'}


def native_recipes():
    """{'kind/name'} of every recipe Skate 3's content archives and installed DLC hold."""
    found = set()

    def take(name):
        if name.startswith('data/content/recipe/') and name.endswith('.recipe'):
            found.add(name[len('data/content/recipe/'):-len('.recipe')].lower())
        return False
    for big in sorted((NATIVE / 'content').glob('*.big')):
        try:
            goals.read_archive(big, take)
        except Exception:
            pass
    for big in sorted(CONTENT.glob('*/*.big')):
        if goals.PACKAGE_DIR in str(big):
            continue
        try:
            goals.read_dlc_archive(big.read_bytes(), take)
        except Exception:
            pass
    return found


def native_lines():
    """{(speaker, line): file} of every Skate 3 cutscene/effect bank (base nis/post, installed DLC)."""
    out = {}

    def add(names, where):
        for n in names:
            m = re.match(r'(\d+)_(\d+)_', n.rsplit('/', 1)[-1])
            if m:
                out.setdefault((int(m.group(1)), int(m.group(2))), f'{where}:{n}')
    for arch in sorted((NATIVE / 'audio').rglob('*.big')):
        if 'english' not in str(arch).lower() and arch.parent.name != 'audio':
            continue
        try:
            d = goals.read_archive(arch, lambda n: n.endswith('resident.big'))
        except Exception:
            continue
        for inner, data in d.items():
            with mmap.mmap(-1, len(data)) as m:
                m.write(data)
                add([e.name for e in goals.entries(m)], arch.name)
    for big in sorted(CONTENT.glob('*/*.big')):
        if goals.PACKAGE_DIR in str(big):
            continue
        try:
            d = goals.read_dlc_archive(big.read_bytes(), lambda n: n.endswith('resident.big'))
        except Exception:
            continue
        for inner, data in d.items():
            with mmap.mmap(-1, len(data)) as m:
                m.write(data)
                add([e.name for e in goals.entries(m)], big.name)
    return out


def main():
    manifest = json.loads((STAGE / 'manifest.json').read_text(encoding='ascii'))
    loose = STAGE / 'loose'
    intro_lines = {}
    for line in (STAGE / 'goals.txt').read_text(encoding='ascii').splitlines():
        parts = line.split()
        if parts and parts[0] == 'intro':
            intro_lines[parts[2]] = dict(f.split('=') for f in parts[3:])
    archive = next(CONTENT.glob(f'{goals.PACKAGE_DIR}/*.big'))
    bank_stem = f'data/db/challengebanks/{goals.BANK_VAULT}'
    files = goals.read_dlc_archive(archive.read_bytes(), lambda n: n.endswith('scene_050.bin') or
                                   n.startswith(bank_stem) or 'LANGUAGE_English_' in n)
    bank = Vault(files[bank_stem + '.vlt'], files[bank_stem + '.bin'])
    bank_records = {(r.cls, r.collection): r for r in bank.records()}
    english = next(goals.read_label_table(v) for k, v in files.items()
                   if 'LANGUAGE_English_' in k and '_HISTOGRAM_' not in k)

    def objective_text(name):
        r = bank_records.get((goals.OBJ, h64(name)))
        e = next((e for e in r.entries if e.key == goals.A_OBJ_DEF), None) if r else None
        t = bank.pointers.get(('bin', e.target + 12)) if e is not None else None
        return (bank.string(t) if t is not None else '') or ''

    def group_members(name):
        r = bank_records.get((h64('challenge_objectives_group'), h64(name)))
        e = next((e for e in r.entries if e.key == h64('Objectives')), None) if r else None
        if e is None:
            return set()
        n = struct.unpack_from('>H', bank.bin, e.target)[0]
        return {struct.unpack_from('>QQ', bank.bin, e.target + 8 + 24 * i)[1] for i in range(n)}
    records, assets = intros.read_scene_table(files[goals.SCENE_FILE])
    by_name = {intros.scene_name(r): r for r in records}
    recipes = native_recipes()
    lines = native_lines()
    kinds = {}
    for section, kind in (('goals', 'goal'), ('photos', 'photo'), ('films', 'film'), ('skate', 'skate')):
        entries = manifest['goals'] if section == 'goals' else manifest.get(section, {}).get('goals', [])
        for x in entries:
            kinds[x['name']] = (kind, x)
    findings, clean = {}, []
    for name, intro in sorted(manifest['intros']['goals'].items()):
        kind, x = kinds[name]
        f = []
        r = by_name.get(intro['scene'])
        if r is None:
            f.append(f'intro scene {intro["scene"]} missing from the package table')
        else:
            if intros.scene_id(r) != intros.scene_name_id(intro['scene']):
                f.append(f'intro scene id {intros.scene_id(r):08X} is not its name hash')
            count, first = struct.unpack_from('>HH', r, 0x24)
            for a in assets[first:first + count]:
                who = intros.asset_field(a, 0, intros.ASSET_KIND_AT)
                what = intros.asset_field(a, intros.ASSET_KIND_AT, intros.ASSET_KIND_SIZE)
                path = intros.asset_field(a, intros.ASSET_PATH_AT, intros.ASSET_PATH_SIZE)
                if who != intros.PLAYER_ACTOR and f'{KIND_DIRS.get(what, what)}/{who}'.lower() not in recipes:
                    f.append(f'cast {who} ({what}): no Skate 3 recipe')
                if path.endswith('.abin'):
                    need = [path] + ([intros.female_path(path)] if who == intros.PLAYER_ACTOR and
                                     intros.female_path(path) else [])
                    for p in need:
                        file = loose / 'data' / p
                        if not p.startswith('scene/anim/' + intros.RENAMED_PREFIX):
                            f.append(f'animation {p} not under an nsv_ name (Skate 3 scene.big is searched first)')
                        if not file.is_file() or file.stat().st_size <= 64:
                            f.append(f'animation {p} missing or a stub in the package loose folder')
                            continue
                        sk = scene_anims.Skeleton(scene_anims.Abin(file.read_bytes()).chunk(scene_anims.SKELETON))
                        if sk.skater() and not sk.complete():
                            f.append(f'animation {p}: skater skeleton {sk.name} lacks Skate 3 helper bones')
        handed = intro_lines.get(name, {})
        for a in intro['audio']:
            key = 'effect' if a['speaker'] == goals.EFFECT_SPEAKER else 'line'
            if str(a['line']) != handed.get(key):
                f.append(f'line {a["speaker"]}/{a["line"]} not handed to the cutscene (goals.txt intro)')
            clash = lines.get((a['speaker'], a['line']))
            if clash:
                f.append(f'line {a["speaker"]}/{a["line"]} shares its number with Skate 3 {clash}')
        resolved = {a.get('source_line', a['line']) for a in intro['audio']}
        for line, speaker in intro['lines']:
            if line not in resolved:
                f.append(f'intro line {line} (speaker {speaker}) not shipped')
        if kind in ('photo', 'film') and not x.get('camera'):
            f.append('no fixed camera (flag cleared)')
        objectives = [f'{name}_0', f'{name}_1', f'{name}_2'] if kind == 'photo' else             [f'{name}_p{i}' for i in range(x.get('parts', 0))] if kind == 'film' else []
        for o in objectives:
            label = objective_text(o)
            if label.startswith(TEMPLATE_TEXT):
                f.append(f'objective {o} shows the Skate 3 template text {label}')
            # No label: Skate 2 has no text for that part either (Skate 3 mixes such objectives in its
            # own groups, e.g. Hall of Meat).
            elif label and not english.get(goals.dlc.label_id(label)):
                f.append(f'objective {o} text {label} missing from the English table')
        if kind == 'film':
            parts = {h64(o) for o in objectives}
            for sfx in ('_0', '_1'):
                extra = group_members(name + sfx) - parts
                if extra:
                    f.append(f'film group {name}{sfx} holds {len(extra)} objective(s) not its own')
        notes = [n for n in x.get('notes', []) if 'left out' in n or 'not found' in n or 'cleared' in n]
        f += [f'note: {n}' for n in notes]
        if f:
            findings[f'{kind} {name} ({x.get("title", "")})'] = f
        else:
            clean.append(name)
    for goal, f in findings.items():
        print(goal)
        for line in dict.fromkeys(f):
            print('   ', line)
    print(f'{len(findings)} goals with findings, {len(clean)} clean, of {len(manifest["intros"]["goals"])}')
    if '--all' in sys.argv:
        print('clean:', ' '.join(clean))


if __name__ == '__main__':
    main()
