#!/usr/bin/env python3
"""src/skate3_face_draw_pass.cpp holds a copy of the recompiled sub_827BD258 (the face-animated characters' draw
pass) with exactly one line changed (r29 = the eight-entry face pose table instead of manager+10332). Fails when
the generated function changes (a new codegen) or the copy drifts. Usage: python tools/test_face_draw_pass.py
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def main():
    gen = (REPO / 'generated' / 'skate3_recomp.36.cpp').read_text(encoding='utf-8')
    start = gen.index('DEFINE_REX_FUNC(sub_827BD258) {')
    end = gen.index('\nDEFINE_REX_FUNC(', start + 10)
    original = gen[start + len('DEFINE_REX_FUNC(sub_827BD258) '):end].rstrip().splitlines()
    src = (REPO / 'src' / 'skate3_face_draw_pass.cpp').read_text(encoding='utf-8')
    a = src.index('// BEGIN copy of generated sub_827BD258')
    b = src.index('// END copy of generated sub_827BD258')
    copy = src[a:b].split('uint32_t pose_table) ', 1)[1].rstrip().splitlines()
    if len(copy) != len(original):
        print(f'FAIL: copy has {len(copy)} lines, generated {len(original)}')
        return 1
    diff = [(i, o, c) for i, (o, c) in enumerate(zip(original, copy)) if o != c]
    want = [(i, o, c) for i, o, c in diff if o == '\tctx.r29.s64 = ctx.r3.s64 + 10332;' and
            c.startswith('\tctx.r29.u64 = pose_table;')]
    if len(diff) != 1 or len(want) != 1:
        for i, o, c in diff[:5]:
            print(f'FAIL line {i}: generated {o!r} copy {c!r}')
        print(f'FAIL: {len(diff)} differing lines (expected exactly the r29 table line)')
        return 1
    print(f'face draw pass copy ok: {len(copy)} lines, only the pose table line differs')
    return 0


if __name__ == '__main__':
    sys.exit(main())
