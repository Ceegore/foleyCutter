"""Loop-Modus (P8): Vorschlag und Crossfade-Render ueber den Standard-Cut-Pfad.

``loop.propose`` liest Audio von einem veroeffentlichten Track-Artefakt und
liefert lokale Stationaritaet, Nahtmetriken fuer den vorgeschlagenen
Crossfade sowie eine Kandidatenregion. ``loop.render`` erzeugt eine neue
Revision ueber ``cuts.cut`` mit ``mode=loop``-Recipe; Originale bleiben
unangetastet, keine One-shot-Fades, keine doppelte Ausgabe.

Strikte Grenzen (Vertrag): ``L=0`` laesst das Signal unverändert; sonst
``2 <= L < N/2`` mit ``N`` = Frames nach Resample; ``y = concat(x[L:N-L],
(1-w)*x[N-L:N] + w*x[:L])`` mit ``L`` Frames Ausgabe. UI darf nur
Crossfade-Laenge, Start und Ende aendern.
"""

from __future__ import annotations

import json
import math
import uuid
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from . import cuts, rendering
from .lib import render_recipe
from .lib.contracts import canonical_hash, normalize_token, preview_name

METHODS = (
    "loop.propose",
    "loop.render",
)

_MIN_RATE = 8000
_MAX_RATE = 96000
_MIN_LOOP_FRAMES = 64
_MAX_SEARCH_S = 120.0
_MAX_CROSSFADE_FRAMES = 2880000
_STAT_WINDOW = 1024
_MIN_STAT_WINDOW = 256


# ---------------------------------------------------------------------------
# Helfer
# ---------------------------------------------------------------------------

