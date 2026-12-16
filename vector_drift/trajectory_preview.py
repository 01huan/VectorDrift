"""Trajectory preview: where the next launch goes in its first PREVIEW_SECONDS.

A pure function, no pygame: it flies a Flight that the caller built exactly
like a real launch (GameScene._build_flight, with copies of the pickups) for
up to ``seconds`` of flight time, one physics step at a time, and returns the
ship's position after every step. Nothing else is touched: no lives, no
pickups of the run, no sounds, no replay. Active abilities are never used
(the preview assumes no key is pressed).

If the flight ends sooner (reached, out of bounds, flung, diverged, time up)
the points stop where it ended. A teleport (wormhole) is kept as a break in
``breaks``, so drawing the path never joins the two ends of a jump.
"""

from dataclasses import dataclass

from . import config
from .physics import Outcome


@dataclass(frozen=True)
class TrajectoryPreview:
    """``points[i]`` is the ship's (x, y) after ``i`` steps of ``dt`` (points[0]: the launch point).

    ``outcome`` is how the flight ended within the preview, or
    Outcome.RUNNING if it was still flying when the preview time ran out.
    ``breaks`` holds the index of each point right after a teleport: the
    path is not joined from points[b - 1] to points[b].
    """
    points: tuple
    dt: float
    outcome: Outcome
    breaks: tuple = ()

    def sampled(self, every_s):
        """The points every ``every_s`` seconds of flight (the launch point first)."""
        stride = max(1, round(every_s / self.dt))
        return self.points[::stride]

    def strokes(self, every_s=None):
        """Points as strokes, split where the ship teleported.

        A stroke is a run of points to draw as one path; each teleport ends
        one and starts the next at the first point kept after it. Without
        ``every_s`` every point is kept, so the path follows the curve the
        ship really flew (one straight move per physics step) instead of
        chords between the dots; with it, every ``every_s`` seconds.
        """
        if not self.points:
            return ()
        stride = 1 if every_s is None else max(1, round(every_s / self.dt))
        breaks = set(self.breaks)
        strokes = [[self.points[0]]]
        for i in range(stride, len(self.points), stride):
            if any(i - stride < b <= i for b in breaks):
                strokes.append([])
            strokes[-1].append(self.points[i])
        return tuple(tuple(stroke) for stroke in strokes if stroke)


def compute_preview(flight, seconds=None):
    """Fly ``flight`` (a fresh, unshared Flight) for up to ``seconds``; a TrajectoryPreview.

    ``seconds`` defaults to config.PREVIEW_SECONDS. A flight that raises while
    stepping ends as DIVERGED, as it does in the game.
    """
    if seconds is None:
        seconds = config.PREVIEW_SECONDS
    steps = max(0, round(seconds / flight.dt))
    points = [(flight.x, flight.y)]
    breaks = []
    for _ in range(steps):
        if not flight.running:
            break
        teleports = flight.teleports      # cumulative: the step's own jump is the difference
        try:
            flight.step()
        except Exception:  # noqa: BLE001 - the game ends such a flight as DIVERGED too
            flight.outcome = Outcome.DIVERGED
            break
        if flight.teleports != teleports:
            breaks.append(len(points))
        points.append((flight.x, flight.y))
    return TrajectoryPreview(tuple(points), flight.dt, flight.outcome, tuple(breaks))


__all__ = ["TrajectoryPreview", "compute_preview"]
