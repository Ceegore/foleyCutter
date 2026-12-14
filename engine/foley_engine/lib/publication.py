"""Safe new-delivery primitives; managed-directory replacement is NOT implemented.
Caller owns a trusted local staging/target root, journal and commit guard.
"""
import os
import stat
from pathlib import Path
from .contracts import sha256_file
from .verify_members import member_name, verify_zip


def regular(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:
        raise ValueError('UNSAFE_FILE')
    return st


def _directory(path):
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:
        raise ValueError('UNSAFE_DIRECTORY')


def check_members(expected):
    keys=set()
    for name in expected:
        key=member_name(name)
        if key in keys:
            raise ValueError('NAME_COLLISION')
        keys.add(key)
    for key in keys:
        parts=key.split('/')
        if any('/'.join(parts[:i]) in keys for i in range(1,len(parts))):
            raise ValueError('FILE_DIRECTORY_COLLISION')


def verify_folder(root, expected):
    """Exact member tree for an owned run, not for shared game/managed directories."""
    root=Path(root); _directory(root); check_members(expected)
    allowed_dirs={p for n in expected for p in (str(Path(n).parent).replace('\\','/'),) if p!='.'}
    allowed_dirs |= {str(parent).replace('\\','/') for p in list(allowed_dirs) for parent in Path(p).parents if str(parent)!='.'}
    seen=set()
    def walk(directory):
        _directory(directory)
        for path in directory.iterdir():
            name=path.relative_to(root).as_posix()
            if name in allowed_dirs:
                walk(path)
                continue
            if name not in expected or name in seen:
                raise ValueError('UNEXPECTED_MEMBER')
            st=regular(path); meta=expected[name]
            if st.st_size!=meta['size_bytes'] or sha256_file(path)!=meta['sha256']:
                raise ValueError('MEMBER_MISMATCH')
            seen.add(name)
    walk(root)
    if seen!=set(expected):
        raise ValueError('MISSING_MEMBER')
    return len(seen)


def sync_file(path):
    regular(path)
    # Windows requires a writable handle for FlushFileBuffers. Staging is owned.
    with open(path,'r+b') as f:
        os.fsync(f.fileno())


def publish_new(staged, final, *, directory=False):
    """No replace. Windows uses os.rename; POSIX regular-file test path uses link.
    Unsupported directory platforms fail closed, never use POSIX overwrite rename.
    Same-parent staging is an explicit precondition. Do not retry on collision.
    """
    staged,final=Path(staged),Path(final)
    if staged.parent.resolve()!=final.parent.resolve() or staged==final:
        raise ValueError('SAME_PARENT_REQUIRED')
    _directory(staged.parent); _directory(final.parent)
    if directory:
        _directory(staged)
    else:
        sync_file(staged)
    if os.name=='nt':
        os.rename(staged,final)
    elif not directory:
        os.link(staged,final,follow_symlinks=False)
        # If interrupted between link and unlink, both names are valid journal evidence.
        staged.unlink()
    else:
        raise NotImplementedError('DIRECTORY_NOREPLACE_WINDOWS_ONLY')


def classify_delivery(*, final_state, staged_state, intent_valid, authorization_current, ledger_committed):
    """Pure recovery decision. States absent/valid/conflict come from actual verify.
    Never deletes/overwrites. A fully published historical delivery can be adopted
    after authorization changes; mark its ledger stale separately.
    """
    if final_state not in ('absent','valid','conflict') or staged_state not in ('absent','valid','conflict'):
        raise ValueError('BAD_VERIFY_STATE')
    if not intent_valid or final_state=='conflict' or staged_state=='conflict':
        return 'conflict'
    if ledger_committed:
        return 'already_committed' if final_state=='valid' else 'stale_missing'
    if final_state=='valid':
        return 'adopt_current' if authorization_current else 'adopt_historical_stale'
    if staged_state=='valid' and authorization_current:
        return 'publish_after_guard'
    return 'incomplete_preserve'


def verified_zip_publish(staged, final, expected):
    """Under external journal + commit guard; verify before and after no-replace."""
    check_members(expected)
    regular(Path(staged))
    verify_zip(staged,expected)
    publish_new(staged,final)
    return verify_zip(final,expected)
