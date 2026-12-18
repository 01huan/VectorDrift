"""Level editor objects: finding, placing, moving, resizing and deleting the
start, target, rocks, holes and pickups, and the right-click menu.
"""

import pygame

from .. import config
from ..config import px


class EditorObjectsMixin:
    """LevelEditorScene methods: see the module docstring."""

    def _object_refs(self):
        refs = [("start", None), ("target", None)]
        refs.extend(("obstacle", i) for i in range(len(self.obstacles)))
        refs.extend(("pickup", i) for i in range(len(self.pickups)))
        refs.extend(("black_hole", i) for i in range(len(self.holes)))
        refs.extend(("white_hole", i) for i in range(len(self.holes)))
        return refs

    def _object_center(self, ref):
        kind, index = ref
        if kind == "start":
            return self.start
        if kind == "target":
            return self.target
        collection = self.obstacles if kind == "obstacle" else self.pickups
        if kind in ("black_hole", "hole"):
            return self.holes[index]["black_center"]
        if kind == "white_hole":
            return self.holes[index]["white_center"]
        return collection[index]["center"]

    def _object_radius(self, ref):
        kind, index = ref
        if kind == "start":
            return self.START_RADIUS
        if kind == "target":
            return self.target_radius
        collection = self.obstacles if kind == "obstacle" else self.pickups
        if kind in ("black_hole", "white_hole", "hole"):
            return self.holes[index]["radius"]
        return collection[index]["radius"]

    def _set_object_center(self, ref, center):
        kind, index = ref
        if kind == "start":
            self.start = center
        elif kind == "target":
            self.target = center
        else:
            if kind == "black_hole" or kind == "hole":
                self.holes[index]["black_center"] = center
            elif kind == "white_hole":
                self.holes[index]["white_center"] = center
            else:
                collection = self.obstacles if kind == "obstacle" else self.pickups
                collection[index]["center"] = center

    def _set_object_radius(self, ref, radius):
        kind, index = ref
        if kind == "target":
            self.target_radius = radius
        elif kind == "start":
            return
        else:
            if kind in ("black_hole", "white_hole", "hole"):
                self.holes[index]["radius"] = radius
            else:
                collection = self.obstacles if kind == "obstacle" else self.pickups
                collection[index]["radius"] = radius

    def _object_at(self, pos):
        world = self._screen_to_world(pos)
        for ref in reversed(self._object_refs()):
            kind, index = ref
            radius = self._object_radius(ref)
            if kind == "black_hole":
                h = self.holes[index]
                centers = [h["black_center"]]
            elif kind == "white_hole":
                h = self.holes[index]
                centers = [h["white_center"]]
            else:
                centers = [self._object_center(ref)]
            for c in centers:
                if (world[0] - c[0]) ** 2 + (world[1] - c[1]) ** 2 <= radius ** 2:
                    return ref
        return None

    def _overlaps(self, center, radius, ignore=None):
        from ..pickups import discs_overlap
        def centers_of(ref):
            kind, index = ref
            if kind == "black_hole":
                h = self.holes[index]
                return [h["black_center"]]
            if kind == "white_hole":
                h = self.holes[index]
                return [h["white_center"]]
            return [self._object_center(ref)]
        for ref in self._object_refs():
            if ref == ignore:
                continue
            for c in centers_of(ref):
                r = self._object_radius(ref)
                if discs_overlap(center, radius, c, r):
                    return True
        # also check the second center of a hole being placed? handled by caller? 
        return False

    def _in_playfield(self, pos):
        # Check if the mouse position is within the viewport (plot area)
        vp_rect = pygame.Rect(self.viewport.rect)
        return vp_rect.collidepoint(pos)

    def _place(self, kind, center):
        radius = self.START_RADIUS if kind == "start" else 1.0 if kind == "target" else 0.5 if kind == "obstacle" else 0.5 if kind in ("hole", "black_hole", "white_hole", "black", "white") else 0.45
        if kind in ("hole", "black_hole", "white_hole", "black", "white"):
            wc = (center[0] + 1.5, center[1])
            if self._overlaps(center, radius) or self._overlaps(wc, radius):
                self.message = "Objects cannot overlap"
                return
            self.holes.append({"black_center": center, "white_center": wc, "radius": radius})
            self.selected = ("black_hole", len(self.holes) - 1)
            self.message = ""
            return
        # The start and the target are single markers: placing one moves it,
        # so its own current spot is not another object in the way.
        own = (kind, None) if kind in ("start", "target") else None
        if self._overlaps(center, radius, ignore=own):
            self.message = "Objects cannot overlap"
            return
        if kind == "start":
            self.start = center
            self._placed_start = True
        elif kind == "target":
            self.target = center
            self.target_radius = radius
            self._placed_target = True
        elif kind == "obstacle":
            self.obstacles.append({"center": center, "radius": radius})
            self.selected = ("obstacle", len(self.obstacles) - 1)
        else:
            self.pickups.append({"center": center, "radius": radius, "kind": kind})
            self.selected = ("pickup", len(self.pickups) - 1)
        self.message = ""

    def _delete_object(self, ref):
        kind, index = ref
        if kind == "start":
            self._placed_start = False
            self.start = (-7.0, 0.0)
        elif kind == "target":
            self._placed_target = False
            self.target = (7.0, 0.0)
            self.target_radius = 1.0
        elif kind == "obstacle":
            self.obstacles.pop(index)
        elif kind in ("hole", "black_hole", "white_hole"):
            self.holes.pop(index)
        else:
            self.pickups.pop(index)
        self.selected = None
        self.context_menu = None
        self.moving = None

    def _open_context_menu(self, pos, ref):
        width, row_height = px(110), px(30)
        # Keep the whole menu on screen and clear of the bottom button row.
        x = max(0, min(pos[0], config.WINDOW_W - width - px(10)))
        max_y = config.WINDOW_H - px(60) - row_height * 2 - px(8)
        y = max(0, min(pos[1], max_y))
        self.context_menu = (ref, pygame.Rect(x, y, width, row_height * 2))

    def _handle_context_menu(self, event):
        if self.context_menu is None:
            return False
        ref, rect = self.context_menu
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if rect.collidepoint(event.pos):
                if event.pos[1] < rect.y + rect.height // 2:
                    self._delete_object(ref)
                else:
                    self.selected = ref
                    self.context_menu = None
                    self.message = "Drag to move; use mouse wheel or +/- to resize"
                return True
            self.context_menu = None
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
            self.context_menu = None
        else:
            return True
        return False

    def _resize_selected(self, amount):
        if self.selected is None or self.selected[0] == "start":
            return
        radius = self._object_radius(self.selected)
        new_radius = max(self.MIN_RADIUS, min(self.MAX_RADIUS, radius + amount))
        if new_radius == radius:
            return                          # already at the size limit: nothing in the way
        if not self._overlaps(
            self._object_center(self.selected), new_radius, ignore=self.selected
        ):
            self._set_object_radius(self.selected, new_radius)
            self.message = ""
        else:
            self.message = "Objects cannot overlap"

    def _move_selected(self, pos):
        world = self._screen_to_world(pos)
        center = (world[0] + self.move_offset[0], world[1] + self.move_offset[1])
        if not self._in_playfield(self.viewport.to_screen(*center)):
            return
        if not self._overlaps(center, self._object_radius(self.moving), ignore=self.moving):
            self._set_object_center(self.moving, center)
            self.message = ""
        else:
            self.message = "Objects cannot overlap"
