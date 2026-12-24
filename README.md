# Vector Drift

![Vector Drift](assets/images/ui/logo.svg)

**Final project — Computer Programming I, Department of Computer Science, National Tsing Hua University**

> **A ship is stranded in deep space. Its engine is dead and its fuel is gone. You cannot steer it — but you can rewrite the space around it.**
>
> In **Vector Drift**, you play the *Cosmic Architect*. You type two short mathematical formulas, `Fx` and `Fy`, which assign a push to every point in space. The arrows on the screen are the laws of physics you just wrote. Launch the ship and watch it ride your field: it accelerates, curves, bounces off asteroids, slips through wormholes and — if your formulas are good — arrives at its home planet.

This is not a demo of a programming exercise. It is a complete, playable game built from scratch in Python with pygame: a custom expression language (lexer, parser, evaluator), a deterministic fixed-step physics engine, procedurally generated levels checked by an automated validator, an offline AI that *solves* levels with particle-swarm optimization, plus a shop, coins, experience, achievements, a daily challenge, replays, a level editor, a function library, a multiplayer LAN Match and a cloud community. It is fully translated into four languages and backed by more than 7,500 automated tests.

**One minute to understand, one minute to run, dozens of hours to master.**

| | |
|---|---|
| **Genre** | Physics puzzle / "program the level" sandbox |
| **You do** | Write force-field formulas; the ship obeys them exactly |
| **Goal** | Guide the ship from its launch pad to the target planet before time runs out |
| **Built with** | Python 3.11–3.14, pygame (pygame-ce on 3.14), NumPy; optional Supabase cloud backend |
| **Platforms** | Windows, macOS, Linux — one-click launchers included |
| **Languages** | English, 繁體中文, 日本語, 한국어 |
| **Scale** | 30 campaign levels + endless generated maps + a new daily map every day |

### Start playing right now

```bash
python -m pip install -r requirements.txt
python main.py
```

Windows: double-click **`run.bat`**. macOS: double-click **`run.command`**. Linux: run **`sh run.sh`**. The launchers find Python, install dependencies into a private environment if needed, and keep the terminal open if anything goes wrong. No account, no internet and no cloud service are required to play.

Your first formula can be two lines:

```
Fx = -x
Fy = -y
```

Plain English: "wherever the ship is, push it back toward the centre." That is a complete force field. Launch it, change the numbers, launch again, and watch the universe change.

---

## Contents

