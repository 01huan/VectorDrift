"""Autocomplete and signature hints for the code editor.

The editor remembers the entries offered for the identifier under the cursor
(:mod:`expr_completion` decides them), lets Up/Down pick one and Tab/Enter
insert it, and draws the small popup.  The popup is only a convenience: every
other key keeps its usual meaning, so the editor works exactly as before
while the popup is closed.
"""

import pygame

from . import config
from .config import px
from .expr_completion import completions_for, insertion_for
from .ui_fonts import _needs_cjk_font, draw_text, fit_text, get_font


class CodeEditorCompleteMixin:
    """Completion state, keys and popup drawing for ``CodeEditor``."""

    def _init_completions(self):
        self.completions = ()
        self.completion_index = 0
        self._completion_span = None       # (start, end) of the replaced text

    # -- state -----------------------------------------------------------------
    def completion_open(self):
        """Whether the completion popup is showing."""
        return bool(self.completions) and self.enabled and self.focused

    def close_completions(self):
        """Dismiss the popup (a click elsewhere, a scene change)."""
        self._close_completions()

    def _close_completions(self):
        self.completions = ()
        self.completion_index = 0
        self._completion_span = None

    def _refresh_completions(self):
        """Offer completions for the identifier ending at the cursor, if any."""
        if not (self.enabled and self.focused) or self.selection() is not None:
            self._close_completions()
            return
        result = completions_for(self.lines[self.line], self.col)
        if result is None:
            self._close_completions()
            return
        # Typing more narrows the list: keep the highlighted entry when it
        # survives.  Deleting widens it again, and then the exact match must
        # be first again, so the old highlight is dropped.
        previous_span = self._completion_span
        widened = previous_span is not None and (
            result.end - result.start < previous_span[1] - previous_span[0])
        previous = (self.completions[self.completion_index].name
                    if self.completions and not widened else None)
        self.completions = result.items
        self._completion_span = (result.start, result.end)
        self.completion_index = 0
        for index, item in enumerate(result.items):
            if item.name == previous:
                self.completion_index = index
                break

    # -- keys ------------------------------------------------------------------
    def _completion_key(self, key):
        """Handle a key while the popup is open; True when it was consumed."""
        if not self.completion_open():
            return False
        if key == pygame.K_ESCAPE:
            self._close_completions()
            return True
        if key in (pygame.K_UP, pygame.K_DOWN):
            step = -1 if key == pygame.K_UP else 1
            self.completion_index = (self.completion_index + step) % len(self.completions)
            return True
        if key in (pygame.K_TAB, pygame.K_RETURN, pygame.K_KP_ENTER):
            # A no-op apply (the typed text already is the only match) lets
            # the key keep its normal meaning: Enter can still launch.
            return self._apply_completion()
        return False

    def _apply_completion(self):
        """Insert the highlighted entry as one undoable edit.

        Returns True when the key is consumed: the entry was applied, or
        nothing fitted on the line.  False only for a true no-op (the typed
        text already is the completion), so the key keeps its normal meaning.
        """
        if not self.completion_open() or self._completion_span is None:
            return False
        item = self.completions[self.completion_index]
        text = self.lines[self.line]
        start, end = self._completion_span
        insert, selection = insertion_for(item, text[end:])
        room = self.max_len - (len(text) - (end - start))
        if len(insert) > room:
            # The full signature does not fit: keep the name if it does.
            insert, selection = item.name, None
            if len(insert) > room:
                # Nothing fits: close the popup and keep the key from doing
                # something else (Tab would move to the next line).
                self._close_completions()
                return True
        new_text = text[:start] + insert + text[end:]
        if new_text == text:
            self._close_completions()
            return False
        before = self._state()
        self.lines[self.line] = new_text
        self.col = start + len(insert)
        self.anchor = None
        self._close_completions()
        self._changed()
        if selection is not None:
            # Select the argument list so typing replaces the placeholders.
            # Set before recording, so undo/redo restores the selection too.
            self.anchor = start + selection[0]
            self.col = start + selection[1]
        self._record(before)
        return True

    # -- drawing ---------------------------------------------------------------
    def _draw_completions(self, surface):
        """The popup: matching signatures, the selected one highlighted, its help."""
        if not self.completion_open() or self._completion_span is None:
            return
        from .i18n import translate

        pad = px(4)
        row_h = self.small_mono.get_height() + px(4)
        desc_font = get_font(12)
        desc_h = desc_font.get_height() + px(2)
        width = min(self.rect.w, max(px(120), self.rect.w - px(8)))
        line = self.line_rect(self.line)
        # Never cover the line being edited: use only the room below it, and
        # stop above the footer (the scene draws its rows after the editor).
        bottom = self.footer_rect.y if self.footer_title else self.rect.bottom
        space = bottom - px(2) - (line.bottom + px(2))
        max_rows = max(1, (space - pad * 2 - desc_h) // row_h)
        rows = min(len(self.completions), max_rows)
        first = max(0, min(self.completion_index - rows // 2,
                          len(self.completions) - rows))
        height = pad * 2 + rows * row_h + desc_h
        area = self.text_area(self.line)
        cursor_x = (area.x - self._scroll[self.line]
                    + self.font.size(self.lines[self.line][: self.col])[0])
        left = self.rect.x + px(4)
        x = min(max(cursor_x, left), max(left, self.rect.right - width - px(4)))
        y = line.bottom + px(2)
        box = pygame.Rect(x, y, width, height)
        pygame.draw.rect(surface, config.EDITOR_TABBAR, box, border_radius=px(4))
        pygame.draw.rect(surface, config.EDITOR_BORDER, box,
                         width=max(1, px(1)), border_radius=px(4))
        for offset in range(rows):
            index = first + offset
            item = self.completions[index]
            row = pygame.Rect(box.x + 1, box.y + pad + offset * row_h, box.w - 2, row_h)
            if index == self.completion_index:
                pygame.draw.rect(surface, config.EDITOR_SELECTION, row)
            # Signatures are code: never translate them.
            draw_text(surface, item.signature, (row.x + px(6), row.centery), 13,
                      config.TEXT, kind="mono", anchor="midleft", translate=False)
        sep_y = box.bottom - pad - desc_h
        pygame.draw.line(surface, config.EDITOR_BORDER, (box.x + px(4), sep_y),
                         (box.right - px(4), sep_y), max(1, px(1)))
        hint = translate("Tab / Enter")
        if rows < len(self.completions):
            hint = f"{self.completion_index + 1} / {len(self.completions)} · {hint}"
        hint_font = get_font(11, cjk=_needs_cjk_font(hint))
        hint_w = hint_font.size(hint)[0] + px(8)
        summary = self.completions[self.completion_index].summary
        room = box.w - px(12) - hint_w
        if room > px(40):
            draw_text(surface, fit_text(summary, room, 12),
                      (box.x + px(6), sep_y + desc_h // 2), 12, config.TEXT_DIM,
                      anchor="midleft")
            draw_text(surface, hint, (box.right - px(6), sep_y + desc_h // 2), 11,
                      config.TEXT_FAINT, anchor="midright")
        else:
            draw_text(surface, fit_text(summary, box.w - px(12), 12),
                      (box.x + px(6), sep_y + desc_h // 2), 12, config.TEXT_DIM,
                      anchor="midleft")