def _int(value: Any, code: str, *, lo: int = 0, hi: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < lo:
        raise ValueError(code)
    if hi is not None and value > hi:
        raise ValueError(code)
    return value


def _float(value: Any, code: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(code)
    v = float(value)
    if not math.isfinite(v):
        raise ValueError(code)
    return v


def _safe_artifact(p: Any, artifact_id: str) -> dict[str, Any]:
    if not isinstance(artifact_id, str) or len(artifact_id) != 36:
        raise ValueError("BAD_ARTIFACT_ID")
    row = p.db.execute(
        "SELECT id, owner_type, owner_id, artifact_role, relative_audio_path, "
        "relative_sidecar_path, audio_hash, sidecar_hash, state "
        "FROM artifact WHERE id=?",
        (artifact_id,),
    ).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_ARTIFACT")
    if row["state"] not in ("published", "pending"):
        raise ValueError("ARTIFACT_NOT_AVAILABLE")
    root = Path(p.root).resolve()
    audio = (root / row["relative_audio_path"]).resolve()
    sidecar = (root / row["relative_sidecar_path"]).resolve()
    for path in (audio, sidecar):
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ValueError("BAD_PATH") from exc
    if not audio.is_file() or not sidecar.is_file():
        raise ValueError("ARTIFACT_MISSING")
    try:
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("SIDECAR_INVALID") from exc
    track = meta.get("track") if isinstance(meta, dict) else None
    if not isinstance(track, dict):
        raise ValueError("SIDECAR_INVALID")
    return {
        "path": audio,
        "rate": int(track.get("sample_rate", 0)),
        "channels": int(track.get("channels", 0)),
        "frames": int(track.get("frames", 0)),
    }


def _read_pcm(path: Path, rate: int, channels: int, frames: int) -> np.ndarray:
    from .library import _read_pcm_view  # reuse exact WAV reader
    if frames <= 0 or rate <= 0 or channels <= 0:
        raise ValueError("SIDECAR_INVALID")
    return _read_pcm_view(path, 0, frames, rate, channels)


def _stationary_windows(x: np.ndarray, rate: int, window: int) -> list[dict[str, Any]]:
    """RMS + Spektralvarianz in gleitenden Fenstern."""
    if x.ndim != 2 or x.shape[1] < 1:
        raise ValueError("BAD_SIGNAL")
    n = x.shape[0]
    window = max(_MIN_STAT_WINDOW, min(window, max(_MIN_STAT_WINDOW, n // 4)))
    hop = max(1, window // 2)
    if n < window:
        return []
    mono = np.mean(x, axis=1)
    out: list[dict[str, Any]] = []
    for start in range(0, n - window + 1, hop):
        seg = mono[start:start + window]
        rms = float(np.sqrt(np.mean(seg * seg)))
        if rms <= 1e-9:
            continue
        spec = np.abs(np.fft.rfft(seg * np.hanning(window)))
        total = float(np.sum(spec))
        spec_var = float(np.sqrt(np.var(spec / total))) if total > 0 else 0.0
        out.append({
            "start": start,
            "end": start + window,
            "rms": rms,
            "spectral_variance": spec_var,
        })
    return out


def _pick_candidate(x: np.ndarray, rate: int, crossfade: int) -> dict[str, Any]:
    n = x.shape[0]
    # Der Vorschlag muss die Crossfade-Schranke 2*L < N selbst erfuellen:
    # mit need=2*L waere N exakt 2*L und loop.propose wuerde immer
    # BAD_CROSSFADE melden (z. B. beim UI-Default 25 ms = 1200 Frames).
    need = max(_MIN_LOOP_FRAMES, 2 * crossfade + 1 if crossfade > 0 else _MIN_LOOP_FRAMES)
    if n < need:
        raise ValueError("LOOP_TOO_SHORT")
    stats = _stationary_windows(x, rate, max(_STAT_WINDOW, need // 4))
    if not stats:
        raise ValueError("NO_STATIONARY_REGION")
    # Bestes Fenster: RMS nahe Gesamt-RMS, kleine Spektralvarianz.
    total_rms = float(np.sqrt(np.mean(x * x)))
    best = min(
        stats,
        key=lambda s: (abs(math.log(max(s["rms"], 1e-9) / max(total_rms, 1e-9))),
                       s["spectral_variance"]),
    )
    start = best["start"]
    end = min(n, start + max(need, best["end"] - best["start"]))
    if end - start < need:
        start = max(0, end - need)
    return {
        "start_frame": start,
        "end_frame_exclusive": end,
        "window_rms": best["rms"],
        "window_spectral_variance": best["spectral_variance"],
        "total_rms": total_rms,
    }


def _crossfade(x: np.ndarray, L: int) -> tuple[np.ndarray, dict[str, Any]]:
    """Kit-Vertrag: y = concat(x[L:N-L], (1-w)x[N-L:N] + w*x[:L])."""
    n = x.shape[0]
    if L == 0:
        return x.copy(), {"crossfade_frames": 0, "input_frames": n, "output_frames": n}
    # Vertrag (wie dsp.loop und loop.render): 2 <= L und 2*L < N. Die fruehere
    # Pruefung L >= N//2 lehnte ungerade N = 2L+1 faelschlich ab.
    if L < 2 or 2 * L >= n or n < 4:
        raise ValueError("BAD_CROSSFADE")
    w = np.linspace(0.0, 1.0, L, dtype=np.float64)
    if x.ndim == 1:
        w2 = w
    else:
        w2 = w[:, None]
    blend = (1.0 - w2) * x[n - L:n] + w2 * x[:L]
    head = x[L:n - L]
    y = np.concatenate([head, blend], axis=0)
    return y, {"crossfade_frames": L, "input_frames": n, "output_frames": n - L}


def _seam_metrics(x: np.ndarray) -> dict[str, Any]:
    if x.shape[0] < 2:
        raise ValueError("LOOP_TOO_SHORT")
    jump = x[0] - x[-1]
    slope = (x[1] - x[0]) - (x[-1] - x[-2])
    internal = np.diff(x, axis=0)
    return {
        "wrap_jump_peak": float(np.max(np.abs(jump))),
        "wrap_slope_change_peak": float(np.max(np.abs(slope))),
        "internal_step_peak": float(np.max(np.abs(internal))),
    }


def _validate_loop_recipe(recipe: dict[str, Any]) -> None:
    if recipe["mode"] != "loop":
        raise ValueError("RECIPE_MODE_NOT_LOOP")
    if any(int(recipe[k]) for k in ("fade_in", "fade_out", "safe_pre", "safe_tail")):
        raise ValueError("LOOP_WITH_FADE")


# ---------------------------------------------------------------------------
# loop.propose
# ---------------------------------------------------------------------------

def _propose(p: Any, tools: Mapping[str, Any], q: Mapping[str, Any]) -> dict[str, Any]:
    artifact_id = q.get("artifact_id")
    if not isinstance(artifact_id, str):
        raise ValueError("BAD_ARTIFACT_ID")
    crossfade = _int(q.get("crossfade_frames", 0), "BAD_CROSSFADE",
                     hi=_MAX_CROSSFADE_FRAMES)
    info = _safe_artifact(p, artifact_id)
    if info["rate"] < _MIN_RATE or info["rate"] > _MAX_RATE:
        raise ValueError("UNSUPPORTED_RATE")
    if info["channels"] not in (1, 2):
        raise ValueError("UNSUPPORTED_CHANNELS")
    audio = _read_pcm(info["path"], info["rate"], info["channels"], info["frames"])
    if audio.shape[0] < _MIN_LOOP_FRAMES:
        raise ValueError("LOOP_TOO_SHORT")
    candidate = _pick_candidate(audio, info["rate"], crossfade)
    sliced = audio[candidate["start_frame"]:candidate["end_frame_exclusive"]]
    N = sliced.shape[0]
    if crossfade and not (2 <= crossfade and 2 * crossfade < N):
        raise ValueError("BAD_CROSSFADE")
    y, meta = _crossfade(sliced, crossfade)
    if meta["output_frames"] != N - crossfade:
        raise ValueError("LOOP_FRAME_MISMATCH")
    seam = _seam_metrics(y)
    peak = float(np.max(np.abs(y)))
    rms = float(np.sqrt(np.mean(y * y)))
    return {
        "artifact_id": artifact_id,
        "rate": info["rate"],
        "channels": info["channels"],
        "candidate": candidate,
        "crossfade": meta,
        "seam": seam,
        "final": {"peak": peak, "rms": rms},
        "warnings": sorted({"LOOP_SEAM_REVIEW", "SEMANTIC_QUALITY_NOT_CHECKED"}),
        "semantic": "not_checked",
        "review": "unreviewed",
    }


# ---------------------------------------------------------------------------
# loop.render (ueber cuts.cut, kein Zweitpfad)
# ---------------------------------------------------------------------------

def _render(p: Any, tools: Mapping[str, Any], q: Mapping[str, Any]) -> dict[str, Any]:
    token = q.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ValueError("BAD_MUTATION_TOKEN")
    assignment_id = q.get("assignment_id")
    track_id = q.get("track_id")
    if not isinstance(assignment_id, str) or not isinstance(track_id, str):
        raise ValueError("BAD_TRACK_CONTEXT")
    start = _int(q.get("start_frame"), "BAD_START", lo=0)
    end = _int(q.get("end_frame_exclusive"), "BAD_END", lo=1)
    if start >= end:
        raise ValueError("BAD_BOUNDS")
    crossfade = _int(q.get("crossfade_frames"), "BAD_CROSSFADE",
                     hi=_MAX_CROSSFADE_FRAMES)
    base_name = q.get("base_name")
    if not isinstance(base_name, str) or not base_name:
        raise ValueError("BAD_BASE_NAME")
    prefix = q.get("prefix")
    if prefix is not None and not isinstance(prefix, str):
        raise ValueError("BAD_PREFIX")
    candidate_id = q.get("candidate_id")
    if candidate_id is not None and not isinstance(candidate_id, str):
        raise ValueError("BAD_CANDIDATE_ID")
    base_revision_id = q.get("base_revision_id")
    if base_revision_id is not None and not isinstance(base_revision_id, str):
        raise ValueError("BAD_BASE_REVISION_ID")
    expected_state_version = q.get("expected_state_version")
    if expected_state_version is not None:
        _int(expected_state_version, "BAD_EXPECTED_STATE_VERSION", lo=0)

    # Effektive N nach Resample auf Basis der Track-Metadaten bestimmen, damit
    # die Crossfade-Schranke 2 <= L < N/2 vor cuts.cut greift (Cut rechnet
    # dasselbe Rezept und dieselben Frames).
    conn = p.db
    tr = conn.execute(
        "SELECT sample_rate, channel_count, frame_count FROM track WHERE id=?",
        (track_id,),
    ).fetchone()
    if tr is None:
        raise ValueError("UNKNOWN_TRACK")
    rate = int(tr["sample_rate"])
    if not (0 <= start < end <= int(tr["frame_count"])):
        raise ValueError("BAD_BOUNDS")
    out_rate = 48000 if rate != 48000 else rate  # siehe render_recipe: '48000'|'native'
    # Default-Output-Rate ist 48000 laut render_recipe.apply.
    n_effective = end - start
    if out_rate != rate:
        n_effective = int(round(n_effective * out_rate / rate))
    if crossfade and not (2 <= crossfade and 2 * crossfade < n_effective):
        raise ValueError("BAD_CROSSFADE")
    if crossfade and (n_effective - crossfade) < 1:
        raise ValueError("BAD_CROSSFADE")

    recipe_params = {
        "mode": "loop",
        "crossfade": crossfade,
        "container": "wav",
        "bits": 24,
        "rate": "48000",
        "channels": "native",
        "dc_remove": False,
        "fade_in": 0,
        "fade_out": 0,
        "safe_pre": 0,
        "safe_tail": 0,
        "peak_target_mdb": None,
    }
    recipe = rendering.recipe_from_params(recipe_params)
    _validate_loop_recipe(recipe)

    cut_q: dict[str, Any] = {
        "assignment_id": assignment_id,
        "track_id": track_id,
        "start_frame": start,
        "end_frame_exclusive": end,
        "mutation_token": token,
        "recipe": recipe_params,
        "origin": "loop",
        "mode": "existing" if candidate_id else "new",
        "base_name": base_name,
    }
    if prefix is not None:
        cut_q["prefix"] = prefix
    if candidate_id:
        cut_q["candidate_id"] = candidate_id
    if base_revision_id:
        cut_q["base_revision_id"] = base_revision_id
    if expected_state_version is not None:
        cut_q["expected_state_version"] = expected_state_version

    # loop.render liefert exakt das gemeinsame Kandidaten-DTO. Zusaetzliche
    # Felder wuerden den RPC-Vertrag verletzen; Loop-Metadaten stehen bereits
    # in der Revision/dem Recipe und im Proposal.
    return cuts.cut(p, tools, cut_q)


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def handle(p: Any, tools: Mapping[str, Any], method: str, q: Mapping[str, Any]) -> dict[str, Any]:
    if method not in METHODS:
        raise ValueError("UNKNOWN_METHOD")
    if not isinstance(q, Mapping):
        raise ValueError("BAD_PARAMS")
    if method == "loop.propose":
        with p.transaction() as conn:
            view = _View(p, conn)
            return _propose(view, tools, q)
    if method == "loop.render":
        return _render(p, tools, q)
    raise ValueError("UNKNOWN_METHOD")


class _View:
    def __init__(self, real: Any, conn: Any) -> None:
        self._real = real
        self._conn = conn

    @property
    def db(self) -> Any:
        return self._conn

    @property
    def root(self) -> Any:
        return self._real.root


__all__ = ["METHODS", "handle", "_crossfade", "_seam_metrics"]