- [The Premise](#the-premise)
- [Vector Drift in One Minute](#vector-drift-in-one-minute)
- [How a Flight Works](#how-a-flight-works)
- [Obstacles, Portals and Pickups](#obstacles-portals-and-pickups)
- [Checkpoints and Multi-Screen Levels](#checkpoints-and-multi-screen-levels)
- [The Formula Language](#the-formula-language)
- [The Blocks Tab](#the-blocks-tab)
- [Hints and the AI Solver](#hints-and-the-ai-solver)
- [Levels and Procedural Generation](#levels-and-procedural-generation)
- [Daily Challenge](#daily-challenge)
- [Coins](#coins)
- [Experience and Levels](#experience-and-levels)
- [Daily Check-in and Chests](#daily-check-in-and-chests)
- [Ships, Abilities and the Shop](#ships-abilities-and-the-shop)
- [Achievements](#achievements)
- [Custom Level Editor](#custom-level-editor)
- [Block Workshop](#block-workshop)
- [Community](#community)
- [LAN Match (Versus)](#lan-match-versus)
- [Replays](#replays)
- [Story, Music and Art](#story-music-and-art)
- [Run the Game](#run-the-game)
- [Controls](#controls)
- [Settings and Languages](#settings-and-languages)
- [Optional Supabase Setup](#optional-supabase-setup)
- [Project Structure](#project-structure)
- [Development and Testing](#development-and-testing)
- [License and Asset Notes](#license-and-asset-notes)

---

## The Premise

The opening story is a six-panel comic. A small coral-red rocket loses its main engine. Drifting, it broadcasts a distress call. Something answers — not a ship, not a station, but a presence made of light that can bend the glowing grid of space itself. It calls itself the Cosmic Architect. That is you. The rocket's last message is the game's instruction manual:

> "I can't move on my own. Write the field, Architect. Guide me home."

Every screen after that is the same bargain. You are given a start, a destination, some hazards and a blank pair of formula boxes. You decide what space feels like. The ship has no will of its own — it simply follows the force you describe, and its whole journey is simulated with the same physics every time.

## Vector Drift in One Minute

If you have never heard of a "vector field", think of a **weather map of wind arrows**. Each arrow tells you which way the wind blows at that spot. A ship in Vector Drift behaves like a leaf in that wind: at every instant the local arrow pushes it, so its path curves and speeds up or slows down depending on where it flies.

Unlike weather, though, you *draw the wind map yourself* with two formulas:

- `Fx = ...` describes the horizontal push at position `(x, y)`.
- `Fy = ...` describes the vertical push at the same point.

Here `x` and `y` are simply the ship's coordinates in metres, measured from the centre of the map. Positive `x` is to the right, positive `y` is upward. A formula such as `Fx = -2*x` means "the farther right the ship is, the harder space pushes it left".

**The play loop:**

1. Choose a level from the level selector (or generate a random one, or play today's Daily Challenge).
2. Type `Fx` and `Fy` into the editor. The arrows on the map update immediately, so you can *see* your formula before launching — no guessing.
3. Press **Enter** to launch. The ship flies under your field for up to the level's time limit.
4. If it reaches the target planet, you clear the level and earn coins, XP and a replay. If not, you lose a life, keep your formula and try again with a better one.

A level is therefore a programming problem whose "output" is a trajectory. There is no single right answer: any field that gets the ship home counts, and the game shows several reference answers in its hint pages for when you want to learn rather than struggle.

**What you see on screen:** a control panel on the left with the two formula boxes, the launch button, lives, time and abilities; and the world on the right, a 20 × 15 metre playfield with a metre grid, the faint arrows of your force field, the ship with its glowing trail, its velocity vector, the rocks and wormholes, pickups, and the target planet. The arrow lengths are scaled to the strongest force currently on screen, so the picture stays readable even when the numbers get large.

## How a Flight Works

Under the friendly presentation sits a real simulation. The world advances in fixed steps of **1/120 second** while the display runs at **60 fps**, so the result is identical on a fast computer and a slow one. Motion uses semi-implicit Euler integration; collisions are tested against the *segments* the ship travelled during a step, not just its final position, so the ship cannot tunnel through a small rock or the planet in a single fast step. Bounces are elastic, and black-hole/white-hole pairs teleport the ship while preserving its direction.

Outcomes of a launch:

* ​**Time up**​: the ship was still flying when the level's clock ran out. The level's remaining lives decide whether you get another launch.
* ​**Abort / Out of bounds / Diverged**​: you stopped the flight yourself, the ship left the map, or the numbers became too violent to simulate. These cost a life in the same way as running out of time.
* ​**Invalid mathematical result**​: the formula asked for something undefined, such as `sqrt(-1)`, `log(0)` or a division by zero. The game reports the exact expression and position instead of crashing.
* ​**Infinite force**​: a formula with a pole, such as `1/x`, can grow without bound near `x = 0`; `tan(x)` does the same at `x = ±π/2`. The simulator detects the blow-up *before* the step is taken and ends the flight as diverged, so one bad formula can never break the game.

The safety net is deliberately layered: the expression parser refuses results beyond 10¹², the physics engine treats forces beyond 10⁶ as diverged, the renderer culls absurd coordinates, and the scene manager swallows any remaining drawing error. A typo, a pasted formula or a broken save file cannot take the game down.

Each level starts with **five lives** by default. Running out of time resumes the next launch from rest at the point where the ship stopped; going out of bounds, diverging or aborting restarts from the level start (or from the last checkpoint on a multi-screen level, where reaching a checkpoint also restores one life up to the cap). The last life lost ends the run and opens the fail screen. A successful launch freezes the ship on the planet for a moment, then opens the win screen with your time, coins, XP and unlocked achievements.

### Trajectory preview

While you set up a launch, the map shows the coming path as a gold line with bright dots where the ship will fly during the **first 1.5 seconds** of the next launch. The preview flies the very same flight the launch will: the same physics engine and time step, the same rocks (including any a Shockwave has already blasted), pickups, wormholes, map edge and bounces, starting from the current launch point (after a time-up, the point where the ship stopped). Only abilities are left out, as if no ability key were pressed. It costs no life and uses nothing up. The dots are a tenth of a second apart, so where they bunch up the ship is slow and where they spread out it is fast; if the flight ends sooner, the dots stop where it ends. There is no preview while the field has an error or cannot be launched, and none in flight. You can turn it off under **Settings → Display → Trajectory preview**. In a **LAN Match** the host chooses whether the match shows it (off by default), so every player races with the same help.

### Unbound

Some maps hide a special pickup marked with an infinity symbol. **Unbound** is the game's most unusual rule: after collecting it the ship **never goes out of bounds**. There is no invisible wall — the ship may keep flying far outside the map, and the camera follows it. A flight that began at the level start can therefore continue well beyond it. The shield no longer protects the map edge, because there is no edge to protect; it is saved for the rocks instead. Encountering a mathematical singularity while unbound ends the flight as **Diverged**, since there is no boundary left to fling the ship back from. On fixed levels the pickup is restored on **every life** (some of them need the ship to leave the map), so one lucky grab can change the whole rest of the level; a generated random map is validated to have its solution on the map, so there Unbound is consumed once like every other pickup. On a multi-screen level, reaching a checkpoint while unbound carries the effect into the next section.

## Obstacles, Portals and Pickups

| Object | What it does |
|---|---|
| **Rock** | A round bumper. Hitting it reflects the ship; a temporary shield lets the ship pass straight through the first rock it touches. |
| **Black / white hole** | A paired portal. Entering a black hole teleports the ship out of its white hole with the same velocity. Some levels seal the pair behind rock walls, so reaching the white hole requires a shockwave. |
| **Shockwave** | Detonates on contact, destroying every rock whose edge lies within a **3 m** blast radius. The explosion and its blast ring are drawn in both the live game and the replay. |
| **Extratime** | Adds **3 seconds** to that launch's clock (and extends the solver's time budget in the same way). The timer never runs backwards. |
| **Shield** | Protects the ship for **3 seconds** against the first rock or map edge it meets, then disappears. |
| **Unbound** | Removes the map boundary for the rest of the flight; refreshed each life. The camera zooms out and the map edge is drawn as a dashed line. |
| **Life** | Restores one life, up to the level's cap. |
| **Coin** | Collectible money on the map; worth spending on hints, abilities and the daily answer. |

Pickups are consumed once, and collision with them uses the same segment test as rocks and the planet. Objects never overlap on generated maps: one shared geometry rule keeps pickups, rocks and portals apart.

## Checkpoints and Multi-Screen Levels

The campaign grows in scope. Early levels fit on one screen; later ones chain two or three screens with **checkpoints** between them. Each screen has its own force-field answer, so reaching a checkpoint is not the end — it is a new programming problem. The camera glides to the next section, your formulas reset, and the clock continues. On failure you resume from the checkpoint you reached, keeping the remaining lives; on success the replay records which section each frame belongs to and plays the whole journey back without a jump.

## The Formula Language

The formulas are not `eval()` strings. Vector Drift implements a small, real language with a hand-written lexer, a recursive-descent parser and an AST evaluator. That means errors are reported in plain language with a character position, expressions can be analysed for singularities before the ship flies, and nothing a player types can execute code.

**Syntax you can use:**

- Variables `x` and `y`; constants `pi` and `e`.
- Operators `+ - * / ^` with the usual precedence; `**` is accepted as another spelling of `^`. Exponents are right-associative and unary minus binds correctly (`-x^2` means `-(x^2)`, while `x^-2` is also valid).
- Implicit multiplication (`2x`, `2(x + 1)`, `2pi`, `2sin(x)`), round or curly brackets and function calls. A Unicode minus sign works too.
- Letters written together multiply: a run of letters splits into the names it is made of, longest first, so `xy` is `x*y`, `pix` is `pi*x` and `asin(x)` is `a*sin(x)`. A run right before `(` that does not end in a function name is an error (`log2(x)`, `ab(x + 1)`: write `ab*(x + 1)`), and so is a number after a name (`x2`: write `2x` or `x^2`).
- Functions always take brackets: `sin(x)`, not `sin x`. As in maths books, `sin^2(x)` means `sin(x)^2` (any power 1, 2, 3, … of `sin`, `cos`, `tan`, `cot`, `sec`, `csc`, `sinh`, `cosh`, `tanh`, `log`, `ln`, `log10`) and `sin^-1(x)`, also written `sin^(-1)(x)` or `sin^{-1}(x)`, means `arcsin(x)`; for any other power write it after the call, e.g. `sin(x)^-2`. The inverse functions are named `arcsin`, `arccos` and `arctan`; without a parameter `a`, the old spelling `asin(x)` says so.
- An `=` sign is not part of a formula: the editor's `Fx` and `Fy` boxes already supply it.
- Spaces are ignored, so `1 000` is 1000, `2 x` is `2x` and `x y` is `xy`, that is `x*y`.
- In a level, a single letter other than `x`, `y` and `e` is a parameter: `a*(5 - x)` shows a slider for `a` (from −10 to 10 in steps of 0.1, starting at 1) in place of TELEMETRY while you set up a launch, and the arrows follow it as you drag (as many parameters as you like: the slider list scrolls). Replays and saved functions keep the formula with the values written in, e.g. `(1.5)*(5 - x)`.
- `e` is always Euler's number, so `1e-5` means 1·e − 5; write powers of ten with `^`, e.g. `10^-5`.

**Built-in functions (22):**

| Category | Functions |
|---|---|
| Trigonometry | `sin`, `cos`, `tan`, `cot`, `sec`, `csc`, `arcsin`, `arccos`, `arctan`, `sinh`, `cosh`, `tanh` |
| Exponentials and logs | `exp`, `log`, `ln`, `log10` |
| Roots and rounding | `sqrt`, `abs`, `floor`, `ceil` |
| Selection | `min`, `max` |

Function names receive the correct number of arguments (`log` also accepts a base); an unknown name is a readable parse error, not a crash. The editor completes names as you type: a popup lists matching signatures (`sin(x)`, `sqrt(x)`, ...) with a one-line explanation, and Tab or Enter inserts the highlighted one with its argument list selected. Custom functions can also be registered in code; the solver's field templates write the same formula language, so they are parsed and evaluated by the same engine the player uses.

**Example answers** (each pair goes into the two editor boxes):

```
# A spring pulling the ship toward the centre
Fx = -x
Fy = -y

# A vortex: the ship circles around the origin
Fx = -y
Fy = x

# Drift right while levelling out vertically
Fx = 2
Fy = -0.5*y

# Pull toward home, gently weakening with distance
Fx = -3*x/(x*x+y*y+1)
Fy = -3*y/(x*x+y*y+1)
```

These are real, tested answers from the campaign, included to show how much variety two lines can express:

| Level | `Fx` | `Fy` | Idea |
|---|---|---|---|
| 1 — First Drift | `5` | `0` | A constant push to the right. |
| 2 — First Pull | `3` | `2 - y` | A pull toward the line `y = 2` swings the ship over a rock. |
| 3 — Seesaw | `-1 - x` | `9(-1 - y)` | Two pulls, the one on `y` nine times as strong: over a rock, under a column, up. |
| 4 — First Blast | `3` | `-x - 2y` | A spring toward a slanted line, with a shockwave. |
| 6 — First Swirl | `-y` | `x + 6` | A swirl that curls under the rocks. |
| 8 — Jump Start | `1` | `-4y` | A swing that falls into a black hole on its way down. |
| 11 — First Ramp | `2` | `2(x + 5.5)` | A push that turns from down to up on the way, diving under a wall. |
| 12 — Borrowed Time | `1.5` | `-7.5y` | A fast swing around `y = 0` that has to pass through the Extratime. |
| 13 — U-Turn | `-0.2x` | `-3y` | Two pulls that keep working after the wormhole. |
| 15 — Plan B, section 1 | `-1` | `-3y` | A swing flown to the left: under a column, over a pillar. |
| 15 — Plan B, section 2 | `-y` | `2(x - 7)` | Another screen, another field: a swirl with a stronger lift, over one big rock. |
| 17 — Breakthrough, section 1 | `y + 3` | `1.5(x + 1)` | One field that pushes down into a wormhole and up again behind it. |
| 19 — Leash, section 2 | `-(y - 1)` | `x - 2 + 4(1 - y)` | A swirl that a pull toward the line `y = 1` holds back. |
| 20 — Winding Road, section 2 | `-0.5y - 2x` | `0.5x - 2y` | A weak swirl held back by a pull toward the same point. |
| 22 — First Switch | `2` | `2 - 4(x + abs(x))` | A pull down that only comes on behind the wall at `x = 0`. |
| 23 — Turning Point | `-x + abs(x)` | `-10(x + abs(x))` | `abs(x)` acts as a switch at `x = 0`. |
| 25 — Second Wind, section 1 | `-(x + 6) + abs(x + 6)` | `-3y` | One kick from a switch, then the ship coasts at a steady speed. |
| 26 — Rush Hour, section 2 | `1.5` | `4(-3 - 0.5x - y)` | A fast swing around a line that slopes down, against the clock. |
| 27 — Back Door, section 1 | `-0.5x` | `-4.5y` | Two pulls at different speeds: through the Shockwave, then up the gap it blasts. |
| 28 — Boomerang | `4 - x` | `0.25((x - 10) + abs(x - 10))` | Push upward only beyond the right edge. |
| 29 — Grand Tour, section 3 | `2` | `-0.5y * (x + 9)` | A pull that gets harder along the way, through a wormhole. |
| 30 — Homecoming, section 1 | `1.5(y + 5)` | `4(x + 3)` | Two Ramps: a dive out of the map, under the end of a wall and up again. |
| 30 — Homecoming, section 2 | `-(y + 2)` | `2(x + 8) - 4((x - 1) + abs(x - 1))` | A swirl into a wormhole, and a switch that bends it over a pillar behind it. |
| 30 — Homecoming, section 3 | `-(y + 2) + (-6 - x)` | `x + 8 - 3((y + 1) + abs(y + 1))` | One big loop home: a swirl, a pull and a switch. |

The editor shows syntax colours, underlines the first error, and limits typed input to 1,000 characters. A preview can run a flight without spending a life, and the "Save" action in the Block Workshop stores a named `Fx`/`Fy` pair for reuse in any level.

## The Blocks Tab

On every level with the editor (the campaign, the Daily Challenge, random, custom and community levels; not the tutorial or the lessons), the editor has two tabs: **Text** (the two formula boxes) and **Blocks**. Text is the default, and the game remembers the tab you used last. The Blocks tab builds a field from the same blocks as the Field Blocks lesson (Push, Pull, Swirl, Ramp, Switch), for players who would rather not start from algebra:

- **+ Add block** adds a block to a list of at most 4. Select a block in the list and its sliders and options appear in a box on the map, beside the field they change; the block's guide lines are drawn on the map, the selected one brighter than the rest.
- From the second block on, a chip at the start of the row shows how it joins the one before it: `+`, `-`, `*` or `/`; click it to cycle. `Fx` and `Fy` are combined on their own, so a block that writes nothing into a component leaves that component as it was. The first block has no chip: there is nothing before it.
- Drag a row up or down to reorder it, or drop it onto another row to combine the two into an **operator group**: the brackets of the field. A group has two slots; drop a row (or a slot's entry) into a slot to nest it, drag a slot's entry back to the list, or click an empty slot to add a block there. Click the operator between a group's slots to cycle it. Groups nest, so `(a + b) * c` and `a + (b * c)` are both a few drags away; the list holds at most 4 top-level entries.
- The same menu also lists the functions you saved in the Block Workshop (the workshop is where a function becomes a block). Picking one adds it as a row carrying its `Fx`/`Fy`; it joins the field like any block, counts toward the 4, and is removed with its cross. The menu scrolls with the mouse wheel when it is long.
- Every change writes the formulas `Fx = …` and `Fy = …` into the editor, shown read-only under the list. The sync goes one way only, blocks to formulas. Dragging a slider counts as one undo step when you let go, so Ctrl+Z on the Text tab undoes it.
- If you edit the formulas by hand on the Text tab, the blocks no longer match them. The list and the block box turn dim and locked, a line says so, and **Use blocks again** writes the blocks' formulas back (one undo step). Typing them back exactly matches the blocks again: nothing is stored, the game just compares the two.
- If you typed a formula and the list is empty, adding a block asks first whether to replace your formula.
- On the Blocks tab, **Apply** on a Hint answer loads that answer's blocks, and their formulas may read differently from the Hint's text with the same force (for example `-(x - 6)` for `6 - x`). On the Text tab Apply fills in the Hint's text as before. The Daily Challenge's answer works the same way: it comes with its own blocks, and its **Apply** on the Blocks tab loads them.

The tab is only an aid for writing the formulas. Flights, records, achievements, XP, coins and replays treat a field built from blocks exactly like a typed one and do not mark it. While the ship flies, neither tab takes input, but you can still switch between them.

## Hints and the AI Solver

Learning is part of the design. On fixed campaign levels, **Hint** opens a step-by-step walkthrough: one idea per page, then a final page that explains the answer and offers one or more complete formulas. The walkthrough teaches *why* a field works, not just what to copy. Applying a revealed answer resets the current section to its start or checkpoint while keeping your lives, best time, coins and clear reward — **Reveal** (250 coins) is the only cost. The answer pages for levels 1 and 2, level 6 (First Swirl, the first swirl) and level 14 (New Horizon, the first checkpoint) are free, so a complete beginner is never stuck behind a price tag.

Random and custom levels have no hand-written hint. Instead they get **Reveal (250 coins)**, an *offline AI Solver* that searches for a working field using **particle-swarm optimization**. It tries a family of parameterized force-field templates (seven of them, from simple attraction to a 37-parameter combined field), moves 150 candidate particles through the search space, simulates each candidate with the **same physics engine the game uses**, and keeps improving the best candidate until the target is reached or a budget of up to 100,000 simulations is spent. It uses all available CPU cores, is deterministic for a given seed, and never contacts a server — the "AI" runs entirely on your machine. The answer it finds is guaranteed to work because success is decided by the real flight simulation, not by a guess.

The same solver has a second job behind the scenes: the procedural level validator calls it with a small budget to confirm that a generated map is actually flyable.

## Levels and Procedural Generation

| Kind | Id | How it appears |
|---|---|---|
| Campaign | `1`–`30` | Hand-designed levels, from "First Drift" to the three-screen finale; sixteen of them span multiple screens, for 52 playable screens in total. |
| Random Drift: Easy | `999` | A fresh map from the easier half of the theme pool: open corridors, fast clocks, ring gates. |
| Random Drift: Hard | `998` | A fresh map from the harder half: sealed maze, wormhole gates, switchbacks, blast doors. |
| Daily Challenge | `900` | One generated map per day, identical for every player. |
| Custom | `1000` and above | Levels you build in the editor and save to your profile. |
| Community | negative ids | Levels downloaded from other players; kept in a separate registry so they can never overwrite your own work. |

Campaign levels introduce one idea at a time — a pull toward a line (First Pull), two pulls that swing at different speeds (Seesaw), shockwaves, wormholes, a swirl around a point (First Swirl), extratime, a review of the swing and the wormhole (Jump Start), Unbound, shields, a push that grows along the way (First Ramp), a flight that needs the Extratime (Borrowed Time), a wormhole with a turn on either side (U-Turn), then multi-screen courses, among them the first one whose screens need different answers (Plan B), a Ramp that a wormhole turns around (Breakthrough), a Swirl that a Pull holds back (Leash), a force that only comes on after a line (First Switch, one more single screen), a Switch's single kick and an Extratime with time to spare (Second Wind), three screens against the clock (Rush Hour), one that asks for another kind of field block on each of its three screens (Grand Tour) and a finale that puts the blocks and the pickups together in new pairs (Homecoming). The level selector would show "Coming soon" cards for planned levels that do not exist yet (`PLANNED_LEVELS`, 30, all of them made by now), and a level's **id** is its permanent identity in saves while its **number** is just its position on the selector: the campaign is played in the order of `LEVELS` in `data_levels.py`, so First Pull (id 15) is level 2 and First Swirl (id 2) is level 6, after the four levels that pull toward a line. The two Random Drift levels keep their place as levels 31 (Easy) and 32 (Hard) but are opened from the **Random Drift** button in the level select's top row (next to Daily) instead of the campaign grid: that page shows both difficulties with their themes, and Play starts a fresh map of the chosen one.

Random levels are not hand-placed. `level_presets.py` holds all the difficulty knobs (targets, rocks, portals, pickups, time limits and eight themes — two corridor flavours, wormhole network, maze, extreme time, switchback, ring and blast door), `random_level.py` lays out one or more screens from them, `level_merge.py` merges the screens (up to three on each card, a theme repeated only when the pool has fewer themes than screens), and `level_validator.py` checks the result **before you ever see it**. Validation has two layers: a fast geometric pass (occupancy grid plus A* reachability, required pickups, sealed wormholes, intended route clear) and a short deterministic solver probe. Difficulty warnings flag maps that may be too easy or too hard, but never reject one outright. The eight themes are split between two cards by measurement (`tools/measure_random_level.py`, which counts how many simple answers arrive; a separate short solver-probe comparison tells a clock-filtered theme from a sealed one), plus one key-pickup rule: a theme that cannot be finished without a required pickup is Hard whatever its rates. Easy keeps the two corridor themes, the extreme-time slalom and the ring; Hard keeps the sealed maze, the wormhole network, the switchback and the blast door. Both cards use the same generator and validation budget, and the solver probe is skipped on them, so an opening takes well under a second. Adding a new random difficulty is a data change, not a code change.

For generated maps the Random Drift page tracks **Maps cleared N** instead of a best time, because the map is different every run; each difficulty counts its own cleared maps.

## Daily Challenge

One map per day, **the same for every player**: the seed is the date plus that day's generator version, so everyone on the planet faces the identical field, rocks and clock. The map is built **answer first** — the generator picks a simple force field, flies it on an empty map, chooses a point of its path as the target, and only then places rocks *outside* that path. Every daily map is therefore solvable by construction.

The rules are deliberately strict but fair:

| Constant | Meaning |
|---|---|
| `DAILY_LEVEL_ID` | `900`, a reserved id that never collides with other level kinds. |
| `DAILY_V2_FROM` | `2026-12-20`: maps of this day and later are built by generator version 2, every earlier day by version 1. Both versions stay in the game, so the map of any day can always be rebuilt. |
| `DAILY_UTC_OFFSET_HOURS` | `8`: "today" is decided in **Taiwan time (UTC+8)**, with no daylight-saving shifts. |
| `DAILY_TIME_LIMIT` | `10.0` seconds of simulated flight per launch. |
| `DAILY_LIVES` | `5` launches. |
| `DAILY_MAX_ATTEMPTS` | `200` generation attempts before a safe fallback map is used. |
| `DAILY_ANSWER_COST` | `250` coins to see the day's reference answer, **once per day**. |

A version 2 map starts by drawing one of nine answer templates, each about equally likely, and then looks for a fair route inside that template:

| Template | Reference answer |
|---|---|
| `swing` | A steady push and a pull up and down toward a level line. |
| `side_swing` | A steady push and a pull left and right. |
| `two_axis` | One term in `x` on `Fx` and one in `y` on `Fy`. |
| `parabola` | A steady push whose up-and-down part grows with `x`. |
| `rotation` | A slow swirl with a steady push. |
| `slanted_swing` | Blocks: a Push and a Pull up and down toward a slanted line. |
| `slanted_side_swing` | Blocks: a Push and a Pull left and right toward a slanted line. |
| `switch_turn` | Blocks: a Push and a Switch that acts on one side of a line only. |
| `two_pulls` | Blocks: a Push and two Pulls, one for each axis. |

The last four are built directly from field blocks. Version 1 drew its answers from the first five only, with stronger coefficients, so parabolas and rotations hardly ever appeared.

**Play picks the day.** The date is decided when you press Play, and Retry / Restart inside the level keep that same day. The daily map uses its own ship, the Daybreak. You can reveal the answer for **250 coins**. The answer also lists the blocks that make the same field (one to three), and its **Apply** on the Blocks tab loads those blocks; on the Text tab it fills in the formulas. **Paying is the only cost** — coins you collect and the clear reward still count exactly as usual, and the page notes that the answer was used. Clearing the same day again pays no second clear reward; the win screen says **Clear reward already collected today**, but the run still counts for your record and your time. Each day's first clear earns a streak bonus; see [Experience and Levels](#experience-and-levels).

### The Daily Challenge page

The Daily button opens a calendar of your own history, not just a single Play button. Days are marked as **cleared (a green check)**, cleared with an "A" badge after buying the answer, **played but not cleared**, **not played**, or in the future (**dimmed**). **Today has an outline**. The "<" / ">" arrows or the left/right arrow keys move between months, from the **earliest month with a record** up to today's; the page always opens on today's month. Hovering a past day shows its time and lives used. No past calendar day can be replayed — only today, through Play.

**Today not cleared yet does not break it**: the streak shown is the run of consecutive days you *did* clear, ending yesterday, until today is cleared. A day cleared **after paying for the answer still counts** toward that streak. The **Streak bonus** is explained on the page and linked to the XP rules below.

## Coins

Coins are the soft currency of the meta-game. You find them on the map (10 coins a coin), and each fixed level or random map pays 40 coins the first time you clear it. **Level ups:** every new player level pays 40 coins, and every fifth level pays an additional 80.

Coins buy:
- **Reveal** (250 coins) — the full answer on a hint page, or the solver's field on a random/custom level;
- the daily answer — `DAILY_ANSWER_COST` is 250 coins, charged once per calendar day for that daily answer;
- answer pages on fixed **levels 1 and 2** (and levels 6 and 14) are free, as noted in the hint walkthroughs;
- ability charges in the shop, from 60 to 180 coins each.

Prices you cannot afford are shown in **red**. Buying a hint is never a punishment: the coins you collected during the run **are kept**, the **clear reward is still paid**, and your best time is recorded — the price is the only cost. There is no "hint penalty" that takes back progress. Coins also appear in the Daily Challenge, where the same rules apply.

## Experience and Levels

Clears, achievements and daily check-in rewards grant experience; nothing else does. The k-th clear of the same source gives `max(1, base // k)`, so replaying content still pays a little but the big reward is for first discoveries.

| Source | XP |
|---|---|
| `XP_FIXED_LEVEL_FIRST`, `XP_FIXED_LEVEL_STEP` | 100 XP for level 1, growing by 20 each level up to 680 XP for level 30. The value goes by the level's number, so it follows the level if the campaign is reordered. |
| `XP_RANDOM_MAP` | 150 XP for the first clear of each random map. |
| `XP_DAILY` | 300 XP for a daily clear, plus a streak bonus. |
| `XP_ACHIEVEMENT_TIERS` | 10, 20, 30 and 40 XP for tiers I–IV. |
| `XP_ACHIEVEMENT_SINGLE` | 40 XP for a one-off achievement, hidden ones included. |

`XP_DAILY_STREAK_STEP` adds 30 XP per consecutive day, counted for at most `XP_DAILY_STREAK_CAP` = 5 days: a first daily clear is worth 300, 330, 360, 390, then 420 XP and no more. A **custom or community map gives no XP** — otherwise players could farm their own maps.

The cost of a player level is `XP_LEVEL_FIRST` = 100 for level 2, then `XP_LEVEL_STEP` = 50 more for each level after that (100, 150, 200, 250 …). `LEVEL_UP_COINS` = 40 coins are paid for each level reached, and `LEVEL_MILESTONE_EVERY` = 5 adds `LEVEL_MILESTONE_COINS` = 80 coins at every fifth level. Each level reached also pays `SHARDS_PER_LEVEL_UP` = 2 chest shards (see [Daily Check-in and Chests](#daily-check-in-and-chests)). A **LEVEL UP** banner and chime celebrate the moment.

Older saves are credited automatically for clears recorded before the XP system existed: a one-time backfill on load, so **running it again gives nothing more**.

## Daily Check-in and Chests

The level select's top-left corner has three rows: the coin balance followed by the **chest shard counter** (`7 / 20`; hover it for where shards come from), the player level with its XP bar, and the **Check-in** button. The button carries a red dot while today's check-in is waiting; once claimed it is dimmed and a press only says "Today's reward claimed".

**Daily check-in.** Once per calendar day, counted in Taiwan time like the Daily Challenge, the check-in card pops up on the first visit to the level select (or opens from the button). Pressing **Check in** draws one reward from the pool below and pays and saves it at that moment; **Claim**, the close mark and Esc only close the card, so quitting there loses nothing. The corner numbers count up and the XP bar grows after the card closes.

| Check-in reward | Weight (= chance in %) |
|---|---|
| +10 coins | 18 |
| +20 coins | 14 |
| +30 coins | 11 |
| +40 coins | 7 |
| +50 coins | 5 |
| +3 chest shards | 12 |
| +5 chest shards | 7 |
| +8 chest shards | 3 |
| +1 ability charge | 8 |
| +50 XP | 10 |
| +100 XP | 5 |

**Chest shards** come from three places, and nowhere else (tutorials, custom and community maps never pay any; fixed levels and random maps only through the level ups their XP brings):

| Source | Shards |
|---|---|
| Daily check-in | 3, 5 or 8, when the draw is a shard reward |
| Daily Challenge | `SHARDS_DAILY_FIRST_CLEAR` = 2 for each challenge day's first clear, also after viewing the answer |
| Level up | `SHARDS_PER_LEVEL_UP` = 2 for every player level reached; older saves start counting from their current level, earlier levels are not paid back |

Every `SHARDS_PER_CHEST` = 20 shards turn into one **chest** at once. Waiting chests pop up only on the level select and cannot be dismissed: tap the chest to open it, or **Open all** when two or more wait. Each chest draws one reward:

| Chest reward | Weight (= chance in %) |
|---|---|
| +100 coins | 28 |
| +150 coins | 20 |
| +250 coins | 8 |
| 1 ability charge | 24 |
| 3 ability charges | 14 |
| 5 ability charges | 6 |

Every ability charge is drawn on its own, with all seven consumable abilities equally likely, so a 3-charge chest can give two of the same ability; the card shows them merged ("Blink ×2"). The weights live in `CHECKIN_REWARDS` and `CHEST_REWARDS` in `vector_drift/config.py` and add up to 100; the game itself never shows the odds. Shards, waiting chests, check-in days and the level the shards were last paid for are saved with the rest of the profile, locally and in the cloud.

## Ships, Abilities and the Shop

All 30 campaign levels fly their own ship skin — thirty distinct ships, plus the Daybreak used only in the Daily Challenge. Random, custom and community levels fly the first one. Skins are cosmetic: every ship has the same mass and hull radius, so unlocking one never changes the difficulty. The shop therefore sells **abilities**, not ships.

| Ability | Key | Price | Effect |
|---|---|---|---|
| Boost | B | 60 | An instant burst of speed along your heading. |
| Retro Burn | X | 80 | Instantly cut speed to 40%. |
| Shield Pulse | V | 100 | A 3-second shield that passes the next rock. |
| Time Freeze | T | 120 | Pause the flight clock for 3 seconds. |
| Phase Shift | G | 140 | Pass through obstacles for 2.5 seconds. |
| Magnet | M | 160 | Pull toward the target for 3 seconds. |
| Blink | Q | 180 | Teleport 2.5 metres along your heading. |

Abilities are consumable charges bought with coins, shown on the in-flight HUD, and their use is recorded in the replay with the exact time and position. Keys can be rebound in Settings. The shop is data-driven: adding an ability means registering one object, and it automatically appears in the shop, on the HUD and in the replay.

## Achievements

There are 26 achievements with 68 unlock keys, spanning progression, skill, mechanics, creation and deliberate failure — from "Frequent Flyer" and "Home Sweet Home" (with four tiers each) to one-off jokes such as "One-Liner" (clear level 3 or later with both formulas at six characters or fewer), "Chain Reaction" (destroy three rocks with one shockwave), "Thinking Outside the Box" (fly beyond the edge and still make it) and "Divide by Zero" (get flung by an infinite force). Tiered achievements unlock each tier separately with its own popup; hidden ones reveal themselves only after you earn them. Each unlock grants XP, and older save files are automatically mapped to the new tier system.

## Custom Level Editor

The editor lets you build a level by pointing and clicking: place the launch pad and target, drop rocks, black/white hole pairs and pickups, select and drag any object, resize it with the wheel, delete it, and add checkpoints to split your map into up to three sections. A validation pass runs before saving, so a level with an unreachable target or overlapping objects is rejected with an explanation rather than failing in play. **Save** overwrites your level; **Save As** creates a uniquely named copy with a fresh id; **Play** launches your level immediately; **Upload** publishes it to the community. **Export .json** writes the level to a plain file for offline backup or sharing, and **Import .json** loads one back through the same validator used for community levels, as a new unsaved level. Uploaded levels stay in sync with their public row.

## Block Workshop

The Block Workshop is a full-screen editor for `Fx`/`Fy` pairs. Write a formula, watch a live preview fly it on an empty field, give it a name and description, tag it, and save it to your profile (up to 60 functions).

The workshop's editor has the same **Text** / **Blocks** tabs as the game (Blocks opens first): build the field from the five blocks, adjust them with sliders, and the formulas appear read-only at the bottom left. The add menu also lists the functions you already saved, so a function you made earlier is a block you can build the next one from. A saved function is a snapshot: editing it later does not change a field that already uses it.

Saved functions appear in the Blocks tab's **+ Add block** menu, in the game and in the workshop, so you can combine a field you wrote earlier into any level. Functions downloaded from the community keep their origin. Player-written names, descriptions and formulas are always displayed verbatim — translations never rewrite your code.

## Community

With a Supabase account, the Community pages turn the game into a shared laboratory. The Levels and Functions tabs let you publish levels and functions, browse what others have made, search by name or uploader with forgiving fuzzy matching, sort by date, popularity, rating or usage, favourite items, give five-star ratings, and update or delete your own rows. You can inspect a function's formulas before importing it, and imported functions keep their origin so usage statistics are credited to the publisher. Community levels get local ids in a negative namespace derived from the remote row, so an uploader can never collide with a built-in level or one of your own. Statistics such as play counts, clear counts, ratings and ability usage are shown on the cards; player identity in those statistics is hashed per item, while one display name per player keeps attribution consistent. Everything downloaded is validated before it becomes playable. Without an account you can still browse and import what others made - uploading, favouriting, rating and managing your own rows ask you to log in - and the game otherwise uses a local guest profile.

## LAN Match (Versus)

LAN Match is the multiplayer mode: two to four computers on the same network, the same map, one shared clock. Every player types a **nickname** first - it is their identity in the lobby, on the in-match roster and in the final ranking. One player **hosts** - the lobby shows the address to type on the other machines (`192.168.1.10:47613`) - and the others **join** by typing it, up to `VERSUS_MAX_PLAYERS` (4) in one match. The host picks the map in a category browser - **fixed levels** (the campaign and the Daily Challenge), **random levels**, your **custom levels** or **community levels** - the **match time** (1 to 15 minutes, 5 by default), and whether the match shows the **trajectory preview** (off by default); everyone presses Ready and the host starts. The community category is the Community page itself, with its search, sort, filters and paging: clicking a level card there picks it as the match map. Custom and community maps are shipped to everyone as their level data; a random map instead carries its seed and the host's tuning (which templates are on, how many screens, the time limit, lives and target size), so every machine generates the same layout. It needs no account, no internet and no Supabase: it is a direct TCP connection over the local network (`VERSUS_PORT`, 47613).

Your own game owns the whole screen; the player you are watching appears in a **small floating window** you can drag anywhere, resize with the wheel, or hide with **F2** (the layout is remembered). The roster in the header lists every player with their lives and phase - click one (or press **F3**) to watch that player.

The rules are the game's rules, cut down to a duel - no coins, XP, hints, solver or abilities, just the field you write:

| Rule | Meaning |
|---|---|
| Same map | The host picks it; every player builds exactly the same map from the same id, seed, day or level snapshot. |
| One clock | `VERSUS_MATCH_SECONDS` = **300 s by default for the whole match** (the host can change it): thinking, editing and flying all count, not only the simulated flight time. |
| Trajectory preview | The host chooses whether the match shows the solo game's preview of your next launch (off by default). When on, every player sees their own; it consumes nothing of the run. |
| Lives | Each player starts with the level's own lives; a missed launch costs one, a checkpoint restores one (capped at the level's maximum). At zero you can only watch. |
| Leaving early | The first to clear the level may leave at once - their rank is fixed by their clear time - and the others keep playing. The menu shows the standing at any moment. |
| Ranking | When the match ends (everyone resolved, the clock out, or only one active player left) the ranking is by **clear time**, then by lives left. The first to solve is first. |
| Host handover | If the host leaves, the host role moves to a random remaining player and the others reconnect to it, so the match goes on - unless nobody is left. |

The host is the referee: it owns the clock, records clears, lives and departures, and publishes the ranking. A player who leaves hands the match to the others; if the connection drops instead, the host settles it, and a guest is shown the ranking - or a neutral "connection lost" card when the host is the one who vanished. After the ranking, Rematch returns everyone to the room to pick a map and ready up again.

## Replays

Every launch is kept as a replay (up to 30 per profile). A replay stores the ship's frames — position, velocity, force and time, capped at 3,600 frames (a flight of about 30 seconds keeps every frame; longer flights are evenly sampled, always keeping the launch and the arrival and preferring the teleports) — plus the pickup and ability events, the consumed objects, the level snapshot and, for daily maps, the exact day and generator version needed to rebuild the map. The replay player has a scrub bar, play/pause, speed control, frame stepping with the arrow keys, and a camera that follows the ship. A side panel shows the record's level, ship and outcome, live telemetry (time, position, velocity, force), the saved Fx and Fy formulas and the playback speed, while the scrub bar marks the recorded ability uses and the pickups reached so far. **Open in Workshop** hands those formulas straight to the Block Workshop, where they can be edited, previewed and saved, and Back returns to the replay. Section changes, wormhole jumps, shockwave explosions and ability flashes all look the same as they did live.

## Story, Music and Art

The six-panel opening is drawn from original artwork, with placeholder text shown if a panel image is missing. Five synthesized music tracks score the menu, story, tutorials, campaign, advanced multi-screen levels and challenge modes; twenty-five sound effects cover launches, bounces, pickups, shields, every ability, achievements and failures. Music and effects are generated by the scripts in `tools/`, can be muted with **Ctrl+M** or the Sound button, and have independent volume sliders. The title logo is an SVG (`assets/images/ui/logo.svg`) read by pygame itself; its transparent margins are trimmed on load so it keeps the size and shape of the original logo. Ship, planet, rock, pickup and story images are loaded from `assets/images/` when present; if you delete them, the game silently falls back to its original code-drawn art and remains fully playable. Images are cached at each display size, so scaling never happens per frame, and collision radii come from the game data rather than from pixels.

### Tutorial

The first time you press **Start**, the game takes you through the story, then **Basics**, then **What is a vector field?**, and only then opens the level selector. Leaving one part early still moves on to the next one.

The **Tutorial** button on the level selector opens a small menu. It offers four choices, **Story**, **Basics**, **What is a vector field?** and **Field Blocks**. Each path teaches the same physics used in the real game.

**Story** plays the opening story again. Use it whenever you want to revisit the six comic panels; it returns to the Tutorial menu when the last panel ends.

**Basics** opens the tutorial screen directly, without the story. It walks you through flying home, running out of time, leaving the map, stacking a block on the **Blocks** tab to build a field and finding help, then demonstrates rocks, portals, every pickup, checkpoints, the planet and launch points with short animated flights.

The lesson is a three-page guide:

1. **A force at every point** — the wind-map idea: a vector attached to every position.
2. **Different rules, different fields** — watch the same ship fly through constant, pulling and swirling fields.
3. **Try it yourself** — edit the formulas on a small map and see the result immediately.

**Field Blocks** builds force fields from blocks instead of typed formulas, for players who would rather not start from algebra. It has 8 pages, one block to set on each, every page with a planet to reach:

1. **Push: the same force everywhere**
2. **Pull: toward a line**
3. **Adding blocks**
4. **Swirl: around a center**
5. **Stretching a swirl**
6. **Ramp: grows with position**
7. **Switch: one side only**
8. **Operators: multiply two blocks**

The last page has no sliders: you pick the operator (`+`, `-`, `*` or `/`) that joins a Ramp to a fixed Pull, and only `*` reaches the planet. Its text also mentions what the Blocks tab offers beyond the lesson: dragging one row onto another for brackets, the limit of 4 blocks, and answers that load as blocks.

On the other pages you move sliders (and pick options such as the swirl's direction) for one block, while the field arrows, the block's guide lines on the map and the formula Fx = …, Fy = … all change with it. Some pages add a fixed block, shown as a read-only line. **Launch** flies with endless lives; afterwards the ship goes back to the start with your values kept, and **Reset** restores the page's own values. The trajectory preview follows your setting in **Settings → Display**. **Next** works at any time, so no page has to be cleared first. Reaching the planet clears the page: its title gets a check mark, the menu button shows your progress (for example **Field Blocks (3/8)**), and the record is saved with your progress. Like the other lesson, it earns no coins, XP or achievements and records no replays. The first **Start** does not include it.

The pages can also be opened in the middle of a level. Pause it, choose **Formula help**, and the **Blocks** section lists the five blocks, each with its formula template (Push: `Fx = a`, `Fy = b`; Swirl: `Fx = -sx(y - b)`, `Fy = sy(x - a)`; and so on). Click a row to open that block's page over the paused level; **Back**, **Esc** or **Done** return to the formula help, and the level, its flight and your formulas are exactly as you left them.

There is also a field guide popup with live demos of every object, so you never have to guess what a pickup or a wormhole does.

## Run the Game

### Requirements

- Python **3.11–3.14** (3.11, 3.12, 3.13 and 3.14 are supported; CI covers 3.11–3.14 on Linux and 3.11/3.14 on Windows and macOS).
- Dependencies: `pygame>=2.5` (on Python 3.14 this resolves to `pygame-ce>=2.5`, an API-compatible fork with cp314 wheels), `numpy>=1.24`, `supabase>=2.0`, `python-dotenv>=1.0`. The cloud packages are optional in practice — the game runs as a guest without them. `pytest` (and `pytest-xdist`) are development-only: install `requirements-dev.txt` to run the tests.
- CJK text: **繁體中文**, **日本語** and **한국어** are drawn with the bundled Noto Sans CJK face in `assets/fonts/`, so no system CJK font is needed on Windows, macOS or Linux. If that file is removed, the game falls back to installed CJK fonts (`sudo apt install fonts-noto-cjk` on Debian/Ubuntu, `sudo dnf install google-noto-sans-cjk-fonts` on Fedora) and finally to boxes while English still works.

### Quick start

```bash
# 1. Install dependencies
python -m pip install -r requirements.txt

# 2. Launch
python main.py
```

On Windows, double-click **`run.bat`**; on macOS, double-click **`run.command`** (it calls `run.sh` through Terminal); on Linux, run **`sh run.sh`**. These scripts locate a suitable Python interpreter, create a private `.venv` and install missing packages automatically if needed, then start the game. If a window cannot be opened, the game prints a readable explanation and a suggested fix instead of a traceback.

### Install and launch from source

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python main.py
```

The game is designed around a 1280 × 720 logical canvas. By default it opens a borderless full-screen window sized to your display; Windows DPI awareness keeps text sharp, and any leftover strip on a 16:10 screen is filled with the background colour. Use the launcher scripts for the simplest setup on any platform.

### Display and runtime options

| Variable | Effect |
|---|---|
| `VECTOR_DRIFT_WINDOWED=1` | Run in a normal window instead of fullscreen. |
| `VECTOR_DRIFT_SCALE=1.5` | Force a UI scale (otherwise detected from the display). |
| `SDL_VIDEODRIVER=dummy` | Headless mode for automated tests; no window is opened. |

Display mode, display size (75%, 90%, 100%), music, sound and key bindings are also editable in the in-game Settings screen and saved under `~/.vector_drift/`.

## Controls

### Main menu and navigation

| Action | Control |
|---|---|
| Confirm / continue | Enter or click |
| Back / pause | Esc |
| Browse pages | Left / Right arrows, mouse wheel, or the on-screen arrows |
| Open the level selector | Levels button on the main menu |
| LAN Match (2-4 players) | LAN Match button on the main menu |
| Tutorial button | Open the Tutorial menu: Story, Basics, or one of the two lessons |

### In a level

| Action | Control |
|---|---|
| Launch the ship | Enter (rebindable to F1–F12) |
| Pause | Esc (rebindable to F1–F12) |
| Edit formulas | Click a formula box, then type; arrow keys move the caret |
| Complete a function | Type a name (`sq`), then Tab or Enter to insert `sqrt(x)`; Up/Down choose, Esc closes |
| See the force field | Arrows are drawn live as you edit, before launching |
| Read a coordinate | Move the mouse over the map: the (x, y) point under it is shown in metres |
| Tune a parameter | Drag its slider, click the track or turn the mouse wheel over it |
| Use an ability | B, X, V, T, G, M or Q (rebindable) |
| Hint / Answer | Hint button; use Left/Right to page through steps |
| Mute sound | Ctrl+M or the Sound button |

### In a LAN Match

| Action | Control |
|---|---|
| Watch the next player | F3, or click a player in the header roster |
| Show / hide the opponent window | F2, or the Show / Hide button in the header |
| Move the opponent window | Drag its title bar |
| Resize the opponent window | Mouse wheel over it |
| Launch / stop your flight | Enter, or the play / stop button in your editor |
| Menu (standing, resume, leave) | Esc |

### In the Block Workshop

| Action | Control |
|---|---|
| Edit / preview | Click in the editor; the preview flies the current field |
| Switch tabs | Click Text or Blocks on the editor's header |
| Add a block or a saved function | + Add block on the Blocks tab (the menu scrolls with the wheel) |
| Change how blocks combine | Click the + - * / chip at the start of a row (from the second block on), or a group's operator |
| Reorder / nest blocks | Drag a row; drop it between rows to move it, on a row to combine, on a slot to nest |
| Adjust a block | Click its row; the sliders float on the preview |
| Complete a function | Type a prefix, then Tab or Enter; Up/Down choose, Esc closes |
| Save a function | Fill in the name (and optional description and tags) beside the editor, then Save |
| Cancel a dialog | Esc |

### Browsing community content

| Action | Control |
|---|---|
| Browse / select | Click a card; mouse wheel scrolls the list |
| Search and sort | Type in the search box; click a sort option or column |
| Favourite / rate | Click the heart or stars on a card |
| Import a level or function | Click Import / Use on the detail panel |
| Publish your own | Upload from the editor or the Block Workshop |

### Replays and editor

| Action | Control |
|---|---|
| Play / pause replay | Space |
| Step frames | Left / Right arrows |
| Scrub | Drag the timeline with the mouse |
| Place / select object | Left click in the playfield |
| Move / resize object | Drag; mouse wheel or + / − changes radius |
| Delete selection | Delete or Backspace |

## Settings and Languages

The Settings screen offers separate music and sound sliders, toggles, display mode and size, the [trajectory preview](#trajectory-preview) switch, and rebinding for launch, pause and every ability (letters, digits or F1–F12, with duplicate keys rejected). Language can be switched between **English**, **繁體中文**, **日本語** and **한국어**. The translation layer handles game text while deliberately leaving player-authored formulas, level names and descriptions untouched. All text is drawn with the bundled Noto Sans CJK face in `assets/fonts/`, so Chinese, Japanese and Korean render identically on Windows, macOS and Linux without any system font; when that file is missing, system font stacks are used (see [Requirements](#requirements)).

### Level design check

`tools/check_level_design.py` measures whether a level can be passed without its idea: it flies the Hint answers, every constant force, the level without its key pickup or wormhole, millions of single blocks, and random answers. `docs/level-design-notes.md` explains the seven criteria and records how the newest levels were designed. It also measures generated levels (a Random Drift map has no Hint answer, so criteria 1, 5 and 7 are skipped; 2, 4 and 6 still run, and 3 runs when the screen has a key element). The level is given by its **id**, not its number:

```bash
python tools/check_level_design.py --level 18          # the full check, some minutes
python tools/check_level_design.py --level 18 --quick  # thinner grids, some seconds
python tools/check_level_design.py --level 19 --without ramp  # no key element: can two blocks do without a Ramp?
python tools/check_level_design.py --level 999 --quick --seed 3  # one Random Drift: Easy layout
python tools/check_level_design.py --level 24 --timed  # an Extratime against the clock: can any single block do without it?
```

On a generated level `--quick` still takes tens of seconds to a few minutes:
every arrival it finds is re-flown by the game's own Flight, and a generated
map has many arrivals. Criteria 1, 5 and 7 need a reference answer and are
skipped there; 2, 4 and 6 run (3 when the screen has a key element).

### Play log

The game keeps a **play log** of what happens on this computer, so a demo booth can see where new players get stuck: in the syntax or in the idea, on which level, and whether they used the Hint, the Blocks tab or a block lesson. It records each launch with its formulas and result, launches the formulas blocked (with the parser's error), the Hint, answers seen, the formula help, lesson pages, the screens opened and the time spent on each level. It does not tell players apart and never resets progress.

- It is written to `~/.vector_drift/play_log.jsonl`, one JSON object per line; past 10 MB the file becomes `play_log.1.jsonl` and a new one starts.
- It is **saved on this computer only and never uploaded**; it is not part of the cloud save.
- It is on by default; turn it off with **Settings → Data → Log: Off**.
- Delete the file (and `play_log.1.jsonl`) to clear it.

Read it with the report script, which prints a plain-text table per level (visits, clears, launches, blocked launches, misses by result, launches left unfinished, launches to clear, median time and how often each kind of help was used), the five most common formula errors, the screens opened and the lesson pages:

```bash
python tools/play_report.py                     # the whole log
python tools/play_report.py --since 2026-12-20  # from that day on
python tools/play_report.py --level 3           # every launch on level 3 with its formulas and result
python tools/play_report.py --file other.jsonl  # another log
```

## Optional Supabase Setup

Everything works offline as a guest, and the game ships with a default public Supabase project already configured for the Community features. To use your own project instead, copy `.env.example` to `.env` and fill in your credentials:

```bash
SUPABASE_URL=https://<your-project>.supabase.co
SUPABASE_KEY=<your-anon-key>
```

Apply `docs/supabase_schema.sql` in your Supabase project first; it defines the tables and database functions for profiles, levels, functions, ratings, favourites and usage counters. On login, the game compares local and cloud profiles, keeps the newer progress, and writes the result back so the two converge. Saved data includes best times, clears, coins, XP, achievements, daily records, custom levels, saved functions, replays, abilities, the interface language and the display name. Without configuration the game simply skips the account screens and uses a local profile.

## Project Structure

```text
VectorDrift/
├── main.py                     Entry point: display, audio, scene manager, game loop
├── run.bat / run.sh / run.command   One-click launchers for each platform
├── requirements.txt            Runtime dependencies
├── requirements-dev.txt        Runtime dependencies plus pytest and pytest-xdist
├── pyproject.toml              Package metadata, pytest and ruff settings
├── docs/supabase_schema.sql    Optional cloud database schema
├── docs/level-design-notes.md  How the newer campaign levels were designed and measured
├── assets/
│   ├── images/                 Ship, planet, rock, pickup, ability and story art
│   ├── music/                  Five background tracks
│   ├── sounds/                 Twenty-five sound effects
│   └── fonts/                  The bundled Noto Sans CJK face
├── tools/
│   ├── make_music.py           Synthesizes the music tracks
│   ├── make_sounds.py          Synthesizes the sound effects
│   ├── check_daily.py          Checks the daily generator
│   ├── check_level_design.py   Measures how hard a level is to pass (campaign or generated)
│   ├── measure_random_level.py Multi-seed difficulty of a Random Drift card, with intervals
│   ├── difficulty_index.py     Difficulty index of the campaign levels (run by hand)
│   ├── fast_flight.py          Flies many force fields at once for that check
│   ├── daily_report.py         Template mix and timing of either daily generator version
│   └── play_report.py          Summarizes the local play log
├── tests/                      326 test modules + conftest, 7,749 collected tests
└── vector_drift/
    ├── config.py               Layout, physics, economy and daily constants
    ├── expr_lexer/parser/grammar/evaluator/registry.py   The formula language
    ├── physics.py / physics_core.py                      Deterministic flight simulation
    ├── trajectory_preview.py   The first 1.5 s of the next launch, before it flies
    ├── data*.py                Levels, models, serialization, validation of public data
    ├── level_presets.py / random_level.py / level_merge.py / level_validator.py
    │                           Procedural generation and validation
    ├── solver/                 Particle-swarm solver, templates, benchmark
    ├── hints.py / hints.toml   Hand-written campaign walkthroughs
    ├── field_blocks.py / field_blocks.toml               Blocks a force field is built from
    ├── tutorial.py / tutorial.toml / intro_story.toml    All teaching and story content
    ├── achievements.py / xp.py / money.py                Progression systems
    ├── checkin.py / chests.py / rewards.py               Daily check-in, chests and their reward draws
    ├── replay.py               Frame-by-frame flight recording
    ├── play_log.py             The local play log (never uploaded)
    ├── versus_match.py / versus_net.py / versus_player.py
    │                           LAN Match rules, LAN link and per-side play
    ├── i18n.py / translations*.py                        Four-language interface
    ├── account/                Profiles, Supabase client, cloud integration
    ├── community*.py           Sharing, search, ratings and statistics
    └── scenes/                 Every screen: menu, game, versus, editor, shop, lab,
                                daily, community, replay, settings, story and tutorials
```

The architecture keeps **data, rules and presentation separate**: levels and tutorials are declarative TOML/Python data, the physics and expression engines have no dependency on the screen, scenes delegate to small helper modules, and the same simulation drives the live game, the trajectory preview, the hint preview, the AI solver, the level validator and the replay player.

## Development and Testing

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The suite contains 326 test modules plus a shared conftest; `pytest` collects 7,749 test cases covering the expression parser, physics outcomes and edge cases, collision geometry, generated levels and their validator, public-level validation, the solver, accounts and cloud sync, replays, the daily generator and calendar, XP and coins, achievements, i18n with verbatim player text, every scene, and the README itself. `pytest-xdist` is included for parallel runs (`pytest -n auto`), which is how CI runs the suite.

To extend the game: add fixed levels to `data_levels.py`; add a random difficulty in `level_presets.py`; add a pickup with one effect function, one renderer and one placement rule; add a solver template to `solver/templates.py`; add a translation in `translations.py` (and the Japanese/Korean catalogues); add art or audio to `assets/` using the slot names documented in the asset READMEs. Each of these is designed as a registry or a data table, so new content does not require rewriting the game loop.

A level's id is its identity in saves (best times, clears, XP counts, replays, `[level.N]` in `hints.toml`), so never change a level's id; its number comes from the order of `LEVELS` in `data_levels.py`, so to insert or reorder levels, move entries in that list and give a new level the next free id. When Hint text refers to another level, write `{level:ID}` with that level's id instead of a number: the game shows it as "Level N" with the level's current number, in every language.

The field blocks that a force field can be built from (Push, Pull, Swirl, Ramp and Switch) are defined in `vector_drift/field_blocks.toml` (names, summaries, parameter ranges) and `vector_drift/field_blocks.py` (the formula each block writes). When you add a fixed level, give each of its Hint answers its block combination in the answer's `blocks` list in `vector_drift/hints.toml` (at most 4 blocks). The Blocks tab loads these when a player applies the answer, and `tests/test_field_blocks_hints.py` checks that every answer has its blocks, that they give the same force as its formulas, and that their formula flies home. The Field Blocks lesson's pages are `[blocks_lesson]` in `vector_drift/tutorial.toml`; `tests/test_blocks_lesson_data.py` flies each of them and checks that every page misses with its own values and reaches the planet with its reference solution.

## License and Asset Notes

All code was written for this university course project. The bundled art is either drawn in code by the game or stored in `assets/images/`; the six story panels were generated from the author's own drawings. Music and sounds are synthesized by the scripts in `tools/` and can be replaced with your own CC0 files using the slot names listed in `assets/README.md`. Missing assets always fall back to code-drawn art or silence, so the game remains complete without them. Kenney and OpenGameArt are recommended CC0 sources if you want to customize the look.
