"""The plan linter is the channel's safety gate, so it is tested on
deliberately broken plans -- a gate that never fails anything is theatre."""

import copy
import json
from pathlib import Path

import pytest

from tools import lint_plan

PLAN_PATH = Path(__file__).resolve().parent.parent / "plans" / "episodes.json"


@pytest.fixture(scope="module")
def plan():
    return json.loads(PLAN_PATH.read_text(encoding="utf-8"))


def test_shipped_plan_is_clean(plan):
    report = lint_plan.lint(plan)
    assert report.errors == []
    assert report.warnings == []


def test_shipped_plan_has_thirty_distinct_episodes(plan):
    ids = [e["id"] for e in plan["episodes"]]
    assert len(ids) == len(set(ids)) == 30


def test_upload_order_is_a_permutation_of_the_catalogue(plan):
    assert sorted(plan["upload_order"]) == sorted(e["id"] for e in plan["episodes"])


def test_upload_order_never_repeats_an_axis_back_to_back(plan):
    axis = {e["id"]: e["axis"] for e in plan["episodes"]}
    seq = [axis[i] for i in plan["upload_order"]]
    assert all(a != b for a, b in zip(seq, seq[1:]))


# ---------------------------------------------------------------- negatives


def _broken(plan, mutate):
    p = copy.deepcopy(plan)
    mutate(p)
    return lint_plan.lint(p)


def test_catches_two_episodes_with_identical_render_settings(plan):
    def mutate(p):
        p["episodes"][1]["render"] = copy.deepcopy(p["episodes"][0]["render"])
    errs = _broken(plan, mutate).errors
    assert any("same video twice" in e for e in errs)


def test_catches_a_duplicated_question(plan):
    def mutate(p):
        p["episodes"][2]["question"] = p["episodes"][0]["question"]
    assert any("duplicate question" in e for e in _broken(plan, mutate).errors)


def test_catches_template_shaped_questions(plan):
    """"Which sort is fastest?" is a template slot: it says nothing another
    episode could not also say, and it is too thin for the similarity check
    to compare, so it is rejected on its own."""
    def mutate(p):
        p["episodes"][0]["question"] = "Which sorting algorithm is the fastest?"
        p["episodes"][5]["question"] = "Which algorithm is fastest of them all?"
    errs = _broken(plan, mutate).errors
    assert sum("too generic" in e for e in errs) == 2


def test_catches_near_duplicate_questions(plan):
    def mutate(p):
        p["episodes"][0]["question"] = (
            "Does an almost-sorted input change which algorithm finishes first?")
        p["episodes"][5]["question"] = (
            "Does an almost-sorted input change which algorithm wins first?")
    errs = _broken(plan, mutate).errors
    assert any("alike" in e for e in errs)


def test_every_shipped_question_carries_enough_distinguishing_words(plan):
    for e in plan["episodes"]:
        content = lint_plan.tokens(e["question"])
        assert len(content) >= lint_plan.MIN_CONTENT_WORDS, (e["id"], content)


def test_catches_a_missing_upload_order(plan):
    assert any("upload_order" in e
               for e in _broken(plan, lambda p: p.pop("upload_order")).errors)


def test_catches_an_incomplete_upload_order(plan):
    def mutate(p):
        p["upload_order"] = p["upload_order"][:-1]
    assert any("missing episode" in e for e in _broken(plan, mutate).errors)


def test_catches_three_of_one_axis_in_a_row(plan):
    def mutate(p):
        axis = {e["id"]: e["axis"] for e in p["episodes"]}
        same = [i for i in p["upload_order"] if axis[i] == "head-to-head"]
        rest = [i for i in p["upload_order"] if axis[i] != "head-to-head"]
        p["upload_order"] = same + rest
    errs = _broken(plan, mutate).errors
    assert any("in a row from axis" in e for e in errs)


def test_catches_an_unknown_algorithm(plan):
    def mutate(p):
        p["episodes"][0]["render"]["algos"] = ["bogosort"]
    assert any("unknown algorithm" in e for e in _broken(plan, mutate).errors)


def test_catches_an_invalid_preset_and_shape(plan):
    def mutate(p):
        p["episodes"][0]["render"]["preset"] = "imax"
        p["episodes"][1]["render"]["shape"] = "spiral"
    errs = _broken(plan, mutate).errors
    assert any("preset" in e for e in errs) and any("shape" in e for e in errs)


def test_catches_a_title_over_youtubes_limit(plan):
    def mutate(p):
        p["episodes"][0]["title"] = "x" * 101
    assert any("over YouTube" in e for e in _broken(plan, mutate).errors)


def test_catches_a_missing_field(plan):
    def mutate(p):
        del p["episodes"][0]["question"]
    assert any("missing field" in e for e in _broken(plan, mutate).errors)


def test_main_exits_non_zero_on_a_broken_plan(plan, tmp_path, capsys):
    bad = copy.deepcopy(plan)
    bad["episodes"][1]["render"] = copy.deepcopy(bad["episodes"][0]["render"])
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    assert lint_plan.main(["--plan", str(path)]) == 1
    assert lint_plan.main(["--plan", str(PLAN_PATH)]) == 0
