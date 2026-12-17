"""Settings shared by the main menu and the paused flight."""

import pygame

from .. import config, i18n
from ..abilities import all_abilities
from ..config import px
from ..preferences import DISPLAY_MODES, DISPLAY_SIZES, LAUNCH, PAUSE, SHORTCUT_MODIFIERS, key_label
from ..ui import Button, draw_panel_box, draw_text, fit_text
from .base import Scene

CARD_W, CARD_H = 780, 596
SUBTITLE_Y = 141
TABS = ("Audio", "Display", "Controls", "Language", "Data")
MODE_LABELS = ("Automatic", "Windowed", "Fullscreen")
# The Data tab's notes under the play log switch (play_log.py).
PLAY_LOG_NOTES = ("Saved on this computer only, never uploaded.",
                  "Records each launch (with its formulas), its result and which help you opened.")


def _layout():
    card = pygame.Rect(0, 0, px(CARD_W), px(CARD_H))
    card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
    return card, card.y + px(178), (card.right - px(156), card.bottom - px(58), px(126), px(36))


class VolumeSlider:
    def __init__(self, rect):
        self.rect = pygame.Rect(rect)
        self.dragging = False

    def handle_event(self, event):
        if (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                and self.rect.inflate(px(14), 0).collidepoint(event.pos)):
            self.dragging = True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self.dragging:
            self.dragging = False
        elif event.type != pygame.MOUSEMOTION or not self.dragging:
            return None
        return max(0, min(100, round((event.pos[0] - self.rect.left) * 100 / self.rect.w)))

    def draw(self, surface, value):
        bar = pygame.Rect(self.rect.left, self.rect.centery - px(3), self.rect.w, px(6))
        pygame.draw.rect(surface, config.PANEL_EDGE, bar, border_radius=px(3))
        progress = round(bar.w * value / 100)
        if progress:
            pygame.draw.rect(surface, config.ACCENT, (bar.x, bar.y, progress, bar.h), border_radius=px(3))
        pygame.draw.circle(surface, config.TEXT, (bar.x + progress, bar.centery), px(6))


