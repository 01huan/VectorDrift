"""The Tutorial menu: what the Tutorial button on level select opens.

Story plays the opening story; however it ends, it comes back to this menu.
Basics opens the tutorial screen directly, without the story.
"What is a vector field?" opens the lesson (lesson.LessonScene) on page 1.
"Field Blocks" opens the lesson "Field Blocks" on page 1, its button showing
how many pages are cleared, "Field Blocks (3/7)", or a check mark once all
are; Back, Esc and Done there come back to this menu.
Back and Esc return to level select.
"""

import pygame

from .. import config, render
from ..config import px
from ..i18n import t, translate, verbatim
from ..tutorial import tutorial
from ..ui import Button, draw_panel_box, draw_text, icon_surface
from .base import Scene

CARD_W = 460
BUTTON_W, BUTTON_H, GAP = 340, 48, 14
TOP = 92                        # title area above the first button
PAD = 32
TITLE_Y = 46
# Temporary: Story and Basics split; revert to a single "Story & Basics" later.
ROWS = (("Story", "story", "primary"), ("Basics", "basics", "primary"),
        ("What is a vector field?", "lesson", "primary"), ("Field Blocks", "blocks", "primary"),
        ("Back", "back", "plain"))


def blocks_lesson_label(session):
    """The Field Blocks button: "Field Blocks (n/7)", or "Field Blocks \u2713" when all are cleared."""
    ids = {page.id for page in tutorial().blocks_lesson.pages}
    total = len(ids)
    done = len(ids & set(session.blocks_lesson_cleared))
    if done == total:
        return verbatim(translate("Field Blocks") + " \u2713")
    return t("Field Blocks ({done}/{total})", done=done, total=total)


def open_blocks_lesson(manager, index=0, on_close=None):
    """The lesson "Field Blocks" on page ``index``; Back, Esc and Done lead back to the menu.

    With ``on_close`` they call it instead and the screen stays (LessonScene).
    """
    from .lesson import LessonScene
    return LessonScene(manager, index, lesson=tutorial().blocks_lesson, done=TutorialMenuScene,
                       save_clears=True, on_close=on_close)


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
            if action == "blocks":
                label = blocks_lesson_label(self.session)
            self.buttons.append((Button((x, y, bw, bh), label, style=style, font_size=18), action))
            y += bh + gap
        # "basics"/"lesson" -> "done" (a check) or "resume" (starts where it stopped).
        self.marks = {}
        self._read_progress()

    def _read_progress(self):
        progress = dict(getattr(self.session, "tutorial_progress", None) or {})
        totals = {"basics": len(tutorial().basics), "lesson": len(tutorial().lesson.pages)}
        for action, total in totals.items():
            saved = progress.get(action, 0)
            saved = saved if isinstance(saved, int) and not isinstance(saved, bool) else 0
            if saved >= total:
                self.marks[action] = "done"
            elif saved > 0:
                self.marks[action] = "resume"

    def _go(self, action):
        self.audio.play("click")
        if action == "story":
            from .story import StoryScene
            self.manager.switch(StoryScene(self.manager, after=TutorialMenuScene))
        elif action == "basics":
            from .tutorial_screen import TutorialScene
            self.manager.switch(TutorialScene(self.manager))
        elif action == "lesson":
            from .lesson import LessonScene
            self.manager.switch(LessonScene(self.manager))
        elif action == "blocks":
            self.manager.switch(open_blocks_lesson(self.manager))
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
        for button, action in self.buttons:
            button.draw(surface)
            mark = self.marks.get(action)
            if mark is None:
                continue
            # Left of the row, in the card's margin: never over the label.
            spot = (button.rect.left - px(6), button.rect.centery)
            if mark == "done":
                check = icon_surface("check", px(16), config.SUCCESS)
                surface.blit(check, check.get_rect(midright=spot))
            else:
                draw_text(surface, "Resume", spot, 13, config.TEXT_DIM, kind="bold",
                          anchor="midright")
