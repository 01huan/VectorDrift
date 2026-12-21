"""Level editor saving: building the LevelSpec, Save / Save As, community upload,
and .json export and import.
"""

from .. import data, level_files
from ..data import LevelSpec, ObstacleSpec, PickupSpec
from ..account import community
from ..account.integration import save_progress


class EditorFilesMixin:
    """LevelEditorScene methods: see the module docstring."""

    def _on_upload_state(self, uploaded):
        self.is_uploaded = bool(uploaded)

    def _on_upload_state_error(self, _exc):
        # A failed probe must not block editing; "Upload" stays as the safe
        # default and the next save can retry the community sync.
        pass

    def _cancel_upload(self):
        """Remove this level's public community row (the Upload button inverts)."""
        account = self.manager.account
        level_id = self._own_level_id()
        if account is None or not account.is_authenticated() or level_id is None or self.busy:
            return
        self.busy = True
        self.message = "Removing from community..."

        def on_ok(_resp=None):
            self.busy = False
            self.is_uploaded = False
            self.message = "Removed from the community."

        def on_err(exc):
            self.busy = False
            self.message = f"Could not remove upload: {exc}"

        try:
            community.delete_community_level_by_local_id(
                account, level_id, on_success=on_ok, on_error=on_err,
            )
        except Exception as exc:  # noqa: BLE001 - report synchronously, never crash the editor
            on_err(exc)

    def _name_conflict(self, name, *, include_current=False):
        """The player's other custom level carrying ``name``, or None.

        Names are compared ignoring case and repeated whitespace.  The level
        currently being edited is normally excluded (it is the one being
        renamed), but ``include_current=True`` is used by Save As, where the
        original name must count as taken by the new copy.
        """
        key = " ".join(str(name or "").split()).casefold()
        exclude = None if include_current else (
            self.level.id if self.level is not None else None
        )
        for lv in getattr(self.session, "custom_levels", ()) or ():
            if exclude is not None and getattr(lv, "id", None) == exclude:
                continue
            other = " ".join(str(getattr(lv, "name", "") or "").split()).casefold()
            if other == key:
                return lv
        return None

    def _build_spec(self, name="Custom", *, save_as=False, reserve_id=True):
        """Validate the current layout and build a ``LevelSpec`` (or None).

        ``save_as`` deliberately ignores the id of the level being edited so
        the copy gets its own id instead of overwriting the original.
        ``reserve_id=False`` is for Export: it builds the same spec without
        consuming a new local id, since exporting must not change the profile.
        """
        self._save_current_section()
        # Check every section, not only the one on screen: overlapping
        # objects are invalid anywhere in the level, not just where the
        # player happens to be looking.
        shown = self.section_index
        pending = (self.selected, self.context_menu, self.moving)
        try:
            for index in range(len(self.sections)):
                self._apply_section(index)
                if any(self._overlaps(self._object_center(ref), self._object_radius(ref), ignore=ref)
                       for ref in self._object_refs()):
                    self.message = "Objects cannot overlap"
                    return None
        finally:
            self._apply_section(shown)
            self.selected, self.context_menu, self.moving = pending
        level_id = None if save_as else (self.level.id if self.level is not None else None)
        if level_id is None and not reserve_id:
            # A placeholder for the exported document; the id is ignored when
            # the file is imported, and Import always starts a new level.
            level_id = 0
        if level_id is None:
            # Never re-issue an id: the high-water mark (saved in the profile)
            # plus every id the profile still references.  A recycled id would
            # inherit the dead level's records / paid-answer / reward state.
            ref_pools = (
                {lv.id for lv in data.LEVELS},
                getattr(self.session, "custom_level_ids", ()) or (),
                getattr(self.session, "records", ()) or (),          # dict keys
                getattr(self.session, "clear_rewarded_levels", ()) or (),
                getattr(self.session, "paid_answer_levels", ()) or (),
                getattr(self.session, "collected_money_pickups", ()) or (),
            )
            ref_ids = []
            for pool in ref_pools:
                for item in pool:
                    # pools of (level_id, x, y[, ...]) keys unpack to ints too
                    candidate = item[0] if isinstance(item, (tuple, list)) and item else item
                    try:
                        ref_ids.append(int(candidate))
                    except (TypeError, ValueError, OverflowError):
                        continue
            try:
                high_water = int(getattr(self.session, "next_custom_level_id", 1000) or 1000)
            except (TypeError, ValueError, OverflowError):
                high_water = 1000
            from ..level_presets import dynamic_ids
            reserved = max(dynamic_ids(), default=999)    # never collide with a random card
            level_id = max([reserved, high_water - 1, *(ref_ids or [reserved])]) + 1
            self.session.next_custom_level_id = level_id + 1

        from vector_drift.data import HoleSpec, SectionSpec, multi_section_level

        def _convert_state(state):
            obs = tuple(ObstacleSpec(center=tuple(o["center"]), radius=o["radius"]) for o in state.get("obstacles", []))
            picks = tuple(PickupSpec(center=tuple(p["center"]), radius=p["radius"], kind=p["kind"]) for p in state.get("pickups", []))
            hs = tuple(HoleSpec(black_center=tuple(h["black_center"]), white_center=tuple(h["white_center"]), radius=h["radius"]) for h in state.get("holes", []))
            return SectionSpec(
                start=tuple(state.get("start", (-7.0, 0.0))),
                target_center=tuple(state.get("target", state.get("target_center", (7.0, 0.0)))),
                target_radius=float(state.get("target_radius", 1.0)),
                time_limit=float(state.get("time_limit", 10.0)),
                obstacles=obs,
                pickups=picks,
                holes=hs,
            )

        sections_states = self.sections or [self._current_state()]
        if len(sections_states) <= 1:
            st = sections_states[0]
            return LevelSpec(
                id=level_id,
                name=name,
                start=tuple(st.get("start", (-7.0, 0.0))),
                target_center=tuple(st.get("target", st.get("target_center", (7.0, 0.0)))),
                target_radius=float(st.get("target_radius", 1.0)),
                ship_id="ship01",
                time_limit=float(st.get("time_limit", 10.0)),
                obstacles=tuple(ObstacleSpec(center=tuple(o["center"]), radius=o["radius"]) for o in st.get("obstacles", [])),
                pickups=tuple(PickupSpec(center=tuple(p["center"]), radius=p["radius"], kind=p["kind"]) for p in st.get("pickups", [])),
                holes=tuple(HoleSpec(black_center=tuple(h["black_center"]), white_center=tuple(h["white_center"]), radius=h["radius"]) for h in st.get("holes", [])),
                sections=(),
            )
        section_specs = tuple(_convert_state(s) for s in sections_states)
        return multi_section_level(
            id=level_id,
            name=name,
            ship_id="ship01",
            sections=section_specs,
            lives=5,
        )

    def _save(self, name="Custom", *, save_as=False):
        """Persist the layout; return the saved spec on success, False on failure.

        With ``save_as`` the original level stays untouched: a fresh id is
        allocated and its old name counts as taken by the copy.
        """
        conflict = self._name_conflict(name, include_current=save_as)
        if conflict is not None:
            self.message = f'A level named "{" ".join(str(name).split())}" already exists in your library.'
            self.audio.play("error")
            return False
        spec = self._build_spec(name, save_as=save_as)
        if spec is None:
            return False
        data.register_custom_level(spec)
        self.session.custom_levels = [lv for lv in self.session.custom_levels if lv.id != spec.id]
        self.session.custom_levels.append(spec)
        self.session.custom_level_ids.add(spec.id)
        save_progress(self.manager.account, self.session)
        # 若該關卡曾上傳到社區，同步更新名稱與內容，讓公開卡片保持一致。
        # 同步是盡力而為：失敗（例如離峰時段名稱衝突、斷線）會吞掉，
        # 下次上傳前或下次存檔時還能再試。
        account = self.manager.account
        if account is not None and account.is_authenticated():
            try:
                community.update_community_level_by_local_id(
                    account, spec.id, name, community.serialize_level(spec),
                )
            except Exception:  # noqa: BLE001 - 本機儲存已完成，社區同步失敗不應回滾
                pass
        return spec

    def _try_upload(self, name, *, save_as=False):
        """Upload the current editor layout to the public community table.

        ``save_as`` uploads a separate copy with a new id/name instead of
        updating the level currently being edited.
        """
        account = self.manager.account
        if account is None or not account.is_configured():
            self.message = "Supabase is not configured."
            return
        if not account.is_authenticated() or account.current_user is None:
            self.message = "Please log in to upload."
            return
        if self.busy:
            return
        conflict = self._name_conflict(name, include_current=save_as)
        if conflict is not None:
            self.message = f'A level named "{" ".join(str(name).split())}" already exists in your library.'
            return
        # Save first (it validates the layout and allocates the id), then
        # upload exactly the saved level.  Building a second spec would
        # allocate a different id, so the public row would not match the
        # local level (later updates/deletes would target the wrong row).
        spec = self._save(name, save_as=save_as)
        if not spec:
            return
        # The upload is now tied to this level; the button becomes Cancel Upload.
        self.level = spec
        self.is_uploaded = False
        self._upload_state_checked = True
        self.busy = True
        self.message = "Uploading to community..."

        def on_ok(_resp):
            self.busy = False
            self.message = "Uploaded to the community."
            self.uploaded = True        # worker thread: update() unlocks Signal Sent
            self.is_uploaded = True

        def on_err(exc):
            self.busy = False
            self.message = f"Upload failed: {exc}"

        from ..account import community

        community.upload_community_level(
            account, spec.name, community.serialize_level(spec),
            on_success=on_ok, on_error=on_err,
        )

    def _export_level(self):
        """Write the current layout to a .json file for sharing or backup."""
        spec = self._build_spec(self.name_buffer.strip() or "Custom", reserve_id=False)
        if spec is None:
            return
        try:
            # Validate the exact document Import will read back, so Export
            # can never produce a file that Import rejects.
            text = level_files.level_file_text(spec)
            level_files.parse_level_file(text, spec.id)
        except ValueError as exc:
            self.message = f"Cannot export: {exc}"
            self.audio.play("error")
            return
        try:
            path = level_files.ask_save_level_path(spec.name)
        except level_files.FileDialogUnavailable:
            self.audio.play("error")
            self.message = "A file dialog is not available on this system."
            return
        if path is None:            # cancelled
            return
        try:
            written = level_files.write_level_text(text, path)
        except (OSError, UnicodeError) as exc:
            self.message = f"Export failed: {exc}"
            self.audio.play("error")
            return
        self.message = f"Exported {written.name}"

    def _import_level(self):
        """Load a .json level file into the editor as a new, unsaved level."""
        if self.busy:
            # The in-flight upload's callback still owns this scene's upload
            # state; importing now would apply it to the wrong level.
            self.message = "Please wait for the upload to finish."
            return
        try:
            path = level_files.ask_open_level_path()
        except level_files.FileDialogUnavailable:
            self.audio.play("error")
            self.message = "A file dialog is not available on this system."
            return
        if path is None:            # cancelled
            return
        try:
            # The file is untrusted public data: the same validator as the
            # community table decides whether it may become a LevelSpec.
            spec = level_files.read_level_file(path, 0)
        except (OSError, ValueError) as exc:
            self.message = f"Import failed: {exc}"
            self.audio.play("error")
            return
        overlap = self._load_imported(spec)
        if overlap:
            self.message = (f'Imported "{spec.name}" - '
                            "overlapping objects must be moved before saving.")
        else:
            self.message = f'Imported "{spec.name}" - press Save to keep it.'

    def _load_imported(self, spec):
        """Replace the editor content with ``spec``; Save creates a new level.

        Returns True when a section has overlapping objects (the editor's
        save rule rejects those).  The editor models only a subset of a
        LevelSpec (no lives, ship, obstacle kind or restitution), so saving an
        imported file normalizes those fields exactly like any editor save.
        """
        self.level = None             # an imported file is a new copy, never an overwrite
        self.naming = False
        self._naming_upload = False
        self._naming_save_as = False
        self.save_choice = None
        self.is_uploaded = False
        self._upload_state_checked = True
        self.dragging = None
        self.name_buffer = spec.name
        if getattr(spec, "sections", ()):
            self.sections = [self._state_from_section(s) for s in spec.sections]
        else:
            self.sections = [self._state_from_section(spec)]
        self.section_index = 0
        self._apply_section(0)
        return self._imported_overlap()

    def _imported_overlap(self):
        """True when any imported section has overlapping objects."""
        overlap = False
        for index in range(len(self.sections)):
            self._save_current_section()
            self._apply_section(index)
            if any(self._overlaps(self._object_center(ref), self._object_radius(ref),
                                  ignore=ref)
                   for ref in self._object_refs()):
                overlap = True
                break
        self._save_current_section()
        self._apply_section(0)
        return overlap
