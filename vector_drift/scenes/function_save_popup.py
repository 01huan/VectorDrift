"""Name the force function currently in use and save it to the Block Workshop.

A small reusable panel used by the Mission Complete screen.  It shows the
Fx/Fy that were just used, asks for a name and writes the pair into the
player's library through the data-level helper in ``function_library``.  The
calling scene owns the modal and its backdrop; this module only owns the
widgets, their layout and the status line.
"""

import pygame

from .. import config
from ..config import px
from ..function_library import MAX_NAME_LEN, save_current_function
from ..ui import Button, TextInput, draw_text, fit_text


class FunctionNamer:
    """Name field, Save/Cancel buttons and a status line for one function."""

    BTN_H = 32

    def __init__(self, fx="", fy="", *, placeholder="Name this function", blocks=()):
        self.fx = ""
        self.fy = ""
        # The blocks the field was built from (kept with the function); none
        # for a typed formula.
        self.blocks = tuple(blocks or ())
        self.name_input = TextInput((0, 0, 1, 1), placeholder, font_size=15,
                                    max_length=MAX_NAME_LEN)
        self.save_button = Button((0, 0, 1, 1), "Save", style="primary", font_size=14)
        self.cancel_button = Button((0, 0, 1, 1), "Cancel", style="plain", font_size=14)
        self.message = ""
        self.message_color = config.TEXT
        self.x = self.y = self.w = 0
        self.set_formulas(fx, fy)

    # ------------------------------------------------------------------ state
    def set_formulas(self, fx, fy):
        """The exact Fx/Fy text that will be stored when Save is pressed."""
        self.fx = "" if fx is None else str(fx)
        self.fy = "" if fy is None else str(fy)

    def reset(self, fx=None, fy=None):
        """Open afresh: clear the name/status, optionally refresh the formulas."""
        if fx is not None or fy is not None:
            self.set_formulas(fx, fy)
        self.name_input.set_text("")
        self.name_input.active = False
        self.say()

    def say(self, text="", color=None):
        self.message = text or ""
        self.message_color = color or config.TEXT

    def place(self, x, y, w):
        """Lay the widgets out in a region starting at (x, y), ``w`` px wide."""
        self.x, self.y, self.w = x, y, w
        save_w, cancel_w, gap = px(70), px(66), px(6)
        name_w = max(px(60), w - save_w - cancel_w - 2 * gap)
        self.name_input.rect = pygame.Rect(x, y, name_w, px(self.BTN_H))
        self.save_button.rect = pygame.Rect(x + name_w + gap, y, save_w, px(self.BTN_H))
        self.cancel_button.rect = pygame.Rect(self.save_button.rect.right + gap, y,
                                              cancel_w, px(self.BTN_H))

    # ------------------------------------------------------------------ input
    def handle_event(self, event):
        """Return ``"save"``, ``"cancel"`` or None; the caller owns the modal."""
        self.name_input.handle_event(event)
        if self.save_button.handle_event(event) == "click":
            return "save"
        if self.cancel_button.handle_event(event) == "click":
            return "cancel"
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                return "save"
            if event.key == pygame.K_ESCAPE:
                return "cancel"
        return None

    def save(self, session, account=None):
        """Write the named formulas into the library; True on success.

        The caller supplies the account so the profile is saved the same way
        the Block Workshop saves it.  User-caused failures (bad name, full
        library, unparsable formulas) never raise: they come back as a message.
        """
        result = save_current_function(session, self.name_input.text, self.fx, self.fy,
                                       blocks=self.blocks)
        self.say(result.message, config.SUCCESS if result.ok else config.WARNING)
        if result.ok:
            from ..account.integration import save_progress

            try:
                save_progress(account, session)
            except Exception:  # noqa: BLE001 - the local library is already saved
                pass
        return result.ok

    # ------------------------------------------------------------------ draw
    def draw(self, surface):
        """Draw the formula preview, the field/buttons and the status line."""
        from ..i18n import verbatim
        preview = f"Fx {self.fx or '-'}    Fy {self.fy or '-'}"
        draw_text(surface, fit_text(verbatim(preview), self.w, 12, "mono"),
                  (self.x, self.y - px(14)), 12, config.TEXT_DIM, kind="mono",
                  anchor="midleft")
        self.name_input.draw(surface)
        self.save_button.draw(surface)
        self.cancel_button.draw(surface)
        if self.message:
            draw_text(surface, fit_text(self.message, self.w, 12, "mono"),
                      (self.x, self.y + px(self.BTN_H) + px(6)), 12,
                      self.message_color, anchor="midleft")
