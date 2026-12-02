"""Layout and frame drawing."""

import pytest
from PIL import Image, ImageDraw

from visrace import theme
from visrace.algorithms import Trace
from visrace.build import make_data
from visrace.render import (Runner, draw_frame, fit, grid_layout, stack_layout)

SIZES = [(1080, 1920), (1920, 1080), (1080, 1080), (540, 960)]


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_stacked_panels_stay_inside_the_frame_and_never_overlap(w, h, count):
    lay = stack_layout(w, h, count)
    for b in lay.panels:
        assert b.x >= 0 and b.y >= 0 and b.right <= w and b.bottom <= h
        assert b.w > 0 and b.h > 0
    for a, b in zip(lay.panels, lay.panels[1:]):
        assert a.bottom <= b.y
    assert lay.panels[-1].bottom <= lay.footer.y


@pytest.mark.parametrize("count,cols", [(9, 3), (4, 2), (6, 3), (2, 2)])
def test_grid_cells_stay_inside_the_frame(count, cols):
    lay = grid_layout(1920, 1080, count, cols)
    assert len(lay.panels) == count
    for b in lay.panels:
        assert b.x >= 0 and b.right <= 1920
        assert b.y >= 0 and b.bottom <= 1080
        assert b.bottom <= lay.footer.y


def _runners(keys=("bubble", "heap", "quick"), n=32):
    data = make_data(n, 1, "shuffle")
    return [Runner(Trace(k, data)) for k in keys], max(data)


def test_frame_has_the_requested_size_and_mode():
    runners, n_max = _runners()
    lay = stack_layout(540, 960, len(runners))
    im = draw_frame(lay, runners, "T", "sub", "foot", n_max, 0.5)
    assert im.size == (540, 960) and im.mode == "RGB"


def test_rendering_is_deterministic():
    """Two passes over the same trace must draw identical frames, or the audio
    pass and the video pass would describe different runs."""
    a, n_max = _runners()
    b, _ = _runners()
    lay = stack_layout(540, 960, 3)
    for r in a + b:
        r.step(120)
    one = draw_frame(lay, a, "T", "s", "f", n_max, 0.3).tobytes()
    two = draw_frame(lay, b, "T", "s", "f", n_max, 0.3).tobytes()
    assert one == two


def test_blind_mode_changes_what_is_drawn():
    runners, n_max = _runners()
    lay = stack_layout(540, 960, 3)
    plain = draw_frame(lay, runners, "T", "s", "f", n_max, 0.3, "race", False)
    blind = draw_frame(lay, runners, "T", "s", "f", n_max, 0.3, "race", True)
    assert plain.tobytes() != blind.tobytes()


def test_overlong_title_is_shrunk_to_fit():
    im = Image.new("RGB", (540, 960))
    d = ImageDraw.Draw(im)
    long_title = "AN EXTREMELY LONG TITLE THAT WOULD OTHERWISE RUN OFF THE EDGE"
    f = fit(d, long_title, 480, theme.display, 76, floor=12)
    assert d.textlength(long_title, font=f) <= 480


def test_sequential_ramp_is_monotone_in_lightness():
    """Bar colour encodes magnitude, so the ramp must never double back."""
    def lum(c):
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    lums = [lum(theme.ramp(i / 40)) for i in range(41)]
    assert all(b >= a - 0.5 for a, b in zip(lums, lums[1:]))
    assert theme.ramp(-1.0) == theme.ramp(0.0)
    assert theme.ramp(2.0) == theme.ramp(1.0)
