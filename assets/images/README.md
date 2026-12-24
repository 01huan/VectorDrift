# Vector Drift image assets

Place CC0 (public domain) PNG files here.  Every slot is looked up by a
resource key; when the file is missing the game silently falls back to the
existing pygame code-drawn art, so the game is fully playable without any PNG.

## Resource key -> file name

| Resource key | File (relative to this folder) | Used for |
|--------------|-------------------------------|----------|
| `ship.ship01` … `ship.ship30` | `ships/ship01.png` … `ships/ship30.png` | Player ship skins, 512 x 512 (panel preview, lives icon, in-flight sprite). One slot per ship in `SHIPS` (`vector_drift/data_models.py`); level N flies `shipNN`, or `ship01` while that ship is not there |
| `ship.daybreak` | `ships/daybreak.png` | Daybreak, the daily challenge's own ship (always flown there), 512 x 512 like the other ships. No level number picks it |
| `target.planet` | `targets/planet.png` | Destination / target planet, 512 x 512 |
| `target.checkpoint` | `targets/checkpoint.png` | Checkpoint on multi-section levels (a launch portal), 512 x 512, drawn at the checkpoint's collision size like the planet. Without it the game draws a white square with the flying ship inside |
| `obstacle.rock01`, `obstacle.rock02` | `obstacles/rock01.png`, `obstacles/rock02.png` | Bumper rocks, 512 x 512: each bumper shows one of them, picked at random and turned by a random angle (fixed per bumper) |
| `pickup.shockwave` | `pickups/shockwave.png` | Shockwave pickup icon, 256 x 256 |
| `pickup.extratime` | `pickups/extratime.png` | Extratime pickup icon (stopwatch), 256 x 256 |
| `pickup.shield` | `pickups/shield.png` | Shield pickup icon, 256 x 256 |
| `pickup.life` | `pickups/life.png` | Life pickup icon, 256 x 256 |
| `pickup.money` | `pickups/money.png` | Coin pickup on the map, 256 x 256 (coin_2) |
| `pickup.unbound` | `pickups/unbound.png` | Unbound pickup icon (infinity sign), 256 x 256 |
| `ability.boost`, `ability.shield_pulse`, `ability.magnet`, `ability.time_freeze`, `ability.phase`, `ability.brake`, `ability.blink` | `abilities/boost.png`, `abilities/shield_pulse.png`, `abilities/magnet.png`, `abilities/time_freeze.png`, `abilities/phase.png`, `abilities/brake.png`, `abilities/blink.png` | Ability icons (Boost, Shield Pulse, Magnet, Time Freeze, Phase Shift, Retro Burn, Blink) on the shop cards and the game panel's ability slots, 256 x 256; every ability has its picture |
| `black_hole.black_hole01` … `black_hole.black_hole10`, `white_hole.white_hole01` … `white_hole.white_hole10` | `black_holes/black_hole01.png` … `black_hole10.png`, `white_holes/white_hole01.png` … `white_hole10.png` | Black / white hole sprites, drawn spinning at the hole's collision size. A level's hole pair uses its pair number (1, 2, ...), falling back to 01 |
| `ui.coin_1` | `ui/coin_1.png` | Coin icon next to the player's balance, 256 x 256 |
| `ui.coin_2` | `pickups/money.png` | Coin icon next to prices and coins earned (same picture as the map coin) |
| `ui.chest` | `ui/chest.png` | The chest on the level select's chest card, 512 x 512 |
| `ui.chest_shard` | `ui/chest_shard.png` | Chest shard icon (shard counter, reward cards, win screen, level-up popup), 256 x 256 |
| `ui.checkin` | `ui/checkin.png` | Calendar icon on the Check-in button and the check-in card, 256 x 256 |
| `ui.xp` | `ui/xp.png` | XP icon on the reward cards, 256 x 256 |
| `ui.start_marker` | `ui/start_marker.png` | Launch pad / start marker ring |
| `ui.logo` | `ui/logo.svg` | Game logo on the main menu and the level panel, an SVG (1980 x 800 canvas, about 50 KB) read by pygame itself; the empty canvas around the drawing is trimmed on load and the height follows the drawing's aspect. pygame's SVG reader (SDL_image's nanosvg) skips the blur filters, gradients and clip path, so in game the glow and shading are flatter than in a browser |
| `background.space` | `background/space.png` | Tiled full-screen backdrop (optional) |
| `story.panel1` … `story.panel6` | `story/panel1.png` … `story/panel6.png` | Intro story panels (`vector_drift/intro_story.toml`), fitted to the window keeping their shape. Done: about 1670 x 941 (16:9), made with ChatGPT's image generation using the author's own drawings `ships/ship01.png` and `targets/planet.png` as reference. Without one, the panel's scene description is shown as placeholder text |

Round props (the planet and the rocks) fill about 98% of their canvas: the
whole canvas is drawn at the collision size, so the picture's circle is the
circle the ship bounces off or reaches. Their glow stays code-drawn. The
planet and the rocks are stored with a 256-colour palette to keep files
small (about 40-60 KB each); at game size this looks the same as the
full-colour original.

Pickups are small on screen (a 0.45-0.5 m radius, under 150 px even at
4K), so their icons are 256 x 256, fitted to 95% of the canvas and stored
the same way (under 20 KB each).
The two coin icons are stored the same way.

Ability icons follow the pickup rule (256 x 256, 95% of the canvas,
256-colour palette, about 10-17 KB each). The file is the ability id
without `ability_` (`ability_brake` -> `abilities/brake.png`), whatever the
source file was called. An ability without its PNG shows a letter avatar:
a rounded square with one capital letter. In shop order each ability takes
the first letter of its name that no earlier ability has taken, then the
next unused letter of its name (Blink is L because Boost has B). Abilities
with a picture keep their letter too, so removing a picture never makes
two avatars alike. All seven have a picture now; the letters are
used only if one goes missing: Boost B, Shield Pulse S, Magnet M,
Time Freeze T, Phase Shift P, Retro Burn R, Blink L.

## Sizing

Each slot declares a default logical-pixel display size in
`vector_drift/image_assets.py` (`AssetSpec.display_w` / `display_h`), turned
into real pixels with `config.UI_SCALE`.

Callers may ask for another real-pixel size at draw time, which takes
precedence over the spec: the same ship image is drawn at one size in the
panel preview, another for the lives icons and another in flight.

The PNG is read from disk once per key.  Each distinct size is scaled once
and cached under `(key, width, height)`, so it is never re-scaled per frame.
A missing or unreadable file is remembered as missing (not retried every
frame) and the code-drawn art is used instead.

## Ship orientation

Draw ship images with the nose pointing right.  The game rotates the image
to the direction of flight, and the lives counter turns it 90 degrees so the
nose points up.  A used life shows the same image in grey, dimmed to about
the brightness of the code-drawn grey rocket.

## Collision

Collision radii remain authoritative in game data
(`ShipSpec.hull_radius`, `ObstacleSpec.radius`, `PickupSpec.radius`) and are
**not** derived from image dimensions or alpha pixels.  Adding a PNG does not
change physics.

## Where to get assets

- Kenney: https://kenney.nl/assets (all packs are CC0, attribution optional)
- OpenGameArt: https://opengameart.org (filter by license, pick CC0)
