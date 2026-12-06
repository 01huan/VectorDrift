# Vector Drift assets

Audio assets are optional. To supply your own, drop in CC0 (public domain)
files and rename them to the slot names below.
Each slot tries `.ogg`, then `.wav`, then `.mp3`.

## Sound effects: `assets/sounds/`

| File name (no extension) | When it plays | Suggested source (CC0) |
|---|---|---|
| `click` | Any button press | Kenney *Interface Sounds* |
| `error` | Clicking Launch while a formula is invalid | Kenney *Interface Sounds* |
| `launch` | Ship launches | Kenney *Sci-fi Sounds* |
| `thruster_loop` | Loops during flight (optional, should loop seamlessly) | Kenney *Sci-fi Sounds* |
| `bounce` | Ship bounces off a rock | Kenney *Sci-fi Sounds* |
| `life_lost` | Time up / out of bounds / diverged / aborted | Kenney *Sci-fi Sounds* |
| `win` | Ship reaches the target | Kenney *Music Jingles* |
| `game_over` | Last life lost | Kenney *Music Jingles* |
| `shield_break` | The shield breaks on the first rock it touches | Kenney *Sci-fi Sounds* |
| `shield` | Shield pickup collected | Kenney *Sci-fi Sounds* |
| `extratime` | Extratime pickup collected | Kenney *Sci-fi Sounds* |
| `life` | Life pickup collected, or checkpoint life restored | Kenney *Music Jingles* |
| `money` | Coin pickup collected | Kenney *Interface Sounds* |
| `shockwave` | Shockwave pickup detonates | Kenney *Sci-fi Sounds* |
| `warp` | Ship warps through a black/white hole pair | Kenney *Sci-fi Sounds* |
| `unbound` | The ship takes an Unbound pickup (a lock clicks open, then a rising shimmer) | Kenney *Sci-fi Sounds* |
| `achievement` | An achievement is unlocked (the popup chime) | Kenney *Music Jingles* |
| `purchase` | Something is bought in the shop | Kenney *Interface Sounds* |
| `magnet` | The Magnet ability is used (a rising electric hum) | Kenney *Sci-fi Sounds* |
| `blip` | Short interface tick (reserved: generated but not played yet) | Kenney *Interface Sounds* |

## Music: `assets/music/`

| File name | When it plays |
|---|---|
| `menu` | Loops on the main menu and browsing screens. |
| `opening` | Plays once during the opening story. |
| `level` | Loops during tutorials, single-section campaign levels and player-created levels. |
| `level_advanced` | Loops during multi-section campaign levels. |
| `challenge` | Loops during Daily Challenge and Random Drift. |

Regenerate the bundled tracks with `python tools/make_music.py`. Pass slot names
to regenerate only those tracks. If an advanced or challenge track is absent,
the game plays `level` for that mode.

## Fonts: `assets/fonts/` (optional)

| File name | Used for | Fallback |
|---|---|---|
| `ui.ttf` | Labels and body text | Segoe UI / Arial |
| `ui_bold.ttf` | Titles and buttons | Segoe UI Semibold |
| `mono.ttf` | Formula boxes and numbers | Consolas |

## Where to get them

- Kenney: https://kenney.nl/assets (all packs are CC0, attribution optional)
- OpenGameArt: https://opengameart.org (filter by license, pick CC0)

Mute anytime with **Ctrl+M** or the *Sound* button in the bottom-right corner.
