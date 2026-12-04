#!/usr/bin/env python3
"""src/skate3_select_peds.cpp (the character select's Pedestrians section) holds copies of recompiled functions
with exactly one line changed each: the five loops over the spawnable skater manager's slots run 0..6 instead of
0..5 (LOOPS), and sub_82559560 (Other's enumerate) takes the group key from its argument. Fails when a generated
function changes (a new codegen), a copy drifts, or another generated function loops over the manager's slots
(round 383b: one missed loop, sub_825B8FE8, left the Pedestrians rows' text unset and crashed the select screen).
Also checks the source's constants against tools/build_nsv_dlc.py. Usage: python tools/test_select_peds.py
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'tools'))
import build_nsv_dlc as dlc  # noqa: E402
from vlt64 import h64  # noqa: E402

# (generated file, function, loop register): the manager's slot loops (compare with 6 -> 7).
LOOPS = [('skate3_recomp.24.cpp', 'sub_8264E2F8', 30), ('skate3_recomp.24.cpp', 'sub_8264E498', 29),
         ('skate3_recomp.19.cpp', 'sub_825B8FE8', 14), ('skate3_recomp.19.cpp', 'sub_825C3E20', 19),
         ('skate3_recomp.24.cpp', 'sub_82654F10', 29)]
COPIES = [(f, n, f'\tctx.cr6.compare<int32_t>(ctx.r{r}.s32, 6, ctx.xer);',
           f'\tctx.cr6.compare<int32_t>(ctx.r{r}.s32, 7, ctx.xer);') for f, n, r in LOOPS] + [
    ('skate3_recomp.16.cpp', 'sub_82559560',
     '\tctx.r4.u64 = (__builtin_rotateleft64(ctx.r7.u64, 32) & 0xFFFFFFFF00000000) | (ctx.r4.u64 & 0xFFFFFFFF);',
     '\tctx.r4.u64 = group;'),
]
FUNC = re.compile(r'DEFINE_REX_FUNC\((sub_[0-9A-F]+)\) \{(.*?)\n\}', re.S)


def manager_slot_loops():
    """Generated functions that load the manager ([[root]+220]+552) and compare a register with 6."""
    found = set()
    for path in sorted((REPO / 'generated').glob('skate3_recomp.*.cpp')):
        text = path.read_text(encoding='utf-8')
        if '552(r' not in text:
            continue
        for m in FUNC.finditer(text):
            b = m.group(2)
            if re.search(r'// lwz r\d+,552\(r\d+\)', b) and re.search(r'// lwz r\d+,220\(r\d+\)', b) and \
                    re.search(r'// cmpl?wi cr6,r\d+,6\n', b):
                found.add(m.group(1))
    return found


def main():
    src = (REPO / 'src' / 'skate3_select_peds.cpp').read_text(encoding='utf-8')
    failures = []
    for file, name, old, new in COPIES:
        gen = (REPO / 'generated' / file).read_text(encoding='utf-8')
        start = gen.index(f'DEFINE_REX_FUNC({name}) {{')
        end = gen.index('\nDEFINE_REX_FUNC(', start + 10)
        original = gen[start:end].rstrip().splitlines()[1:]
        a = src.index(f'// BEGIN copy of generated {name}\n')
        b = src.index(f'// END copy of generated {name}')
        copy = src[a:b].rstrip().splitlines()[2:]
        if len(copy) != len(original):
            failures.append(f'{name}: copy has {len(copy)} lines, generated {len(original)}')
            continue
        diff = [(i, o, c) for i, (o, c) in enumerate(zip(original, copy)) if o != c]
        if len(diff) != 1 or diff[0][1] != old or not diff[0][2].startswith(new):
            failures += [f'{name} line {i}: generated {o!r} copy {c!r}' for i, o, c in diff[:4]]
            failures.append(f'{name}: {len(diff)} differing lines (expected exactly one)')
        if f'extern "C" REX_FUNC({name})' not in src:
            failures.append(f'{name}: copied but not hooked')
    loops = manager_slot_loops()
    if loops != {n for _, n, _ in LOOPS}:
        failures.append(f'manager slot loops in generated/: {sorted(loops)}; copied: {sorted(n for _, n, _ in LOOPS)}')
    group = re.search(r'kPedGroup = 0x([0-9A-F]+)ull;', src)
    label = re.search(r'kPedLabel\[\] = "([A-Z_]+)";', src)
    if not group or int(group[1], 16) != h64(dlc.PED_GROUP):
        failures.append(f'kPedGroup does not match h64({dlc.PED_GROUP!r}) = {h64(dlc.PED_GROUP):016X}')
    if not label or label[1] != dlc.PED_SECTION_LABEL:
        failures.append(f'kPedLabel does not match {dlc.PED_SECTION_LABEL}')
    if h64('default') != dlc.SKATER_ROOT:
        failures.append('SKATER_ROOT is not h64("default")')
    for f in failures:
        print('FAIL:', f)
    if failures:
        return 1
    print(f'select peds copies ok: {len(COPIES)} functions, one line each ({len(LOOPS)} slot loops, no other in '
          f'generated/); group {dlc.PED_GROUP}, label {dlc.PED_SECTION_LABEL}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
