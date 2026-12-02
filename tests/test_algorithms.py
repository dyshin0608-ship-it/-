"""The algorithms must actually sort. Everything downstream assumes it."""

import itertools

import pytest

from visrace.algorithms import ALGORITHMS, Trace, replay
from visrace.build import make_data

SHAPES = ["shuffle", "reverse", "nearly", "fewunique"]
SEEDS = [1, 7, 20261202]


@pytest.mark.parametrize("key,shape,seed",
                         list(itertools.product(ALGORITHMS, SHAPES, SEEDS)))
def test_sorts_correctly(key, shape, seed):
    data = make_data(40, seed, shape)
    trace = Trace(key, data)
    assert trace.final == sorted(data)
    assert trace.initial == data, "the trace must not mutate the caller's data"


@pytest.mark.parametrize("key", list(ALGORITHMS))
def test_replay_reconstructs_the_final_array(key):
    """Rendering replays events rather than re-running the sort, so the two
    must agree exactly or the last frame would disagree with the standings."""
    data = make_data(32, 3, "shuffle")
    trace = Trace(key, data)
    states = list(replay(trace))
    assert len(states) == len(trace) + 1
    assert states[0] == data
    assert states[-1] == sorted(data)


@pytest.mark.parametrize("key", list(ALGORITHMS))
def test_counters_match_the_event_stream(key):
    data = make_data(32, 5, "shuffle")
    trace = Trace(key, data)
    cmps = sum(1 for ev, _ in trace.frames if ev[0] == "cmp")
    writes = sum(2 if ev[0] == "swap" else 1
                 for ev, _ in trace.frames if ev[0] in ("swap", "set"))
    assert (cmps, writes) == (trace.comparisons, trace.writes)


@pytest.mark.parametrize("key", list(ALGORITHMS))
def test_event_indices_stay_in_range(key):
    data = make_data(24, 11, "shuffle")
    trace = Trace(key, data)
    for ev, touched in trace.frames:
        for idx in touched:
            assert 0 <= idx < len(data), f"{key} touched index {idx}"


def test_single_element_and_empty_inputs():
    for n in (0, 1, 2):
        data = list(range(n, 0, -1))
        for key in ALGORITHMS:
            assert Trace(key, data).final == sorted(data), f"{key} with n={n}"


def test_known_complexity_ordering_holds_on_average():
    """Quick/merge/heap must beat the quadratic sorts at a size where the
    difference is supposed to show -- a guard against an instrumentation bug
    that silently skips work."""
    data = make_data(96, 42, "shuffle")
    fast = max(len(Trace(k, data)) for k in ("quick", "merge", "heap"))
    slow = min(len(Trace(k, data)) for k in ("bubble", "selection", "gnome"))
    assert fast < slow
