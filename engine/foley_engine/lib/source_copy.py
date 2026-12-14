"""Reference source snapshot. Caller authorizes paths, checks all ancestor handles,
reserves disk, creates private project directory and journals staging/commit.
Not a hostile-filesystem sandbox or DB dedup implementation.
"""
import hashlib
import os
from pathlib import Path
import stat
import uuid
from .contracts import sha256_file
from .publication import publish_new, regular


def _identity(st):
    """Kanonische Datei-Identität (dev, ino, size, mtime_ns, birth/ctime).

    Windows-Hinweis (verifiziert auf CPython 3.12.15/Windows 11):
    ``os.fstat`` liefert ``st_ctime_ns`` als Änderungszeit, ``Path.lstat``
    dagegen als Erzeugungszeit. ``st_dev``, ``st_ino``, ``st_size`` und
    ``st_mtime_ns`` stimmen überein. Wir verwenden deshalb ``st_birthtime_ns``
    (unter Windows via ``os.fstat``/``lstat`` konsistent) und fallen auf
    ``st_ctime_ns`` nur dann zurück, wenn das Feld fehlt.
    """
    if not stat.S_ISREG(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400:
        raise ValueError('UNSAFE_SOURCE')
    birth = getattr(st, 'st_birthtime_ns', None)
    if birth is None and hasattr(st, 'st_birthtime'):
        birth = int(getattr(st, 'st_birthtime') * 1_000_000_000)
    ctime_ns = int(birth) if birth is not None else int(st.st_ctime_ns)
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, ctime_ns)


def _stamp(st):
    return _identity(st)


def copy_source(source, target, *, max_bytes, expected_sha=None, cancelled=lambda:False):
    """Stream copy + same-handle hash + re-read verification + no-replace publish.
    Caller must not assign Source-ID before result verification and DB commit.
    On published-file verification error, keep evidence for recovery/quarantine.
    """
    source, target = Path(source), Path(target)
    if type(max_bytes) is not int or max_bytes < 1:
        raise ValueError('BAD_LIMIT')
    if expected_sha is not None and (not isinstance(expected_sha,str) or len(expected_sha)!=64 or any(c not in '0123456789abcdef' for c in expected_sha)):
        raise ValueError('BAD_EXPECTED_HASH')
    before = _stamp(source.lstat())
    if before[2] == 0 or before[2] > max_bytes:
        raise ValueError('SOURCE_SIZE_LIMIT')
    parent = target.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or getattr(parent,'st_file_attributes',0)&0x400:
        raise ValueError('UNSAFE_TARGET_PARENT')
    # lexists also rejects a dangling symlink; final no-replace handles races.
    if os.path.lexists(target): raise FileExistsError(target)
    stage = target.with_name('.source-'+uuid.uuid4().hex+'.part')
    owned = False
    try:
        digest=hashlib.sha256(); count=0
        flags=os.O_RDONLY | getattr(os,'O_BINARY',0) | getattr(os,'O_NOFOLLOW',0)
        with os.fdopen(os.open(source,flags),'rb') as src:
            if _stamp(os.fstat(src.fileno())) != before: raise ValueError('SOURCE_CHANGED')
            with stage.open('xb') as out:
                owned=True
                while True:
                    if cancelled(): raise ValueError('SOURCE_CANCELLED')
                    block=src.read(1024*1024)
                    if not block: break
                    count+=len(block)
                    if count>before[2] or count>max_bytes: raise ValueError('SOURCE_CHANGED')
                    digest.update(block);out.write(block)
                out.flush();os.fsync(out.fileno())
            if count!=before[2] or _stamp(os.fstat(src.fileno()))!=before or _stamp(source.lstat())!=before:
                raise ValueError('SOURCE_CHANGED')
        sha=digest.hexdigest()
        if expected_sha is not None and sha!=expected_sha: raise ValueError('SOURCE_HASH_CHANGED')
        if regular(stage).st_size!=count or sha256_file(stage)!=sha: raise ValueError('COPY_VERIFY_FAILED')
        if cancelled(): raise ValueError('SOURCE_CANCELLED')
        publish_new(stage,target)
        if regular(target).st_size!=count or sha256_file(target)!=sha: raise ValueError('PUBLISHED_SOURCE_VERIFY_FAILED')
        return {'sha256':sha,'size_bytes':count,'original_basename':source.name}
    finally:
        if owned and stage.exists():stage.unlink()
