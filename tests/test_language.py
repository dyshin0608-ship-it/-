"""Korean typeface switching and labels.

Groundwork for a Korean build of the video. Inter and JetBrains Mono carry no
Hangul at all -- Korean text in them renders as empty boxes, silently -- so the
switch has to swap every weight, not just the body font.
"""

import pytest
from PIL import Image, ImageDraw

from visrace import theme
from visrace.algorithms import ALGORITHMS, LABELS_KO, label_for

FACTORIES = ["display", "semibold", "regular", "mono", "mono_regular"]


@pytest.fixture(autouse=True)
def restore_language():
    """The typeface set is module state; never leak it into another test."""
    before = theme.language()
    yield
    theme.use_language(before)


def _draws(font, text: str) -> bool:
    """True when the font has real glyphs for text, not the .notdef box."""
    def shot(s):
        im = Image.new("L", (160, 90), 0)
        ImageDraw.Draw(im).text((5, 5), s, font=font, fill=255)
        return im.tobytes()
    return shot(text) not in (shot(""), shot(" "))


def test_english_is_the_default():
    assert theme.language() == "en"


@pytest.mark.parametrize("name", FACTORIES)
def test_every_weight_has_hangul_in_korean_mode(name):
    theme.use_language("ko")
    font = getattr(theme, name)(44)
    assert _draws(font, "가"), f"{name} cannot draw Hangul"


@pytest.mark.parametrize("name", FACTORIES)
def test_every_weight_still_has_latin_and_digits_in_korean_mode(name):
    """Numbers and algorithm counters stay on screen in the Korean build."""
    theme.use_language("ko")
    font = getattr(theme, name)(44)
    assert _draws(font, "A") and _draws(font, "7")


@pytest.mark.parametrize("name", FACTORIES)
def test_english_mode_is_unchanged_after_switching_back(name):
    original = getattr(theme, name)(40).getname()
    theme.use_language("ko")
    theme.use_language("en")
    assert getattr(theme, name)(40).getname() == original


def test_english_faces_cannot_draw_hangul():
    """The reason the switch exists: this fails silently without it."""
    assert not _draws(theme.display(44), "가")


def test_unknown_language_is_rejected():
    with pytest.raises(ValueError):
        theme.use_language("jp")


# ------------------------------------------------------------------ labels


def test_every_algorithm_has_a_korean_name():
    assert set(LABELS_KO) == set(ALGORITHMS)
    assert all(v.strip() for v in LABELS_KO.values())


def test_korean_names_are_distinct():
    assert len(set(LABELS_KO.values())) == len(LABELS_KO)


@pytest.mark.parametrize("key", list(ALGORITHMS))
def test_label_for_picks_the_language(key):
    assert label_for(key, "en") == ALGORITHMS[key][0]
    assert label_for(key, "ko") == LABELS_KO[key]
    assert label_for(key) == ALGORITHMS[key][0]


def test_korean_labels_are_written_in_hangul():
    for name in LABELS_KO.values():
        assert any("가" <= ch <= "힣" for ch in name), name
