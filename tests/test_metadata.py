"""Upload copy has hard platform limits and two lines that must never drop out."""

import argparse
import json

import pytest

from tools import metadata


def args(**over):
    base = dict(algos="bubble,heap,quick", mode="race", items=48,
                shape="shuffle", lang="en", json=False)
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


def test_unknown_algorithm_is_rejected():
    with pytest.raises(SystemExit):
        metadata.build(args(algos="bubble,bogosort"))


def test_json_mode_is_valid_json():
    data = json.loads(metadata.build(args(json=True)))
    assert set(data) == {"lang", "titles", "description", "tags"}
    assert data["lang"] == "en"


@pytest.mark.parametrize("shape", ["reverse", "nearly", "fewunique"])
def test_shape_titles_read_as_noun_phrases(shape):
    """'on An Almost-Sorted Array' was a .title() call leaking into copy."""
    data = json.loads(metadata.build(args(shape=shape, json=True)))
    joined = " ".join(data["titles"])
    assert " An " not in joined and " A " not in joined
    assert metadata.SHAPE_TITLES["en"][shape] in joined


# ------------------------------------------------------------- localisation


@pytest.mark.parametrize("lang", list(metadata.LANGS))
@pytest.mark.parametrize("mode", ["race", "rounds"])
@pytest.mark.parametrize("shape", ["shuffle", "reverse", "nearly", "fewunique"])
def test_every_language_stays_inside_the_platform_limits(lang, mode, shape):
    data = json.loads(metadata.build(
        args(lang=lang, mode=mode, shape=shape, json=True)))
    for t in data["titles"]:
        assert 0 < len(t) <= 100, (lang, t)
    assert len(", ".join(data["tags"])) <= 500
    assert len(data["description"]) <= 5000


def test_korean_copy_is_actually_korean():
    data = json.loads(metadata.build(args(lang="ko", json=True)))
    joined = " ".join(data["titles"]) + data["description"]
    assert any("가" <= ch <= "힣" for ch in joined)
    assert "버블 정렬" in joined and "퀵 정렬" in joined


def test_korean_keeps_the_english_algorithm_names_for_searchability():
    """The names stay on screen in English, so the Korean description pairs
    both: Korean search matches one, the video shows the other."""
    text = metadata.build(args(lang="ko"))
    assert "버블 정렬 (Bubble Sort)" in text


def test_every_language_carries_the_sourcing_claim():
    assert "No stock footage" in metadata.build(args(lang="en"))
    assert "스톡 영상" in metadata.build(args(lang="ko"))


def test_both_checklists_name_the_policy_that_bites():
    """The policy's own heading is "Generic or Repetitive Content"; the
    rename to "inauthentic content" is only mentioned in a dated note."""
    assert "Generic or Repetitive Content" in metadata.CHECKLIST["en"]
    assert "different question" in metadata.CHECKLIST["en"]
    assert "획일적" in metadata.CHECKLIST["ko"]
    assert "채널 단위" in metadata.CHECKLIST["ko"]


def test_checklists_tell_you_to_disclose_the_synthesised_narration():
    """YouTube does not say whether a generic synthetic narrator counts as
    realistic, and states that disclosing costs nothing. Guessing no is the
    only choice with a downside."""
    assert "disclosure" in metadata.CHECKLIST["en"].lower()
    assert "narration" in metadata.CHECKLIST["en"]
    assert "공개" in metadata.CHECKLIST["ko"]
    assert "내레이션" in metadata.CHECKLIST["ko"]


def test_both_descriptions_explain_what_a_bar_is():
    """A viewer who does not already know what sorting visualisation is has
    to be able to work it out from the description alone."""
    assert "Each bar is one number" in metadata.build(args(lang="en"))
    assert "막대 하나가 숫자 하나" in metadata.build(args(lang="ko"))


def test_unknown_language_is_rejected():
    with pytest.raises(SystemExit):
        metadata.build(args(lang="jp"))


def test_korean_tags_have_no_duplicates():
    data = json.loads(metadata.build(args(lang="ko", json=True)))
    assert len(data["tags"]) == len(set(data["tags"]))
