"""Verify exact ZIP members against a trusted expected snapshot. No extraction.
Manifest parsing/schema, audio probing, sidecar semantics and publish are separate.
"""
import hashlib
import re
import stat
import zipfile


def member_name(name):
    if not isinstance(name,str) or not name or len(name)>240:
        raise ValueError('BAD_MEMBER')
    for component in name.split('/'):
        if (not re.fullmatch(r'[a-zA-Z0-9_-][a-zA-Z0-9_.-]*',component)
                or component.endswith('.') or '..' in component
                or re.match(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)',component,re.I)):
            raise ValueError('BAD_MEMBER')
    return name.casefold()


def verify_zip(path, expected, *, max_members=30001, max_total=64*1024**3):
    """expected: {relative_name: {'size_bytes': int, 'sha256': lowercase hex}}.
    Caller must derive from verified immutable staging/manifest, not trust ZIP names.
    For externally supplied ZIPs, bound archive size/central-directory separately.
    """
    if len(expected)>max_members: raise ValueError('MEMBER_LIMIT')
    keys=set(); total=0
    for name, meta in expected.items():
        key=member_name(name)
        if key in keys: raise ValueError('NAME_COLLISION')
        keys.add(key)
        size=meta['size_bytes']; digest=meta['sha256']
        if type(size) is not int or size<0 or not isinstance(digest,str) or not re.fullmatch('[a-f0-9]{64}',digest):
            raise ValueError('BAD_EXPECTATION')
        total+=size
    for key in keys:
        parts=key.split('/')
        if any('/'.join(parts[:i]) in keys for i in range(1,len(parts))):
            raise ValueError('FILE_DIRECTORY_COLLISION')
    if total>max_total: raise ValueError('TOTAL_LIMIT')
    with zipfile.ZipFile(path) as archive:
        entries=archive.infolist()
        if len(entries)!=len(expected):
            raise ValueError('MEMBER_COUNT')
        seen=set()
        for entry in entries:
            name=entry.orig_filename
            key=member_name(name)
            if key in seen or name not in expected or name!=entry.filename:
                raise ValueError('UNEXPECTED_OR_DUPLICATE_MEMBER')
            seen.add(key)
            mode=(entry.external_attr>>16)&0xffff
            if entry.is_dir() or stat.S_IFMT(mode) not in (0,stat.S_IFREG) or entry.flag_bits&1 or entry.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED):
                raise ValueError('UNSUPPORTED_MEMBER')
            if entry.file_size!=expected[name]['size_bytes']:
                raise ValueError('SIZE_MISMATCH')
        for entry in entries:
            h=hashlib.sha256(); size=0
            with archive.open(entry) as stream:
                while chunk:=stream.read(1024*1024):
                    size+=len(chunk)
                    if size>entry.file_size:
                        raise ValueError('SIZE_MISMATCH')
                    h.update(chunk)
            if size!=entry.file_size or h.hexdigest()!=expected[entry.filename]['sha256']:
                raise ValueError('HASH_MISMATCH')
    return {'members':len(expected),'size_bytes':total}
