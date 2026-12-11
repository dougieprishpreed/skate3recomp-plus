"""Loaded (through PYTHONPATH) by every Python process that tools/dev_stage.py runs against a shadow root.

The shadow is a tree of symlinks to the live dev run folder. Before anything writes to a shadow file (open for
writing, truncate, chmod, utime), the link is swapped for a private file (an empty one when the write truncates,
a copy otherwise), so the live file is never written through it. Any write, rename, removal or mkdir aimed at the
live run folder itself is refused: a staged run may only change the shadow.
"""
import os
import sys
import threading

_SHADOW = os.environ.get('SKATE3_SHADOW_ROOT')
_LIVE = os.environ.get('SKATE3_LIVE_ROOT')

if _SHADOW and _LIVE:
    import shutil

    _S = os.path.normcase(os.path.abspath(_SHADOW)) + os.sep
    _R = os.path.normcase(os.path.abspath(_LIVE)) + os.sep
    _busy = threading.local()
    _WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC

    def _path(p):
        if p is None or isinstance(p, int):
            return None
        try:
            return os.path.normcase(os.path.abspath(os.fsdecode(os.fspath(p))))
        except TypeError:
            return None

    def _under(p, root):
        return p is not None and (p + os.sep).startswith(root)

    def _detach(p, keep):
        if not os.path.islink(p):
            return
        if keep and os.path.isfile(p):
            tmp = p + '.devstage-copy'
            shutil.copyfile(p, tmp)
            os.replace(tmp, p)
        else:
            os.unlink(p)

    def _refuse(p, what):
        raise PermissionError(f'dev_stage shadow run: {what} in the live run folder refused: {p} '
                              f'(write under SKATE3_DEV_ROOT instead)')

    def _guard_write(p, keep, what):
        if _under(p, _S):
            _detach(p, keep)
        elif _under(p, _R) or _under(os.path.normcase(os.path.realpath(p)), _R):
            _refuse(p, what)

    def _hook(event, args):
        if getattr(_busy, 'on', False):
            return
        if event not in ('open', 'os.truncate', 'os.chmod', 'os.utime', 'shutil.copystat', 'shutil.copymode',
                         'os.remove', 'os.rmdir', 'os.mkdir', 'os.rename', 'os.link', 'os.symlink',
                         'shutil.rmtree'):
            return
        _busy.on = True
        try:
            if event == 'open':
                path, mode, flags = (tuple(args) + (None, None, None))[:3]
                p = _path(path)
                if p is None:
                    return
                if isinstance(mode, str):
                    if not any(c in mode for c in 'wax+'):
                        return
                    truncate = 'w' in mode
                else:
                    if not (flags or 0) & _WRITE_FLAGS:
                        return
                    truncate = bool(flags & os.O_TRUNC)
                _guard_write(p, not truncate, 'write')
            elif event in ('os.truncate', 'os.chmod', 'os.utime'):
                _guard_write(_path(args[0]), True, event)
            elif event in ('shutil.copystat', 'shutil.copymode'):
                _guard_write(_path(args[1]), True, event)
            else:
                names = args[:2] if event in ('os.rename', 'os.link', 'os.symlink') else args[:1]
                if event == 'os.symlink':
                    names = args[1:2]
                for a in names:
                    p = _path(a)
                    if _under(p, _R):
                        _refuse(p, event)
        finally:
            _busy.on = False

    sys.addaudithook(_hook)
