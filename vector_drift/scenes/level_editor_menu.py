"""Level editor menu: list of player-created levels + a New card."""
import pygame

from ..desktop import canvas_mouse_position

from .. import config, data
from ..config import px
from ..ui import Button, draw_text, fit_text
from ..account import community
from .base import Scene
from .level_preview import draw_level_preview


class LevelEditorMenuScene(Scene):
    music = "menu"

    def __init__(self, manager):
        super().__init__(manager)
        self.back_button = Button((px(40), config.WINDOW_H - px(86), px(180), px(46)), "Levels",
                                  style="plain", font_size=17)
        self.community_button = Button((px(60), px(20), px(200), px(40)), "Public Levels",
                                       style="plain", font_size=17)
        self.cards = []
        self.delete_rects = []        # parallel to self.cards: delete button per level; the NEW card gets an empty slot
        self.message = ""
        self.message_timer = 0.0
        self.page = 0
        self._rebuild()

    def _rebuild(self):
        self.cards = []
        self.delete_rects = []
        self.prev_button = None
        self.next_button = None
        
        all_levels = self.session.custom_levels
        # One slot per page is reserved for the NEW card, so a full page is
        # 11 levels + NEW (3 rows of 4) instead of spilling off the screen.
        page_size = 11
        self.page_count = max(1, (len(all_levels) + page_size - 1) // page_size)
        self.page = max(0, min(self.page, self.page_count - 1))
        
        current_page_levels = all_levels[self.page * page_size : (self.page + 1) * page_size]
        
        x, y = px(60), px(100)
        for i, lv in enumerate(current_page_levels):
            rect = pygame.Rect(x + (i % 4) * px(260), y + (i // 4) * px(180), px(240), px(160))
            preview = pygame.Rect(rect.x + px(10), rect.y + px(30), px(220), px(120))
            self.cards.append((lv, rect, preview))
            self.delete_rects.append(
                pygame.Rect(rect.right - px(22), rect.y + px(6), px(16), px(16))
            )

        # NEW is itself the last card: it takes the slot after the level cards.
        new_rect = pygame.Rect(x + (len(self.cards) % 4) * px(260),
                               y + (len(self.cards) // 4) * px(180), px(240), px(160))
        self.cards.append((None, new_rect, None))
        self.delete_rects.append(pygame.Rect(-1, -1, 0, 0))

        if self.page_count > 1:
            self.prev_button = Button((px(260), config.WINDOW_H - px(86), px(100), px(46)), "Prev", style="plain", font_size=17)
            self.next_button = Button((config.WINDOW_W - px(160), config.WINDOW_H - px(86), px(100), px(46)), "Next", style="plain", font_size=17)

    def handle_event(self, event):
        if self.back_button.handle_event(event) == "click" or (
                event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
            self.audio.play("click")
            from .levels import LevelSelectScene
            self.manager.switch(LevelSelectScene(self.manager))
            return
        if self.prev_button and self.prev_button.handle_event(event) == "click":
            self.audio.play("click")
            self.page -= 1
            self._rebuild()
            return
        if self.next_button and self.next_button.handle_event(event) == "click":
            self.audio.play("click")
            self.page += 1
            self._rebuild()
            return
        if self.community_button.handle_event(event) == "click":
            self.audio.play("click")
            from .community import open_community
            open_community(self.manager, "levels", back_to=LevelEditorMenuScene)
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            # Delete a locally created level (not uploaded to the community).
            for (lv, rect, _preview), del_rect in zip(self.cards, self.delete_rects):
                if del_rect.collidepoint(event.pos):
                    self.audio.play("click")
                    self._delete_local_level(lv)
                    return
            for lv, rect, _preview in self.cards:
                if rect.collidepoint(event.pos):
                    self.audio.play("click")
                    if lv is None:
                        # The NEW card: open the editor as a new level.
                        from .level_editor import LevelEditorScene
                        self.manager.switch(LevelEditorScene(self.manager))
                    else:
                        self.session.level_id = lv.id
                        self.session.fx_text = self.session.fy_text = ""
                        self.session.blocks = []
                        self.session.random_seed = None
                        self.session.level_source = "level_editor"
                        from .game import GameScene
                        self.manager.switch(GameScene(self.manager))
                    return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
            for lv, rect, _preview in self.cards:
                if lv is None:      # the NEW card has nothing to edit
                    continue
                if rect.collidepoint(event.pos):
                    # right click: edit
                    self.audio.play("click")
                    from .level_editor import LevelEditorScene
                    self.manager.switch(LevelEditorScene(self.manager, level=lv))
                    return

    def _delete_local_level(self, lv):
        """Remove a player-created level and its community upload (if any)."""
        self.session.custom_levels = [x for x in self.session.custom_levels if x.id != lv.id]
        self.session.custom_level_ids.discard(lv.id)
        # Custom levels live only in CUSTOM_LEVELS; built-in LEVELS are
        # immutable and must never be popped here.
        data.CUSTOM_LEVELS.pop(lv.id, None)
        # Persist locally and sync to the cloud if signed in.
        from ..account.integration import save_progress
        save_progress(self.manager.account, self.session)
        # 若該關卡先前上傳到社區，同步刪除對應的社區關卡（只刪自己的上傳）。
        account = self.manager.account
        if account is not None and account.is_authenticated():
            try:
                community.delete_community_level_by_local_id(account, lv.id)
            except Exception:  # noqa: BLE001 - 本機刪除已完成，社區刪除失敗不應回滾
                pass
        self.message = "Deleted."
        self.message_timer = 1.5
        # The list is rebuilt only when the data changes (init / deletion /
        # page turn); rebuilding every frame would allocate new buttons and
        # discard their hover state between events.
        self._rebuild()

    def update(self, dt):
        # Cards and paging buttons are rebuilt on data changes only
        # (see _rebuild callers), not every frame: per-frame rebuilds
        # allocate fresh Buttons and lose their hover state.
        if getattr(self, "message_timer", 0) > 0:
            self.message_timer -= dt
            if self.message_timer <= 0:
                self.message = ""

    def _draw_level_preview(self, surface, lv, rect: pygame.Rect) -> None:
        """Draw a small layout preview of a player-created level inside ``rect``."""
        draw_level_preview(surface, lv, rect)

    def draw(self, surface):
        surface.fill(config.BG)
        self.back_button.draw(surface)
        self.community_button.draw(surface)
        if self.prev_button:
            self.prev_button.draw(surface)
        if self.next_button:
            self.next_button.draw(surface)
        draw_text(surface, "Level Editor", (config.WINDOW_W // 2, px(40)), 30, config.TEXT, kind="bold", anchor="center")
        if self.page_count > 1:
            draw_text(surface, f"Page {self.page + 1} / {self.page_count}", (config.WINDOW_W // 2, config.WINDOW_H - px(60)), 15, config.TEXT, anchor="center")
        for (lv, rect, preview), del_rect in zip(self.cards, self.delete_rects):
            card_bg = config.ACCENT if lv is None else config.PANEL_BG  # the NEW card stands out
            pygame.draw.rect(surface, card_bg, rect, border_radius=px(6))
            pygame.draw.rect(surface, config.PANEL_EDGE, rect, width=max(1, px(1)), border_radius=px(6))
            if lv is None:           # the NEW card
                draw_text(surface, "New", rect.center, 40, config.TEXT, kind="bold", anchor="center")
                continue
            self._draw_level_preview(surface, lv, preview)
            from ..i18n import t, verbatim
            custom_name = getattr(lv, "name", None)
            name = (verbatim(custom_name) if custom_name
                    else t("Campaign level {level}", level=data.level_number(lv.id)))
            # Leave room for the delete button at the card's top-right corner.
            draw_text(surface, fit_text(name, px(120), 16, "bold"),
                      (rect.x + px(90), rect.y + px(10)), 16, config.TEXT, kind="bold")
            hover = del_rect.collidepoint(canvas_mouse_position(self.manager))
            bg = config.DANGER if hover else (140, 60, 70)
            pygame.draw.rect(surface, bg, del_rect, border_radius=px(3))
            draw_text(surface, "×", del_rect.center, 16, (255, 255, 255),
                      kind="bold", anchor="center")
        if self.message:
            # The bottom centre is used by the page indicator; put status text
            # above the cards instead so the two cannot be drawn on top of
            # each other in any language.
            draw_text(surface, fit_text(self.message, config.WINDOW_W - px(80), 15),
                      (config.WINDOW_W // 2, px(74)), 15, config.SUCCESS, anchor="center")


# aliases
LevelEditorSelectScene = LevelEditorMenuScene
EditorMenuScene = LevelEditorMenuScene
CustomLevelMenuScene = LevelEditorMenuScene
