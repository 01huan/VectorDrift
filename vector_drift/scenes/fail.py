"""Level-failed screen: Retry Level (keeps formulas) / Levels / Main Menu."""

import pygame

from .. import config
from ..config import px
from ..image_assets import COIN_BALANCE
from ..ui import draw_coins, draw_text
from .base import Scene, back_label, draw_overlay_card, result_buttons


class FailScene(Scene):
    def __init__(self, manager, background=None):
        super().__init__(manager)
        self.background = background
        self.retry_button, self.levels_button, self.menu_button = result_buttons("Retry Level", back_label(self.session))
        for b in (self.retry_button, self.levels_button, self.menu_button):
            b.rect.y = config.WINDOW_H // 2 + px(50)

    def handle_event(self, event):
        if self.retry_button.handle_event(event) == "click" or (
                event.type == pygame.KEYDOWN
                and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)):
            self.audio.play("click")
            from .game import GameScene
            self.manager.switch(GameScene(self.manager))       # formulas kept in session
        elif self.levels_button.handle_event(event) == "click":
            self.audio.play("click")
            from .base import back_scene_for_level
            Target = back_scene_for_level(self.session, self)
            self.manager.switch(Target(self.manager))
        elif self.menu_button.handle_event(event) == "click":
            self.audio.play("click")
            from .menu import MenuScene
            self.manager.switch(MenuScene(self.manager))

    def draw(self, surface):
        s = self.session.stats
        lines = [
            ("Last result", s.get("reason", "")),
            ("Attempts", str(s.get("attempts", 0))),
        ]
        draw_overlay_card(surface, self.background, "MISSION FAILED", config.DANGER, lines, card_h=280)
        draw_coins(surface, int(self.session.money), (px(12), px(12)), 16, config.TEXT, icon=COIN_BALANCE)
        for b in (self.retry_button, self.levels_button, self.menu_button):
            b.draw(surface)


# draw_text is not called here, but tests spy on it through this module.
__all__ = [
    "FailScene",
    "draw_text",
]
