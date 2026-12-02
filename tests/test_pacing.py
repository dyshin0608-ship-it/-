"""Pacing decides whether the video has dead air at the end."""

import pytest

from visrace.algorithms import Trace
from visrace.build import make_data, plan
from visrace.render import Runner


@pytest.mark.parametrize("total,frames", [(1615, 750), (197, 144), (10, 7),
                                          (3793, 2010), (1, 30)])
def test_fractional_pacing_consumes_everything(total, frames):
    """The slowest algorithm has to finish on the last work frame. An earlier
    version rounded up and finished a third of the way in."""
    r = Runner(Trace("bubble", [1, 2, 3]))
    taken = sum(r.take(total / frames) for _ in range(frames))
    assert taken == total


def test_runner_finishes_exactly_at_the_end_of_the_work_window():
    data = make_data(48, 20261202, "shuffle")
    traces = [Trace(k, data) for k in ("bubble", "heap", "quick")]
    intro_f, work_f, hold_f, spf = plan(traces, 30, 28.0, 1.1, 2.8)
    runners = [Runner(t) for t in traces]
    for _ in range(work_f):
        for r in runners:
            r.step(r.take(spf))
    assert all(r.finished for r in runners), "every algorithm should be done"
    slowest = max(runners, key=lambda r: len(r.trace))
    assert slowest.cursor == len(slowest.trace)


def test_plan_reserves_intro_and_hold():
    traces = [Trace("quick", make_data(32, 1, "shuffle"))]
    intro_f, work_f, hold_f, spf = plan(traces, 30, 10.0, 1.0, 2.0)
    assert intro_f == 30 and hold_f == 60
    assert intro_f + work_f + hold_f == 300
    assert spf > 0


def test_runner_load_resets_position_but_keeps_totals():
    data = make_data(24, 2, "shuffle")
    r = Runner(Trace("bubble", data))
    r.step(50)
    before = r.ops
    r.rounds = 1
    r.load(Trace("bubble", make_data(24, 3, "shuffle")))
    assert r.cursor == 0 and not r.heat and not r.writes
    assert r.ops == before, "cumulative ops must survive a new array"
    assert r.rounds == 1


@pytest.mark.parametrize("seconds,fps", [(3.0, 24), (2.0, 30), (1.5, 60),
                                         (5.0, 24), (28.0, 30)])
def test_a_render_is_exactly_as_long_as_requested(seconds, fps):
    """A short render used to come out LONGER than asked for: the intro and
    hold did not fit, the work phase collapsed to one frame, and the whole
    run happened in a single frame."""
    traces = [Trace("bubble", make_data(32, 1, "shuffle"))]
    intro_f, work_f, hold_f, spf = plan(traces, fps, seconds, 1.1, 2.8)
    assert intro_f + work_f + hold_f == max(3, round(seconds * fps))
    assert work_f >= 1 and intro_f >= 1 and hold_f >= 1


@pytest.mark.parametrize("seconds,fps", [(3.0, 24), (2.0, 30), (1.5, 60)])
def test_the_run_itself_keeps_most_of_a_short_render(seconds, fps):
    traces = [Trace("bubble", make_data(32, 1, "shuffle"))]
    intro_f, work_f, hold_f, _ = plan(traces, fps, seconds, 1.1, 2.8)
    total = intro_f + work_f + hold_f
    assert work_f / total >= 0.35, "the race must not be squeezed out"


def test_same_frame_finishers_are_ranked_by_work_not_argument_order():
    from visrace.build import award
    data = make_data(40, 1, "shuffle")
    runners = [Runner(Trace(k, data)) for k in ("bubble", "quick", "heap")]
    for r in runners:
        r.step(len(r.trace))
    assert award(runners, 0) == 3
    by_rank = sorted(runners, key=lambda r: r.rank)
    assert [r.trace.key for r in by_rank] == ["quick", "heap", "bubble"]


def test_award_continues_from_an_existing_rank():
    from visrace.build import award
    data = make_data(24, 1, "shuffle")
    runners = [Runner(Trace(k, data)) for k in ("merge", "shell")]
    assert award(runners, 2) == 4
    assert sorted(r.rank for r in runners) == [3, 4]
