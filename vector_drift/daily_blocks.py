"""A daily challenge's reference answer written as field blocks.

An answer drawn as blocks carries them itself (DailyField.blocks). Every other
daily answer is linear, Fx = a + b*x + c*y and Fy = d + e*x + f*y
(daily_level.DailyField.coeffs = (a, b, c, d, e, f)), and each template maps
onto one to three blocks:

    template     answer                          blocks
    swing        Fx = a, Fy = d + f*y (f < 0)    Push(a, d), Pull(axis y, c 0, m 0, k -f)
    side_swing   Fx = a + b*x (b < 0), Fy = d    Push(a, d), Pull(axis x, c 0, m 0, k -b)
    parabola     Fx = a, Fy = d + e*x            Push(a, d), Ramp(target Fy, var x, c 0, k e)
    rotation     Fx = a + c*y, Fy = d + e*x      Push(a, d), Swirl around (0, 0):
                 (c and e of opposite signs)       e > 0: ccw, sx -c, sy e
                                                   e < 0: cw,  sx c,  sy -e
    two_axis     Fx = a + b*x, Fy = d + f*y      Push(a, d), one block for x and one for y:
                                                   coefficient < 0: Pull(axis, k = |coefficient|)
                                                   coefficient > 0: Ramp(target, var, k = coefficient)

Push comes first and only when a or d is not 0. Every coefficient the
generator draws lies on the blocks' slider grids, so no parameter is snapped
and compose() of the blocks flies the same field as the answer (the tests
check every answer the generator can draw).

Pure Python: no pygame.
"""

from .field_blocks import Block


def _push(a, d):
    return (Block("push", params={"fx": a, "fy": d}),) if a or d else ()


def _axis_block(axis, coeff):
    """``coeff * axis`` on its own component: Pull when it pulls back, Ramp when it pushes out."""
    if coeff < 0:
        return Block("pull", options={"axis": axis}, params={"c": 0, "m": 0, "k": -coeff})
    return Block("ramp", options={"target": "f" + axis, "var": axis}, params={"c": 0, "k": coeff})


def _swirl(c, e):
    if e > 0:
        return Block("swirl", options={"direction": "ccw"},
                     params={"a": 0, "b": 0, "sx": -c, "sy": e})
    return Block("swirl", options={"direction": "cw"},
                 params={"a": 0, "b": 0, "sx": c, "sy": -e})


def blocks_for_field(field):
    """The blocks of a daily answer (a daily_level.DailyField), as a tuple of Block.

    The answer's own blocks when it carries them, otherwise the mapping above.
    ValueError for a template this module does not know.
    """
    if field.blocks:
        return tuple(field.blocks)
    a, b, c, d, e, f = field.coeffs
    template = field.template
    if template == "swing":
        rest = (_axis_block("y", f),)
    elif template == "side_swing":
        rest = (_axis_block("x", b),)
    elif template == "parabola":
        rest = (Block("ramp", options={"target": "fy", "var": "x"}, params={"c": 0, "k": e}),)
    elif template == "rotation":
        rest = (_swirl(c, e),)
    elif template == "two_axis":
        rest = (_axis_block("x", b), _axis_block("y", f))
    else:
        raise ValueError(f"no blocks for daily template {template!r}")
    return _push(a, d) + rest


__all__ = ["blocks_for_field"]