class SettingsScene(Scene):
    def __init__(self, manager, on_back=None):
        super().__init__(manager)
        self.on_back = on_back
        self.card, top, back_rect = _layout()
        self.tab = "Audio"
        self.message = ""
        self.capturing = None
        self.audio_dirty = False
        self.left = self.card.x + px(30)
        self.right = self.card.right - px(30)
        self.back_button = Button(back_rect, "Back", style="plain", font_size=16)
        self.tabs = self._row_buttons(TABS, self.card.y + px(80), 38)
        self.language_buttons = [
            (language, Button((self.left, top + px(57 * i), px(280), px(44)),
                              i18n.LANGUAGE_NAMES[language], style="plain", font_size=18))
            for i, language in enumerate(i18n.SUPPORTED_LANGUAGES)
        ]
        self.volume_rows = []
        for i, (name, label) in enumerate((("music", "Music volume"), ("sfx", "Sound effects volume"))):
            y = top + px(i * 100)
            slider = VolumeSlider((self.left, y + px(32), px(525), px(28)))
            toggle = Button((self.right - px(130), y + px(22), px(130), px(39)), "",
                            style="plain", font_size=15)
            self.volume_rows.append((name, label, slider, toggle))
        self.mode_buttons = self._row_buttons(MODE_LABELS, top + px(31), 42)
        self.size_buttons = self._row_buttons([f"{value}%" for value in DISPLAY_SIZES], top + px(126), 42)
        self.preview_button = Button((self.left, top + px(221), px(160), px(42)), "",
                                     style="plain", font_size=16)
        self.log_button = Button((self.left, top, px(160), px(42)), "", style="plain", font_size=16)
        actions = [(LAUNCH, "Launch", pygame.K_RETURN), (PAUSE, "Pause", pygame.K_ESCAPE)]
        actions.extend((ability.id, ability.name, ability.key_code) for ability in all_abilities())
        self.key_buttons = [
            (action, label, default, Button((self.right - px(176), top + px(i * 34), px(176), px(29)),
                                           "", style="plain", font_size=14))
            for i, (action, label, default) in enumerate(actions)
        ]
        self.reset_button = Button((self.left, self.card.bottom - px(58), px(210), px(36)),
                                   "Restore default keys", style="plain", font_size=15)

    @property
    def preferences(self):
        return self.manager.preferences

    def _row_buttons(self, labels, top, height):
        gap = px(9)
        width = (self.right - self.left - (len(labels) - 1) * gap) // len(labels)
        return [Button((self.left + i * (width + gap), top, width, px(height)), label,
                       style="plain", font_size=16) for i, label in enumerate(labels)]

    def _save(self):
        if not self.preferences.save():
            self.message = "Could not save settings."

    def on_exit(self):
        self._finish_audio()

    def _finish_audio(self):
        if self.audio_dirty:
            self._save()
            self.audio_dirty = False
        for _name, _label, slider, _toggle in self.volume_rows:
            slider.dragging = False

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            if self.capturing is not None:
                self.capturing, self.message = None, ""
            else:
                self._back()
            return
        if self.back_button.handle_event(event) == "click":
            self._back()
            return
        for tab, button in zip(TABS, self.tabs):
            if button.handle_event(event) == "click":
                self._finish_audio()
                self.tab, self.capturing, self.message = tab, None, ""
                self.audio.play("click")
                return
        if self.tab == "Audio":
            self._audio_event(event)
        elif self.tab == "Display":
            self._display_event(event)
        elif self.tab == "Controls":
            self._controls_event(event)
        elif self.tab == "Data":
            self._data_event(event)
        else:
            for language, button in self.language_buttons:
                if button.handle_event(event) == "click":
                    self._select_language(language)
                    break

    def _audio_event(self, event):
        for name, _label, slider, toggle in self.volume_rows:
            if toggle.handle_event(event) == "click":
                setting = f"{name}_on"
                setattr(self.preferences, setting, not getattr(self.preferences, setting))
                apply = getattr(self.audio, "apply_preferences", None)
                if apply is not None:
                    apply(self.preferences)
                self.audio.play("click")
                self.message = ""
                self._save()
                return
            value = slider.handle_event(event)
            if value is None:
                continue
            setting = f"{name}_volume"
            if value != getattr(self.preferences, setting):
                setattr(self.preferences, setting, value)
                apply = getattr(self.audio, "set_volumes", None)
                if apply is not None:
                    apply(self.preferences.music_volume, self.preferences.sfx_volume)
                self.audio_dirty = True
            if not slider.dragging:
                self.message = ""
                self._finish_audio()
                self.audio.play("click")
            return
        if event.type == pygame.WINDOWFOCUSLOST:
            self._finish_audio()

    def _display_event(self, event):
        settings = self.preferences
        if self.preview_button.handle_event(event) == "click":
            settings.trajectory_preview = not settings.trajectory_preview
            self.message = ""
            self._save()
            self.audio.play("click")
            return
        for mode, button in zip(DISPLAY_MODES, self.mode_buttons):
            if button.handle_event(event) == "click":
                self._set_display(mode, settings.display_size)
                return
        for size, button in zip(DISPLAY_SIZES, self.size_buttons):
            if button.handle_event(event) == "click":
                self._set_display(settings.display_mode, size)
                return

    def _data_event(self, event):
        if self.log_button.handle_event(event) == "click":
            self.preferences.play_log = not self.preferences.play_log
            self.message = ""
            self._save()
            self.audio.play("click")

    def _set_display(self, mode, size):
        settings = self.preferences
        if (mode, size) == (settings.display_mode, settings.display_size):
            return
        if self.manager.apply_display is not None and not self.manager.apply_display(mode, size):
            self.message = "Could not change the display."
            return
        settings.display_mode, settings.display_size = mode, size
        self.message = ""
        self._save()
        self.audio.play("click")

    def _controls_event(self, event):
        if self.reset_button.handle_event(event) == "click":
            self.preferences.bindings.clear()
            self.capturing, self.message = None, ""
            self._save()
            self.audio.play("click")
            return
        for action, _label, _default, button in self.key_buttons:
            if button.handle_event(event) == "click":
                self.capturing = action
                self.message = ("Choose F1–F12." if action in (LAUNCH, PAUSE)
                                else "Choose a letter, number, or F1–F12.")
                self.audio.play("click")
                return
        if self.capturing is None or event.type != pygame.KEYDOWN:
            return
        if getattr(event, "mod", 0) & SHORTCUT_MODIFIERS:
            return
        error = self.preferences.bind(self.capturing, event.key)
        self.message = error or ""
        if error is None:
            self.capturing = None
            self._save()
            self.audio.play("click")

    def _select_language(self, language):
        previous = getattr(self.session, "language", None)
        changed = i18n.set_language(language)
        self.session.language = language
        self.audio.play("click")
        if changed or language != previous:
            from ..account.integration import save_progress
            save_progress(self.manager.account, self.session)

    def _back(self):
        self._finish_audio()
        self.audio.play("click")
        if self.on_back is not None:
            self.on_back()
        else:
            from .menu import MenuScene
            self.manager.switch(MenuScene(self.manager))

    def draw(self, surface):
        surface.fill(config.BG)
        draw_panel_box(surface, self.card, radius=10)
        draw_text(surface, "Settings", (self.left, self.card.y + px(24)), 32, config.TEXT, kind="bold")
        self._draw_choices(surface, TABS, self.tabs, self.tab)
        if self.tab == "Audio":
            self._draw_audio(surface)
        elif self.tab == "Display":
            self._draw_display(surface)
        elif self.tab == "Controls":
            self._draw_controls(surface)
        elif self.tab == "Data":
            self._draw_data(surface)
        else:
            self._draw_language(surface)
        if self.message:
            x = self.left + px(225) if self.tab == "Controls" else self.left
            text = fit_text(self.message, self.back_button.rect.left - x - px(10), 14)
            draw_text(surface, text, (x, self.back_button.rect.centery), 14,
                      config.TEXT_DIM, anchor="midleft")
        self.back_button.draw(surface)

    @staticmethod
    def _draw_choices(surface, values, buttons, selected):
        for value, button in zip(values, buttons):
            button.style = "primary" if value == selected else "plain"
            button.draw(surface)

    def _draw_audio(self, surface):
        for name, label, slider, toggle in self.volume_rows:
            value = getattr(self.preferences, f"{name}_volume")
            y = slider.rect.top - px(25)
            draw_text(surface, label, (self.left, y), 20, config.TEXT, kind="bold")
            draw_text(surface, f"{value}%", (slider.rect.right, y + px(4)), 16, config.ACCENT,
                      kind="mono", anchor="topright")
            slider.draw(surface, value)
            enabled = getattr(self.preferences, f"{name}_on")
            toggle.label = ("Music: On" if enabled else "Music: Off") if name == "music" else (
                "Sound: On" if enabled else "Sound: Off")
            toggle.draw(surface)

    def _draw_display(self, surface):
        first = self.mode_buttons[0].rect
        second = self.size_buttons[0].rect
        draw_text(surface, "Display mode", (self.left, first.top - px(30)), 19, config.TEXT, kind="bold")
        self._draw_choices(surface, DISPLAY_MODES, self.mode_buttons, self.preferences.display_mode)
        draw_text(surface, "Game size", (self.left, second.top - px(30)), 19, config.TEXT, kind="bold")
        self._draw_choices(surface, DISPLAY_SIZES, self.size_buttons, self.preferences.display_size)
        button = self.preview_button
        on = self.preferences.trajectory_preview
        draw_text(surface, "Trajectory preview", (self.left, button.rect.top - px(30)), 19, config.TEXT,
                  kind="bold")
        button.label = "Preview: On" if on else "Preview: Off"
        button.style = "primary" if on else "plain"
        button.draw(surface)
        note = fit_text("Shows the first 1.5 s of the next launch.",
                        self.right - button.rect.right - px(16), 15)
        draw_text(surface, note, (button.rect.right + px(16), button.rect.centery), 15,
                  config.TEXT_DIM, anchor="midleft")

    def _draw_data(self, surface):
        button = self.log_button
        on = self.preferences.play_log
        draw_text(surface, "Play log", (self.left, button.rect.top - px(30)), 19, config.TEXT, kind="bold")
        button.label = "Log: On" if on else "Log: Off"
        button.style = "primary" if on else "plain"
        button.draw(surface)
        y = button.rect.bottom + px(16)
        for note in PLAY_LOG_NOTES:
            draw_text(surface, fit_text(note, self.right - self.left, 15), (self.left, y), 15,
                      config.TEXT_DIM)
            y += px(24)

    def _draw_controls(self, surface):
        draw_text(surface, "Select an action to change its key.", (self.left, self.card.y + px(SUBTITLE_Y)),
                  16, config.TEXT_DIM)
        for action, label, default, button in self.key_buttons:
            active = action == self.capturing
            draw_text(surface, label, (self.left, button.rect.centery), 16, config.TEXT, anchor="midleft")
            key = self.preferences.binding(action, default)
            button.label = "Press a key" if active else key_label(key)
            button.style = "primary" if active else "plain"
            button.draw(surface)
        self.reset_button.draw(surface)

    def _draw_language(self, surface):
        draw_text(surface, "Choose the language used by Vector Drift.",
                  (self.left, self.card.y + px(SUBTITLE_Y)), 16, config.TEXT_DIM)
        current = i18n.current_language()
        for language, button in self.language_buttons:
            button.style = "primary" if language == current else "plain"
            button.draw(surface)
