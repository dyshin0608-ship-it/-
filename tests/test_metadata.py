"""Upload copy has hard platform limits and two lines that must never drop out."""

import argparse
import json

import pytest

from tools import metadata


def args(**over):
    base = dict(algos="bubble,heap,quick", mode="race", items=48,
                shape="shuffle", seconds=28.0, json=False)
    base.update(over)
    return argparse.Namespace(**base)


@pytest.mark.parametrize("mode", ["race", "rounds"])
@pytest.mark.parametrize("shape", ["shuffle", "reverse", "nearly", "fewunique"])
def test_every_title_fits_youtubes_limit(mode, shape):
    data = json.loads(metadata.build(args(mode=mode, shape=shape, json=True)))
    assert data["titles"]
    for t in data["titles"]:
        assert 0 < len(t) <= 100, t


def test_tag_field_stays_under_the_500_character_cap():
    data = json.loads(metadata.build(args(
        algos=",".join(["bubble", "cocktail", "gnome", "insertion", "selection",
                        "shell", "heap", "merge", "quick"]), json=True)))
    assert len(", ".join(data["tags"])) <= 500
    assert len(data["tags"]) == len(set(data["tags"]))


def test_description_states_that_nothing_is_third_party():
    """This line is the channel's standing claim about its own sourcing."""
    text = metadata.build(args())
    assert "No stock footage" in text
    assert "no licensed samples" in text


def test_description_lists_every_algorithm_in_the_run():
    text = metadata.build(args(algos="merge,shell"))
    assert "Merge Sort" in text and "Shell Sort" in text
    assert "Bubble Sort" not in text


def test_checklist_mentions_the_policy_that_actually_bites():
    assert "inauthentic-content" in metadata.CHECKLIST
    assert "different question" in metadata.CHECKLIST


def test_unknown_algorithm_is_rejected():
    with pytest.raises(SystemExit):
        metadata.build(args(algos="bubble,bogosort"))


def test_json_mode_is_valid_json():
    data = json.loads(metadata.build(args(json=True)))
    assert set(data) == {"titles", "description", "tags"}


@pytest.mark.parametrize("shape", ["reverse", "nearly", "fewunique"])
def test_shape_titles_read_as_noun_phrases(shape):
    """'on An Almost-Sorted Array' was a .title() call leaking into copy."""
    data = json.loads(metadata.build(args(shape=shape, json=True)))
    joined = " ".join(data["titles"])
    assert " An " not in joined and " A " not in joined
    assert metadata.SHAPE_TITLES[shape] in joined
