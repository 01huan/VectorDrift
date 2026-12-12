"""Replay timeline: frame-time lookup, seeking, and the scrubber drawing."""

import math
import sys
from bisect import bisect_right

import pygame

from .. import config
from ..config import px

# Cap on event ticks drawn per frame: a corrupted record can hold thousands.
MAX_EVENT_MARKS = 200


def _rm():
    return sys.modules["vector_drift.scenes.replay"]


def draw_text(*a, **k):
    """Late-bound so tests can monkeypatch ``scenes.replay.draw_text``."""
    return _rm().draw_text(*a, **k)


class ReplayTimelineMixin:

    @staticmethod
    def _make_frame_times(frames):
        times = [float(frame.t) for frame in frames]
        if all(later > earlier for earlier, later in zip(times, times[1:])):
            return times
        start = times[0] if times else 0.0
        return [start + i / config.FPS for i in range(len(frames))]

    def _seek_index(self, index):
        frame = self.player.seek(index)
        if frame is not None and self._frame_times:
            self._playback_time = self._frame_times[self.player.index]
        return frame

    def _sync_index_to_time(self):
        if not self._frame_times:
            return
        self._playback_time = max(self._frame_times[0],
                                  min(self._frame_times[-1], self._playback_time))
        index = bisect_right(self._frame_times, self._playback_time) - 1
        self.player.seek(max(0, index))

    def _seek_time(self, fraction):
        """Seek playback to a 0..1 position along the timeline."""
        if not self._frame_times:
            return
        fraction = max(0.0, min(1.0, float(fraction)))
        start = self._frame_times[0]
        end = self._frame_times[-1]
        self._playback_time = start + (end - start) * fraction
        self._sync_index_to_time()
        self._sync_pickups_to_current()
        self.paused = True
        try:
            self.player.pause()
        except Exception:
            pass

    def seek_time(self, fraction):
        return self._seek_time(fraction)

    def seek_to(self, fraction):
        return self._seek_time(fraction)

    def _timeline_fraction(self):
        if not self._frame_times:
            return 0.0
        start = self._frame_times[0]
        end = self._frame_times[-1]
        if end <= start:
            return 0.0
        return (self._playback_time - start) / (end - start)

    def _timeline_hit(self, pos):
        rect = getattr(self, "timeline_rect", None)
        if rect is None:
            return False
        # Generous hit area around the bar.
        hit = rect.inflate(0, px(20))
        return hit.collidepoint(pos)

    def _timeline_x(self, rect, start_t, end_t, when):
        """Track x for a flight time, or None when it is outside the record."""
        if end_t <= start_t:
            return None
        try:
            when = float(when)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(when):
            return None
        fraction = (when - start_t) / (end_t - start_t)
        if fraction < 0.0 or fraction > 1.0:
            return None
        return rect.x + int(rect.w * fraction)

    def _timeline_marks(self, rect, start_t, end_t):
        """(x, colour, above) for the recorded events, in flight order.

        Abilities mark above the track, pickups below it: the same events the
        playback re-simulates (ability flashes, coins, shockwaves), so the bar
        doubles as an overview of what has happened so far.  Pickup marks fill
        in as playback advances; ability marks are known from the record.
        Pure layout, so tests can check it without a display.
        """
        marks = []

        def mark(when, color, above):
            if len(marks) >= MAX_EVENT_MARKS:
                return
            x = self._timeline_x(rect, start_t, end_t, when)
            if x is not None:
                marks.append((x, color, above))

        for event in getattr(self, "_ability_events", ()) or ():
            if isinstance(event, dict):
                mark(event.get("t"), config.ACCENT, True)
        for event in getattr(self, "_pickup_sync_events", ()) or ():
            if not isinstance(event, dict):
                continue
            kind = event.get("kind")
            if kind == "money":
                mark(event.get("t"), config.TRAIL, False)
            elif kind == "shockwave":
                mark(event.get("t"), config.WARNING, False)
        marks.sort(key=lambda m: m[0])           # abilities and pickups interleaved
        return marks

    def _draw_timeline_marks(self, surface, rect, start_t, end_t):
        """Draw the event ticks returned by :meth:`_timeline_marks`."""
        for x, color, above in self._timeline_marks(rect, start_t, end_t):
            y = rect.y - px(6) if above else rect.bottom + px(2)
            pygame.draw.rect(surface, color, pygame.Rect(x - px(1), y, px(2), px(4)),
                             border_radius=px(1))

    def _draw_timeline_hover(self, surface, rect):
        """A ghost line and its time under the mouse while it rests on the bar."""
        if not self._frame_times:
            return
        if self._dragging_timeline or self._timeline_dragging:
            return
        pos = getattr(self, "_mouse_pos", (-1, -1))
        if not (rect.x <= pos[0] <= rect.right and rect.y - px(12) <= pos[1] <= rect.bottom + px(12)):
            return
        start_t, end_t = self._frame_times[0], self._frame_times[-1]
        fraction = (pos[0] - rect.x) / max(1, rect.w)
        when = start_t + (end_t - start_t) * max(0.0, min(1.0, fraction))
        pygame.draw.line(surface, config.TEXT_FAINT, (pos[0], rect.y - px(4)),
                         (pos[0], rect.bottom + px(4)), max(1, px(1)))
        draw_text(surface, f"{when:.2f} s", (pos[0], rect.y - px(10)), 10,
                  config.TEXT_DIM, anchor="midbottom")

    def _draw_timeline(self, surface):
        rect = self.timeline_rect
        card = getattr(self, "timeline_card_rect", None)
        if card is None:
            card = rect.inflate(px(40), px(56))
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(8))
        pygame.draw.rect(surface, config.PANEL_EDGE, card, width=max(1, px(1)),
                         border_radius=px(8))

        if not self._frame_times:
            # Empty track when there is nothing to seek.
            pygame.draw.rect(surface, config.PANEL_EDGE, rect, border_radius=px(4))
            draw_text(surface, "-- / -- s", (card.x + px(20), card.y + px(18)), 14,
                      config.TEXT_FAINT, anchor="midleft")
            return

        start_t, end_t = self._frame_times[0], self._frame_times[-1]
        frac = max(0.0, min(1.0, self._timeline_fraction()))

        # Track background, then the filled part up to the playhead.
        pygame.draw.rect(surface, config.PANEL_EDGE, rect, border_radius=px(4))
        fill_w = int(rect.w * frac)
        if fill_w > 0:
            pygame.draw.rect(surface, config.ACCENT,
                             pygame.Rect(rect.x, rect.y, fill_w, rect.h),
                             border_radius=px(4))

        self._draw_timeline_marks(surface, rect, start_t, end_t)
        self._draw_timeline_hover(surface, rect)

        # Playhead: a line through the track and a two-tone knob.
        ph_x = rect.x + fill_w
        pygame.draw.line(surface, config.ACCENT, (ph_x, rect.y - px(8)),
                         (ph_x, rect.bottom + px(8)), max(1, px(2)))
        pygame.draw.circle(surface, config.ACCENT, (ph_x, rect.centery), px(6))
        pygame.draw.circle(surface, config.TEXT, (ph_x, rect.centery), px(3))

        # Time labels: now on the left, the record's length on the right.
        draw_text(surface, f"{self._playback_time:.2f} s",
                  (card.x + px(20), card.y + px(18)), 14, config.TEXT,
                  kind="bold", anchor="midleft")
        draw_text(surface, f"{end_t:.2f} s", (card.right - px(20), card.y + px(18)), 12,
                  config.TEXT_DIM, anchor="midright")
