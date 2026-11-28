"""Drawing for the hold-Back chooser: a vertical switch whose knob follows the pointer.

Pure cairo/Pango, so it renders the same in the GTK popup and in an offscreen PNG.
The knob starts at the press point (top stop, dictation). Sliding the pointer down
carries it to the bottom stop (issue recording); releasing Back chooses. The knob
breathes with the mic level because dictation is already capturing while Back is held.
"""
import math

import gi
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

WIDTH, HEIGHT, SHADOW = 320, 232, 28  # logical px; the window adds SHADOW on every side
TRACK_TOP, TRACK_BOTTOM = 62, 170     # knob centre range inside the capsule
KNOB_X = 44                           # knob centre from the capsule's left edge
FONT = "Ubuntu Sans, Noto Sans, DejaVu Sans"
INK = (0.965, 0.955, 0.94)
RED = (1.0, 0.36, 0.33)
GLASS = (0.085, 0.09, 0.105)


def _rounded(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _text(cr, text, x, y, size, weight, rgba, spacing=0):
    layout = PangoCairo.create_layout(cr)
    font = Pango.FontDescription.from_string(f"{FONT} {size}px")
    font.set_weight(weight)
    layout.set_font_description(font)
    if spacing:
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_letter_spacing_new(int(spacing * Pango.SCALE)))
        layout.set_attributes(attrs)
    layout.set_text(text, -1)
    cr.set_source_rgba(*rgba)
    cr.move_to(x, y)
    PangoCairo.show_layout(cr, layout)
    return layout.get_pixel_size()


def _mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def draw(cr, travel=0.0, live=False, level=0.0):
    """Paint the switch at (SHADOW, SHADOW).

    travel: 0 = knob at the dictation stop, 1 = at the issue stop (clamped).
    """
    import cairo
    travel = max(0.0, min(1.0, travel))
    issue = travel >= 1.0
    cr.save()
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_rgba(0, 0, 0, 0)
    cr.paint()
    cr.restore()
    x0, y0, w, h = SHADOW, SHADOW, WIDTH, HEIGHT

    # Diffuse ambient shadow, offset down: many faint layers, no visible banding.
    for i in range(1, SHADOW + 1):
        t = i / SHADOW
        cr.set_source_rgba(0, 0, 0, 0.011 * (1 - t) ** 2)
        _rounded(cr, x0 - i * 0.8, y0 - i * 0.6 + 10, w + i * 1.6, h + i * 1.2, 30 + i)
        cr.fill()

    # Glass body with a faint top light.
    _rounded(cr, x0, y0, w, h, 30)
    body = cairo.LinearGradient(0, y0, 0, y0 + h)
    body.add_color_stop_rgba(0, *_mix(GLASS, (1, 1, 1), 0.06), 0.985)
    body.add_color_stop_rgba(1, *GLASS, 0.985)
    cr.set_source(body)
    cr.fill_preserve()
    cr.set_line_width(1)
    rim = cairo.LinearGradient(0, y0, 0, y0 + h)
    rim.add_color_stop_rgba(0, 1, 1, 1, 0.16)
    rim.add_color_stop_rgba(1, 1, 1, 1, 0.04)
    cr.set_source(rim)
    cr.stroke()

    # Track: white at the dictation stop, red at the issue stop.
    tx, ty0, ty1 = x0 + KNOB_X, y0 + TRACK_TOP, y0 + TRACK_BOTTOM
    _rounded(cr, tx - 3, ty0 - 3, 6, ty1 - ty0 + 6, 3)
    track = cairo.LinearGradient(0, ty0, 0, ty1)
    track.add_color_stop_rgba(0, *INK, 0.20)
    track.add_color_stop_rgba(1, *RED, 0.30)
    cr.set_source(track)
    cr.fill()
    for stop_y, rgb in ((ty0, INK), (ty1, RED)):
        cr.arc(tx, stop_y, 3.5, 0, 2 * math.pi)
        cr.set_source_rgba(*rgb, 0.5)
        cr.fill()

    # Knob, with a halo that breathes with the mic level while dictating.
    ky = ty0 + (ty1 - ty0) * travel
    tint = _mix(INK, RED, travel)
    halo = 15 + (8 * level if not issue else 4)
    glow = cairo.RadialGradient(tx, ky, 8, tx, ky, halo + 10)
    glow.add_color_stop_rgba(0, *tint, 0.38)
    glow.add_color_stop_rgba(1, *tint, 0.0)
    cr.set_source(glow)
    cr.arc(tx, ky, halo + 10, 0, 2 * math.pi)
    cr.fill()
    cr.arc(tx, ky, 11, 0, 2 * math.pi)
    cr.set_source_rgba(*tint, 1)
    cr.fill()
    if issue:  # the knob itself becomes the record / stop mark
        cr.set_source_rgba(*GLASS, 1)
        if live:
            _rounded(cr, tx - 4, ky - 4, 8, 8, 1.5)
        else:
            cr.arc(tx, ky, 4.5, 0, 2 * math.pi)
        cr.fill()

    # Labels at each stop; the chosen one is bright, the other recedes.
    lx = x0 + 80
    rows = ((ty0, "Dictate", "Keep talking", INK, 1 - travel),
            (ty1, "Stop issue recording" if live else "Record issue",
             "Finish and save the bundle" if live else "Screen, voice and clicks", RED, travel))
    for cy, title, sub, rgb, weight in rows:
        strength = 0.46 + 0.54 * (1.0 if (cy == ty1) == issue else weight * 0.4)
        title_rgb = _mix(INK, rgb, 0.55) if rgb is RED else INK
        _text(cr, title, lx, cy - 22, 21, Pango.Weight.SEMIBOLD, (*title_rgb, strength))
        _text(cr, sub, lx, cy + 4, 13, Pango.Weight.NORMAL, (*INK, 0.52 * strength))

    # One quiet instruction along the bottom edge.
    if issue:
        hint = "RELEASE TO STOP RECORDING" if live else "RELEASE TO START RECORDING"
    else:
        hint = "SLIDE DOWN TO STOP RECORDING" if live else "SLIDE DOWN TO RECORD AN ISSUE"
    _text(cr, hint, lx, y0 + h - 31, 11, Pango.Weight.MEDIUM, (*(RED if issue else INK), 0.62 if issue else 0.46),
          spacing=1.1)


def render_png(path, scale=2, **state):
    import cairo
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, int((WIDTH + 2 * SHADOW) * scale),
                                 int((HEIGHT + 2 * SHADOW) * scale))
    cr = cairo.Context(surface)
    cr.scale(scale, scale)
    draw(cr, **state)
    surface.write_to_png(str(path))
