"""Level editor: place and modify objects in the playfield."""

import pygame

from ..desktop import canvas_mouse_position
from .. import config, sprites
from ..config import px
from ..coordinate_readout import draw_coordinate_readout
from ..image_assets import load_image
from ..ui import Button, draw_panel_box, draw_text, fit_text
from ..i18n import t
from ..account import community
from ..coords import Viewport
from .base import Scene
from .level_editor_sections import EditorSectionsMixin
from .level_editor_objects import EditorObjectsMixin
from .level_editor_files import EditorFilesMixin


class LevelEditorScene(EditorFilesMixin, EditorObjectsMixin, EditorSectionsMixin, Scene):
    music = "menu"
    MIN_RADIUS = 0.1
    MAX_RADIUS = 5.0
    START_RADIUS = 0.45
    MAX_NAME_LEN = 40

    def __init__(self, manager, level=None):
        super().__init__(manager)
        self.level = level
        # Use the same viewport as the game scene for consistent coordinates
        self.viewport = Viewport()
        self.back_button = Button((config.WINDOW_W - px(260), config.WINDOW_H - px(60), px(120), px(40)),
                                 "Leave", style="plain", font_size=16)
        self.save_button = Button((config.WINDOW_W - px(130), config.WINDOW_H - px(60), px(120), px(40)),
                                 "Save", style="primary", font_size=16)
        # Wider buttons: translated labels (e.g. Japanese "Upload (login)")
        # must not spill out of their box and overlap the next button.
        self.upload_button = Button((config.WINDOW_W - px(460), config.WINDOW_H - px(60), px(190), px(40)),
                                    "Upload", style="primary", font_size=13)
        self.palette = ["start", "target", "obstacle", "hole", "shockwave", "extratime", "shield", "life", "money", "unbound"]
        self.add_checkpoint_button = Button((config.WINDOW_W - px(620), config.WINDOW_H - px(60), px(150), px(40)),
                                           "Add Checkpoint", style="primary", font_size=13)
        self.delete_checkpoint_button = Button((config.WINDOW_W - px(780), config.WINDOW_H - px(60), px(150), px(40)),
                                              "Delete Checkpoint", style="plain", font_size=13)
        self.prev_section_button = Button((config.WINDOW_W - px(940), config.WINDOW_H - px(60), px(70), px(40)),
                                         "Prev", style="plain", font_size=14)
        self.next_section_button = Button((config.WINDOW_W - px(860), config.WINDOW_H - px(60), px(70), px(40)),
                                         "Next", style="plain", font_size=14)
        # Offline sharing / backup: the palette ends above these two buttons
        # and the bottom row is already full, so they live in the left panel.
        self.export_button = Button((px(10), px(530), px(150), px(38)),
                                    "Export .json", style="plain", font_size=13)
        self.import_button = Button((px(10), px(576), px(150), px(38)),
                                    "Import .json", style="plain", font_size=13)
        self.checkpoint_button = self.add_checkpoint_button
        self.dragging = None
        self.moving = None
        self.move_offset = (0.0, 0.0)
        self.selected = None
        self.context_menu = None
        self.start = (-7.0, 0.0)
        self.target = (7.0, 0.0)
        self.target_radius = 1.0
        self.obstacles = []
        self.pickups = []
        self.holes = []
        self.time_limit = 10.0
        self.sections = []
        self.section_index = 0
        self._placed_start = False
        self._placed_target = False
        self.naming = False
        self._naming_upload = False   # naming mode is used for uploading to the community
        self.name_buffer = ""
        self.message = ""
        self.busy = False             # set while a community upload is in flight
        self.uploaded = False         # an upload finished; reported to achievements on the main thread
        # Editing a saved level offers a choice: save over it, or Save As a
        # separate copy with a new (unique) name and a fresh id.
        self.save_choice = None        # None or {"upload": bool} while the choice panel is open
        card_w, card_h = px(470), px(196)
        self.choice_rect = pygame.Rect(0, 0, card_w, card_h)
        self.choice_rect.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        btn_w, btn_h, gap = px(140), px(40), px(10)
        row_x = self.choice_rect.centerx - (3 * btn_w + 2 * gap) // 2
        row_y = self.choice_rect.bottom - px(52)
        self.save_as_button = Button((row_x, row_y, btn_w, btn_h), "Save As", style="primary", font_size=15)
        self.save_direct_button = Button((row_x + btn_w + gap, row_y, btn_w, btn_h),
                                         "Save", style="primary", font_size=15)
        self.save_choice_cancel_button = Button((row_x + 2 * (btn_w + gap), row_y, btn_w, btn_h),
                                                "Cancel", style="plain", font_size=15)
        self._naming_save_as = False   # naming mode creates a new copy instead of renaming this level
        self.is_uploaded = False       # this level already has a public community row
        self._upload_state_checked = False
        if level is not None:
            self.start = getattr(level, "start", self.start)
            self.target = getattr(level, "target_center", self.target)
            self.target_radius = getattr(level, "target_radius", self.target_radius)
            self.obstacles = [dict(center=o.center, radius=o.radius) for o in getattr(level, "obstacles", ())]
            self.holes = [dict(black_center=tuple(getattr(h, "black_center", h[0] if isinstance(h, (tuple,list)) else (0.0,0.0))), white_center=tuple(getattr(h, "white_center", h[1] if isinstance(h, (tuple,list)) else (0.0,0.0))), radius=float(getattr(h, "radius", (h[2] if isinstance(h, (tuple,list)) and len(h)>2 else 0.5)))) for h in getattr(level, "holes", ())]
            self.pickups = [dict(center=p.center, radius=getattr(p, "radius", 0.45), kind=getattr(p, "kind", "shockwave")) for p in getattr(level, "pickups", ())]
            self.time_limit = float(getattr(level, "time_limit", 10.0))
            self._placed_start = True
            self._placed_target = True
            self.name_buffer = getattr(level, "name", "Custom")
            # Multi-section support.
            if getattr(level, "sections", ()):
                self.sections = [self._state_from_section(s) for s in level.sections]
            else:
                self.sections = [self._current_state()]
            self.section_index = 0
            # Ensure current fields mirror section 0.
            self._apply_section(0)
        else:
            self.sections = [self._current_state()]

    def _screen_to_world(self, pos):
        return self.viewport.to_world(*pos)

    def _naming_box(self):
        """The single name-input rectangle, shared by input and drawing."""
        return pygame.Rect(config.WINDOW_W // 2 - px(220), config.WINDOW_H - px(120),
                           px(440), px(44))

    def _own_level_id(self):
        """Id of an editor-created level (community copies are not ours to remove)."""
        level_id = getattr(self.level, "id", None) if self.level is not None else None
        try:
            return level_id if level_id is not None and int(level_id) >= 1000 else None
        except (TypeError, ValueError, OverflowError):
            return None

    def handle_event(self, event):
        if self.save_choice is not None:
            # A modal choice owns all input while it is open: the editor behind
            # it must not react to clicks, keys or the wheel.
            upload = bool(self.save_choice.get("upload"))
            action = None
            for button, choice in ((self.save_as_button, "save_as"),
                                   (self.save_direct_button, "save"),
                                   (self.save_choice_cancel_button, "cancel")):
                if button.handle_event(event) == "click":
                    action = choice
                    break
            if action is not None:
                self.audio.play("click")
                self.save_choice = None
                if action == "cancel":
                    self.message = ""
                elif action == "save_as":
                    self.naming = True
                    self._naming_upload = upload
                    self._naming_save_as = True
                    self.name_buffer = ""
                    self.message = "Enter a new name for the copy."
                else:
                    name = getattr(self.level, "name", "Custom") or "Custom"
                    if upload:
                        self._try_upload(name)
                    elif self._save(name):
                        from .level_editor_menu import LevelEditorMenuScene
                        self.manager.switch(LevelEditorMenuScene(self.manager))
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if not self.choice_rect.collidepoint(event.pos):
                    self.save_choice = None
                    self.message = ""
                    return
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self.save_choice = None
                self.message = ""
                return
            return
        if self.naming:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                # Cancel naming if clicked outside the name box
                if not self._naming_box().collidepoint(event.pos):
                    self.naming = False
                    self._naming_upload = False
                    self._naming_save_as = False
                    self.name_buffer = ""
                    self.message = ""
                    return
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    name = " ".join(self.name_buffer.split())
                    save_as = self._naming_save_as
                    if save_as and not name:
                        self.message = "Enter a new name for the copy."
                        self.audio.play("error")
                        return
                    name = name or "Custom"
                    upload = self._naming_upload
                    if upload:
                        self._naming_upload = False
                        self._naming_save_as = False
                        self.naming = False
                        self._try_upload(name, save_as=save_as)
                    else:
                        saved = self._save(name, save_as=save_as)
                        if saved:
                            self._naming_save_as = False
                            self.naming = False
                            if save_as:
                                # The copy has never been published, even when
                                # the level it came from was.
                                self.level = saved
                                self.is_uploaded = False
                                self._upload_state_checked = True
                            from .level_editor_menu import LevelEditorMenuScene
                            self.manager.switch(LevelEditorMenuScene(self.manager))
                elif event.key == pygame.K_BACKSPACE:
                    self.name_buffer = self.name_buffer[:-1]
                elif event.unicode and event.unicode.isprintable():
                    if len(self.name_buffer) < self.MAX_NAME_LEN:
                        self.name_buffer += event.unicode
            return
        if self._handle_context_menu(event):
            return
        if self.back_button.handle_event(event) == "click":
            self.audio.play("click")
            from .level_editor_menu import LevelEditorMenuScene
            self.manager.switch(LevelEditorMenuScene(self.manager))
            return
        if self.save_button.handle_event(event) == "click":
            self.audio.play("click")
            if self.level is not None:
                # Already saved: let the player overwrite it or save a new copy.
                self.save_choice = {"upload": False}
                self.message = ""
                return
            self.naming = True
            self._naming_upload = False
            self._naming_save_as = False
            if not self.name_buffer:
                self.name_buffer = "Custom"
            return
        if self.upload_button.handle_event(event) == "click":
            self.audio.play("click")
            if self.is_uploaded:
                # Published level: the button is "Cancel Upload" instead.
                self._cancel_upload()
                return
            if self.level is not None:
                self.save_choice = {"upload": True}
                self.message = ""
                return
            self.naming = True
            self._naming_upload = True
            self._naming_save_as = False
            self.message = ""
            if not self.name_buffer:
                self.name_buffer = "Custom"
            return
        if self.add_checkpoint_button.handle_event(event) == "click":
            self.audio.play("click")
            self.add_checkpoint()
            return
        if self.delete_checkpoint_button.handle_event(event) == "click":
            self.audio.play("click")
            self.delete_checkpoint()
            return
        if self.prev_section_button.handle_event(event) == "click":
            self.audio.play("click")
            self.prev_section()
            return
        if self.next_section_button.handle_event(event) == "click":
            self.audio.play("click")
            self.next_section()
            return
        if self.export_button.handle_event(event) == "click":
            self.audio.play("click")
            self._export_level()
            return
        if self.import_button.handle_event(event) == "click":
            self.audio.play("click")
            self._import_level()
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i, kind in enumerate(self.palette):
                r = pygame.Rect(px(10), px(60 + i * 46), px(160), px(40))
                if r.collidepoint(event.pos):
                    self.dragging = kind
                    self.selected = None
                    return
            ref = self._object_at(event.pos)
            if ref is not None:
                self.selected = ref
                self.moving = ref
                world = self._screen_to_world(event.pos)
                center = self._object_center(ref)
                self.move_offset = (center[0] - world[0], center[1] - world[1])
                return
            self.selected = None
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
            ref = self._object_at(event.pos)
            if ref is not None:
                self._open_context_menu(event.pos, ref)
                return
        if event.type == pygame.MOUSEMOTION and self.moving is not None:
            self._move_selected(event.pos)
            return
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.dragging:
                if self._in_playfield(event.pos):
                    if self.dragging == "start" and self._placed_start:
                        self.message = "Start is already placed"
                    elif self.dragging == "target" and self._placed_target:
                        self.message = "Target is already placed"
                    else:
                        self._place(self.dragging, self._screen_to_world(event.pos))
                self.dragging = None
                return
            if self.moving is not None:
                ref = self.moving
                self.moving = None
                if not self._in_playfield(event.pos):
                    # Drag-to-trash: releasing an existing object over the
                    # palette (or anywhere outside the playfield) deletes it.
                    self._delete_object(ref)
                    self.message = "Deleted."
                return
        if event.type == pygame.MOUSEWHEEL:
            self._resize_selected(event.y * 0.1)
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_DELETE, pygame.K_BACKSPACE) and self.selected:
                self._delete_object(self.selected)
            elif event.key in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
                self._resize_selected(0.1)
            elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                self._resize_selected(-0.1)

    def update(self, dt):
        if self.uploaded:
            self.uploaded = False
            self.is_uploaded = True
            from ..achievements import unlock
            unlock(self.manager, "signal_sent")
        account = self.manager.account
        authenticated = bool(
            account is not None
            and account.is_configured()
            and account.is_authenticated()
            and account.current_user is not None
        )
        self.upload_button.enabled = authenticated
        if not authenticated:
            self.upload_button.label = "Upload (login)"
            self.upload_button.style = "primary"
        else:
            level_id = self._own_level_id()
            if level_id is not None and not self._upload_state_checked and not self.busy:
                # Probe once, off the main thread, whether this level is public.
                self._upload_state_checked = True
                try:
                    community.is_own_level_uploaded(
                        account, level_id,
                        on_success=self._on_upload_state,
                        on_error=self._on_upload_state_error,
                    )
                except Exception:  # noqa: BLE001 - offline: keep the Upload label
                    self._upload_state_checked = False
            self.upload_button.label = "Cancel Upload" if self.is_uploaded else "Upload"
            self.upload_button.style = "danger" if self.is_uploaded else "primary"

    def draw(self, surface):
        surface.fill(config.BG)
        # The left panel is where objects are picked up (and where they can be
        # dropped to delete); the right side is the placeable playfield. Draw
        # an unmistakable divider so the two areas can never be confused.
        panel = pygame.Rect(0, 0, config.PANEL_W, config.WINDOW_H)
        pygame.draw.rect(surface, config.PANEL_BG, panel)
        divider = max(1, px(2))
        pygame.draw.line(surface, config.PANEL_EDGE,
                         (config.PANEL_W - divider, 0),
                         (config.PANEL_W - divider, config.WINDOW_H), divider)
        pygame.draw.line(surface, config.ACCENT,
                         (config.PANEL_W, 0), (config.PANEL_W, config.WINDOW_H), divider)
        draw_text(surface, "Palette", (px(16), px(16)), 16, config.TEXT_DIM, kind="bold")
        for i, kind in enumerate(self.palette):
            r = pygame.Rect(px(10), px(60 + i * 46), px(160), px(40))
            pygame.draw.rect(surface, config.PANEL_BG, r, border_radius=px(6))
            label = kind
            center = (r.centerx - px(40), r.centery)
            if kind == "start":
                img = load_image("ui.start_marker", size_px=(px(24), px(24)))
                if img is not None:
                    surface.blit(img, img.get_rect(center=center))
                else:
                    pygame.draw.circle(surface, (100, 200, 100), center, px(8))
            elif kind == "target":
                img = load_image("target.planet", size_px=(px(24), px(24)))
                if img is not None:
                    surface.blit(img, img.get_rect(center=center))
                else:
                    pygame.draw.circle(surface, (200, 100, 100), center, px(10))
            elif kind == "obstacle":
                img = load_image("obstacle.rock01", size_px=(px(24), px(24)))
                if img is not None:
                    surface.blit(img, img.get_rect(center=center))
                else:
                    sprites.draw_obstacle(surface, center, px(12), 0.0)
            elif kind in ("hole", "black_hole", "white_hole", "black", "white"):
                pygame.draw.circle(surface, (20, 20, 40), center, px(10))
                pygame.draw.circle(surface, (220, 220, 255), (center[0]+px(18), center[1]), px(10))
            else:
                pickup_key = {
                    "shockwave": "pickup.shockwave",
                    "extratime": "pickup.extratime",
                    "shield": "pickup.shield",
                    "life": "pickup.life",
                    "money": "pickup.money",
                    "unbound": "pickup.unbound",
                }.get(kind, "pickup.shockwave")
                img = load_image(pickup_key, size_px=(px(24), px(24)))
                if img is not None:
                    surface.blit(img, img.get_rect(center=center))
                else:
                    sprites.draw_pickup(surface, center, px(12), 0.0, kind=kind)
            draw_text(surface, fit_text(label, px(72), 12), (r.x + px(80), r.centery),
                      12, config.TEXT, anchor="midleft")
        self.export_button.draw(surface)
        self.import_button.draw(surface)
        self.back_button.draw(surface)
        self.save_button.draw(surface)
        self.upload_button.draw(surface)
        self.add_checkpoint_button.draw(surface)
        self.delete_checkpoint_button.draw(surface)
        self.prev_section_button.draw(surface)
        self.next_section_button.draw(surface)
        # Use viewport for world-to-screen conversion (same as gameplay)
        sx, sy = self.viewport.to_screen(*self.start)
        sprites.draw_start_marker(surface, (sx, sy), self.START_RADIUS * self.viewport.scale, 0.0)
        tx, ty = self.viewport.to_screen(*self.target)
        if self.section_count > 1 and self.section_index < self.section_count - 1:
            sprites.draw_checkpoint(surface, (tx, ty), self.target_radius * self.viewport.scale, 0.0)
        else:
            sprites.draw_target(surface, (tx, ty), self.target_radius * self.viewport.scale, 0.0)
        for i, o in enumerate(self.obstacles):
            ox, oy = self.viewport.to_screen(*o["center"])
            sprites.draw_obstacle(surface, (ox, oy), o["radius"] * self.viewport.scale, 0.0)
            if self.selected == ("obstacle", i):
                pygame.draw.circle(surface, config.ACCENT, (int(ox), int(oy)), int(o["radius"] * self.viewport.scale) + px(3), 1)
        for i, p in enumerate(self.pickups):
            px_, py_ = self.viewport.to_screen(*p["center"])
            sprites.draw_pickup(surface, (px_, py_), p["radius"] * self.viewport.scale, 0.0, kind=p["kind"])
            if self.selected == ("pickup", i):
                pygame.draw.circle(surface, config.ACCENT, (int(px_), int(py_)), int(p["radius"] * self.viewport.scale) + px(3), 1)
        for i, h in enumerate(self.holes):
            bc = self.viewport.to_screen(*h["black_center"])
            wc = self.viewport.to_screen(*h["white_center"])
            r = h["radius"] * self.viewport.scale
            sprites.draw_black_hole(surface, bc, r, 0.0)
            sprites.draw_white_hole(surface, wc, r, 0.0)
            if self.selected == ("hole", i):
                pygame.draw.circle(surface, config.ACCENT, (int(bc[0]), int(bc[1])), int(r)+px(3), 1)
                pygame.draw.circle(surface, config.ACCENT, (int(wc[0]), int(wc[1])), int(r)+px(3), 1)
            elif self.selected == ("black_hole", i):
                pygame.draw.circle(surface, config.ACCENT, (int(bc[0]), int(bc[1])), int(r)+px(3), 1)
            elif self.selected == ("white_hole", i):
                pygame.draw.circle(surface, config.ACCENT, (int(wc[0]), int(wc[1])), int(r)+px(3), 1)
        if self.selected == ("start", None):
            pygame.draw.circle(surface, config.ACCENT, (int(sx), int(sy)), int(self.START_RADIUS * self.viewport.scale) + px(3), 1)
        elif self.selected == ("target", None):
            pygame.draw.circle(surface, config.ACCENT, (int(tx), int(ty)), int(self.target_radius * self.viewport.scale) + px(3), 1)
        # Draw the headings after world objects so a prop placed near the top
        # cannot cover them.
        draw_text(surface, f"Section {self.section_index + 1} / {self.section_count}",
                  (config.WINDOW_W // 2, px(58)), 16, config.TEXT, kind="bold", anchor="center")
        draw_text(surface, "Level Editor", (config.WINDOW_W // 2, px(30)), 24,
                  config.TEXT, kind="bold", anchor="center")
        if self.dragging:
            mx, my = canvas_mouse_position(self.manager)
            draw_text(surface, fit_text(self.dragging, px(120), 14),
                      (min(mx + px(10), config.WINDOW_W - px(125)),
                       min(my + px(10), config.WINDOW_H - px(76))), 14, config.ACCENT)
        if self.naming:
            box = self._naming_box()
            pygame.draw.rect(surface, config.PANEL_BG, box, border_radius=px(6))
            pygame.draw.rect(surface, config.ACCENT, box, width=2, border_radius=px(6))
            # The template's fixed prefix is translated by t(); the name being
            # typed is player text and must stay verbatim (e.g. "obstacle").
            from ..i18n import verbatim
            label = verbatim(t("Name: {name}", name=self.name_buffer + "_"))
            draw_text(surface, fit_text(label, box.w - px(24), 20),
                      (box.x + px(12), box.centery), 20, config.ACCENT, anchor="midleft")
        elif self.save_choice is None and self.dragging is None and self.moving is None:
            draw_text(surface, fit_text(
                "Right-click an object: Delete / Modify | Drag to move | Wheel or +/- to resize",
                config.WINDOW_W - px(40), 13),
                (config.WINDOW_W // 2, config.WINDOW_H - px(76)), 13,
                config.TEXT_DIM, anchor="center")
        if not self.naming and self.save_choice is None:
            # The playfield is a coordinate graph: (x, y) under the mouse.
            draw_coordinate_readout(surface, canvas_mouse_position(self.manager),
                                    self.viewport)
        # The bottom row is occupied by buttons (WINDOW_H - px(60) .. -px(20));
        # keep the status line above it so translated messages cannot overlap.
        if self.message:
            plot_center_x = (config.WINDOW_W + config.PANEL_W) // 2
            draw_text(surface, fit_text(self.message, config.WINDOW_W - config.PANEL_W - px(40), 14),
                      (plot_center_x, px(88)), 14, config.ACCENT, anchor="center")
        if self.context_menu is not None:
            _, rect = self.context_menu
            pygame.draw.rect(surface, config.PANEL_BG, rect, border_radius=px(4))
            pygame.draw.rect(surface, config.ACCENT, rect, width=1, border_radius=px(4))
            draw_text(surface, "Delete", (rect.centerx, rect.y + rect.height // 4), 13, config.TEXT, anchor="center")
            draw_text(surface, "Modify", (rect.centerx, rect.y + rect.height * 3 // 4), 13, config.TEXT, anchor="center")
        if self.dragging or self.moving is not None:
            # Outline the placeable area and mark the trash zone while a drag
            # is in progress.
            pygame.draw.rect(surface, config.SUCCESS, pygame.Rect(self.viewport.rect),
                             width=max(1, px(2)))
            mx, my = canvas_mouse_position(self.manager)
            if 0 <= mx < config.PANEL_W and 0 <= my < config.WINDOW_H:
                trash = pygame.Rect(px(10), config.WINDOW_H - px(96),
                                    config.PANEL_W - px(20), px(34))
                pygame.draw.rect(surface, config.DANGER, trash,
                                 width=max(1, px(2)), border_radius=px(4))
                draw_text(surface, fit_text("Release here to delete", trash.w - px(12), 13),
                          trash.center, 13, config.DANGER, anchor="center")
        if self.save_choice is not None:
            # Modal Save / Save As choice for an already saved level.
            shade = pygame.Surface((config.WINDOW_W, config.WINDOW_H), pygame.SRCALPHA)
            shade.fill((5, 8, 18, 180))
            surface.blit(shade, (0, 0))
            draw_panel_box(surface, self.choice_rect, config.PANEL_BG, config.ACCENT, 6)
            upload = bool(self.save_choice.get("upload"))
            draw_text(surface, "Upload level" if upload else "Save level",
                      (self.choice_rect.centerx, self.choice_rect.y + px(22)), 22,
                      config.ACCENT, kind="bold", anchor="midtop")
            draw_text(surface, "Choose how to save this level:",
                      (self.choice_rect.centerx, self.choice_rect.y + px(64)), 14,
                      config.TEXT_DIM, anchor="midtop")
            self.save_as_button.draw(surface)
            self.save_direct_button.draw(surface)
            self.save_choice_cancel_button.draw(surface)
