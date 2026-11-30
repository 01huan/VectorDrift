"""The Tutorial menu: what the Tutorial button on level select opens.

Story & Basics plays the opening story, then the tutorial screen
(story.scene_after_story), as the first Start does without this menu.
"What is a vector field?" opens the lesson (lesson.LessonScene) on page 1.
Back and Esc return to level select.
"""

import pygame

from .. import config, render
from ..config import px
from ..ui import Button, draw_panel_box, draw_text
from .base import Scene

CARD_W = 460
BUTTON_W, BUTTON_H, GAP = 340, 48, 14
TOP = 92                        # title area above the first button
PAD = 32
TITLE_Y = 46
ROWS = (("Story & Basics", "story", "primary"), ("What is a vector field?", "lesson", "primary"),
        ("Back", "back", "plain"))


class TutorialMenuScene(Scene):
    music = "menu"

    def __init__(self, manager):
        super().__init__(manager)
        self.background = render.make_space_background((config.WINDOW_W, config.WINDOW_H), seed=5,
                                                       star_count=260)
        bw, bh, gap = px(BUTTON_W), px(BUTTON_H), px(GAP)
        height = px(TOP) + len(ROWS) * bh + (len(ROWS) - 1) * gap + px(PAD)
        self.card = pygame.Rect(0, 0, px(CARD_W), height)
        self.card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        x, y = self.card.centerx - bw // 2, self.card.y + px(TOP)
        self.buttons = []               # (button, action)
        for label, action, style in ROWS:
            self.buttons.append((Button((x, y, bw, bh), label, style=style, font_size=18), action))
            y += bh + gap

    def _go(self, action):
        self.audio.play("click")
        if action == "story":
            from .story import StoryScene
            self.manager.switch(StoryScene(self.manager))
        elif action == "lesson":
            from .lesson import LessonScene
            self.manager.switch(LessonScene(self.manager))
        else:
            from .levels import LevelSelectScene
            self.manager.switch(LevelSelectScene(self.manager))

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self._go("back")
            return
        for button, action in self.buttons:
            if button.handle_event(event) == "click":
                self._go(action)
                return

    def draw(self, surface):
        surface.blit(self.background, (0, 0))
        draw_panel_box(surface, self.card)
        draw_text(surface, "Tutorial", (self.card.centerx, self.card.y + px(TITLE_Y)), 30,
                  config.ACCENT, kind="bold", anchor="center")
        for button, _action in self.buttons:
            button.draw(surface)
