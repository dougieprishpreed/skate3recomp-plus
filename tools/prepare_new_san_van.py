"""Build the New San Van mod (all of it, or selected components) from installer scratch and
publish with rollback.

The host installer extracts both games with its shared XDVDFS reader and DLC
with the runtime's STFS reader. A full preparation never reads an existing mod.
A component update (--components) builds only the requested components and the
ones derived from them (tools/nsv_components.py); inputs from components that
are not being rebuilt are read from the installed copy, and only the rebuilt
components are published.

Since v0.3.0 the installation keeps the original Skate 2 files the builders read
(tools/skate2_source_backup.py); a later update passes --source-backup (and the
saved DLC folder as --dlc-source) instead of asking for the disc.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from prepare_skate2_world import prepare
from skate2_navigation import prepare_navigation
from extract_world_loose import extract
from build_skate2_sky_water import build as sky_water
import nsv_components
import skate2_source_backup as saved

HERE = Path(__file__).resolve().parent
CONTENT = Path(nsv_components.CONTENT)
MANIFEST = 'install-manifest.json'
# The components' folders and files under mods/skate2 (a full install publishes all of them).
FOLDERS = tuple(o for c in nsv_components.COMPONENTS for o in c.outputs
                if not o.startswith('CONTENT/') and '.' not in o)
FILES = tuple(o for c in nsv_components.COMPONENTS for o in c.outputs
              if not o.startswith('CONTENT/') and '.' in o)
# The saved Skate 2 copy: published when this run (re)made it, never listed in the install manifest.
SAVED = (saved.FOLDER, saved.DLC_FOLDER)


def run(name, *args):
    print(f'Preparing {name}', flush=True)
    # Honor the host's read-only/signed resources policy in preparation children.
    bytecode = ['-B'] if sys.dont_write_bytecode else []
    subprocess.run([sys.executable, *bytecode, '-E', '-s', str(HERE / (name + '.py')),
                    *map(str, args)], check=True)


def publish_pairs(stage: Path, root: Path, content_root: Path, components):
    """(staged, installed) pairs for a full install (every component's outputs and every staged content
    package, the retail Skate 3 DLC included) or for the given components."""
    full = components is None
    pairs = []
    for cid in nsv_components.ORDER if full else components:
        for out in nsv_components.BY_ID[cid].outputs:
            if full and out.startswith('CONTENT/'):
                continue
            pairs.append((nsv_components.resolve(out, stage / 'mods/skate2', stage / CONTENT),
                          nsv_components.resolve(out, root / 'mods/skate2', content_root / CONTENT)))
    if full:
        for branch in ('00000002', 'Headers/00000002'):
            pairs.extend((p, content_root / CONTENT / branch / p.name)
                         for p in sorted((stage / CONTENT / branch).iterdir()))
    pairs.extend((stage / 'mods/skate2' / n, root / 'mods/skate2' / n)
                 for n in SAVED if (stage / 'mods/skate2' / n).exists())
    pairs.append((stage / 'mods/skate2' / MANIFEST, root / 'mods/skate2' / MANIFEST))
    return pairs


def publish(stage: Path, root: Path, content_root: Path, components=None):
    """Journal before every rename; recover a power loss before starting again."""
    journal = root / 'install-state/nsv-transaction.json'
    if journal.exists():
        raise ValueError('An unfinished publication must be recovered first')
    backup_name = 'nsv-' + uuid.uuid4().hex
    backup_dirs = set()
    pairs = publish_pairs(stage, root, content_root, components)
    # Completion record is always installed last.
    pairs.sort(key=lambda p: p[0].name == MANIFEST)
    operations = []
    journal.parent.mkdir(parents=True, exist_ok=True)

    def save():
        tmp = journal.with_suffix('.tmp')
        with tmp.open('w', encoding='utf-8') as f:
            json.dump(operations, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(journal)

    try:
        for number, (src, dest) in enumerate(pairs):
            if not src.exists():
                raise ValueError(f'Preparation did not produce {src.name}')
            dest.parent.mkdir(parents=True, exist_ok=True)
            # Keep each backup on its destination volume, including custom
            # user content roots. Backup renames must remain atomic.
            owner = root if dest.is_relative_to(root / 'mods/skate2') else content_root
            backup = owner / 'install-backups' / backup_name
            old = backup / str(number)
            backup_dirs.add(backup)
            op = dict(source=str(src), destination=str(dest), backup=str(old),
                      had_old=dest.exists())
            operations.append(op)
            save()
            if op['had_old']:
                old.parent.mkdir(parents=True, exist_ok=True)
                dest.rename(old)
            shutil.move(str(src), str(dest))
    except BaseException:
        recover(root, content_root)
        raise
    journal.unlink()
    for backup in backup_dirs:
        if backup.exists():
            (backup / 'manifest.json').write_text(json.dumps(operations, indent=2), encoding='utf-8')


def recover(root: Path, content_root: Path):
    journal = root / 'install-state/nsv-transaction.json'
    if not journal.exists():
        return
    ops = json.loads(journal.read_text(encoding='utf-8'))
    # Never use an on-disk journal to operate outside the installation.
    for op in ops:
        dest, backup = Path(op['destination']).resolve(), Path(op['backup']).resolve()
        if not (dest.is_relative_to(root / 'mods/skate2') or
                dest.is_relative_to(content_root / CONTENT)):
            raise ValueError('Unsafe transaction destination')
        if not (backup.is_relative_to(root / 'install-backups') or
                backup.is_relative_to(content_root / 'install-backups')):
            raise ValueError('Unsafe transaction backup')
    for op in reversed(ops):
        dest, backup = Path(op['destination']), Path(op['backup'])
        if backup.exists() or not op['had_old']:
            if dest.is_dir():
                shutil.rmtree(dest)
            else:
                dest.unlink(missing_ok=True)
        if backup.exists():
            backup.rename(dest)
    journal.unlink()


def staged_files(stage: Path, components):
    """sha256/size of every staged file this run will publish (manifest keys are stage-relative)."""
    if components is None:
        roots = [stage / 'mods/skate2', stage / CONTENT]
    else:
        roots = [nsv_components.resolve(out, stage / 'mods/skate2', stage / CONTENT)
                 for cid in components for out in nsv_components.BY_ID[cid].outputs]
    files = {}
    skip = tuple((stage / 'mods/skate2' / n).as_posix() + '/' for n in SAVED)
    for top in roots:
        for p in ([top] if top.is_file() else sorted(top.rglob('*'))):
            if p.is_file() and p.name != MANIFEST and not p.as_posix().startswith(skip):
                with p.open('rb') as f:
                    digest = hashlib.file_digest(f, 'sha256').hexdigest()
                files[p.relative_to(stage).as_posix()] = dict(bytes=p.stat().st_size, sha256=digest)
    return files


def owned(key: str, components) -> bool:
    """Is manifest entry `key` (stage-relative) one of the given components' outputs?"""
    for cid in components:
        for out in nsv_components.BY_ID[cid].outputs:
            prefix = (CONTENT.as_posix() + '/' + out[len('CONTENT/'):] if out.startswith('CONTENT/')
                      else 'mods/skate2/' + out)
            if key == prefix or key.startswith(prefix + '/'):
                return True
    return False


