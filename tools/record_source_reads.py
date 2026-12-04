"""Run a builder and list the files it opens under a source folder (the Skate 2 backup's coverage check).

  python tools/record_source_reads.py OUT.txt SOURCE_DIR tools/build_x.py [builder args...]

Appends one source-relative path per opened file to OUT.txt (sorted, unique). Used to check that
nsv_components.SKATE2_BACKUP covers everything a builder reads from the original Skate 2 data.
"""
from __future__ import annotations

import os
from pathlib import Path
import runpy
import sys


def main():
    out, source, script, *args = sys.argv[1:]
    source = os.path.normcase(os.path.realpath(source))
    seen = set()

    def hook(event, payload):
        if event != 'open' or not payload or not isinstance(payload[0], (str, bytes, os.PathLike)):
            return
        try:
            path = os.path.normcase(os.path.realpath(os.fsdecode(payload[0])))
        except (TypeError, ValueError):
            return
        if path.startswith(source + os.sep):
            seen.add(Path(path[len(source) + 1:]).as_posix())

    sys.addaudithook(hook)
    sys.argv = [script, *args]
    sys.path.insert(0, str(Path(script).resolve().parent))
    try:
        runpy.run_path(script, run_name='__main__')
    finally:
        old = set(Path(out).read_text(encoding='utf-8').split()) if Path(out).is_file() else set()
        Path(out).write_text(''.join(p + '\n' for p in sorted(old | seen)), encoding='utf-8')


if __name__ == '__main__':
    main()
