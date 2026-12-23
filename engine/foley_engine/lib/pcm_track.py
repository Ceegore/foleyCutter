"""Lazy frame-range access to an engine-owned PCM WAV (decoded track or render).

A decoded source track can be half an hour of float32 audio. Rendering a
two-second cut from it must not decode, copy and hash the whole file again,
and neither must drawing a waveform. ``PcmTrack`` parses the RIFF/RF64 header
once and then reads exactly the frames that are asked for.

The object behaves like a ``[frames, channels]`` array for ``len()``,
``.shape`` and plain ``start:stop`` slicing, so the pure DSP code can take
either a real array or a track. No file handle stays open between reads
(Windows would otherwise block renames and deletes of project files).
"""
from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

_EXTENSIBLE = 0xFFFE
_PCM = 1
_FLOAT = 3
_HEADER_SCAN_LIMIT = 1024 * 1024  # chunks before ``data`` are tiny


class PcmTrack:
    """Read-only view of a PCM WAV that loads only the requested frames."""

    __slots__ = ("path", "rate", "channels", "frames", "_offset", "_tag",
                 "_bits", "_width")

    def __init__(self, path):
        self.path = Path(path)
        size = self.path.stat().st_size
        with self.path.open("rb") as fh:
            head = fh.read(12)
            if len(head) < 12 or head[:4] not in (b"RIFF", b"RF64") or head[8:12] != b"WAVE":
                raise ValueError("NOT_PCM_WAV")
            rf64 = head[:4] == b"RF64"
            pos = 12
            fmt = None
            data_size64 = None
            offset = None
            length = None
            while pos + 8 <= size and pos < _HEADER_SCAN_LIMIT:
                fh.seek(pos)
                hdr = fh.read(8)
                if len(hdr) < 8:
                    break
                cid = hdr[:4]
                csize = int.from_bytes(hdr[4:8], "little")
                if cid == b"ds64":
                    raw = fh.read(min(csize, 28))
                    if len(raw) >= 16:
                        data_size64 = int.from_bytes(raw[8:16], "little")
                elif cid == b"fmt ":
                    raw = fh.read(min(csize, 64))
                    if len(raw) < 16:
                        raise ValueError("BAD_FMT")
                    tag, channels, rate = struct.unpack("<HHI", raw[:8])
                    bits = struct.unpack("<H", raw[14:16])[0]
                    if tag == _EXTENSIBLE:
                        if len(raw) < 26:
                            raise ValueError("BAD_FMT")
                        tag = struct.unpack("<H", raw[24:26])[0]
                    fmt = (tag, channels, rate, bits)
                elif cid == b"data":
                    offset = pos + 8
                    if csize == 0xFFFFFFFF or (rf64 and data_size64 is not None):
                        length = data_size64 if data_size64 is not None else size - offset
                    else:
                        length = csize
                    break
                pos += 8 + csize + (csize & 1)
        if fmt is None or offset is None or length is None:
            raise ValueError("WAV_STRUCTURE")
        tag, channels, rate, bits = fmt
        if (tag, bits) not in ((_PCM, 16), (_PCM, 24), (_PCM, 32), (_FLOAT, 32), (_FLOAT, 64)):
            raise ValueError("UNSUPPORTED_PCM")
        if channels < 1 or rate < 1:
            raise ValueError("BAD_FMT")
        width = bits // 8
        length = min(length, size - offset)
        self.rate = int(rate)
        self.channels = int(channels)
        self.frames = int(length // (width * channels))
        self._offset = int(offset)
        self._tag = tag
        self._bits = bits
        self._width = width

    # -- array-like surface -------------------------------------------------

    @property
    def shape(self) -> tuple[int, int]:
        return (self.frames, self.channels)

    @property
    def ndim(self) -> int:
        return 2

    def __len__(self) -> int:
        return self.frames

    def __getitem__(self, key):
        if not isinstance(key, slice) or key.step not in (None, 1):
            raise TypeError("PcmTrack supports only start:stop slices")
        start, stop, _ = key.indices(self.frames)
        return self.read(start, max(start, stop))

    def __array__(self, dtype=None, copy=None):
        x = self.read(0, self.frames)
        return x if dtype is None else x.astype(dtype, copy=False)

    # -- reading ------------------------------------------------------------

    def _raw(self, start: int, end: int) -> bytes:
        if type(start) is not int or type(end) is not int or not 0 <= start <= end <= self.frames:
            raise ValueError("BOUNDS")
        frame_bytes = self._width * self.channels
        want = (end - start) * frame_bytes
        with self.path.open("rb") as fh:
            fh.seek(self._offset + start * frame_bytes)
            raw = fh.read(want)
        if len(raw) != want:
            raise ValueError("SIZE_MISMATCH")
        return raw

    def read(self, start: int, end: int) -> np.ndarray:
        """Frames ``[start, end)`` as float64 ``[n, channels]``."""
        return self.read_native(start, end).astype(np.float64, copy=False)

    def read_native(self, start: int, end: int) -> np.ndarray:
        """Frames ``[start, end)`` in the smallest exact float type.

        float32 files stay float32 (half the memory of float64 for a long
        source); integer PCM becomes float64 scaled to ``[-1, 1)``.
        """
        raw = self._raw(start, end)
        ch = self.channels
        if self._tag == _FLOAT:
            return np.frombuffer(raw, dtype="<f4" if self._bits == 32 else "<f8").reshape(-1, ch)
        if self._bits == 24:
            b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
            v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
            v = np.where(v >= 0x800000, v - 0x1000000, v)
            return (v.astype(np.float64) / 8388608.0).reshape(-1, ch)
        dtype = "<i2" if self._bits == 16 else "<i4"
        scale = float(1 << (self._bits - 1))
        return (np.frombuffer(raw, dtype=dtype).astype(np.float64) / scale).reshape(-1, ch)

    def codec(self) -> str:
        if self._tag == _FLOAT:
            return "pcm_f32le" if self._bits == 32 else "pcm_f64le"
        return f"pcm_s{self._bits}le"
