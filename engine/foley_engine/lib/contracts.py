"""Pure reference primitives. No path authorization, no production schemas."""
import hashlib
import json
import os
import re
import stat
import unicodedata
from collections import OrderedDict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from threading import Lock

MAX_SAFE = 2**53 - 1
# Longest single cut that can be rendered, in seconds. The source track may be
# far longer. Defined here because both the renderer and the detector need it
# and this module pulls in no numeric libraries.
MAX_CLIP_SECONDS = 300
MAX_LINE = 1024 * 1024
# Media extensions that are not part of a name. Must cover everything the
# import accepts (``media.SUPPORTED_EXTENSIONS``); otherwise the extension ends
# up in clip names (``take_avi_v001.wav``).
EXT = {'.wav', '.flac', '.mp4', '.mov', '.mkv', '.webm', '.mp3', '.m4a', '.aac', '.ogg',
       '.opus', '.aif', '.aiff', '.avi', '.m4v', '.mts', '.m2ts'}
_TOOL_CACHE_MAX = 16
_TOOL_CACHE = OrderedDict()
_TOOL_CACHE_LOCK = Lock()
RESERVED = re.compile(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', re.I)
LABEL = re.compile(r'^\s*(?:[-*+]\s+)?(?:\*\*|__)?(wunsch-dateiname|dateiname|output filename|filename|asset name)(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(.*?)\s*$', re.I)


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('DUPLICATE_KEY')
        out[key] = value
    return out


def _integer(s):
    n = int(s)
    if abs(n) > MAX_SAFE:
        raise ValueError('UNSAFE_INTEGER')
    return n


def _constant(s):
    raise ValueError('NON_FINITE')


def _float(s):
    import math
    v = float(s)
    if not math.isfinite(v):
        raise ValueError('NON_FINITE')
    if v.is_integer() and abs(v) > MAX_SAFE:
        raise ValueError('UNSAFE_INTEGER')
    return v


def strict_json(raw: bytes, limit=MAX_LINE):
    if len(raw) > limit:
        raise ValueError('JSON_LIMIT')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs,
                           parse_int=_integer, parse_float=_float, parse_constant=_constant)
        # JSON escapes can create lone surrogates even after valid UTF-8 decode.
        stack = [(value, 0)]
        while stack:
            item, depth = stack.pop()
            if depth > 64:
                raise ValueError('JSON_DEPTH')
            if isinstance(item, str):
                item.encode('utf-8', errors='strict')
            elif isinstance(item, dict):
                stack.extend((v, depth+1) for pair in item.items() for v in pair)
            elif isinstance(item, list):
                stack.extend((v, depth+1) for v in item)
        return value
    except (RecursionError, UnicodeError) as exc:
        raise ValueError('BAD_JSON') from exc


def canonical_hash(value):
    """Only already schema-normalized hash DTOs (int/str/bool/null); no floats."""
    def validate(v):
        if isinstance(v, bool) or v is None or isinstance(v, str):
            return
        if isinstance(v, int) and abs(v) <= MAX_SAFE:
            return
        if isinstance(v, list):
            for i in v:
                validate(i)
            return
        if isinstance(v, dict) and all(isinstance(k, str) for k in v):
            for i in v.values():
                validate(i)
            return
        raise ValueError('NON_CANONICAL_HASH_DTO')
    validate(value)
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _tool_identity(st):
    birth = getattr(st, 'st_birthtime_ns', None)
    if birth is None and hasattr(st, 'st_birthtime'):
        birth = int(getattr(st, 'st_birthtime') * 1_000_000_000)
    return (int(st.st_dev), int(st.st_ino), int(st.st_size),
            int(st.st_mtime_ns), int(st.st_ctime_ns),
            -1 if birth is None else int(birth))


def _tool_stat(path):
    st = Path(path).stat()
    if not stat.S_ISREG(st.st_mode):
        raise ValueError('TOOL_NOT_REGULAR')
    return _tool_identity(st)


# Tool hashes that survive the process. The pinned tools are large (an FFmpeg
# "full build" is about 240 MB per executable, Electron another 220 MB), and
# every start read all of them before the first answer: well over a minute on
# a busy machine. The file named by this variable keeps the digest together
# with the identity it was computed for, so an unchanged tool is not read
# again. The controller sets the variable; worker processes inherit it.
TOOL_CACHE_ENV = 'FOLEY_TOOL_CACHE'
_TOOL_DISK_VERSION = 1
_SHA256_HEX = re.compile(r'^[0-9a-f]{64}$')


def _tool_cache_file():
    raw = os.environ.get(TOOL_CACHE_ENV, '').strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else None


def _tool_disk_load(path):
    """The cache file as ``{key: entry}``; anything unreadable counts as empty."""
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict) or doc.get('version') != _TOOL_DISK_VERSION:
        return {}
    tools = doc.get('tools')
    return tools if isinstance(tools, dict) else {}


