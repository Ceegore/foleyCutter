"""Bounded JSONL request framing and dispatch. No project auth or method schemas.
Use a binary buffered stream. Framing errors are fatal; semantic errors respond once.
"""
import json
import logging
from .contracts import MAX_LINE, strict_json
from .i18n import tr


class TransportError(ValueError):
    pass


class ServiceError(Exception):
    def __init__(self, code, message, retryable=False, details=None):
        super().__init__(message)
        self.code, self.message = code, message
        self.retryable, self.details = retryable, details or {}


def read_message(stream, limit=MAX_LINE):
    raw = stream.readline(limit+1)
    if not raw:
        return None  # clean EOF only
    if len(raw) > limit or not raw.endswith(b'\n'):
        raise TransportError('FRAME_LIMIT_OR_TRUNCATED')
    try:
        obj = strict_json(raw, limit)
    except ValueError as exc:
        raise TransportError('INVALID_JSON_FRAME') from exc
    if obj is None:
        raise TransportError('INVALID_ENVELOPE')
    return obj


def encode_message(obj, limit=MAX_LINE):
    raw = (json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(',', ':'))+'\n').encode('utf-8')
    if len(raw) > limit:
        raise TransportError('FRAME_LIMIT')
    strict_json(raw, limit)
    return raw


def dispatch_request(obj, methods):
    """methods[name] is a service wrapper performing schema/auth/CAS itself.
    No arbitrary exception details go to UI. Default logging goes to stderr; caller configures safe logging.
    """
    if not isinstance(obj, dict) or not isinstance(obj.get('id'), str) or not 1 <= len(obj['id']) <= 128:
        raise TransportError('UNBOUND_REQUEST_ID')
    def error(code, message):
        return {'v':1,'type':'response','id':obj['id'],'error':{'code':code,'message':message,'retryable':False,'details':{}}}
    if set(obj) != {'v','type','id','method','params'} or obj['type'] != 'request' or type(obj['v']) is not int or obj['v'] != 1:
        return error('BAD_ENVELOPE',tr("Ungueltiger Anfragerahmen", 'Invalid request envelope'))
    if not isinstance(obj['method'], str) or obj['method'] not in methods:
        return error('UNKNOWN_METHOD',tr("Methode nicht erlaubt", 'Method not allowed'))
    if not isinstance(obj['params'], dict):
        return error('BAD_PARAMS',tr("Objekt erwartet", 'Expected object'))
    try:
        result = methods[obj['method']](obj['params'])
    except ServiceError as exc:
        return {'v':1,'type':'response','id':obj['id'],'error':{'code':exc.code,'message':exc.message,'retryable':exc.retryable,'details':exc.details}}
    except Exception:
        # Production logger must redact sensitive paths/params. No details to caller.
        logging.getLogger(__name__).error('Service failed; inspect local diagnostics')
        return error('INTERNAL',tr("Interner Fehler im Dienst", 'Service failed'))
    return {'v':1,'type':'response','id':obj['id'],'result':result}
