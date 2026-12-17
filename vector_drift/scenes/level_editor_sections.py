"""Level editor sections: the checkpoints that split a level into up to three screens, and moving between them."""



class EditorSectionsMixin:
    """LevelEditorScene methods: see the module docstring."""

    # Product limit (README): a custom level has up to three screens.
    MAX_SECTIONS = 3

    def _state_from_section(self, section):
        def _get(attr, key, default):
            if isinstance(section, dict):
                return section.get(key, default)
            val = getattr(section, attr, None)
            if val is None:
                val = getattr(section, key, None)
            return default if val is None else val

        start = _get("start", "start", self.start)
        target = _get("target_center", "target_center", None)
        if target is None:
            target = _get("target", "target", self.target)
        target_radius = float(_get("target_radius", "target_radius", self.target_radius))
        time_limit = float(_get("time_limit", "time_limit", 10.0))
        # obstacles
        obs_raw = _get("obstacles", "obstacles", ())
        obstacles = []
        for o in obs_raw or ():
            if isinstance(o, dict):
                obstacles.append({"center": tuple(o.get("center", o.get("center"))), "radius": float(o.get("radius", 0.5))})
            else:
                obstacles.append({"center": tuple(getattr(o, "center", (0.0, 0.0))), "radius": float(getattr(o, "radius", 0.5))})
        # pickups
        pick_raw = _get("pickups", "pickups", ())
        pickups = []
        for p in pick_raw or ():
            if isinstance(p, dict):
                pickups.append({"center": tuple(p.get("center", (0.0, 0.0))), "radius": float(p.get("radius", 0.45)), "kind": str(p.get("kind", "shockwave"))})
            else:
                pickups.append({"center": tuple(getattr(p, "center", (0.0, 0.0))), "radius": float(getattr(p, "radius", 0.45)), "kind": str(getattr(p, "kind", "shockwave"))})
        # holes
        hole_raw = _get("holes", "holes", ())
        holes = []
        for h in hole_raw or ():
            if isinstance(h, dict):
                holes.append({
                    "black_center": tuple(h.get("black_center", h.get("black", (0.0, 0.0)))),
                    "white_center": tuple(h.get("white_center", h.get("white", (0.0, 0.0)))),
                    "radius": float(h.get("radius", 0.5)),
                })
            else:
                bc = getattr(h, "black_center", None)
                wc = getattr(h, "white_center", None)
                if bc is None and isinstance(h, (tuple, list)):
                    bc = h[0] if len(h) > 0 else (0.0, 0.0)
                    wc = h[1] if len(h) > 1 else (0.0, 0.0)
                holes.append({
                    "black_center": tuple(bc) if bc is not None else (0.0, 0.0),
                    "white_center": tuple(wc) if wc is not None else (0.0, 0.0),
                    "radius": float(getattr(h, "radius", (h[2] if isinstance(h, (tuple, list)) and len(h) > 2 else 0.5))),
                })
        return {
            "start": tuple(start),
            "target": tuple(target),
            "target_center": tuple(target),
            "target_radius": target_radius,
            "obstacles": obstacles,
            "pickups": pickups,
            "holes": holes,
            "time_limit": time_limit,
            # Older saved states never stored these: a section that has a
            # start/target on screen counts as placed.
            "placed_start": bool(_get("placed_start", "placed_start", True)),
            "placed_target": bool(_get("placed_target", "placed_target", True)),
        }

    def _current_state(self):
        return {
            "start": tuple(self.start),
            "target": tuple(self.target),
            "target_center": tuple(self.target),
            "target_radius": float(self.target_radius),
            "obstacles": [dict(center=tuple(o["center"]), radius=float(o["radius"])) for o in self.obstacles],
            "pickups": [dict(center=tuple(p["center"]), radius=float(p["radius"]), kind=str(p["kind"])) for p in self.pickups],
            "holes": [dict(black_center=tuple(h["black_center"]), white_center=tuple(h["white_center"]), radius=float(h["radius"])) for h in self.holes],
            "time_limit": float(self.time_limit),
            "placed_start": bool(self._placed_start),
            "placed_target": bool(self._placed_target),
        }

    def _apply_section(self, index):
        if not self.sections:
            self.sections = [self._current_state()]
        if index < 0 or index >= len(self.sections):
            return
        self.section_index = index
        state = self.sections[index]
        self.start = tuple(state.get("start", self.start))
        self.target = tuple(state.get("target", state.get("target_center", self.target)))
        self.target_radius = float(state.get("target_radius", self.target_radius))
        self.obstacles = [dict(center=tuple(o["center"]), radius=float(o["radius"])) for o in state.get("obstacles", [])]
        self.pickups = [dict(center=tuple(p["center"]), radius=float(p["radius"]), kind=str(p["kind"])) for p in state.get("pickups", [])]
        self.holes = [dict(black_center=tuple(h["black_center"]), white_center=tuple(h["white_center"]), radius=float(h["radius"])) for h in state.get("holes", [])]
        self.time_limit = float(state.get("time_limit", 10.0))
        self._placed_start = bool(state.get("placed_start", True))
        self._placed_target = bool(state.get("placed_target", True))
        self.selected = None
        self.context_menu = None
        self.moving = None

    def _save_current_section(self):
        if not self.sections:
            self.sections = [self._current_state()]
            self.section_index = 0
            return
        if self.section_index < 0 or self.section_index >= len(self.sections):
            self.sections.append(self._current_state())
            self.section_index = len(self.sections) - 1
            return
        self.sections[self.section_index] = self._current_state()

    @property
    def section_count(self):
        return len(self.sections) if self.sections else 1

    @property
    def current_section(self):
        return self.section_index

    def goto_section(self, index):
        if index < 0 or index >= len(self.sections):
            return False
        self._save_current_section()
        self.section_index = index
        self._apply_section(index)
        return True

    def next_section(self):
        if self.section_index < len(self.sections) - 1:
            return self.goto_section(self.section_index + 1)
        return False

    def prev_section(self):
        if self.section_index > 0:
            return self.goto_section(self.section_index - 1)
        return False

    def add_checkpoint(self):
        if self.section_count >= self.MAX_SECTIONS:
            self.message = f"A level can have at most {self.MAX_SECTIONS} sections."
            return False
        self._save_current_section()
        new_state = {
            "start": (-7.0, 0.0),
            "target": (7.0, 0.0),
            "target_center": (7.0, 0.0),
            "target_radius": 1.0,
            "obstacles": [],
            "pickups": [],
            "holes": [],
            "time_limit": 10.0,
            "placed_start": True,
            "placed_target": True,
        }
        # Insert after current section.
        insert_at = self.section_index + 1
        if insert_at > len(self.sections):
            insert_at = len(self.sections)
        self.sections.insert(insert_at, new_state)
        self.section_index = insert_at
        self._apply_section(self.section_index)
        return True

    def add_section(self):
        return self.add_checkpoint()

    def _merge_section_states(self, first, second):
        """Merge ``second`` into ``first`` across the checkpoint between them.

        ``second`` is drawn shifted by ``first``'s target minus its start
        (see data.section_shift), so its objects move by that shift. The
        merged screen keeps the first start, the second goal (shifted, with
        its radius) and the sum of both time limits.
        """
        first_target = tuple(first.get("target", first.get("target_center", (7.0, 0.0))))
        second_start = tuple(second.get("start", (-7.0, 0.0)))
        second_target = tuple(second.get("target", second.get("target_center", (7.0, 0.0))))
        dx = first_target[0] - second_start[0]
        dy = first_target[1] - second_start[1]

        def shifted(items, keys):
            moved = []
            for item in items or ():
                copy = dict(item)
                for key in keys:
                    x, y = copy[key]
                    copy[key] = (x + dx, y + dy)
                moved.append(copy)
            return moved

        merged = dict(first)
        merged["target"] = (second_target[0] + dx, second_target[1] + dy)
        merged["target_center"] = merged["target"]
        merged["target_radius"] = float(second.get("target_radius", merged.get("target_radius", 1.0)))
        merged["time_limit"] = (float(first.get("time_limit", 10.0))
                                + float(second.get("time_limit", 10.0)))
        merged["obstacles"] = (list(first.get("obstacles", ()))
                               + shifted(second.get("obstacles", ()), ("center",)))
        merged["pickups"] = (list(first.get("pickups", ()))
                             + shifted(second.get("pickups", ()), ("center",)))
        merged["holes"] = (list(first.get("holes", ()))
                           + shifted(second.get("holes", ()), ("black_center", "white_center")))
        # The start comes from the first section, the goal from the second.
        merged["placed_start"] = bool(first.get("placed_start", True))
        merged["placed_target"] = bool(second.get("placed_target", True))
        return merged

    def delete_checkpoint(self):
        # Delete a checkpoint boundary, merging sections to avoid data loss.
        if len(self.sections) <= 1:
            return False
        self._save_current_section()
        if self.section_index < len(self.sections) - 1:
            # Merge next section into current.
            self.sections[self.section_index] = self._merge_section_states(
                self.sections[self.section_index], self.sections[self.section_index + 1])
            del self.sections[self.section_index + 1]
            self._apply_section(self.section_index)
            return True
        # Current is last: merge into previous and move back.
        if self.section_index > 0:
            self.sections[self.section_index - 1] = self._merge_section_states(
                self.sections[self.section_index - 1], self.sections[self.section_index])
            del self.sections[self.section_index]
            self.section_index -= 1
            self._apply_section(self.section_index)
            return True
        return False

    def delete_section(self):
        return self.delete_checkpoint()

    def remove_checkpoint(self):
        return self.delete_checkpoint()

    def remove_section(self):
        return self.delete_checkpoint()
