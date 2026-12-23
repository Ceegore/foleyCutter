"""The controller's protocol pipes are private to it.

Background (found with a time trace, then confirmed by experiment): the
controller reads requests with a blocking read on its stdin pipe. On Windows a
child process is handed the parent's standard handles, and a pipe with a
synchronous read pending blocks every other operation on it. The analysis
worker touches stdin while Python starts, so it froze until the next request
arrived: a batch only advanced while the UI happened to be polling. The same
sharing let a stray ``print`` in any child write into the response pipe.

Real processes, no mocks.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
import wave
from pathlib import Path

import numpy as np
import pytest

from test_rpc_product import ControllerProcess, ENGINE, _load_tools

RATE = 48000


def _three_hits(dst: Path) -> None:
    rng = np.random.default_rng(7)
    x = rng.standard_normal(4 * RATE) * 10 ** (-66 / 20)
    for at in (0.8, 1.9, 3.0):
        n = int(RATE * 0.25)
        burst = rng.standard_normal(n) * np.exp(-np.arange(n) / (RATE * 0.04)) * 0.4
        x[int(at * RATE):int(at * RATE) + n] += burst
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(np.clip(x * 32767, -32768, 32767).astype("<i2").tobytes())


def test_batch_finishes_without_request_traffic() -> None:
    """Start a batch, then stay silent. One status call per 20 s must be enough
    to see it finish; before the fix the worker sat frozen between requests."""
    _load_tools()
    tmp = Path(tempfile.mkdtemp(prefix="foley-idle-"))
    wav = tmp / "three_hits.wav"
    _three_hits(wav)
    ctl = ControllerProcess()
    try:
        ctl.ok("hello", {"protocol_version": 1})
        ctl.ok("project.create", {"root": str(tmp / "project"), "name": "idle"})
        imp = ctl.ok("import.commit", {"paths": [str(wav)], "copy_mode": "copy", "recurse": False,
                                       "mutation_token": "i-" + uuid.uuid4().hex})
        assert not imp["errors"], imp
        created = ctl.ok("batch.create", {"assignment_ids": [imp["items"][0]["assignment_id"]],
                                          "profile": "general",
                                          "mutation_token": "c-" + uuid.uuid4().hex})
        ctl.ok("batch.start", {"batch_id": created["batch_id"],
                               "mutation_token": "s-" + uuid.uuid4().hex})
        status = {}
        polls = 0
        for _ in range(9):                      # at most 9 requests in 3 minutes
            time.sleep(20)
            status = ctl.ok("batch.status", {"batch_id": created["batch_id"]})
            polls += 1
            if status["state"] in ("completed", "completed_with_issues", "cancelled", "interrupted"):
                break
        assert status.get("state") == "completed", (polls, status)
        assert status["items"][0]["candidate_count"] == 3, status
        names = [c["name"] for c in ctl.ok("candidates.list", {"limit": 10, "offset": 0})["items"]]
        assert sorted(names) == ["three_hits_v001.wav", "three_hits_v002.wav", "three_hits_v003.wav"]
    finally:
        ctl.close()


_PROBE = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
from foley_engine.__main__ import _private_protocol_streams
reader, writer = _private_protocol_streams()
# What a child process (or a library that prints) can reach now:
os.write(1, b"stray print\n")                       # must not reach the response pipe
leaked = os.read(0, 16)                              # must not block and must see nothing
writer.write(b'{"protocol":"line"}\n'); writer.flush()
first = reader.readline()                            # the real request pipe still works
writer.write(b"got:" + first); writer.flush()
writer.write(("fd0=%r inheritable_in=%s inheritable_out=%s\n" % (
    leaked, os.get_inheritable(reader.fileno()), os.get_inheritable(writer.fileno()))).encode())
writer.flush()
"""


def test_protocol_pipes_are_private_and_not_inherited() -> None:
    proc = subprocess.Popen([sys.executable, "-B", "-c", _PROBE, str(ENGINE)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = proc.communicate(b"request-1\n", timeout=120)
    assert proc.returncode == 0, err.decode("utf-8", "replace")
    lines = out.decode("utf-8").splitlines()
    assert lines == ['{"protocol":"line"}', "got:request-1",
                     "fd0=b'' inheritable_in=False inheritable_out=False"], (lines, err)
    assert b"stray print" in err and b"stray print" not in out


def test_replaced_streams_are_left_alone(monkeypatch) -> None:
    """Embedded use and tests replace sys.stdin/sys.stdout; then the real
    descriptors are not the controller's to rearrange."""
    from foley_engine import __main__ as main

    class Fake:
        def __init__(self):
            self.buffer = object()

    fake_in, fake_out = Fake(), Fake()
    monkeypatch.setattr(sys, "stdin", fake_in)
    monkeypatch.setattr(sys, "stdout", fake_out)
    before = (os.fstat(0).st_mode, os.fstat(1).st_mode)
    assert main._private_protocol_streams() == (fake_in.buffer, fake_out.buffer)
    assert (os.fstat(0).st_mode, os.fstat(1).st_mode) == before
