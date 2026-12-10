"""Sound effects and music loaded from optional asset files.

Missing files (or no audio device) simply mean silence for that slot.
See assets/README.md for the slot list.
"""

import wave

import pygame

from . import config

SOUND_SLOTS = ["click", "error", "launch", "thruster_loop", "life_lost", "win", "game_over",
               "shield_break", "shockwave", "extratime", "shield", "life", "money",
               "bounce", "warp", "blip", "purchase", "unbound", "achievement", "magnet",
               "boost", "retro_burn", "time_freeze", "phase", "blink"]
# Music tracks (assets/music) and whether each one loops.
MUSIC_SLOTS = {"menu": True, "opening": False, "level": True,
               "level_advanced": True, "challenge": True}
LEVEL_MUSIC_VARIANTS = ("level_advanced", "challenge")
RADIO_TRACKS = ("level", *LEVEL_MUSIC_VARIANTS)
TRACK_TITLES = {
    "menu": "Main Theme",
    "opening": "Opening",
    "level": "Quiet Orbit",
    "level_advanced": "Rising Orbit",
    "challenge": "Drift Signal",
}
FADE_OUT_S = 0.6
FADE_IN_S = 1.0
EXTENSIONS = (".ogg", ".wav", ".mp3")

SFX_VOLUME = 0.7
MUSIC_VOLUME = 0.35

# "Fade the current track out, then stop" marker for SoundBank._next_music
# (None there means "no change pending").
_STOP = object()


def _find(folder, name):
    for ext in EXTENSIONS:
        path = config.ASSETS_DIR / folder / (name + ext)
        if path.exists():
            return path
    return None