def _tool_disk_get(key, identity):
    path = _tool_cache_file()
    if path is None:
        return None
    entry = _tool_disk_load(path).get(key)
    if not isinstance(entry, dict) or entry.get('identity') != list(identity):
        return None
    digest = entry.get('sha256')
    if not isinstance(digest, str) or not _SHA256_HEX.match(digest):
        return None
    return digest


def _tool_disk_put(key, identity, digest):
    """Remember one digest. The cache is an optimisation: failures are ignored."""
    path = _tool_cache_file()
    if path is None:
        return
    try:
        tools = {k: v for k, v in _tool_disk_load(path).items()
                 if isinstance(k, str) and isinstance(v, dict)}
        tools.pop(key, None)
        tools[key] = {'identity': list(identity), 'sha256': digest}
        while len(tools) > _TOOL_CACHE_MAX:
            tools.pop(next(iter(tools)))
        raw = json.dumps({'version': _TOOL_DISK_VERSION, 'tools': tools},
                         ensure_ascii=False, indent=1, sort_keys=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f'{path.name}.{os.getpid()}.tmp')
        try:
            tmp.write_text(raw, encoding='utf-8')
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink()
    except OSError:
        return


def tool_sha256(path):
    """SHA-256 fuer ffmpeg/ffprobe-Tools mit Identitaets-Cache (keine Mediendaten).

    Cache-Key: absoluter aufgeloester Pfad + stat-Identitaet. Vor und nach dem
    Lesen wird statisch verglichen; nur unveraenderte Tools werden gespeichert.

    Two layers: one per process, and one on disk when ``FOLEY_TOOL_CACHE``
    names a file. A stored digest is used only while the resolved path, volume,
    file id, size, modification time, creation time and birth time are all
    unchanged; replacing or updating a tool changes at least one of them and
    the file is read again. What the cache cannot see is a file altered in
    place by someone who also restores its timestamps. Whoever can do that can
    equally rewrite the pin in ``tools.json``, which lies in the same folder.
    """
    p = Path(path).resolve()
    key = str(p)
    before = _tool_stat(p)
    with _TOOL_CACHE_LOCK:
        hit = _TOOL_CACHE.get(key)
        if hit is not None and hit[0] == before:
            _TOOL_CACHE.move_to_end(key)
            return hit[1]
    digest = _tool_disk_get(key, before)
    stored = digest is not None
    if digest is None:
        digest = sha256_file(p)
        after = _tool_stat(p)
        if after != before:
            raise ValueError('TOOL_CHANGED')
    with _TOOL_CACHE_LOCK:
        _TOOL_CACHE[key] = (before, digest)
        _TOOL_CACHE.move_to_end(key)
        while len(_TOOL_CACHE) > _TOOL_CACHE_MAX:
            _TOOL_CACHE.popitem(last=False)
    if not stored:
        _tool_disk_put(key, before, digest)
    return digest


_STABLE_CACHE_MAX = 64
_STABLE_CACHE = OrderedDict()
_STABLE_CACHE_LOCK = Lock()


def stable_sha256(path):
    """SHA-256 of an engine-owned, write-once file, cached by file identity.

    Decoded tracks are hundreds of megabytes and are read for every cut made
    from them. Re-hashing an unchanged file each time made a batch over one
    long take spend most of its time hashing. Identity is the resolved path
    plus device, inode, size, mtime, ctime and birth time; a file that changes
    while it is being hashed is never cached.
    """
    p = Path(path).resolve()
    key = str(p)
    before = _tool_identity(p.stat())
    with _STABLE_CACHE_LOCK:
        hit = _STABLE_CACHE.get(key)
        if hit is not None and hit[0] == before:
            _STABLE_CACHE.move_to_end(key)
            return hit[1]
    digest = sha256_file(p)
    if _tool_identity(p.stat()) != before:
        return digest
    with _STABLE_CACHE_LOCK:
        _STABLE_CACHE[key] = (before, digest)
        _STABLE_CACHE.move_to_end(key)
        while len(_STABLE_CACHE) > _STABLE_CACHE_MAX:
            _STABLE_CACHE.popitem(last=False)
    return digest


def normalize_token(raw, *, strip_extension=True):
    if not isinstance(raw, str) or len(raw) > 4096:
        raise ValueError('BAD_NAME')
    value = unicodedata.normalize('NFKC', raw).strip()
    if (not value or value in {'.', '..'} or '..' in value
            or any(c in value for c in '/\\:<>"|?*')
            or any(unicodedata.category(c).startswith('C') for c in value)
            or value.endswith('.') or RESERVED.match(value)):
        raise ValueError('UNSAFE_NAME')
    suffix = Path(value).suffix.lower()
    if strip_extension and suffix in EXT:
        value = value[:-len(suffix)]
    value = value.lower().translate(str.maketrans({'ä':'ae','ö':'oe','ü':'ue','ß':'ss'}))
    value = unicodedata.normalize('NFKD', value)
    value = ''.join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r'[^a-z0-9_-]+', '_', value)
    value = re.sub(r'_+', '_', value).strip('_-')
    if not value or RESERVED.match(value):
        raise ValueError('UNSAFE_NORMALIZED_NAME')
    return value