def write_manifest(stage: Path, root: Path, components):
    files = staged_files(stage, components)
    installed = root / 'mods/skate2' / MANIFEST
    if components is not None and installed.is_file():
        previous = json.loads(installed.read_text(encoding='utf-8')).get('files', {})
        files = {**{k: v for k, v in previous.items() if not owned(k, components)}, **files}
    versions = {c.id: list(c.markers) for c in nsv_components.COMPONENTS}
    manifest = dict(version=2, components=versions, files=dict(sorted(files.items())))
    path = stage / 'mods/skate2' / MANIFEST
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source', type=Path, help='extracted Skate 2 data directory')
    ap.add_argument('--native-data', type=Path, required=True)
    ap.add_argument('--dlc-source', type=Path, help='extracted Skate 2 DLC (or the saved copy\'s dlc folder)')
    ap.add_argument('--source-backup', type=Path,
                    help='the saved Skate 2 copy (mods/skate2/skate2-source-v1), restored instead of --source')
    ap.add_argument('--stage', type=Path, required=True,
                    help='scratch root already containing extracted Skate 3 DLC and headers')
    ap.add_argument('--root', type=Path, required=True)
    ap.add_argument('--content-root', type=Path, required=True)
    ap.add_argument('--ffmpeg', type=Path)
    ap.add_argument('--nav-baker', type=Path, default=HERE / 'nsv_nav_bake.exe')
    ap.add_argument('--components', default='all',
                    help='comma-separated component ids to update (tools/nsv_components.py), or all')
    args = ap.parse_args()
    root, stage, content_root = args.root.resolve(), args.stage.resolve(), args.content_root.resolve()
    if stage == root or stage.is_relative_to(root / 'mods'):
        raise ValueError('Preparation requires a separate scratch stage')
    selected = nsv_components.parse(args.components)
    full = args.components.strip() in ('', 'all')
    need = nsv_components.needs(selected)
    if args.source_backup is not None and args.source is not None:
        raise ValueError('--source and --source-backup are exclusive')
    if need['skate2'] and args.source is None and args.source_backup is None:
        raise ValueError('These updates need the Skate 2 game files')
    if need['skate2_dlc'] and args.dlc_source is None:
        raise ValueError('These updates need the Skate 2 DLC')
    if 'jumbotron' in selected and args.ffmpeg is None:
        raise ValueError('The jumbotron clip needs the bundled media tool')
    recover(root, content_root)
    if not full:
        print('Updating New San Van: ' + ', '.join(selected), flush=True)
    mods = stage / 'mods/skate2'
    installed = root / 'mods/skate2'
    from_saved = args.source_backup is not None
    if from_saved and need['skate2']:
        args.source = saved.restore(args.source_backup, installed / saved.CITY,
                                    stage.parent / 'skate2-restored' / 'data')
    saved_dlc = installed / saved.DLC_FOLDER / 'dlc'
    dlc_from_saved = (args.dlc_source is not None and
                      args.dlc_source.resolve() == saved_dlc.resolve())
    if dlc_from_saved and need['skate2_dlc']:
        saved.verify_dlc(installed / saved.DLC_FOLDER)
    # Retail content packages (Skate 3 DLC: scene files, marquee recipes): staged by a full install,
    # installed otherwise.
    content_in = stage if full else content_root
    # Inputs a selected component reads from another component: the rebuilt
    # copy in the stage, or the installed one.
    def input_of(cid, path):
        return (mods if cid in selected else installed) / path
    if 'city' in selected:
        prepare(args.source, stage)
    if 'sky' in selected:
        sky_water(args.source / 'big/miscboot.big', mods / 'sky-water-v1')
    ocean = input_of('sky', 'sky-water-v1/S2_DIST_Water.rx2')
    if 'city' in selected:
        print('Preparing pedestrian navigation from city collision...', flush=True)
        prepare_navigation(mods / 'world-support-gvr-v1', args.native_data,
                           args.nav_baker, stage / 'navigation-scratch', ocean)
    if 'skyline' in selected:
        extract(args.source / 'content/worldproxy.big', mods / 'proxy-v1')
    if 'dlc_maps' in selected:
        run('build_skate2_dlc_maps', '--source', args.dlc_source, '--root', stage,
            '--native-data', args.native_data, '--nav-baker', args.nav_baker,
            '--skate2-source', args.source, '--ocean-model', ocean)
    if 'training_facility' in selected:
        run('build_skate2_training_facility', '--source', args.source, '--root', stage)
    if 'audio' in selected:
        run('build_skate2_audio', '--skate2', args.source, '--native-data', args.native_data,
            '--dlc-source', args.dlc_source, '--root', stage)
    if 'livingworld' in selected:
        run('build_skate2_livingworld', '--source', args.source, '--native-data', args.native_data,
            '--root', stage, '--bam-stream', input_of('city', 'world-support-gvr-v1'))
    if 'jumbotron' in selected:
        run('build_jumbotron_video', '--movies', args.source / 'movies', '--root', stage,
            '--ffmpeg', args.ffmpeg)
    if 'menu' in selected:
        run('build_nsv_dlc', '--root', stage,
            '--audio-root', stage if 'audio' in selected else root,
            '--livingworld-root', stage if 'livingworld' in selected else root,
            '--native-data', args.native_data, '--content-root', content_in)
    if 'ped_anims' in selected:
        run('build_skate2_ped_anims', args.source / 'big/anim.big', args.native_data / 'big/miscload.big',
            mods / 'ped-anims-v1')
    if 'guard_patrols' in selected:
        run('build_skate2_guard_patrols', '--root', stage, '--source', args.source,
            '--native-data', args.native_data,
            '--ped-anims-root', stage if 'ped_anims' in selected else root)
    if 'area_looks' in selected:
        run('build_skate2_area_looks', '--root', stage, '--source', args.source,
            '--city-root', stage if 'city' in selected else root)
    if 'goals' in selected:
        run('build_skate2_goals', '--root', stage, '--source', args.source,
            '--native-data', args.native_data, '--dlc-source', args.dlc_source,
            '--content-root', content_in,
            '--city-root', stage if 'city' in selected else root,
            '--livingworld-root', stage if 'livingworld' in selected else root)
    for cid in selected:
        missing = nsv_components.missing_markers(nsv_components.BY_ID[cid], mods, stage / CONTENT)
        if missing:
            raise ValueError(f'{cid} preparation did not complete: ' + ', '.join(missing))
    # The saved Skate 2 copy: made from the original files, and remade whenever the city is rebuilt
    # (worldbam.big is saved as the city's own files plus the entries the city build changes).
    if need['skate2'] and (not from_saved or 'city' in selected):
        city = (mods if 'city' in selected else installed) / saved.CITY
        saved.create(args.source, city, mods / saved.FOLDER)
    if need['skate2_dlc'] and args.dlc_source is not None and not dlc_from_saved:
        saved.create_dlc(args.dlc_source, mods / saved.DLC_FOLDER)
    write_manifest(stage, root, None if full else selected)
    publish(stage, root, content_root, None if full else selected)
    print('New San Van update complete.' if not full else 'New San Van installation complete.',
          flush=True)


if __name__ == '__main__':
    main()
