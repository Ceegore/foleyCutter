"""Pure reference primitives. No path authorization, no production schemas."""
import hashlib
import json
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

MAX_SAFE = 2**53 - 1
MAX_LINE = 1024 * 1024
EXT = {'.wav', '.flac', '.mp4', '.mov', '.mkv', '.webm', '.mp3', '.m4a', '.aac', '.ogg'}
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
