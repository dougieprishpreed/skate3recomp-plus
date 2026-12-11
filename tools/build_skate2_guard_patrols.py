"""Give New San Van's security guards Skate 2's patrols (no-skate zones, Hit And Bounce's guards).

Skate 2's zone guards walk their zone's patrol waypoints and keep to the zone: its pedestrian AI graph
has the states Patrol (aigraph/pedestrian_patrol.xml), PatrolZoneBoundary (patrolzoneowner_boundary.xml:
approach the skater, then ReturnToPatrolZone) and two chase endings that send a guard back to its zone
(pedestrian_returntopatrolzone(auto)endchase.xml), entered from Wander when IsPatrolling. Skate 3 removed
those files and transitions from data/state/livingworldentities/pedestrian (miscload.big) but kept every
behaviour and condition they use (Patrol, IsPatrolling, ReturnToPatrolZone, PatrolZoneOwnerIsInOwnZone,
ApproachZonePointOfInterest, SetPatrolZoneMaintainInterestTimerOnBegin, ... are registered names in the
executable). Only patrolling guards and zone owners enter them; Skate 2 ran the same states in the graph
every pedestrian used.

The game loads its stategraphs once at boot from miscload.big, by fixed path, in compiled form
(tools/stategraph.py; Skate 3's own Pedestrian.stategraph reproduces byte for byte). The output is the
Skate 2 ped animation copy of miscload.big (tools/build_skate2_ped_anims.py) with
Pedestrian.stategraph replaced by Skate 3's graph plus Skate 2's patrol pieces. Everything else in the
graph stays Skate 3's. src/skate3_world_loading.cpp routes it instead of the ped animation copy while
skate3_skate2_guard_patrols is on.

Usage: python tools/build_skate2_guard_patrols.py [--root out/build/relwithdebinfo] [--source "../Skate 2/data"]
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_skate2_goals as G  # noqa: E402
import build_skate2_ped_anims as ped_anims  # noqa: E402
import stategraph as S  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PED = 'data/state/livingworldentities/pedestrian/'
ENTRY = PED + 'Pedestrian.stategraph'
MARKER = 'GUARD_PATROLS_COMPLETE_V1'
SKATE2_FILES = ('aigraph/patrolzoneowner_boundary.xml', 'aigraph/pedestrian_patrol.xml',
                'aigraph/pedestrian_returntopatrolzoneendchase.xml',
                'aigraph/pedestrian_returntopatrolzoneautoendchase.xml')


def include(name):
    return f'<include filename="{name}"/>'


def insert_after(text, anchor, addition, label):
    if text.count(anchor) != 1:
        raise ValueError(f'{label}: anchor {anchor!r} found {text.count(anchor)} times')
    return text.replace(anchor, anchor + '\n    ' + addition)


def merged_sources(s3, s2):
    """{path: XML text}: Skate 3's sources with Skate 2's patrol pieces added."""
    src = {n: d.decode('latin1') for n, d in s3.items() if n.endswith('.xml')}
    for n in SKATE2_FILES:
        if PED + n in src:
            raise ValueError(f'Skate 3 already has {n}')
        src[PED + n] = s2[PED + n].decode('latin1')
    top = PED + 'Pedestrian.xml'
    src[top] = insert_after(src[top], include('aigraph/pedestrian_colliding.xml'),
                            include('aigraph/patrolzoneowner_boundary.xml'), 'Pedestrian.xml')
    src[top] = insert_after(src[top], include('aigraph/pedestrian_plugin.xml'),
                            include('aigraph/pedestrian_patrol.xml'), 'Pedestrian.xml')
    for name, after, added in (
            ('aigraph/pedestrian_endchase.xml', 'aigraph/pedestrian_aggressivecaptureendchase.xml',
             'aigraph/pedestrian_returntopatrolzoneendchase.xml'),
            ('aigraph/pedestrian_autoendchase.xml', 'aigraph/pedestrian_aggressivecaptureautoendchase.xml',
             'aigraph/pedestrian_returntopatrolzoneautoendchase.xml')):
        src[PED + name] = insert_after(src[PED + name], include(after), include(added), name)
    # Wander -> Patrol while patrolling: Skate 2's transition, first in its Wander state.
    s2_wander = s2[PED + 'aigraph/pedestrian_wander.xml'].decode('latin1')
    m = re.search(r'[ \t]*<transition target="Patrol">.*?</transition>', s2_wander, re.S)
    if m is None:
        raise ValueError("Skate 2's Wander has no Patrol transition")
    wander = src[PED + 'aigraph/pedestrian_wander.xml']
    first = wander.find('<transition ')
    if first < 0:
        raise ValueError("Skate 3's Wander has no transitions")
    line = wander.rfind('\n', 0, first) + 1
    src[PED + 'aigraph/pedestrian_wander.xml'] = wander[:line] + m.group(0).strip('\n') + '\n\n' + wander[line:]
    # Alert -> PatrolZoneBoundary: Skate 2's DoAlert leaves for the zone boundary state when the skater it
    # is alerted to, or the guard itself, leaves the zone (and its buffer); Skate 3 dropped the transition.
    s2_alert = s2[PED + 'aigraph/pedestrian_alert.xml'].decode('latin1')
    m = re.search(r'[ \t]*<transition target="PatrolZoneBoundary">.*?</transition>', s2_alert, re.S)
    if m is None:
        raise ValueError("Skate 2's Alert has no PatrolZoneBoundary transition")
    alert = src[PED + 'aigraph/pedestrian_alert.xml']
    anchor = '<behaviour name="AlertToWantTarget" want="alertto"/>'
    if alert.count(anchor) != 1 or 'PatrolZoneBoundary' in alert:
        raise ValueError("Skate 3's Alert changed: expected one AlertToWantTarget and no zone transition")
    at = alert.rfind('\n', 0, alert.find(anchor)) + 1
    block = m.group(0).strip('\r\n').replace('\r\n', '\n').replace('\n', '\r\n' if '\r\n' in alert else '\n')
    eol = '\r\n' if '\r\n' in alert else '\n'
    src[PED + 'aigraph/pedestrian_alert.xml'] = alert[:at] + block + eol + eol + alert[at:]
    return src


def check(tree):
    """Every transition names a state of the graph; the patrol states are in."""
    states = {e.get('name') for e in tree.iter('state')}
    # Targets may name a nested state as Parent.Child (Skate 3's own NonInterruptibleChase.PedestrianTakeDownChasee).
    missing = sorted(t for t in {t.get('target') for t in tree.iter('transition')} if t.split('.')[-1] not in states)
    if missing:
        raise ValueError(f'transitions to unknown states: {missing}')
    for name in ('Patrol', 'PatrolZoneBoundary', 'ReturnToPatrolZone'):
        if name not in states:
            raise ValueError(f'merged graph lacks state {name}')
    return len(states)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--root', type=Path, default=Path(os.environ.get('SKATE3_DEV_ROOT') or REPO / 'out' / 'build' / 'relwithdebinfo'))
    ap.add_argument('--source', type=Path, default=REPO.parent / 'Skate 2' / 'data')
    # Skate 3's data folder (default <root>/game/data) and the installation holding the prepared
    # mods/skate2/ped-anims-v1 (default --root): the installer passes both.
    ap.add_argument('--native-data', type=Path)
    ap.add_argument('--ped-anims-root', type=Path)
    args = ap.parse_args()
    native = (args.native_data or args.root / 'game' / 'data') / 'big' / 'miscload.big'
    anims = (args.ped_anims_root or args.root) / 'mods' / 'skate2' / 'ped-anims-v1' / 'miscload.big'
    if not anims.is_file():
        raise SystemExit(f'{anims} missing: run tools/build_skate2_ped_anims.py first')
    s3 = G.read_archive(native, lambda n: n.startswith(PED))
    s2 = G.read_archive(args.source / 'big' / 'miscload.big', lambda n: n.startswith(PED))
    read3 = lambda n: s3[n].decode('latin1')
    if S.compile_tree(S.expand(read3(PED + 'Pedestrian.xml'), read3, PED)) != s3[ENTRY]:
        raise SystemExit("Skate 3's Pedestrian.stategraph no longer compiles from its XML")
    src = merged_sources(s3, s2)
    tree = S.expand(src[PED + 'Pedestrian.xml'], lambda n: src[n], PED)
    states = check(tree)
    graph = S.compile_tree(tree)
    if S.compile_tree(S.parse(graph)) != graph:
        raise SystemExit('merged stategraph does not round-trip')
    out = ped_anims.patched(anims.read_bytes(), graph, ENTRY)
    folder = args.root / 'mods' / 'skate2' / 'guard-patrols-v1'
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    (folder / 'miscload.big').write_bytes(out)
    (folder / MARKER).write_text(
        f'{MARKER}\nsize {len(out)}\nnative {native.stat().st_size}\n'
        f'graph {len(graph)} {hashlib.sha256(graph).hexdigest()}\n', encoding='ascii')
    print(f'{folder / "miscload.big"}: {len(out)} bytes; Pedestrian.stategraph {len(s3[ENTRY])} -> '
          f'{len(graph)} bytes, {states} states (Skate 2 patrol, zone boundary, return-to-zone chase ends)')


if __name__ == '__main__':
    main()