def safe_token(raw, fallback=None, *, strip_extension=True):
    """Tolerant counterpart of ``normalize_token`` for names we did not choose.

    ``normalize_token`` rejects anything unsafe, which is right for a name the
    user types as an output name. A source file already on disk, or a label in
    a request list, is a different matter: ``take..2.wav``, ``Tür: zu?`` and
    ``ドア.wav`` are perfectly good input and must not make a cut, a listing or
    a whole import fail. Unsafe characters are replaced instead; ``fallback`` is
    returned when nothing usable is left (a name with no Latin letters or
    digits at all, such as a purely CJK file name), so the caller can name the
    clip after something meaningful of its own. Never raises.
    """
    try:
        return normalize_token(raw, strip_extension=strip_extension)
    except (ValueError, TypeError):
        pass
    if not isinstance(raw, str):
        return fallback
    value = unicodedata.normalize('NFKC', raw[:4096])
    value = ''.join(' ' if unicodedata.category(c).startswith('C') else c for c in value)
    value = re.sub(r'[/\\:<>"|?*]+', '_', value).strip(' .')
    if strip_extension:
        dot = value.rfind('.')
        if dot > 0 and value[dot:].lower() in EXT:
            value = value[:dot]
    value = re.sub(r'\.+', '_', value).strip(' ._')
    if not value:
        return fallback
    try:
        return normalize_token(value, strip_extension=False)
    except ValueError:
        pass
    if RESERVED.match(value):
        # A Windows device name (CON, NUL, COM1 ...) is fine once it is no
        # longer the whole stem.
        try:
            return normalize_token('x_' + value, strip_extension=False)
        except ValueError:
            pass
    return fallback


def parse_filename_hint(text):
    """TXT/prompt only; Markdown documents use the specified AST parser."""
    if len(text.encode('utf-8')) > MAX_LINE:
        raise ValueError('PROMPT_LIMIT')
    hints = set()
    fence = None
    for line in text.splitlines():
        stripped = line.lstrip()
        marker = re.match(r'^(`{3,}|~{3,})', stripped)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and stripped[len(token):].strip() == '':
                fence = None
            continue
        if fence is not None:
            continue
        match = LABEL.fullmatch(line)
        if match:
            raw = match.group(2).strip()
            for wrapper in ('**', '__', '`', '"', "'"):
                if raw.startswith(wrapper) and raw.endswith(wrapper) and len(raw) > 2*len(wrapper):
                    raw = raw[len(wrapper):-len(wrapper)].strip()
            # Accept common **Filename:** value layout: regex captures opening tail **.
            normalize_token(raw)
            hints.add(raw)
    if len(hints) > 1:
        raise ValueError('AMBIGUOUS_HINT')
    return next(iter(hints), None)


def preview_name(prefix, base, variant_no, extension='wav'):
    if type(variant_no) is not int or not 1 <= variant_no <= MAX_SAFE:
        raise ValueError('BAD_VARIANT')
    if extension not in {'wav', 'flac'}:
        raise ValueError('BAD_FORMAT')
    p = normalize_token(prefix, strip_extension=False) if prefix.strip() else ''
    b = normalize_token(base)
    stem = b if not p or b == p or b.startswith(p+'_') else p+'_'+b
    suffix = f'_v{variant_no:03d}'
    if len(stem)+len(suffix) > 100:
        digest = hashlib.sha256(stem.encode()).hexdigest()[:12]
        stem = stem[:100-len(suffix)-13].rstrip('_-')+'_'+digest
    return stem+suffix+'.'+extension


def interval(start, end, frames):
    if not all(type(v) is int for v in (start, end, frames)) or not 0 <= start < end <= frames <= MAX_SAFE:
        raise ValueError('INVALID_BOUNDS')
    return start, end


def proxy_interval(start, end, proxy_rate, native_rate, native_frames):
    if not all(type(v) is int for v in (start,end,proxy_rate,native_rate,native_frames)) or not (0 <= start < end and proxy_rate > 0 and native_rate > 0):
        raise ValueError('BAD_MAPPING')
    return interval(min(native_frames,start*native_rate//proxy_rate),
                    min(native_frames,(end*native_rate+proxy_rate-1)//proxy_rate),native_frames)


def seconds_to_frame(seconds: str, rate: int):
    if not re.fullmatch(r'\d{1,12}(?:\.\d{1,12})?', seconds) or type(rate) is not int or rate <= 0:
        raise ValueError('BAD_TIME')
    n = int((Decimal(seconds)*rate).to_integral_value(rounding=ROUND_HALF_UP))
    if n > MAX_SAFE:
        raise ValueError('BAD_TIME')
    return n
