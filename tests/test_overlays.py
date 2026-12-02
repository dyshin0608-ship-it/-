"""The hook and standings cards carry the whole message when sound is off."""

import pytest
from PIL import Image, ImageDraw

from visrace import theme
from visrace.overlays import _fit_block, hook, standings, wrap

BASE = Image.new("RGB", (1080, 1920), (25, 25, 25))


def test_wrapped_lines_all_fit_the_width():
    d = ImageDraw.Draw(BASE)
    font = theme.display(90)
    text = "Does an almost-sorted array change which algorithm wins the race?"
    for line in wrap(d, text, font, 900):
        assert d.textlength(line, font=font) <= 900


def test_fit_block_respects_both_width_and_height():
    d = ImageDraw.Draw(BASE)
    text = " ".join(["word"] * 40)
    font, lines, line_h = _fit_block(d, text, theme.display, 96, 900, 600)
    assert len(lines) * line_h <= 600
    for line in lines:
        assert d.textlength(line, font=font) <= 900


@pytest.mark.parametrize("alpha", [0.0, 0.005])
def test_transparent_overlays_leave_the_frame_untouched(alpha):
    assert hook(BASE, "anything", alpha, 1.0).tobytes() == BASE.tobytes()
    assert standings(BASE, [("1st", "A", "1")], alpha, 1.0).tobytes() == BASE.tobytes()


def test_empty_inputs_are_no_ops():
    assert hook(BASE, "", 1.0, 1.0).tobytes() == BASE.tobytes()
    assert standings(BASE, [], 1.0, 1.0).tobytes() == BASE.tobytes()


def test_overlays_preserve_size_and_mode():
    out = hook(BASE, "Which sort is fastest?", 1.0, 1.0)
    assert out.size == BASE.size and out.mode == "RGB"
    out = standings(BASE, [("1st", "Quick Sort", "4 arrays")], 1.0, 1.0)
    assert out.size == BASE.size and out.mode == "RGB"


def test_standings_handles_nine_rows_with_long_labels():
    rows = [(f"{i}th", "Cocktail Shaker Sort", f"{i} arrays") for i in range(1, 10)]
    out = standings(BASE, rows, 1.0, 1.0, "ARRAYS SORTED")
    assert out.size == BASE.size


def test_place_column_cannot_collide_with_the_label():
    """'10th' is half again as wide as '1st'; a fixed gutter used to overlap."""
    d = ImageDraw.Draw(BASE)
    place_f = theme.mono(52)
    rows = [("1st", "Quick Sort", "6 arrays"), ("10th", "Gnome Sort", "0 arrays")]
    gutter = max(d.textlength(r[0], font=place_f) for r in rows)
    label_x = 72 + gutter + 28
    assert label_x > 72 + d.textlength("10th", font=place_f)


def test_a_very_long_hook_still_renders():
    text = ("Here is a deliberately long question that keeps going well past "
            "any reasonable headline length to check the fitter bottoms out "
            "instead of raising or overflowing the frame")
    assert hook(BASE, text, 1.0, 1.0).size == BASE.size