class SoundBank:
    # Pause-menu switches, independent of each other and of Ctrl+M ``muted``
    # (which silences both). Class defaults so bare instances still work.
    music_on = True
    sfx_on = True
    music_volume = 100
    sfx_volume = 100

    def __init__(self):
        self.sounds = {}
        self.music_paths = {}
        self._durations = {}
        self.music = None               # track now playing (or fading in)
        self._next_music = None         # track to start once the fade-out ends
        self._fade = 1.0                # 0..1 music fade level
        self.muted = False
        self.enabled = pygame.mixer.get_init() is not None
        self._loop_channels = {}
        if not self.enabled:
            print("[audio] No audio device; running silent.")
            return

        missing = []
        for name in SOUND_SLOTS:
            path = _find("sounds", name)
            if path is None:
                missing.append(name)
                continue
            try:
                sound = pygame.mixer.Sound(str(path))
                sound.set_volume(SFX_VOLUME)
                self.sounds[name] = sound
            except pygame.error as exc:
                print(f"[audio] Could not load {path.name}: {exc}")
        for name in MUSIC_SLOTS:
            path = _find("music", name)
            if path is not None:
                self.music_paths[name] = path
        if missing:
            print(f"[audio] Silent slots (no file in assets/sounds): {', '.join(missing)}")

    # -- effects ------------------------------------------------------------
    def play(self, name):
        sound = self.sounds.get(name)
        if sound and self._sfx_audible():
            try:
                sound.play()
            except pygame.error:
                pass

    @staticmethod
    def _loop_alive(channel):
        """True when a loop channel still sounds (or cannot be queried)."""
        busy = getattr(channel, "get_busy", None)
        if not callable(busy):
            return True
        try:
            if channel.get_busy():
                return True
        except Exception:
            return True
        paused = getattr(channel, "get_pause", None)
        if callable(paused):
            try:
                if channel.get_pause():
                    return True
            except Exception:
                pass
        return False

    def start_loop(self, name):
        sound = self.sounds.get(name)
        channel = self._loop_channels.get(name)
        if channel is not None:
            if self._loop_alive(channel):
                return
            # A dead loop channel would never restart: drop it so the sound
            # plays again below.
            self._loop_channels.pop(name, None)
        if sound:
            channel = sound.play(loops=-1)
            if channel is not None:
                channel.set_volume(1.0 if self._sfx_audible() else 0.0)
                self._loop_channels[name] = channel

    def stop_loop(self, name):
        channel = self._loop_channels.pop(name, None)
        if channel is not None:
            channel.stop()

    # -- music --------------------------------------------------------------
    def next_radio_track(self):
        """Tune to the next installed gameplay track."""
        tracks = [name for name in RADIO_TRACKS if name in self.music_paths]
        current = self._next_music or self.music
        if tracks:
            index = tracks.index(current) + 1 if current in tracks else 0
            self.set_music(tracks[index % len(tracks)])

    def radio_position(self):
        """Current title, elapsed seconds in this loop, and track duration."""
        if not self.enabled or self.music not in self.music_paths:
            return None, 0.0, 0.0
        elapsed = pygame.mixer.music.get_pos() / 1000
        if elapsed < 0:
            return None, 0.0, 0.0
        name = self.music
        if name not in self._durations:
            path = self.music_paths[name]
            try:
                if path.suffix.lower() == ".wav":
                    with wave.open(str(path), "rb") as wav:
                        duration = wav.getnframes() / wav.getframerate()
                else:
                    duration = pygame.mixer.Sound(str(path)).get_length()
            except (OSError, EOFError, wave.Error, pygame.error):
                duration = 0.0
            self._durations[name] = duration
        duration = self._durations[name]
        if duration > 0:
            elapsed = elapsed % duration if MUSIC_SLOTS.get(name) else min(elapsed, duration)
        return TRACK_TITLES.get(name, name), elapsed, duration

    def set_music(self, name):
        """Fade over to track ``name`` (None = silence). The same track keeps playing."""
        if name in LEVEL_MUSIC_VARIANTS and name not in self.music_paths:
            name = "level"
        if name == self.music and self._next_music is None:
            return
        if name == self.music:                      # changed back mid-fade
            self._next_music = None
            return
        # None must fade the current track out and stop it; a plain None in
        # _next_music would read as "nothing pending".
        self._next_music = _STOP if name is None else name
        if self.music is None:
            self._fade = 0.0                        # nothing to fade out

    def update(self, dt):
        """Run the music fades; call once per frame."""
        if self._next_music is not None:
            self._fade = max(0.0, self._fade - dt / FADE_OUT_S)
            if self._fade <= 0.0:
                self._start(None if self._next_music is _STOP else self._next_music)
                self._next_music = None
        elif self.music is not None and self._fade < 1.0:
            self._fade = min(1.0, self._fade + dt / FADE_IN_S)
        self._apply_music_volume()

    def _start(self, name):
        self.music = name
        if not self.enabled:
            return
        pygame.mixer.music.stop()
        path = self.music_paths.get(name)
        if path is None:
            return
        try:
            pygame.mixer.music.load(str(path))
            pygame.mixer.music.set_volume(0.0)
            pygame.mixer.music.play(loops=-1 if MUSIC_SLOTS.get(name, False) else 0)
        except pygame.error as exc:
            print(f"[audio] Could not play music: {exc}")

    def _apply_music_volume(self):
        if self.enabled:
            audible = self.music_on and not self.muted
            pygame.mixer.music.set_volume(MUSIC_VOLUME * self.music_volume / 100 * self._fade
                                          if audible else 0.0)

    def set_volumes(self, music, sfx):
        """Apply independent percentages of the original audio mix."""
        self.music_volume, self.sfx_volume = music, sfx
        for sound in self.sounds.values():
            sound.set_volume(SFX_VOLUME * sfx / 100)
        self._apply_music_volume()

    def apply_preferences(self, preferences):
        self.music_on, self.sfx_on = preferences.music_on, preferences.sfx_on
        self.set_volumes(preferences.music_volume, preferences.sfx_volume)
        self._apply_switches()

    # -- mute ---------------------------------------------------------------
    def _sfx_audible(self):
        return self.sfx_on and not self.muted

    def _apply_loop_volume(self):
        for channel in self._loop_channels.values():
            channel.set_volume(1.0 if self._sfx_audible() else 0.0)

    def _apply_switches(self):
        if not self.enabled:
            return
        self._apply_loop_volume()
        self._apply_music_volume()

    def toggle_mute(self):
        """Ctrl+M: silence everything (keeps the music/sfx switches as they are)."""
        self.muted = not self.muted
        self._apply_switches()

    def toggle_music(self):
        """Pause-menu Music switch; sound effects are untouched."""
        self.music_on = not self.music_on
        self._apply_switches()

    def toggle_sfx(self):
        """Pause-menu Sound switch; music is untouched."""
        self.sfx_on = not self.sfx_on
        self._apply_switches()
