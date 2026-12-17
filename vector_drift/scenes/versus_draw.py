"""LAN Match drawing: header and roster, the panes, the opponent window and the
pause, result and connection-lost cards.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pygame

from .. import config
from ..config import px
from ..data import section_count
from ..i18n import t, verbatim
from ..ui import draw_text, fit_text
from ..versus_match import CLEARED, ELIMINATED, FLIGHT, LEFT, WAITING, fmt_match_clock
from .versus_layout import HEADER_H, TITLE_H, panel_rect
from .versus_shared import LOCAL_BORDER, OPPONENT_BORDER, PHASE_COLORS, _number


class VersusDrawMixin:
    """VersusScene methods: see the module docstring."""

    # ------------------------------------------------------------------ draw
    def draw(self, surface):
        surface.fill(config.BG)
        self._draw_header(surface)
        self._draw_pane(surface, self.me_pane, self.me_editor, self.me_renderer, local=True)
        if self._window_visible:
            self._draw_opponent_window(surface)
        if self._pause:
            self._draw_pause(surface)
        if self._connection_lost:
            self._draw_lost(surface)
        elif self.finished:
            self._draw_result(surface)

    # --- header -------------------------------------------------------------
    def _draw_header(self, surface):
        bar = pygame.Rect(0, 0, config.WINDOW_W, px(HEADER_H))
        pygame.draw.rect(surface, config.PANEL_BG, bar)
        # One line for both labels: stacked, the CJK font's taller line box
        # makes the two lines overlap even when the glyphs do not.
        name_rect = draw_text(surface, fit_text(self.level.name, px(320), 17, kind="bold"),
                              (px(16), px(4)), 17, config.TEXT, kind="bold")
        draw_text(surface, "LAN Match", (name_rect.right + px(8), name_rect.centery),
                  12, config.ACCENT, kind="bold", anchor="midleft")

        remaining = self._remaining()
        color = (config.DANGER if remaining <= 30 else
                 config.WARNING if remaining <= 60 else config.TEXT)
        draw_text(surface, fmt_match_clock(remaining),
                  (config.WINDOW_W // 2, px(2)), 34, color, kind="mono", anchor="midtop")
        share = 0.0 if self.duration <= 0 else max(0.0, min(1.0, remaining / self.duration))
        track = pygame.Rect(px(16), bar.bottom - px(5), bar.w - px(32), px(3))
        pygame.draw.rect(surface, config.GRID_MAJOR, track, border_radius=px(2))
        fill = track.copy()
        fill.w = round(track.w * share)
        pygame.draw.rect(surface, color, fill, border_radius=px(2))

        self.focus_button.label = "Hide" if self._window_visible else "Show"
        self.focus_button.draw(surface)
        dot = (self.focus_button.rect.left - px(14), px(20))
        alive = self._link_alive
        pygame.draw.circle(surface, config.SUCCESS if alive else config.DANGER, dot, px(5))
        draw_text(surface, "LAN", (dot[0] - px(8), dot[1]), 13, config.TEXT_DIM,
                  anchor="midright")
        self._draw_roster(surface)

    def _roster_chips(self):
        """[(seat, rect)] of the roster chips in the header (for drawing and clicks)."""
        chips = []
        x = px(16)
        y = px(44)
        w, h, gap = px(178), px(24), px(6)
        for seat in self.seats:
            chips.append((seat, pygame.Rect(x, y, w, h)))
            x += w + gap
        return chips

    def _draw_roster(self, surface):
        for seat, rect in self._roster_chips():
            phase = self._phase_of(seat)
            color = PHASE_COLORS.get(phase, config.TEXT_DIM)
            mine = seat == self.seat
            watched = seat == self.watched
            if seat in self.departed:
                color = config.TEXT_FAINT
            bg = (22, 30, 54) if watched else (16, 22, 42)
            pygame.draw.rect(surface, bg, rect, border_radius=px(4))
            edge = config.ACCENT if watched else (config.PANEL_EDGE if not mine else color)
            pygame.draw.rect(surface, edge, rect, max(1, px(1)), border_radius=px(4))
            label = fit_text(verbatim(self._name_of(seat)), rect.w - px(52), 13)
            draw_text(surface, label, (rect.x + px(8), rect.centery), 13,
                      config.TEXT if not mine else config.ACCENT, anchor="midleft")
            lives = "-" if seat in self.departed else str(self._lives_of(seat))
            draw_text(surface, lives, (rect.right - px(8), rect.centery), 13, color,
                      kind="bold", anchor="midright")

    # --- panes --------------------------------------------------------------
    def _draw_pane(self, surface, pane, editor, renderer, local):
        surface.set_clip(pane)
        pygame.draw.rect(surface, (13, 18, 34), pane)
        pygame.draw.rect(surface, LOCAL_BORDER, pane, max(1, px(1)))
        self._draw_map(surface, renderer, local)
        self._draw_name_row(surface, pane, local)
        editor.draw(surface)
        self.run_button.draw(surface)
        self._draw_status(surface, pane, editor, local)
        surface.set_clip(None)

    def _draw_opponent_window(self, surface):
        """The floating small window on the player you watch.

        Drag its title bar to move it, wheel over it to resize it, F2 to hide
        it: your own playfield always keeps the full screen.
        """
        win = self._window
        surface.set_clip(win)
        layer = pygame.Surface(win.size, pygame.SRCALPHA)
        layer.fill((8, 12, 26, 228))
        surface.blit(layer, win.topleft)
        pygame.draw.rect(surface, OPPONENT_BORDER, win, max(1, px(1)))
        # Title bar: who, how they are doing, and a drag grip.
        bar = pygame.Rect(win.x, win.y, win.w, px(TITLE_H))
        pygame.draw.rect(surface, (20, 26, 46), bar)
        view = self.watched_view
        name = self._name_of(self.watched) if self.watched is not None else "…"
        draw_text(surface, "OPPONENT", (bar.x + px(8), bar.centery), 12, (200, 170, 255),
                  kind="bold", anchor="midleft")
        draw_text(surface, fit_text(verbatim(name), bar.w - px(220), 13),
                  (bar.x + px(78), bar.centery), 13, config.TEXT, anchor="midleft")
        phase = view.phase if view is not None else WAITING
        if bar.w >= px(430):
            draw_text(surface, self._phase_label(phase), (bar.right - px(80), bar.centery), 12,
                      PHASE_COLORS.get(phase, config.TEXT_DIM), kind="bold", anchor="midright")
        for offset in (4, 8, 12):
            pygame.draw.circle(surface, config.TEXT_FAINT, (bar.x + px(offset), bar.centery),
                               px(1))
        self._draw_map(surface, self.opp_renderer, local=False)
        line_y = self.opp_map.bottom + px(6)
        for prefix, text in (("Fx", view.fx_text if view else ""),
                             ("Fy", view.fy_text if view else "")):
            shown = f"{prefix} = {text}" if text else f"{prefix} ="
            draw_text(surface, fit_text(verbatim(shown), win.w - px(16), 13),
                      (win.x + px(8), line_y), 13,
                      config.SYN_VARIABLE if text else config.TEXT_FAINT, kind="mono")
            line_y += px(17)
        surface.set_clip(None)

    def _draw_map(self, surface, renderer, local):
        if local:
            view = self.me
            version = (view.fx_text, view.fy_text, view.section)
        else:
            view = self.watched_view
            version = ((view.fx_text, view.fy_text, view.section)
                       if view is not None else ("", "", 0))
        field = view.field if view is not None else None
        renderer.draw_base(surface, field=field, version=version)
        if view is None:
            return
        level = view.level
        total = section_count(self.level)
        section = view.section
        launch = view.launch_pos if local else None
        if local:
            pickups, holes = view.pickups, view.holes
        else:
            taken = set(map(tuple, view.taken))
            pickups = [SimpleNamespace(center=s.center, radius=s.radius, kind=s.kind,
                                       consumed=tuple(s.center) in taken)
                       for s in getattr(level, "pickups", ())]
            holes = getattr(level, "holes", ())
            destroyed = set(map(tuple, view.destroyed))
            if destroyed:
                level = replace(level, obstacles=tuple(
                    o for o in getattr(level, "obstacles", ())
                    if tuple(o.center) not in destroyed))
        renderer.draw_section(surface, level, section, total, pickups, holes, launch,
                              self._t, self.ship)
        if local:
            self._draw_preview(surface, renderer)
            points = view.trail_points()
            breaks = getattr(view.flight, "trail_breaks", ()) if view.flight else ()
            renderer.draw_path(surface, points, breaks)
        else:
            renderer.draw_path(surface, view.trail)
        pos = view.position if local else view.pos
        renderer.draw_ship(surface, pos, view.heading, self.ship)
        if local and view.flight is not None:
            renderer.draw_velocity(surface, pos, (view.flight.vx, view.flight.vy))

    def _draw_name_row(self, surface, pane, local):
        panel = panel_rect(pane, self.me_map if local else self.opp_map)
        x, y = panel.x, panel.y + px(12)
        color = config.ACCENT if local else (200, 170, 255)
        who = "YOU" if local else "OPPONENT"
        draw_text(surface, who, (x, y), 13, color, kind="bold", anchor="midleft")
        name_x = x + px(78)
        name = self._name_of(self.seat) if local else (
            self._name_of(self.watched) if self.watched is not None else "…")
        draw_text(surface, fit_text(verbatim(name), px(180), 16),
                  (name_x, y), 16, config.TEXT, anchor="midleft")
        phase = self._phase_of(self.seat) if local else (
            self.watched_view.phase if self.watched_view is not None else WAITING)
        draw_text(surface, self._phase_label(phase), (name_x + px(188), y), 13,
                  PHASE_COLORS.get(phase, config.TEXT_DIM), kind="bold", anchor="midleft")
        self._draw_lives(surface, panel.right, self._lives_of(self.seat) if local
                         else (self.watched_view.lives if self.watched_view else 0), y)

    def _draw_lives(self, surface, right, lives, y):
        from .. import sprites

        value = _number(lives)
        lives = 0 if value is None else max(0, int(value))
        max_lives = max(lives, int(_number(getattr(self.level, "lives", 0)) or 0))
        shown = min(max_lives, 8)
        size = px(15)
        for index in range(shown):
            center = (right - (shown - index) * (size + px(3)), y)
            try:
                sprites.draw_ship_icon(surface, center, size, self.ship, alive=index < lives)
            except Exception:   # noqa: BLE001 - an icon never stops the match
                pygame.draw.circle(surface, config.SUCCESS if index < lives else config.TEXT_FAINT,
                                   center, px(4))
        if max_lives > shown:
            draw_text(surface, f"×{lives}", (right - shown * (size + px(3)) - px(6), y),
                      13, config.TEXT_DIM, anchor="midright")

    def _phase_label(self, phase):
        return {FLIGHT: "FLYING", CLEARED: "CLEARED", ELIMINATED: "OUT OF LIVES",
                WAITING: "WAITING"}.get(phase, "EDITING")

    def _draw_status(self, surface, pane, editor, local):
        panel = panel_rect(pane, self.me_map if local else self.opp_map)
        y = editor.rect.bottom + px(12)
        left = panel.x
        view = self.me if local else self.watched_view
        phase = view.phase if view is not None else WAITING
        color, text = config.TEXT_DIM, ""
        if phase == FLIGHT:
            text = t("Flight time left: {seconds} s", seconds=f"{view.time_left:.1f}")
            color = config.WARNING
            track = pygame.Rect(left, y + px(18), panel.w, px(4))
            pygame.draw.rect(surface, config.GRID_MAJOR, track, border_radius=px(2))
            limit = max(1e-6, _number(getattr(view.level, "time_limit", None)) or 1e-6)
            fill = track.copy()
            fill.w = round(track.w * max(0.0, min(1.0, view.time_left / limit)))
            pygame.draw.rect(surface, config.WARNING, fill, border_radius=px(2))
        elif phase == CLEARED:
            text, color = "Cleared! You can leave (Esc) or keep watching.", config.SUCCESS
            if not local:
                text = "Cleared!"
        elif phase == ELIMINATED:
            text, color = "Out of lives - watching the others", config.DANGER
        elif view is not None and not view.valid:
            text, color = "Fix the formula to launch", config.DANGER
        elif local:
            text = "Enter: launch · Esc: menu · F2: focus · F3: next player"
        else:
            text = "Editing their field…"
        draw_text(surface, text, (left, y), 14, color)

    # --- overlays -----------------------------------------------------------
    def _draw_pause(self, surface):
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 200))
        surface.blit(shade, (0, 0))
        card = pygame.Rect(0, 0, px(560), px(420))
        card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(8))
        pygame.draw.rect(surface, config.PANEL_EDGE, card, max(1, px(1)), border_radius=px(8))
        draw_text(surface, "MENU", (card.centerx, card.y + px(28)), 34, config.TEXT,
                  kind="bold", anchor="center")
        draw_text(surface, "The match clock keeps running.", (card.centerx, card.y + px(66)),
                  15, config.WARNING, anchor="center")
        # Where everyone stands right now - shown before you leave early.
        draw_text(surface, "STANDING", (card.x + px(40), card.y + px(96)), 12,
                  config.TEXT_FAINT, kind="bold")
        y = card.y + px(120)
        for entry in self._provisional_ranking():
            color = (config.SUCCESS if entry.rank == 1 else
                     config.TEXT if entry.status != LEFT else config.TEXT_FAINT)
            if entry.seat == self.seat:
                row = pygame.Rect(card.x + px(30), y - px(10), card.w - px(60), px(26))
                pygame.draw.rect(surface, (24, 32, 56), row, border_radius=px(4))
            draw_text(surface, str(entry.rank), (card.x + px(44), y), 15, color,
                      kind="bold", anchor="midleft")
            draw_text(surface, fit_text(verbatim(entry.name), px(260), 15),
                      (card.x + px(72), y), 15, color, anchor="midleft")
            if entry.status == CLEARED and entry.clear_time is not None:
                detail = t("cleared at {time}", time=fmt_match_clock(entry.clear_time))
            elif entry.status == LEFT:
                detail = "left the match"
            elif entry.status == ELIMINATED:
                detail = "out of lives"
            else:
                detail = "playing"
            draw_text(surface, detail, (card.right - px(40), y), 13, config.TEXT_DIM,
                      anchor="midright")
            y += px(28)
        draw_text(surface, "Esc: resume", (card.centerx, card.y + px(250)), 14,
                  config.TEXT_DIM, anchor="center")
        self.resume_button.draw(surface)
        self.leave_button.draw(surface)

    def _draw_result(self, surface):
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 210))
        surface.blit(shade, (0, 0))
        card = self._overlay_card()
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(8))
        draw_text(surface, "RANKING", (card.centerx, card.y + px(26)), 38, config.TEXT,
                  kind="bold", anchor="center")
        y = card.y + px(78)
        for entry in self.ranking:
            color = (config.SUCCESS if entry.rank == 1 else
                     config.TEXT if entry.status != LEFT else config.TEXT_FAINT)
            if entry.seat == self.seat:
                row = pygame.Rect(card.x + px(30), y - px(12), card.w - px(60), px(34))
                pygame.draw.rect(surface, (24, 32, 56), row, border_radius=px(4))
            draw_text(surface, str(entry.rank), (card.x + px(52), y), 20, color,
                      kind="bold", anchor="midleft")
            draw_text(surface, fit_text(verbatim(entry.name), px(300), 17),
                      (card.x + px(92), y), 17, color, anchor="midleft")
            if entry.status == CLEARED and entry.clear_time is not None:
                detail = t("cleared at {time}", time=fmt_match_clock(entry.clear_time))
            elif entry.status == LEFT:
                detail = "left the match"
            elif entry.status == ELIMINATED:
                detail = "out of lives"
            else:
                detail = "did not clear"
            draw_text(surface, detail, (card.right - px(52), y), 15, config.TEXT_DIM,
                      anchor="midright")
            y += px(40)
        draw_text(surface, t("Match clock: {clock}", clock=fmt_match_clock(self._remaining())),
                  (card.centerx, card.y + px(268)), 15, config.TEXT_DIM, anchor="center")
        if not self._link_alive:
            note = "The host left" if not self.is_host else "Opponent disconnected"
            draw_text(surface, note, (card.centerx, card.y + px(296)), 15,
                      config.DANGER, anchor="center")
        if self.is_host:
            self.rematch_button.enabled = True
            self.rematch_button.draw(surface)
        else:
            draw_text(surface, "The host can start a rematch",
                      (card.centerx, card.y + px(330)), 15, config.TEXT_DIM, anchor="center")
        self.menu_button.draw(surface)

    def _overlay_card(self):
        """The card shared by the ranking and the lost-connection screens."""
        card = pygame.Rect(0, 0, px(680), px(420))
        card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2 - px(10))
        return card

    def _draw_lost(self, surface):
        """The guest's link died without a result: say so, award nothing."""
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 210))
        surface.blit(shade, (0, 0))
        card = self._overlay_card()
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(8))
        pygame.draw.rect(surface, config.DANGER, card, max(1, px(2)), border_radius=px(8))
        draw_text(surface, "CONNECTION LOST", (card.centerx, card.y + px(60)), 40,
                  config.DANGER, kind="bold", anchor="center")
        draw_text(surface, "The match ended without a result.", (card.centerx, card.y + px(130)),
                  17, config.TEXT, anchor="center")
        draw_text(surface, "The host may have quit or crashed; nothing is awarded.",
                  (card.centerx, card.y + px(160)), 15, config.TEXT_DIM, anchor="center")
        if getattr(self, "_lost_reason", "link") == "timeout":
            draw_text(surface, "The clock ran out and no ranking arrived from the host.",
                      (card.centerx, card.y + px(190)), 15, config.WARNING, anchor="center")
        self.menu_button.draw(surface)
