"""Login / register screens backed by Supabase Auth."""

from __future__ import annotations

import pygame

from .. import config, render
from ..account.validation import (
    auth_error_kind,
    describe_auth_error,
    email_problem,
    normalize_email,
)
from ..config import px
from ..i18n import t
from ..ui import Button, draw_text, get_font
from .base import Scene


def _auth_error_status(exc, email=""):
    """The sentence for a failed auth call, translated when the cause is known.

    None means the error was not recognised: the caller shows the raw text.
    """
    if auth_error_kind(exc) == "other":
        return None
    return t(describe_auth_error(exc), email=email)


class _TextInput:
    def __init__(self, rect, placeholder="", password=False):
        self.rect = pygame.Rect(rect)
        self.placeholder = placeholder
        self.password = password
        self._text = ""
        self.cursor = 0
        self.active = False
        self._keydown_inserted = False
        self._last_keydown_char = ""

    @property
    def text(self):
        return self._text

    @text.setter
    def text(self, value):
        self._text = value
        if self.cursor > len(self._text):
            self.cursor = len(self._text)

    def _font(self):
        return get_font(16, "ui")

    def _scroll_offset(self, display, cursor):
        """How far the text shifts left so the cursor stays inside the box."""
        inner = self.rect.w - px(16)
        if inner <= 0:
            return 0
        font = self._font()
        total = font.size(display)[0]
        if total <= inner:
            return 0
        caret = font.size(display[:cursor])[0]
        return max(0, min(caret - inner, total - inner))

    def _insert(self, text):
        if not text:
            return
        self.text = self.text[:self.cursor] + text + self.text[self.cursor:]
        self.cursor += len(text)

    def _delete_before(self):
        # At the start of the field Backspace does nothing; it must never eat
        # the last character from there.
        if self.cursor > 0:
            self.cursor -= 1
            self.text = self.text[:self.cursor] + self.text[self.cursor+1:]

    def _delete_after(self):
        if self.cursor < len(self.text):
            self.text = self.text[:self.cursor] + self.text[self.cursor + 1:]

    def _move_cursor_to_pos(self, x):
        font = self._font()
        display = "*" * len(self.text) if self.password else self.text
        x += self._scroll_offset(display, self.cursor)     # undo the drawn text's shift
        # find nearest cursor index
        best = 0
        best_dist = abs((self.rect.x + px(8)) - x)
        for i in range(len(display) + 1):
            w = font.size(display[:i])[0]
            pos_x = self.rect.x + px(8) + w
            dist = abs(pos_x - x)
            if dist < best_dist:
                best_dist = dist
                best = i
        self.cursor = best

    def handle_event(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._keydown_inserted = False
            self._last_keydown_char = ""
            self.active = self.rect.collidepoint(event.pos)
            if self.active:
                self._move_cursor_to_pos(event.pos[0])
            return
        if not self.active:
            return
        if event.type == pygame.TEXTINPUT:
            txt = getattr(event, "text", "")
            if self._keydown_inserted and txt == self._last_keydown_char:
                self._keydown_inserted = False
                self._last_keydown_char = ""
                return
            self._insert(txt)
            self._keydown_inserted = False
            self._last_keydown_char = ""
            return
        if event.type != pygame.KEYDOWN:
            return
        self._keydown_inserted = False
        self._last_keydown_char = ""
        mod = getattr(event, "mod", 0)
        ctrl = bool(mod & pygame.KMOD_CTRL)
        if event.key == pygame.K_BACKSPACE:
            self._delete_before()
        elif event.key == pygame.K_DELETE:
            self._delete_after()
        elif event.key == pygame.K_LEFT:
            self.cursor = max(0, self.cursor - 1)
        elif event.key == pygame.K_RIGHT:
            self.cursor = min(len(self.text), self.cursor + 1)
        elif event.key == pygame.K_HOME:
            self.cursor = 0
        elif event.key == pygame.K_END:
            self.cursor = len(self.text)
        elif ctrl and event.key in (pygame.K_c, pygame.K_x) and self.password:
            pass                    # a password never goes to the clipboard (nor is cut)
        elif ctrl and event.key == pygame.K_c:
            try:
                pygame.scrap.put_text(self.text)
            except Exception:
                pass
        elif ctrl and event.key == pygame.K_v:
            try:
                txt = pygame.scrap.get_text()
            except Exception:
                txt = None
            if txt:
                self._insert(txt)
        elif ctrl and event.key == pygame.K_x:
            try:
                pygame.scrap.put_text(self.text)
            except Exception:
                pass
            self.text = ""
            self.cursor = 0
        elif ctrl and event.key == pygame.K_a:
            self.cursor = len(self.text)
        elif event.key in (
            pygame.K_KP0, pygame.K_KP1, pygame.K_KP2,
            pygame.K_KP3, pygame.K_KP4, pygame.K_KP5,
            pygame.K_KP6, pygame.K_KP7, pygame.K_KP8,
            pygame.K_KP9
        ):
            keypad_map = {
                pygame.K_KP0: "0",
                pygame.K_KP1: "1",
                pygame.K_KP2: "2",
                pygame.K_KP3: "3",
                pygame.K_KP4: "4",
                pygame.K_KP5: "5",
                pygame.K_KP6: "6",
                pygame.K_KP7: "7",
                pygame.K_KP8: "8",
                pygame.K_KP9: "9",
            }

            ch = keypad_map[event.key]
            self._insert(ch)
            self._keydown_inserted = True
            self._last_keydown_char = ch

        elif event.key == pygame.K_KP_PERIOD:
            self._insert(".")
            self._keydown_inserted = True
            self._last_keydown_char = "."

        elif event.unicode and len(event.unicode) == 1 and event.unicode.isprintable():
            self._insert(event.unicode)
            self._keydown_inserted = True
            self._last_keydown_char = event.unicode
            pass

    def draw(self, surface):
        pygame.draw.rect(surface, config.EDITOR_BG, self.rect, border_radius=px(4))
        pygame.draw.rect(surface, config.ACCENT if self.active else config.EDITOR_BORDER,
                         self.rect, width=max(1, px(1)), border_radius=px(4))
        display = "*" * len(self.text) if self.password else self.text
        offset = self._scroll_offset(display, self.cursor) if display else 0
        previous_clip = surface.get_clip()
        surface.set_clip(self.rect)         # long text scrolls; it never leaves the box
        try:
            if not display:
                draw_text(surface, self.placeholder, (self.rect.x + px(8), self.rect.centery),
                          16, config.TEXT_FAINT, anchor="midleft")
            else:
                # Typed credentials and names are player text: never translate them.
                draw_text(surface, display, (self.rect.x + px(8) - offset, self.rect.centery),
                          16, config.TEXT, anchor="midleft", translate=False)
            if self.active:
                font = self._font()
                prefix = "*" * self.cursor if self.password else self.text[:self.cursor]
                cx = self.rect.x + px(8) + font.size(prefix)[0] - offset
                pygame.draw.line(surface, config.EDITOR_CURSOR,
                                 (cx, self.rect.y + px(6)), (cx, self.rect.bottom - px(6)), max(1, px(1)))
        finally:
            surface.set_clip(previous_clip)


class LoginScene(Scene):
    music = "menu"

    def __init__(self, manager):
        super().__init__(manager)
        self.background = render.make_space_background((config.WINDOW_W, config.WINDOW_H), seed=9, star_count=220)
        cx = config.WINDOW_W // 2
        self.email_input = _TextInput((cx - px(180), px(220), px(360), px(40)), "Email")
        self.password_input = _TextInput((cx - px(180), px(280), px(360), px(40)), "Password", password=True)
        self.email_input.active = True
        self.login_button = Button((cx - px(180), px(340), px(170), px(44)), "Login", style="primary", font_size=17)
        self.register_button = Button((cx + px(10), px(340), px(170), px(44)), "Register", style="plain", font_size=17)
        self.forgot_button = Button((cx - px(180), px(400), px(170), px(36)), "Forgot password", style="plain", font_size=14)
        self.back_button = Button((cx + px(10), px(400), px(170), px(36)), "Back", style="plain", font_size=14)
        self.delete_local_button = Button((cx - px(180), px(460), px(360), px(36)), "Delete local data", style="danger", font_size=14)
        self.clear_local_button = self.delete_local_button
        self.delete_guest_data_button = self.delete_local_button
        self.status = ""
        self._busy = False
        self._conflict = None
        self.use_local_button = Button((cx - px(180), px(420), px(170), px(44)), "Use Local", style="primary", font_size=15)
        self.use_cloud_button = Button((cx + px(10), px(420), px(170), px(44)), "Use Cloud", style="plain", font_size=15)

    def _delete_local(self):
        account = self.manager.account
        if account is not None:
            try:
                account.delete_local_data(self.session)
            except Exception:
                from vector_drift.account.integration import clear_guest_profile
                clear_guest_profile(self.session)
        else:
            from vector_drift.account.integration import clear_guest_profile
            clear_guest_profile(self.session)
        self._set_status("Local data deleted.")

    def _set_status(self, msg):
        self.status = msg

    def handle_event(self, event):
        if self._conflict is not None:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.use_local_button.handle_event(event) == "click":
                    self._resolve_conflict(True)
                    return
                if self.use_cloud_button.handle_event(event) == "click":
                    self._resolve_conflict(False)
                    return
            return
        self.email_input.handle_event(event)
        self.password_input.handle_event(event)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.login_button.handle_event(event) == "click":
                self._try_login()
                return
            if self.register_button.handle_event(event) == "click":
                from .auth import RegisterScene
                self.manager.switch(RegisterScene(self.manager))
                return
            if self.forgot_button.handle_event(event) == "click":
                self._forgot_password()
                return
            if self.back_button.handle_event(event) == "click":
                from .menu import MenuScene
                self.manager.switch(MenuScene(self.manager))
                return
            if self.delete_local_button.handle_event(event) == "click":
                self._delete_local()
                return
        elif event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._try_login()
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            from .menu import MenuScene          # Esc works like Back
            self.manager.switch(MenuScene(self.manager))

    def _resolve_conflict(self, prefer_local: bool):
        c = self._conflict
        if c is None:
            return
        account = self.manager.account
        from vector_drift.account.integration import (
            apply_profile_to_session,
            save_guest_profile,
            save_progress,
        )
        chosen = c["local"] if prefer_local else c["cloud"]
        apply_profile_to_session(self.session, chosen, c["user_id"], c["email"])
        if prefer_local:
            if account is not None:
                save_progress(account, self.session)
        else:
            save_guest_profile(self.session)
        self._conflict = None
        from .menu import MenuScene
        self.manager.switch(MenuScene(self.manager))

    def _try_login(self):
        if self._busy:
            return
        email = normalize_email(self.email_input.text)
        self.email_input.text = email
        password = self.password_input.text
        if not email or not password:
            self._set_status("Email and password are required.")
            return
        if email_problem(email):
            self._set_status("Enter a valid email address.")
            return
        account = self.manager.account
        if account is None or not account.is_configured():
            self._set_status("Supabase is not configured.")
            return
        if account.is_busy:
            self._set_status("Please wait, finishing previous request...")
            return
        self._busy = True
        self.login_button.enabled = False
        self.email_input.active = False
        self.password_input.active = False
        self._set_status("Signing in...")

        def ok(_user):
            self._busy = False
            self.login_button.enabled = True
            profile = account.profile
            if profile is not None and account.current_user is not None:
                from vector_drift.account.integration import (
                    profiles_equal,
                    save_guest_profile,
                    save_progress,
                )
                from vector_drift.account.local_profile_manager import LocalProfileManager
                # 先將目前未登入賺的進度寫入本地，避免登入後被雲端舊資料覆蓋。
                save_guest_profile(self.session)
                local = LocalProfileManager().load()
                if local is None or profile is None or profiles_equal(local, profile):
                    from vector_drift.account.integration import apply_profile_to_session
                    chosen = local if local is not None else profile
                    apply_profile_to_session(self.session, chosen, account.current_user.id, account.current_user.email)
                    # 本地較新且雲端已有資料時，把本地推回雲端，讓兩端收斂。
                    if chosen is not None and chosen is not profile and profile is not None:
                        save_progress(account, self.session)
                else:
                    # 資料不同：詢問使用者要用本地還是雲端覆蓋另一個。
                    self._conflict = {
                        "local": local,
                        "cloud": profile,
                        "user_id": account.current_user.id,
                        "email": account.current_user.email,
                    }
                    self._set_status("Local and cloud data differ. Choose which to keep.")
                    return
            from .menu import MenuScene
            self.manager.switch(MenuScene(self.manager))

        def err(exc):
            self._busy = False
            self.login_button.enabled = True
            self._set_status(_auth_error_status(exc, email) or f"Login failed: {exc}")

        account.sign_in_async(email, password, on_success=ok, on_error=err)
    def _forgot_password(self):
        email = normalize_email(self.email_input.text)
        self.email_input.text = email
        if not email:
            self._set_status("Enter your email first.")
            return
        if email_problem(email):
            self._set_status("Enter a valid email address.")
            return
        account = self.manager.account
        if account is None or not account.is_configured():
            self._set_status("Supabase is not configured.")
            return
        if account.is_busy:
            self._set_status("Please wait, finishing previous request...")
            return
        self._set_status(t("Sending reset email to {email}...", email=email))

        def ok():
            # Supabase always answers 200 here (it must not reveal whether an
            # account exists), so a reset request for a mistyped address looks
            # exactly like a delivered one: never promise that an email was sent.
            self._set_status(t(
                "If {email} has an account, a reset email was sent. "
                "No email? Check the spelling and spam.", email=email))

        def err(exc):
            self._set_status(_auth_error_status(exc, email) or f"Reset failed: {exc}")

        account.request_password_reset_async(email, on_success=ok, on_error=err)

    def update(self, dt):
        pass

    def draw(self, surface):
        surface.blit(self.background, (0, 0))
        cx = config.WINDOW_W // 2
        draw_text(surface, "LOGIN", (cx, px(120)), 40, config.TEXT, kind="bold", anchor="center")
        if self._conflict is None:
            draw_text(surface, "Email", (cx - px(180), px(220) - px(4)), 14, config.TEXT_DIM,
                      anchor="bottomleft")
            draw_text(surface, "Password", (cx - px(180), px(280) - px(4)), 14, config.TEXT_DIM,
                      anchor="bottomleft")
            self.email_input.draw(surface)
            self.password_input.draw(surface)
            self.login_button.draw(surface)
            self.register_button.draw(surface)
            self.forgot_button.draw(surface)
            self.back_button.draw(surface)
            self.delete_local_button.draw(surface)
        if self._conflict is None:
            if self.status:
                msg = self.status
                if self._busy:
                    dots = "." * (int(pygame.time.get_ticks() / 400) % 4)
                    msg = self.status.rstrip(".") + dots
                # Below the Delete local data button (y 460..496), never on it.
                draw_text(surface, msg, (cx, px(516)), 15, config.WARNING, anchor="center")
            if self.manager.account is not None and self.manager.account.is_busy:
                draw_text(surface, "Please wait, contacting server...", (cx, px(540)), 13, config.TEXT_FAINT, anchor="center")
        else:
            draw_text(surface, "Local and cloud data differ.", (cx, px(360)), 16, config.WARNING, anchor="center")
            draw_text(surface, "Choose which to keep:", (cx, px(380)), 14, config.TEXT_DIM, anchor="center")
            self.use_local_button.rect.y = px(410)
            self.use_cloud_button.rect.y = px(410)
            self.use_local_button.draw(surface)
            self.use_cloud_button.draw(surface)
            if self.status:
                draw_text(surface, self.status, (cx, px(480)), 15, config.WARNING, anchor="center")


class RegisterScene(Scene):
    music = "menu"

    def __init__(self, manager):
        super().__init__(manager)
        self.background = render.make_space_background((config.WINDOW_W, config.WINDOW_H), seed=10, star_count=220)
        cx = config.WINDOW_W // 2
        self.email_input = _TextInput((cx - px(180), px(200), px(360), px(40)), "Email")
        self.email_input.active = True
        self.name_input = _TextInput((cx - px(180), px(260), px(360), px(40)), "Name / ID (optional)")
        self.password_input = _TextInput((cx - px(180), px(320), px(360), px(40)), "Password (min 6 chars)", password=True)
        self.confirm_input = _TextInput((cx - px(180), px(380), px(360), px(40)), "Confirm password", password=True)
        self.register_button = Button((cx - px(180), px(440), px(170), px(44)), "Create account", style="primary", font_size=15)
        self.back_button = Button((cx + px(10), px(440), px(170), px(44)), "Back", style="plain", font_size=17)
        self.status = ""
        self._busy = False

    def handle_event(self, event):
        self.email_input.handle_event(event)
        self.name_input.handle_event(event)
        self.password_input.handle_event(event)
        self.confirm_input.handle_event(event)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.register_button.handle_event(event) == "click":
                self._try_register()
                return
            if self.back_button.handle_event(event) == "click":
                from .auth import LoginScene
                self.manager.switch(LoginScene(self.manager))
                return
        elif event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._try_register()
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            from .auth import LoginScene         # Esc works like Back
            self.manager.switch(LoginScene(self.manager))

    def _try_register(self):
        if self._busy:
            return
        email = normalize_email(self.email_input.text)
        self.email_input.text = email
        name = self.name_input.text.strip()
        password = self.password_input.text
        confirm = self.confirm_input.text
        if not email or not password:
            self._set_status("Email and password are required.")
            return
        if email_problem(email):
            self._set_status("Enter a valid email address.")
            return
        if password != confirm:
            self._set_status("Passwords do not match.")
            return
        if len(password) < 6:
            self._set_status("Password must be at least 6 characters.")
            return
        account = self.manager.account
        if account is None or not account.is_configured():
            self._set_status("Supabase is not configured.")
            return
        if account.is_busy:
            self._set_status("Please wait, finishing previous request...")
            return
        self._busy = True
        self.register_button.enabled = False
        self._set_status("Creating account...")

        def ok(_user):
            self._busy = False
            self.register_button.enabled = True
            if account.status == "pending_verification":
                self._set_status("Account created. Please verify your email, then log in.")
            else:
                profile = account.profile
                if profile is not None and account.current_user is not None:
                    from vector_drift.account.integration import (
                        apply_best_profile,
                        save_guest_profile,
                        save_progress,
                    )
                    # 先將目前未登入賺的進度寫入本地，避免登入後被雲端舊資料覆蓋。
                    save_guest_profile(self.session)
                    chosen = apply_best_profile(
                        self.session, profile,
                        account.current_user.id,
                        account.current_user.email,
                    )
                    # 本地較新且雲端已有資料時，把本地推回雲端，讓兩端收斂。
                    if chosen is not None and chosen is not profile and profile is not None:
                        save_progress(account, self.session)
                from .menu import MenuScene
                self.manager.switch(MenuScene(self.manager))

        def err(exc):
            self._busy = False
            self.register_button.enabled = True
            self._set_status(_auth_error_status(exc, email) or f"Register failed: {exc}")

        account.sign_up_async(email, password, name=name, on_success=ok, on_error=err)

    def _set_status(self, msg):
        self.status = msg

    def update(self, dt):
        pass

    def draw(self, surface):
        surface.blit(self.background, (0, 0))
        cx = config.WINDOW_W // 2
        draw_text(surface, "REGISTER", (cx, px(120)), 40, config.TEXT, kind="bold", anchor="center")
        draw_text(surface, "Email", (cx - px(180), px(200) - px(4)), 14, config.TEXT_DIM,
                  anchor="bottomleft")
        draw_text(surface, "Name / ID", (cx - px(180), px(260) - px(4)), 14, config.TEXT_DIM,
                  anchor="bottomleft")
        draw_text(surface, "Password", (cx - px(180), px(320) - px(4)), 14, config.TEXT_DIM,
                  anchor="bottomleft")
        draw_text(surface, "Confirm", (cx - px(180), px(380) - px(4)), 14, config.TEXT_DIM,
                  anchor="bottomleft")
        self.email_input.draw(surface)
        self.name_input.draw(surface)
        self.password_input.draw(surface)
        self.confirm_input.draw(surface)
        self.register_button.draw(surface)
        self.back_button.draw(surface)
        if self.status:
            draw_text(surface, self.status, (cx, px(500)), 15, config.WARNING, anchor="center")
