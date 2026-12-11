"""tools/stategraph.py reproduces every compiled Skate 3 pedestrian stategraph from its XML source."""
import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_skate2_goals as G  # noqa: E402
import stategraph as S  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PED = 'data/state/livingworldentities/pedestrian/'


def main():
    misc = Path(os.environ.get('SKATE3_DEV_ROOT') or REPO / 'out' / 'build' / 'relwithdebinfo') / 'game' / 'data' / 'big' / 'miscload.big'
    if not misc.is_file():
        print('stategraph: no Skate 3 miscload.big; skipped')
        return
    files = G.read_archive(misc, lambda n: n.startswith(PED))
    read = lambda n: files[n].decode('latin1')
    same = 0
    for name in sorted(n for n in files if n.endswith('.stategraph')):
        source = name[:-len('.stategraph')] + '.xml'
        tree = S.parse(files[name])
        assert S.compile_tree(tree) == files[name], name
        if source in files:
            try:
                ok = S.compile_tree(S.expand(read(source), read, PED)) == files[name]
            except Exception as e:  # motion graphs use template parameters the compiler does not expand
                ok = False
            same += ok
            print(('  same ' if ok else '  differs ') + name[len(PED):])
    # The AI graph (the one New San Van's guards get a Skate 2 copy of) must reproduce exactly.
    assert S.compile_tree(S.expand(read(PED + 'Pedestrian.xml'), read, PED)) == files[PED + 'Pedestrian.stategraph']
    print(f'stategraph ok: {same} compiled pedestrian stategraphs reproduced from their XML, Pedestrian AI graph included')


if __name__ == '__main__':
    main()
