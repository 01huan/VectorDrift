# Level design notes

How the campaign levels added on 2026-12-20 were designed: what each one
teaches, every version that was tried, what was measured, and what was given up.

## How to read these notes

The player types a force field F = (Fx, Fy), two formulas in x and y. The ship
starts at rest, the field pushes it, and it has to reach the planet. The map is
20 m wide (x from -10 to 10) and 15 m high (y from -7.5 to 7.5); a ship that
leaves it has lost. Rocks bounce the ship like a perfect ball. The ship is
0.4 m wide, so its center cannot come closer to a rock than the rock's radius
plus 0.2 m.

The same forces can be put together from *blocks* with sliders:

| Block | Force | What it does |
|---|---|---|
| Push | (fx, fy) | the same force everywhere |
| Pull | k (c + m y - x) on x, or k (c + m x - y) on y | pulls toward a line, so the ship swings about it |
| Swirl | (-sx (y - b), sy (x - a)), or both signs flipped | turns the ship around the point (a, b), wider and wider |

A level is good when the idea it teaches is what gets you through, and nothing
simpler does. Seven criteria check that. A level with two screens must meet them
on each screen.

1. Every reference answer arrives.
2. No constant force arrives: Fx and Fy from -10 to 10 in steps of 0.5 (1,681 answers).
3. The level's key element is needed: with it taken away, nothing arrives.
4. No single Push, Pull or Swirl arrives, on a grid of every 4th slider step
   (13,267,701 answers).
5. Move any slider of a reference answer by one step: at least half of these
   neighbours still arrive. The answer must not depend on luck.
6. Of 2,000 random answers of one or two blocks, fewer than 3% arrive.
7. The reference answer arrives at least 1 s before the time is up.

`python tools/check_level_design.py --level ID` measures all of them. It flies
the answers many at a time with numpy, then flies every arrival again with the
game's own physics, so an arrival in these tables is always a real one.

For criterion 3 there are two kinds of evidence. The first is a sample: the
random answers of criterion 6 plus 5,000 answers per reference answer with the
same blocks and other numbers, flown without the element. The second is a proof:
a flood fill over the map shows whether the ship could get to the planet at all
without touching the element, whatever the force.

## What we learned along the way

- **More force is only more speed.** A ship that starts at rest in a field k
  times as strong flies exactly the same path, sqrt(k) times as fast. So a time
  limit alone never makes a pickup necessary: the player just pushes harder. The
  limit must be shorter than what the sliders can do, or the pickup must sit in
  the only way through.
- **One Swirl always turns the same way.** Its path never has an S in it. So a
  level whose only way through is an S cannot be passed by one Swirl, unless it
  bounces.
- **Bounces are the hard part.** Among 13 million answers some always find a
  way by bouncing. Adding rocks to stop them often adds new surfaces to bounce
  off. What worked better: leave the map's edges open so that bouncing ships are
  lost, and line the rocks up with the start so that a straight shot comes
  straight back.

## Borrowed Time (id 16, level 12)

**Teaches:** a curved flight against the clock. The Extratime, optional in First
Extratime, is now a must.

**The natural solution:** the pull from First Pull swings the ship up and down
around y = 0 while a push carries it right: over the rock in front, down through
the gap with the Extratime, over the second wall, down to the planet.
F = (1.5, -7.5y).

### Rounds

The plan was at most 8 rounds, one change and one check each. That limit was not
kept: variants were tried in batches, so 8 rounds became about 23 layouts in 10
batches before the work was stopped. It took no more layouts after that, and the
closest one was kept. The batches are listed here as the rounds, with the number
of single blocks that arrived for each measured layout. That is criterion 4. The
early batches were measured on a random part of the grid, so their numbers compare
with each other only where the sample is the same.

1. **Three half swings,** planet at (8, 3), limit 10 s. On the full grid 3,624
   single Swirls, 14 Pulls and 1 constant force arrived. Three half swings are
   too close to a plain arc. *Dropped.*
2. **Four half swings,** planet at (8, -3), limit 3.5 s, so that the path needs
   a second S. Two layouts: 29 of 1.02 million sampled single blocks arrived;
   with extra rocks above the second wall, 99. *Kept the first.*
3. **Fewer rocks** near the start, and the lower half of the second wall open;
   measured on 2.04 million. The round 2 layout: 63; the three variants 28, 48 and 53.
   An open map edge helped more than a rock.
4. **Second wall and floor:** one floor rock 29, two floor rocks 30, a taller
   second wall 12, a taller wall with a floor rock 12 (of 2.04 million). *Kept
   the taller wall.*
5. **A hood of rocks over the planet,** against ships that drop in from above:
   two layouts, 7 each of 4.08 million. *Kept.*
6. **Variants of the hood:** moved left 7; second wall opened at the bottom 56
   and 547. The bottom must stay closed.
7. **Planet moved to x = 8.7,** so that only a long flight gets there: 6 of 4.08 million.
8. **Limit 3.0 s,** now on the full grid: 15. With a bigger first rock 7, with
   one more floor rock 12, with a thicker top on the second wall **3**. *This
   last one is the final layout.*
9. **Deeper swings** (3.5 m instead of 3 m), full grid: 6, 5 and 6; a fourth
   layout was stopped unfinished. With 4 m the reference answer itself hit a rock.
10. **The Extratime in a pocket** off the main path. Only the neighbours and the
    constant forces were checked before the work was stopped.

### Result

Start (-8, -3), planet (8.7, -3) with radius 1, limit 3 s, Extratime at (-4, -3).

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (1.5, -7.5y) | arrives | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Extratime | 0 of 7,000 (473 with it); no way past it | met |
| 4 | single blocks | 3 of 13,267,701 | **not met** |
| 5 | neighbours | 6 of 10 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.55 s of 6.00 s | met |

The three that arrive are Swirls that bounce 11, 14 and 23 times:
F = (-7.05(y - 0.4), 0.05(x + 3.6)), F = (4.45(y + 10), -9.85(x + 7.6)) and
F = (4.05(y + 7.2), -9.25(x + 5.6)).

**Also not met:** the Extratime was meant to lie off the straight line from the
start to the planet. All three are at y = -3, so it lies on that line. A rock at
(-6.2, -3) blocks the line, and the ship reaches the Extratime only on its way
down from the first swing, but the layout misses the rule as it was written. It
was noticed after the work on this level had stopped.

**Why criterion 3 is a proof:** the gap in the first wall lets the ship's center
through only between y = -3.4 and y = -2.6. The Extratime touches every ship
whose center is within 0.65 m of it, which covers the whole gap.

### Tried and dropped

- *F = (1.2, -6y) as a second reference answer:* it arrives after 5.08 s of 6,
  with 0.92 s left instead of 1. It still works in the game, but the Hint does
  not show it.
- *Only a short limit, with the Extratime anywhere:* stronger forces beat it.
- *Solid rock everywhere except the path:* more surfaces, more lucky bounces.

## U-Turn (id 17, level 13)

**Teaches:** a wormhole keeps the ship's speed and its direction, so the field
has to work on both sides of it. First Wormhole could be passed with a plain
swing; here the path bends before the wormhole and again after it.

**The natural solution:** two pulls toward the middle of the map, a strong one on
y and a weak one on x. The strong one swings the ship up over the left column
and down into the black hole while the weak one carries it to the right. It
comes out of the white hole moving down, and the same field turns it round under
the right column and up to the planet. F = (-0.2x, -3y).

### Rounds

Each round is one layout, checked with all seven criteria.

1. **A closed wall at x = 0, the wormhole, and one rock** (radius 1, at
   (-4.7, -1.6)) on the straight line to the black hole. The planet is open from
   all sides. 3 constant forces and 25,097 single blocks arrive, and 4 random
   answers. The closed wall makes the wormhole necessary, but not the turns: the
   ship gets past one rock on either side and falls to the planet from anywhere.
2. **A column instead of the rock,** closed down to the map edge, so that the way
   to the black hole is over the top; and a second column hanging from the top
   edge in front of the planet, so that the way to the planet is from below. No
   constant force arrives any more and 40 single blocks do. The ones looked at
   were Pulls on x only: they push the ship level against the side of a rock,
   which throws it upward by luck.
3. **The left column rearranged** so that one of its rocks is exactly at the
   ship's height, y = -3. A level push now hits it in the middle and comes
   straight back. No single block arrives. *This is the final layout.*

### Result

Start (-7, -3), planet (7.7, 2.5) with radius 1, limit 8 s, wormhole from
(-2.4, 0) to (3, 4) with radius 0.5.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-0.2x, -3y) | arrives | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the wormhole | 0 of 7,000 (476 with it); no way past it | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 10 of 12 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 5.13 s of 8.00 s | met |

**Why criterion 3 is a proof:** the wall at x = 0 reaches past both map edges and
its rocks overlap, so the flood fill finds no way across without the wormhole.
**Without a turn** means a constant force, criterion 2.

### Tried and dropped

- *Guarding the planet with a ring of rocks:* not needed. One column that hangs
  from the top edge forces the turn and leaves the right side open, so ships that
  bounce are lost instead of getting another chance.
- *A search over random layouts* was prepared for this level and stopped before
  it gave a result. A layout that a person can explain is easier to fix: each of
  the two changes above answers one thing that the round before had shown.

## Winding Road (id 18, level 20, two screens)

**Teaches:** choosing the kind of field. Both screens have a closed wall and one
Shield, which passes one rock, but the first needs a swing and the second a turn.

**The natural solutions:**

- *Section 1:* a pull toward x = 0 with a small push up, F = (-4x, 1.2). The ship
  climbs in three sweeps, like a road up a mountain: right under the lower row,
  back left above it and through the Shield, up through the wall, and right again
  to the checkpoint.
- *Section 2:* a swirl held back by a pull toward the same point,
  F = (-0.5y - 2x, 0.5x - 2y). A pull alone goes straight up through the center
  and back down. The weak swirl opens that line into a loop: up on the right,
  round at the top, down on the left.

Two facts carried the design. One Swirl always turns the same way, so it cannot
fly the S of section 1. And from rest its path grows about 2.7 times wider for
every radian it turns, so it cannot go 12 m up and come back down beside its own
path, as section 2 asks, before it leaves the map.

### Rounds

Every round is one layout, checked with all seven criteria. The two sections
took 6 + 2 = 8 rounds. Sketches in which the reference answer itself did not
arrive were corrected before the checks were run and are not counted, except the
first one.

**Section 1**

1. **Three sweeps through a wall at y = 2.5.** F = (-5x, 1.5). The ship crosses the
   wall at a flat angle in the middle of a sweep and touches several rocks at once,
   but a Shield passes only one. The reference answer did not arrive. Lesson:
   cross the wall at the end of a sweep, where the ship moves straight up.
2. **Two sweeps,** a lower row, the Shield at the left end, the wall at y = 2, the
   checkpoint at (-1, 6). F = (-4x, 1.7). 923 single blocks arrive; the ones
   printed were vertical Pulls that hit the seam between two rocks above the start.
3. **Lower row shifted** so that a rock's center is right above the start, the
   trick from U-Turn: 415. The rest are Swirls with their center at the left
   edge, which slide along the underside of both rows until they reach the Shield.
4. **Two more rocks** to stop that sliding: 312. It treated the symptom.
5. **Three sweeps again, with the wall in between the second and the third.** The wall is lowered to y = -0.9 and the checkpoint moved to
   (6, 6), so that after the wall the ship still has to cross the whole map.
   F = (-4x, 1.2). A ship that slides along the wall is pushed up and to the left,
   away from the checkpoint now: 16. The four looked at took the Shield, bounced
   back to the right and broke through the wall there.
6. **A second layer of rocks on the wall** from x = -1.25 to the right edge. A
   Shield passes one rock, so only the left end can be crossed: 0. *Final.*

**Section 2**

1. **The planet in a closed box,** the Shield above it: 49 single blocks arrive.
   The ones printed are very flat Swirls (sx below 0.3, sy from 3 to 10) that go
   up almost along x = 0 and so stay narrow enough to come back.
2. **One rock at (0, 2.3):** the ship has to be at x > 1 to get past it, so the
   path must be wide from the start: 0. *Final.*

### Result

Section 1: start (-6, -7), checkpoint (6, 6), Shield (-4.4, -2.4), limit 8 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-4x, 1.2) | arrives | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Shield | 0 of 7,000 (572 with it); no way past it | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 9 of 10 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.47 s of 8.00 s | met |

Section 2: start (0, -6), planet (-4.6, -1.2), Shield (-2.2, 4.9), limit 8 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-0.5y - 2x, 0.5x - 2y) | arrives | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Shield | 0 of 7,000 (213 with it); no way past it | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 18 of 20 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 3.34 s of 8.00 s | met |

**Why criterion 3 is a proof:** the flood fill finds no way to the target without
passing a rock, and only a Shield passes a rock.

**From one section to the next:** the new section starts at rest at its own
(0, -6), without the first section's Shield. tests/test_level18.py plays both
sections in the real game scene and checks that position and speed stay finite
and that neither section gets stuck.

### Tried and dropped

- *A Swirl with a Pull on only one axis,* or with its pulls toward other points,
  for section 2. Formulas that turned the ship all the way round existed, but only
  with numbers like a = 6, b = 1, sx = 0.3, sy = 1.5 and two more centers. Nobody
  would find them, and no Hint could explain them.
- *Walls in the strip that both screens share:* a rule of the game keeps it empty
  apart from the checkpoint, so both walls end below or above it.

## First Ramp (id 19, level 11)

From here on the notes are about three more levels, with ids 19 to 21. They were
put in between the others, so the level numbers in the headings above, written
before that, have moved up: Borrowed Time is level 10 now, U-Turn 11 and Winding
Road 15.

**Teaches:** a force that grows with the position. A *Ramp* block is
Fx or Fy = k (x - c) (or k (y - c)): zero at c, stronger the further the ship is
from it, and pushing the other way on the other side. (A *Switch*, used later,
is the same but stays zero on one side.)

**The natural solution:** F = (2, 2(x + 5.5)), a Push to the right and a Ramp on
Fy. The ship starts left of x = -5.5, so it is pushed down at first; then the
force turns round and grows as the ship goes right. The path dives 9 m, passes
under a hanging wall and climbs behind it, steeper and steeper, to a planet
that is higher than the start. The way always bends to the same side.

That height is what keeps the Pull out: a Pull that takes the ship down under the
wall swings it back to the height it started from, not higher. A constant push
cannot turn at all.

**The rival is the Swirl.** Its Fy = sy (x - a) *is* a ramp in x; only its Fx is
different. Before any layout was checked, the paths of all Ramp answers with
tidy numbers were compared with the closest Swirl paths: for nearly every way
that bends to one side there is a Swirl within 0.1 to 0.7 m of it. So no layout
can tell the two apart by the shape of the way alone, and the rocks have to do it.

### Rounds

A round is one layout, checked on the full grids. "Single" is the number of the
13,267,701 single blocks that arrive, "near" how many of the 8 neighbours of the
reference answer do. No constant force arrived in any round.

**This level used 14 layouts, two more than the limit of 12.** The first
check measured four layouts in one go (rounds 1 to 4), and rounds 13 and 14 were
run before that was counted. The layout that was kept is the tenth.

1. **A wall at x = 1.5 hanging from the top edge,** start (-8, 3), planet
   (7.9, 5.6): single 210, near 4. All of them are Swirls, and 158 never touch a rock.
2. **A rock left of the way down** at (-6.6, -2.9), because those Swirls go down
   further left than the Ramp: single 43, near 4. Every one needs a bounce now.
3. **A second rock there,** (-3.8, -6.3): single 47, near 2. It gives the Swirls
   one more thing to bounce off, and it is in the way of the neighbours.
4. **A rock right of the way up,** (6.1, -2.0), as well: single 50, near 1. Dropped
   with the one before.
5. **A hook of two rocks at the foot of the wall,** (0, -4.3) and (-1.5, -4.3),
   with the rock of round 2: single 73, near 4. The hook turns ships round.
6. **Only one rock right of the way up,** (4.1, -5.2): single 388, near 3. So the rock
   of round 2 is the one that counts.
7. **Round 2 with the wall leaning to the right,** 0.4 m per rock, along the ship's way up:
   single 21, near 4. A Swirl that comes up too early hits the wall.
8. **Everything 0.3 m lower:** single 3, near 4. Most of the Swirls dive deeper
   than the Ramp, and now the bottom edge takes them.
9. **The left rock further down the way,** (-6.0, -4.2): single 3, near 4.
10. **A smaller left rock** (radius 0.5) with the same edge towards the way,
    (-5.7, -4.0): single 2, near 4. *Final.*
11. **Another 0.2 m lower:** single 7, near 3. Too low: the neighbours leave the map too.
12. **A bigger left rock** (radius 1.2) with the same edge, (-6.3, -4.4): single 6, near 4.
13. **The planet 0.8 m to the left** on top of that, as the Swirls that were left
    pass to its right: single 2, near 3.
14. **The wall and the planet 0.3 m up and 0.1 m left:** single 27, near 5. The same
    trade as in round 8, the other way.

### Result

Start (-8, 2.7), planet (7.9, 5.3), limit 9 s; a wall of nine rocks from
(1.5, -4.6) to (4.7, 7.4) and one rock at (-5.7, -4.0).

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (2, 2(x + 5.5)) | arrives, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | two blocks without a Ramp | 2 of 20,000 (at most 5) | met |
| 4 | single blocks | 2 of 13,267,701 | **not met** |
| 5 | neighbours | 4 of 8 | met, just |
| 6 | random answers | 0 of 2,000 (6 of 199,998) | met |
| 7 | time | 3.94 s of 9.00 s | met |

**Criterion 4 is missed by two Swirls,** (-1.25(y - 3.2), 6.65(x + 6.8)) with one
bounce and (-0.25(y - 9.6), 2.05(x + 4.8)) with two. They are not lucky
chains of bounces: both use the same growing Fy as the Ramp, touch a rock lightly
and go on. A player who finds one has found the idea of the level with another
block.

**Criterion 3 without a key element.** There is no pickup or wormhole to take away,
so the question is whether two blocks can do it without a Ramp. They can, but
hardly: 2 of 20,000 random answers, and 220 of 4 million (105 of them without a
bounce). On a coarse grid (Push every 2 units, Pull and Swirl every unit or two):

| Blocks | Arrive | Example |
|---|---|---|
| Push and Pull on x | 7 of 307,461 | (-6x, 8), 4 bounces |
| Push and Pull on y | 2 of 307,461 | (10, -8 + 5(5 + x - y)), 2 bounces |
| Push and Swirl | 6 of 3,543,122 | (8 - 0.5(y - 4), -4 + 10(x + 6)), no bounce |

The Pull on y leans: in 5 (5 + x - y) the 5x is a ramp in all but name. The
Swirl with a Push is the Ramp again, with its strong side on Fy. Apart from the
Pulls on x, which live on their bounces, nothing arrives without an Fy that grows
with x.

### Tried and dropped

- *A way that bends to one side without climbing above the start:* a Pull passes
  it, so the Ramp would not be needed.
- *An S-shaped way,* which no Swirl can fly: a Ramp with a Push cannot fly it either
  with two or three tidy blocks, and it is what the next levels ask for.

## Back Door (id 20, level 27, two screens)

**Teaches:** using a pickup as part of the way instead of as a bonus. Each screen
has a target that rocks close off completely. On the first one a Shockwave makes
a door, on the second an Unbound lets the ship come in from behind, from outside
the map.

### Section 1: rounds

The natural solution is two Pulls, F = (-0.5x, -4.5y), around the middle of the
map. The quick one swings the ship from 3 m below the line y = 0 to 3 m above it and
back: over a column, down through the Shockwave and up again. The slow one
carries it to the right, so the second way up ends in the corner that the blast
has just opened.

"Single" is the number of the 13,267,701 single blocks that arrive, "near" the
neighbours of the reference answer that do, of 12. No constant force arrived in
any round.

1. **A closed corner, the Shockwave below it, a column in front of the ship:** single 1,
   near 11. The one is a Swirl, (-4.25(y - 10), 6.65(x + 5.2)), that crosses the
   upper half, bounces 5 times and drops onto the Shockwave from above.
2. **A second column hanging from the top edge at x = 1** to close the upper half:
   single 3, near 11. These bounce 5, 9 and 11 times. The new column did not close
   the way so much as give ships one more wall to bounce off.
3. **That column taken away, a roof of two rocks over the Shockwave instead,**
   (3.85, 0) and (2.3, 0): single 0, near 11. The Shockwave can only be reached
   from below or from the left now, as the reference answer does. The blast takes
   the roof away together with the corner's floor. *Final.*

### Section 1: result

Start (-8, -3), checkpoint (7.5, 2.2), Shockwave (4.6, -2.8), limit 8 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-0.5x, -4.5y) | arrives, no bounce, 4 rocks blasted | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Shockwave | 0 of 7,000 (479 with it); no way past the rocks | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 11 of 12 | met |
| 6 | random answers | 0 of 2,000 (10 of 199,998) | met |
| 7 | time | 3.87 s of 8.00 s | met |

**Why criterion 3 is a proof:** the flood fill finds no way to the checkpoint past
the rocks, and only the Shockwave removes a rock. No straight flight reaches the
Shockwave either: the column in front of the ship is in the way of all of them.

### Section 2: rounds

The natural solution is a Swirl held back by two Pulls around the same point,
F = (-(y + 2) - 2(x - 3), (x - 3) - 3(y + 2)). It is the recipe of Winding Road's second
screen, but there the center is the middle of the map and the swirl is a nudge.
Here the center (3, -2) has to be chosen, the swirl is as strong as it takes to open
the path into a wide loop, and half of that loop lies outside the map.

The way was found before the rocks. All 3-block fields of this kind with whole
numbers were flown with the Unbound already on, and kept if the ship stayed in
the lower half until it left the map, came back over the top edge and never got
further out than 17 m. 64 of 777,924 did. The gentlest of them with small
numbers is the reference answer; it reaches x = 16.9 and y = 8.5.

1. **A row of rocks at y = 0 from edge to edge, a column right of the planet, one rock
   on the straight way to the Unbound:** single 0, near 18 of 20, random 8 of
   199,998, constants 0. *Final.*

One round was enough because the two parts exclude a single Swirl by its shape. A
Swirl's path from rest gets wider all the time: when it has turned far enough to
come down again, it is almost five times further to the left than it ever was to
the right. The row sends the ship out on the right, the column makes it come in
from above, and a Swirl cannot do both inside the map's width.

### Section 2: result

Start (-9, -6.5), planet (-4.5, 4.2), Unbound (8.5, -3.2), limit 8 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-(y + 2) + 2(3 - x), x - 3 + 3(-2 - y)) | arrives, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Unbound | 0 of 7,000 (106 with it); no way past the rocks | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 18 of 20 | met |
| 6 | random answers | 0 of 2,000 (8 of 199,998) | met |
| 7 | time | 3.24 s of 8.00 s | met |

**Why criterion 3 is a proof:** the row runs past both edges, so there is no way to
the upper half inside the map, and without the Unbound leaving the map is the end.

**From one section to the next:** the camera pans by (16.5, 8.7), so the two screens
share only the corner right of and above the checkpoint. That is why section 2
starts as far down and left as it does, and why its props keep away from its own
lower left corner.

### Tried and dropped

- *A planet that a C-shaped turn reaches,* coming back in through the right edge. A
  single Swirl with sx much larger than sy flies that way, so there would have
  been nothing to add to it.
- *A Swirl with a Pull on one axis only:* with the Pull on x the ship never comes down
  again, with the Pull on y only 4 of 747,054 answers on the grid came in from
  above, all with the same shape and forces up to 5 per meter.
- *The Unbound in the lower left corner,* close to the ship: the screens share that
  corner during the pan, so nothing may stand there.

## Grand Tour (id 21, level 29, three screens)

**Teaches:** choosing the right tool. Each screen asks for another one of the newer
blocks: a force that grows along the way (Ramp), a force that comes on after a
line (Switch), two blocks multiplied (Pull times Ramp). None of the three answers
passes one of the other screens.

### Section 1: rounds

The natural solution is a Push that two Ramps turn, F = (10 + 2y, 3(x + 4.5)). Left
of x = -4.5 it points down and right, right of it up and right, so the ship
dives under a hanging wall and climbs behind it. With one Ramp, as in First Ramp,
a Swirl is never further than about 0.15 m from the path (that level's notes say
how it got around that). With a Ramp on each axis it can be more than 1 m away:
the path has two nearly straight arms, where a Swirl draws a round bow.

"Single" is the number of the 13,267,701 single blocks that arrive, "near" the
neighbours of the reference answer that do, of 11 or 12, "random" is out of 199,998.

1. **A wall hanging at x = 0, a column right of it,** F = (8 + 2y, x + 4) from (-8, -1):
   single 23,986, near 7, random 188, constants 2.
2. **A bank of three rocks under the way down, no column:** single 257, near 0. The
   bank works, but this path turns so sharply that no neighbour gets through.
3. **A gentler V,** F = (8 + 2y, 3(x + 4.5)) from (-8, 1) to (6.9, 5.2): single 70,
   near 12, random 13. At least 14 of the 70 pass under the bank.
4. **One more rock, down to the bottom edge:** single 59, near 12. Nothing passes
   under the bank now. What is left hits the wall and is led through the gap by
   the bank, which is as good a mirror as the wall.
5. **A rock left of the wall's foot,** (-1.5, -3): single 96, near 12. One more mirror.
6. **No bank, everything 1 m lower,** F = (10 + 2y, 3(x + 4.5)), so that the bottom edge
   does the bank's work: single 979, near 11 of 11. An edge does not throw a ship
   back. 904 of the 979 pass one spot right below the start.
7. **The bank again, the wall three rocks shorter:** single 23,434, constants 1. The
   long wall is what makes the dive necessary.
8. **A small rock on that spot,** (-7.5, -2): single 255, near 11.
9. **A rock right of the wall's foot,** (1.5, -4.5): single 65, near 11. The Swirls turn up
   right behind the wall, the answer swings out further.
10. **The rock under the start full size at** (-7, -3): single 21, near 11. It throws ships to
    the left now.
11. **A rock left of the wall's foot,** (-1.1, -4.3): single 29, near 11. Round 5 again.
12. **The start 0.1 m to the left, the wall's foot 0.5 m lower, the checkpoint at
    (5.7, 4.7):** single 0, near 7, random 1. The 21 of round 10 came up to the right of
    the answer, at y = 0 by 0.5 m on average, 16 of them after passing half a meter
    or less above the bottom edge. A deeper path takes that half meter away,
    a checkpoint further left does the rest. *Final.*

Round 12 was the last one allowed and changes three things at once. Rounds before
it changed one each, apart from rounds 3 and 6, which moved the whole path.

### Section 1: result

Start (-8.1, 0), checkpoint (5.7, 4.7), limit 8 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (10 + 2y, 3(x + 4.5)) | arrives, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | two blocks without a Ramp | 1 of 20,000 | met (5 allowed) |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 7 of 11 | met |
| 6 | random answers | 0 of 2,000 (1 of 199,998) | met |
| 7 | time | 2.73 s of 8.00 s | met |

The answer without a Ramp is F = (8.7, -9.5 + 8.7((x + 4) + |x + 4|)), a Push plus a
Switch. It makes the same two arms with a kink between them.

### Section 2: rounds

The natural solution is a Push with two Switches, F = (1, (x + 5) + |x + 5| - 4(x + |x|)).
Up to x = -5 there is nothing but the small push, which carries the ship flat
along the bottom edge and under the first wall. Then a lift comes on, and from
x = 0 on a stronger pull down bends the climb into an arch over the second wall.

The numbers were chosen before the rocks: 2,520 answers of this shape were flown
over an empty screen. Three of them (one path at three speeds) rise furthest
above the straight line from start to end with all of their neighbours still
close to them; the one with the smallest numbers was taken.

"Near" is out of 12, "no Switch" the number of 20,000 answers of two blocks without
a Switch that arrive.

1. **A wall hanging at x = -2.5, a wall standing at x = 4.5, the checkpoint at (8.2, 1.6):**
   single 60, near 11, random 5, no Switch 3. The 60 bounce at least twice: zigzag
   between the walls, then over the second one almost flat.
2. **The checkpoint 2.6 m lower,** (8.6, -1): single 1, near 10, random 3, no Switch 3. The
   arch comes down steeply, the flat lines fly past above it. The one left
   bounces 5 times.
3. **The second wall's rocks moved** so that the one in front of the ship throws it down:
   single 19, near 10, no Switch 4. Taken back.
4. **The checkpoint 0.4 m higher,** (8.6, -0.6), out of the way of that one: single 3, near
   11, no Switch 3. Taken back.
5. **A rock behind the top of the second wall,** (6, 2.6): single 0, near 10, random 2, no
   Switch 2. It is the place that the one of round 2 needed; the answer stays
   0.8 m away from it. *Final.*

### Section 2: result

Start (-8, -6.5), checkpoint (8.6, -1), limit 8 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (1, (x + 5) + abs(x + 5) - 4(x + abs(x))) | arrives, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | two blocks without a Switch | 2 of 20,000 | met (5 allowed) |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 10 of 12 | met |
| 6 | random answers | 0 of 2,000 (2 of 199,998) | met |
| 7 | time | 5.80 s of 8.00 s | met |

The two without a Switch are F = (1.9 - 9.5(x - 0.3), 10), which bounces 3 times, and
F = (-1.8(x - 9.5), -3.55(y + 6)), which bounces twice.

**From one section to the next:** the camera pans by (13.7, 11.2), so the screens share
x >= 3.7, y >= 3.7 of section 1, the corner with the checkpoint.

### Section 3: rounds

The natural solution is F = (2, -0.5y(x + 9)), a Push plus a Pull toward y = 0 that is
multiplied by a Ramp in x. The Pull gets harder along the way: 1.3 per meter at
x = -6.4, 6 per meter at x = 3. The wall goes from edge to edge, so the wormhole
is the only way. On the left the ship swings up gently and meets the hole while
it still rises. Behind the exit the same speed has to be turned down within 2 m.

A Push plus a plain Pull on y, the obvious simpler try, is called "Push + Pull" here:
how many of 223,300 such answers on a grid arrive. Near is 14 of 14 in every round.

1. **The wall, the hole at (-2.2, 2.3), the exit at (2, 5), two rocks under it:** single
   1,290, random 40, Push + Pull 1,045. The place of the exit was chosen from
   three by looking where single blocks go behind it.
2. **The rocks under the exit at (1.8, 3.2) and (3, 4):** single 1,058, Push + Pull 1,077.
3. **Only the right one of them:** single 6,752, Push + Pull 1,425.
4. **At (1.5, 3.2) and (2.9, 3.9):** single 980, Push + Pull 1,129. Rounds 2 to 4 ran
   in one go, only with these two counts. Round 2 was taken on.
5. **A small rock in the gap between them and the wall:** single 1,011, random 36,
   Push + Pull 1,051.
6. **A rock over the first swing,** (-6, 0.5): single 479, random 20, Push + Pull 571.
7. **A rock under the entrance,** (-2, 0.5): single 513, random 12, Push + Pull 513.
8. **A rock over the entrance,** (-3.1, 3.5): single 269, random 9, Push + Pull 290. The
   answer enters at 49 degrees upward. Of the 479 of round 6 only 13 entered at
   0 to 90 degrees, so the hole is open on that side only.
9. **A small rock over the exit,** (3, 6.5): single 276, random 29, Push + Pull 293. Rocks
   round the exit throw as many ships back on the way as they stop.
10. **A new right half:** the exit at (3, 6.2), a shelf of two rocks under it and nothing
    else, the planet at (8.7, -3.9): single 123, random 10, Push + Pull 145. Ships
    that are too fast or too steep now leave the map instead of bouncing.
11. **A closed roof over the first swing** up to the wall, three more rocks: single 28,
    random 8, Push + Pull 90.
12. **The exit and its shelf 0.8 m higher,** right under the top edge: single 12,
    random 5, Push + Pull 57. *Final,* because it is the last round allowed.

### Section 3: result

Start (-8.6, -6), planet (8.7, -3.9), wormhole (-2.2, 2.3) to (3, 7), limit 8 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (2, -0.5y * (x + 9)) | arrives, no bounce, one jump | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the wormhole | 0 of 7,000 (188 with it); no way past the rocks | met |
| 4 | single blocks | 12 of 13,267,701 | **not met** |
| 5 | neighbours | 14 of 14 | met |
| 6 | random answers | 0 of 2,000 (5 of 199,998) | met |
| 7 | time | 3.32 s of 8.00 s | met |

**Why criterion 3 is a proof:** the rocks of the wall overlap from edge to edge and
the flood fill finds no way past them. Without the wormhole nothing gets across.

**How far criterion 4 is missed:** it allows five single blocks with 10 bounces or more
each. There are twelve, all Swirls. Six have 10 to 24 bounces, six have fewer:

| Bounces | Swirl |
|---|---|
| 6 | (-5.65(y + 0.8), 0.45(x - 0.8)) |
| 6 | (-9.05(y + 0.4), 0.85(x - 0.4)) |
| 6 | (0.85(y + 9.2), -4.65(x + 6.8)) |
| 7 | (-9.05y, 0.05(x + 8.4)) |
| 9 | (1.25(y + 9.2), -6.85(x + 6.8)) |
| 9 | (-7.45(y + 0.8), 0.05(x + 5.6)) |

All of them rattle about between the roof, the rock under the entrance and the wall
until one bounce happens to point into the hole. A next round would have made the
roof one rock longer at its lower end, (-6.2, -1.2). Flown only against the 28 of
round 11, that rock together with round 12's change left 2.

**Round 13, an extra one past the limit of 12,** was run later with the user's
consent, the only time this was done. It changed one thing: that rock, at
(-6.2, -1.2) with radius 0.8. The gap between it and the next rock of the roof is
0.11 m, too narrow for the ship. Measured on the full grids:

| | Criterion | Round 12 | Round 13 |
|---|---|---|---|
| 1 | reference answer | arrives, no bounce | the same, 0.21 m clear of the new rock |
| 2 | constant forces | 0 of 1,681 | 0 of 1,681 |
| 3 | without the wormhole | 0 of 7,000 (188 with it) | 0 of 7,000 (167 with it); no way past the rocks |
| 4 | single blocks | 12, six with fewer than 10 bounces | **11, five with fewer than 10 bounces: not met** |
| 5 | neighbours | 14 of 14 | 14 of 14 |
| 6 | random answers | 0 of 2,000 (5 of 199,998) | 0 of 2,000 (3 of 199,998) |
| 7 | time | 3.32 s | 3.32 s |

The rock stops three of the twelve Swirls and lets two new ones in,
(-5.05(y + 1.6), 0.45(x + 10)) with 20 bounces and (-5.25y, 0.25(x - 6.8)) with 6: it
is one more thing to bounce off. The guess of 2 was wrong because it was flown
only against Swirls that were known from round 11, and those that round 12 had
let in since were not among them.

So the rock was not kept, and the level stays as round 12 left it. This is the
final version: one rock more does not bring the number from twelve to five, and
every Swirl that is left needs at least 6 bounces, so nobody finds one by thinking.

**What else passes:** a Push plus a plain Pull never does without a bounce, nor does it
with a Ramp added instead of multiplied (29 of 79,380, all bounce). A Push, a Pull
and a Switch can, on 20 of 40,824 tries, F = (4, 1 - y - 5((x + 2) + |x + 2|)) for one: a
Switch turns the pull down on where the Ramp turns it up. So the operator is the
natural way through this screen, not the only one.

**From one section to the next:** the camera pans by (17.2, 5), so the screens share
x >= 7.2, y >= -2.5 of section 2, with nothing but the checkpoint in it.

### Tried and dropped

- *One Ramp in section 1,* as in First Ramp: a Swirl is always right next to the path.
- *A wall without a foot in section 1:* the ships that drop round its end turn up at once.
- *An exit in the lower half in section 3:* more than ten times as many Swirls find the planet
  from there, because the hard Pull throws everything across y = 0 again.

## First Switch (id 22, level 22)

From here on the notes are about the three levels that made the campaign 24 long, with
ids 22 to 24. They were put in between the others too. All headings on this page,
the older ones included, now give the numbers of the campaign of 24 levels; where the
older text names another number, it is the one from the time of writing.

**Teaches:** a force that comes on only after a line. First Ramp has shown a force
that grows along the way, but it acts from the start. Here the pull down must not
be there at all until the ship is over the wall.

**The natural solution:** push up and to the right, straight over the wall, then let
a force down come on at the wall and bring the ship to the planet behind it.
F = (2, 2 - 4(x + |x|)), a Push and one Switch. The Switch's line x = 0 is where the
wall stands, and c = 0 is where its slider starts, so the first step is free.

### Rounds

The path was chosen first, on an empty map: some thousand paths drawn at random and
then 24 with whole or half numbers were compared by how far the nearest single Push,
Pull or Swirl stays from them. Then 12 rounds, one change each. "Single" is criterion 4, "random" criterion 6 of 2,000,
"no Switch" the number of 20,000 answers of two blocks without a Switch that arrive.
Every constant failed and all 8 neighbours arrived in every round.

| Round | Change | Single | Random | No Switch |
|---|---|---|---|---|
| 1 | Only the wall at x = 0, 2 m to each side open; start (-8, -5) | 5,119 | 1 | 13 |
| 2 | A rock over the start, (-7.2, -2), against steep climbs | 1,736 | 1 | 6 |
| 3 | A rock inside the bend, (6.2, -1.2), against coming down too early | 271 | 1 | 4 |
| 4 | Another rock over the start, (-8.2, -3.2) | 2,676 | 2 | 21 |
| 5 | That rock moved to (-7.7, -2.8) | 377 | 1 | 10 |
| 6 | The start moved to (-9, -6), so the line is as long as it can be | 227 | 0 | 3 |
| 7 | A rock to the left over the start, (-9.2, -1.8) | 3,076 | 1 | 26 |
| 8 | That rock moved to (-8.9, -1.8) | 219 | 0 | 6 |
| 9 | A rock to the right of the start, (-6.6, -5.8) | 63 | 0 | 6 |
| 10 | A rock on the wall's top, (1.2, 2) | 22 | 0 | 3 |
| 11 | A second rock inside the bend, (4.6, 2.8) | 59 | 0 | 4 |
| 12 | A second wall under (6.2, -1.2), down to the bottom edge | **5** | 0 | 4 |

**Rounds 4 and 7, two steps back with one reason.** A rock over the start should
throw steep ships back to the left, off the map. When its center is a little to the
*left* of the ship, the ship hits its right half and is thrown to the right instead,
straight onto the diagonal that the answer flies. 2,559 of the 2,676 of round 4 and
2,430 of the 3,076 of round 7 came off that one rock. Moving its center a little to
the right of the ship turned the mirror round, both times.

**Round 11, a step back, and what it showed.** 18 of the 22 Swirls of round 10
passed (4.6, 2.8), so a rock there looked right. It stopped them and let in new
ones. Reading their paths showed that 54 of the 59 did not come over the top like
the answer at all: they fell into the pit right behind the wall and slipped under the
rock at (6.2, -1.2). Round 12 closed the pit.

### Result

Start (-9, -6), planet (8.4, -4) with radius 1, limit 9 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (2, 2 - 4(x + abs(x))) | arrives, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | two blocks without a Switch | 4 of 20,000 | met (5 allowed) |
| 4 | single blocks | 5 of 13,267,701 | **not met** |
| 5 | neighbours | 8 of 8 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.18 s of 9.00 s | met |

**How far criterion 4 is missed:** it allows up to five single blocks if each bounces
10 times or more. There are exactly five, but they bounce less:

| Bounces | Swirl, clockwise |
|---|---|
| 3 | (0.65(y + 7.6), -8.85(x + 4.4)) |
| 5 | (1.45(y + 6), -5.65(x + 4.4)) |
| 6 | (1.25(y + 6.8), -7.85(x + 3.2)) |
| 8 | (2.65(y + 6.4), -7.25(x + 5.6)) |
| 8 | (3.05(y + 6.4), -9.45(x + 4.8)) |

Round 12 was the last one allowed, so the level stays like this. Nobody finds one of
those by thinking: none of the 13 million flies there without a bounce.

**The four without a Switch:** F = (2.4(4.5 - 2.6y - x), 5.8(-7.3 - 1.75x - y)) arrives
without a bounce, two slanted Pulls at full strength. The other three bounce 1, 6 and
14 times.

### Tried and dropped

Only on an empty map, before the first round:

- *A Switch in x that turns the ship round,* F = (3 - 3(x - 2) - 3|x - 2|, 0.5): a there and
  back path is nice to watch, but a Swirl stays within 1.1 m of it all the way.
- *A Pull plus a Switch:* three things to set at once, too much for the first Switch.
- *The Switch's line away from 0:* the paths were no better, and x = 0 needs no number.

## Breakthrough (id 23, level 17, two screens)

**Teaches:** what First Ramp and First Wormhole showed, now together: a force that
grows with the place turns round when a wormhole changes the place. Then a Shield
that has to be saved for the one thin spot of a box.

### Section 1: rounds

The natural solution is F = (y + 3, 1.5(x + 1)), two Ramps. The wall stands at x = -1, on the
line of the Ramp in x. Left of it the Ramp pushes the ship down, so it dives into the
black hole. The exit lies right of the wall. There the same Ramp pushes up: the
ship dives on under the roof, is turned round, and climbs to the checkpoint.

**The path came first.** The plan was a Push and one Ramp. 2,600 paths drawn at random
with a wormhole in them were compared on an empty map by how far the nearest single
block stays from them all the way. On a rough grid the best looked 3.5 m
away. On a finer one a Swirl with its middle at the edge of its sliders copied every one of
them within 0.3 m: far from its middle a Swirl's other force hardly changes, so it is
a Push. Two Ramps that grow the same way are something a Swirl cannot be, since its
two forces always have opposite signs. Their best paths stay about 2 m away from
every single block. Of those this one was taken: whole and half numbers, and the dive
shows why the force turns round.

"Near" is out of 8. No round had an answer that got home without the wormhole.

| Round | Change | Single | No bounce | Near | Constants | Random |
|---|---|---|---|---|---|---|
| 1 | The wall, the hole at (-4.1, -3.1), the exit at (2.5, -2), one rock over it, the checkpoint at (6.9, 5.2) | 29,877 | 5,700 | 8 | 3 | 2 |
| 2 | The rock becomes a roof of four that reaches down to the right | 1,812 | 96 | 8 | 0 | 0 |
| 3 | The roof one rock longer, (4.3, -2.7) | 164 | 0 | 8 | 0 | 0 |
| 4 | A rock under the checkpoint, (7.5, 0.5) | 256 | 0 | 8 | 0 | 0 |
| 5 | That rock moved to (7.2, -0.4) | 247 | 0 | 7 | 0 | 0 |
| 6 | That rock taken out, the checkpoint 0.7 m to the left, (6.2, 5.2) | 26 | 0 | 8 | 0 | 0 |
| 7 | The wall 0.25 m higher, so a rock's middle is as high as the start | 8 | 0 | 8 | 0 | 1 |
| 8 | A rock below the exit, (1.2, -3.6) | 1 | 0 | 8 | 0 | 0 |
| 9 | The checkpoint 0.1 m further to the left, (6.1, 5.2) | **0** | 0 | 7 | 0 | 0 |

**Why a rock in the way made it worse (rounds 4 and 5):** nearly all of the Swirls of
round 3 flew past the place, but what it threw back met the roof's end 2 m away
and got home in two or three more bounces. Moving the checkpoint (round 6) did what
the rock could not: the answer climbs straight up first, the Swirls rise
slantwise, so at the height of the checkpoint they are further to the right.

**Round 7** came from reading the paths: 13 of the 26 were Pulls toward the right.
They flew level into the wall, hit a rock just above its middle and were thrown up.
Now they come straight back and never leave the line y = 1.

### Section 1: result

Start (-6, 1), checkpoint (6.1, 5.2), wormhole (-4.1, -3.1) to (2.5, -2), limit 8 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (y + 3, 1.5(x + 1)) | arrives, no bounce, one jump | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the wormhole | 0 of 7,000 (533 with it); no way past the wall | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 7 of 8 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 3.31 s of 8.00 s | met |

### Section 2: rounds

The natural solution is F = (2, -4y), the Push and the Pull of First Pull. The ship swings
over the first wall, comes down to the Shield, and on the next swing goes up through
the corner of the box. The box is two rocks thick but for that corner, and a Shield
passes one rock. It lasts 3 s; the ship gets to the corner 0.8 s after the Shield.

The path was picked on an empty map again, this time with the finer grid from the
start: of 900 random ones with a Push and a Pull it stays further from every single
block than any other with whole numbers, 2.6 m. One and a half swings are too many
turns for one Swirl.

| Round | Change | Single | Near | Random |
|---|---|---|---|---|
| 1 | The wall at x = -4, the Shield at (0.8, -4), the box | 188 | 8 of 10 | 0 |
| 2 | The wall one rock higher and to the left, (-4.8, -0.8) | 32 | 8 of 10 | 0 |
| 3 | A rock over the start, (-6.3, 0.4) | **0** | 8 of 10 | 0 |

All of the 188 bounce at least twice: they come low over the wall or are thrown to
the Shield from below. Both rocks take places that the answer passes far above.

### Section 2: result

Start (-9, -4), planet (8.5, 2.2), limit 8 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (2, -4y) | arrives, no bounce, Shield used | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Shield | 0 of 7,000 (476 with it); no way into the box | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 8 of 10 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.09 s of 8.00 s | met |

**The Shield is not on a straight way:** it lies as low as the start, right behind the
first wall, so a ship that flies straight to it is thrown straight back.

**More than one answer works:** of 960 pairs of a Push to the right and a level Pull with
half and whole numbers 20 arrive, F = (1, -2y) and F = (3, -6y) for two of them.

**From one section to the next:** the camera pans by (15.1, 9.2), so the screens share
x >= 5.1, y >= 1.7 of section 1, the corner with the checkpoint. Section 2 starts at the
bottom left because of that: with a start further up the two screens would share a
strip as high as the map, and no rock could stand near the checkpoint.

### Tried and dropped

Only on an empty map, before the first rounds:

- *A Push and one Ramp in section 1:* one Swirl copies it, see above.
- *The swing of section 2 upside down,* from (-9, 4): the same path, but a worse overlap
  with section 1.

## Rush Hour (id 24, level 26, three screens)

**Teaches:** planning a whole flight against the clock. Borrowed Time asked for one
Extratime; here every screen does, and each one wants another kind of field.

**How the Extratime is made a must,** the same way on all three screens, with what
Borrowed Time had shown: a stronger field flies the same path faster, so a short
limit alone is beaten by pushing harder. So the limit is shorter than the time the
answer's path takes when its strongest slider is at its end, *and* the Extratime fills
the only gap of a wall, so nobody gets home without touching it. The limits are 2.3
to 2.8 s instead of the usual 8 to 10 s for that reason only; the bonus of 3 s
leaves more than a second to spare.

The Extratime closes no way, it is the clock that needs it. So criterion 3 is
measured harder here: without the Extratime the whole grid of single blocks is
flown and 20,000 random answers of two blocks (`--timed`).

**The paths** were chosen on an empty map like those of Breakthrough, 2,800 random ones
of four kinds of field, by how far the nearest single block stays away.

### Section 1: rounds

The natural solution is F = (1.5(-(x + 5) + |x + 5|), 5(-2 - y)), a Switch and a Pull. The Switch
pushes to the right only while the ship is left of x = -5: one kick, then it coasts. The
Pull toward y = -2 swings it under the first wall and over the column behind it.

1. **The whole layout as it is now:** a wall that is open only at the bottom edge, the
   Extratime in that gap, a rock in the straight way to it, a column that is open only
   above: single 0, near 8 of 10, random 0.
2. **The checkpoint 0.1 m further to the right,** (8.8, -2.2), after section 2 was done:
   its first wall just touched the strip that both screens show during the pan. The same
   numbers again. *Final.*

One round was enough for the criteria. Three things learned on other screens went into this first layout:
the lower gap is at the edge of the map, so whatever comes in at a wrong angle
is lost; the path has three turns, more than a Swirl can fly; and it stays 3.3 m away from
every single block on the empty map.

### Section 1: result

Start (-8, 3), checkpoint (8.8, -2.2), limit 2.4 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (1.5(-(x + 5) + abs(x + 5)), 5(-2 - y)) | arrives, no bounce, Extratime taken | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Extratime | 0 of 13,267,701 single blocks, 0 of 20,000 of two blocks; no way past it | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 8 of 10 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 3.44 s of 5.40 s | met |

With every force doubled, the most the sliders allow, the same path takes 2.43 s.

### Section 2: rounds

The natural solution is F = (1.5, 4(-3 - 0.5x - y)), a Push and a Pull. The Pull's line slopes down
to the right, so each swing ends lower than the one before: over the first wall, down
through the shaft, far down, and up again to the checkpoint.

| Round | Change | Single | 10 bounces or more | Without Extratime | Near |
|---|---|---|---|---|---|
| 1 | The wall, a shaft behind it with the Extratime in its floor; limit 3 s | 288 | 134 | 175 | 10 of 10 |
| 2 | The right side of the shaft goes on below the gap, three rocks down to y = -5.9 | 3 | 2 | 0 | 10 of 10 |
| 3 | Limit 2.8 s | 2 | 1 | 0 | 10 of 10 |
| 4 | A rock behind the dive, (3.4, -5.4) | **0** | 0 | 0 | 9 of 10 |

"Without Extratime" counts single blocks on the whole grid. Constants and random answers
stayed at 0 all the time.

**Round 1 to 2:** every Swirl that arrived left the gap sideways and flew almost level to
the checkpoint. The answer falls 5 m further before it turns. Making that fall a must took
out 285 of 288 in one go.

**Round 3** repaired a slip: at full slider strength the answer's path takes 2.98 s, not
quite the 3 s of the limit. One of 7,000 answers like the reference one got home
without the Extratime that way.

### Section 2: result

Start (-9, -3), checkpoint (8.6, -2.7), limit 2.8 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (1.5, 4(-3 - 0.5x - y)) | arrives, no bounce, Extratime taken | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Extratime | 0 of 13,267,701 single blocks, 0 of 20,000 of two blocks; no way past it | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 9 of 10 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.72 s of 5.80 s | met |

### Section 3: rounds

The natural solution is F = (-1.5(y - 2), 1.5(x - 1) + 5(2 - y)). The Swirl around (1, 2) carries the
ship in an arch from the bottom left over the wall; the Pull toward y = 2 keeps it from
being flung off the map. It drops nearly straight down through the gap in the
floor, is turned round and comes to the planet from below.

1. **The whole layout as it is now:** a wall that is open only above, a floor from the
   wall to the right edge, the Extratime in the gap of that floor, two rocks hanging
   from the floor between the gap and the planet: single 0, near 12 of 14, random 0.
   *Final.*

On the empty map none of the single blocks flown stayed within 4 m of this path to its
end, the only one of 2,800 paths of which that can be said with a fine grid. The two
hanging rocks were in the first layout because of section 2: what leaves a gap
slantwise must not see the planet.

### Section 3: result

Start (-9, -6.5), planet (6, 0.3), limit 2.3 s.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-1.5(y - 2), 1.5(x - 1) + 5(2 - y)) | arrives, no bounce, Extratime taken | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Extratime | 0 of 13,267,701 single blocks, 0 of 20,000 of two blocks; no way past it | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 12 of 14 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 3.30 s of 5.30 s | met |

At full slider strength the same path takes 2.33 s.

**From one section to the next:** the camera pans by (17.8, 0.8) and by (17.6, 3.8), so
the screens share only a strip of 2.2 and of 2.4 m at the side.

### Tried and dropped

Only on an empty map, before the first rounds:

- *A Switch that pushes only above y = 0:* a fine wave, but the straight way to the only
  good place for an Extratime is nearly the path itself, so no rock can block it.
- *Two screens that go up or back to the left:* the strip shared during the pan would have
  held the places of the walls.

## Random Drift (ids 999 Easy, 998 Hard)

The Random Drift cards are generated, so they have no single reference answer
and no fixed layout. They are measured with the same tool as the campaign
levels: `python tools/check_level_design.py --level 999 --quick --seed 3`
(criteria 1, 5 and 7 need a hint answer and are skipped on a generated level;
2, 3, 4 and 6 still run).

Each theme was measured alone, one screen per level, four seeds per theme,
counting how many answers arrive among the full constant-push grid (1,681 per
screen), 1,500 uniformly random single blocks and 1,500 uniformly random one or
two blocks per screen (6,724 constant pushes and 6,000 answers of each random
kind per theme; every arrival re-flown by the game's own Flight).
`tools/measure_random_level.py --level <card>
--template K --seeds 4 --single 1500 --random 1500` reproduces one row (it
prints the theme's name; after the split, on 999 K = 0/1/2/3 is theme
I/II/V/VII and on 998 K = 0/1/2/3 is theme IV/III/VI/VIII). Arrival rates:

| Theme | constant pushes | random single | random 1-2 blocks |
|---|---|---|---|
| Random Drift I (open corridor) | 3.29 % | 2.47 % | 3.12 % |
| Random Drift II (dense corridor) | 2.57 % | 0.88 % | 1.72 % |
| Random Drift III (wormhole gates) | 0.94 % | 0.93 % | 1.32 % |
| Random Drift IV (maze) | 0.37 % | 0.62 % | 0.70 % |
| Random Drift V (extreme time) | 0.00 % | 0.23 % | 0.30 % |
| Random Drift VI (switchback) | 0.12 % | 0.17 % | 0.35 % |
| Random Drift VII (ring) | 2.04 % | 4.02 % | 3.85 % |
| Random Drift VIII (blast door) | 0.85 % | 0.33 % | 0.43 % |

The 95 % Wilson intervals of the three new rows (constant pushes / random
single / random 1-2 blocks) are: switchback 0.06-0.23 / 0.09-0.31 / 0.23-0.53
%, ring 1.73-2.40 / 3.55-4.54 / 3.39-4.37 %, blast door 0.65-1.10 / 0.22-0.51 /
0.30-0.63 %.

Fewer arriving answers means a harder map. Answers within one map are not
independent samples (they share its rocks), so these numbers describe the
answer pool, not a promise about every map: single maps can invert the order
(one wormhole seed took 45 of 1,681 constant pushes, one dense-corridor seed
7). The split rests on the pooled card comparison below, not on one map.

So the Easy card (id 999) keeps the two corridor themes, the extreme-time
slalom and the ring, and the Hard card (id 998) keeps the sealed maze, the
wormhole network, the switchback and the blast door.

The rule the split follows: fewer arriving answers means harder, but arrival
alone is not enough. A theme is Hard when its rates sit in the Hard cluster
(constant pushes <= ~1.2 % and random single <= ~1.0 %) and the short solver
probe does not easily confirm it; it is Easy when simple answers arrive often
or the short attraction-family probe passes it easily; a theme whose rates
fall between the clusters is decided by the solver-probe comparison (five
screens, the card probe cap). One exception overrides the rates: a theme that
requires a key pickup is Hard, because no answer reaches the target without
it.

Extreme time is the case where the measures disagree: its short clock filters
weak answers, so few arrive, but the attraction family (1x-32x) reaches every
sampled screen (5 of 5 seeds; 8x/16x catch four of the five, 1x one). At the
cards' short probe cap the validator flags 5 of 5 extreme-time screens and 0
of 5 maze or wormhole screens; at the campaign's 600-step cap a wormhole
screen can also be passed (3 of 5), though it needs seconds of flight while
extreme time's clock is half a second. That is why extreme time is on the Easy
card.

The three new themes: the ring sits with the Easy themes -- 2.04 / 4.02 /
3.85 %, in the band of the two corridors (the gate used to be placed on the
start's side and the approach was a straight line; the gate is now drawn
anywhere on the ring, so the ship has to go around to it). The switchback
lands in the Hard cluster (0.12 / 0.17 / 0.35 %, below the maze on every
answer space) and the 120-step card probe with a small particle budget
confirmed 0 of 5 switchback screens, so it is Hard. The blast door (0.85 /
0.33 / 0.43 %) is now in the Hard cluster too -- its shockwave used to sit on
the start -> target line just outside the ring, and is now drawn anywhere
around the ring that its blast still reaches the rocks -- and the shockwave is
a required key element anyway: the ring around the planet cannot be opened
without it. So it stays Hard.

Both cards allow up to three screens: level_merge draws distinct themes
unless the draw asks for more screens than the pool has themes (each card
now has four themes, so three distinct screens are the normal case; the
two-template Hard card of earlier versions could fill three with one theme
repeated). The AI Solver probe is switched off on the cards: it is
informational and never rejects a level, so it only cost opening time. On the
five original themes, across 1,000 seeds per card no opening took a second:
Easy averaged 0.08 s (max 0.32 s), Hard 0.17 s (max 0.47 s, 0.53 s under
load); the exact times move with machine load.

The card-level numbers below were measured on the five original themes and
are kept as recorded.

The final card comparison measured every screen of three generated levels per
card, with the full constant-push grid and 1,000 random single blocks plus
1,000 random one-or-two-block answers per screen. Arrivals, with 95 % Wilson
intervals (again per answer, not per map):

| Answer space | Easy (999) | Hard (998) |
|---|---|---|
| constant pushes (exhaustive) | 1.73 % [1.44-2.07] | 0.46 % [0.32-0.65] |
| random single blocks | 1.05 % [0.78-1.42] | 0.47 % [0.30-0.74] |
| random one or two blocks | 1.25 % [0.95-1.64] | 0.65 % [0.44-0.95] |

The intervals do not overlap for constant pushes or single blocks (they only
touch for one-or-two-block answers): the Easy card is roughly two to four
times as likely to be passed by a simple answer as the Hard card.

The same comparison after the ring/blast-door placement change (three
generated levels per card again) separates on every answer space:

| Answer space | Easy (999) | Hard (998) |
|---|---|---|
| constant pushes (exhaustive) | 3.85 % [3.42-4.34] | 0.30 % [0.19-0.46] |
| random single blocks | 1.68 % [1.32-2.12] | 0.40 % [0.25-0.65] |
| random one or two blocks | 2.02 % [1.63-2.51] | 0.55 % [0.36-0.83] |

A third, independent signal is the game's own AI Solver with a deliberately
tight budget (`general_poly`, 10 particles, 400 simulations, 3 runs per
screen, 10 seeds per card): the Easy card solved 42 of 42 runs after a median
of 40 simulations (mean 45), the Hard card 35 of 42 after a median of 50 (mean
78). It needs more search to find an answer on the Hard card and sometimes
does not within the budget, which agrees with the labels. (The solver
run uses `PSOSolver` with `PSOConfig(template_key="general_poly",
n_particles=10, max_simulations=400, early_stop_on_success=True,
n_workers=1)` and run seed `5000 + 131*seed + 17*section + run`, three runs per
screen and ten seeds per card.)

## Smoothing the difficulty curve

The campaign of 24 levels did not get harder step by step: some neighbours
jumped up by more than two points on the scale below, and some fell back. Four
more levels, with ids 25 to 28, were put into the four places where it jumped
the most. Each one was given a range of difficulty to land in.

### The difficulty index

`python tools/difficulty_index.py` measures every screen with the first reference
answer of hints.toml and its blocks:

    S = 1.0 blocks + 0.4 nz + 0.4 frac + 2 (1 - near) + 2 luck + 0.5 key + 0.7 timed

- *blocks:* how many blocks the answer has;
- *nz:* how many of their sliders are not zero;
- *frac:* how many of their sliders are not whole numbers;
- *near:* the share of the neighbours of criterion 5 that still arrive (1 when there
  are none);
- *luck:* 1 - log10(rand + 1) / log10(214), where *rand* is how many of the 2,000
  random answers of criterion 6 arrive. First Drift lets 213 of them in, so its
  luck is 0; a screen that none of them passes has luck 1;
- *key:* 1 when the screen has a pickup (a coin does not count) or a wormhole;
- *timed:* 1 when the answer flies longer than the time limit, so it lives on an
  Extratime.

A level scores its hardest screen, plus 0.4 for every screen after the first.

The index sees how complex an answer is and how hard it is to hit by chance. It
does not see how hard the idea is to have: New Horizon (1.80) and First Swirl
(4.10) are both easy by it, but only the second asks for something new. So it is
one measure among others, and every level below also says in words how hard it
is thought to be.

### The 24 levels

| No. | id | Level | Index | Step |
|---|---|---|---|---|
| 1 | 1 | First Drift | 1.40 | |
| 2 | 15 | First Pull | 4.27 | +2.87 |
| 3 | 3 | First Blast | 6.84 | +2.57 |
| 4 | 4 | First Wormhole | 6.04 | -0.80 |
| 5 | 2 | First Swirl | 4.10 | -1.94 |
| 6 | 5 | First Extratime | 3.59 | -0.51 |
| 7 | 6 | First Unbound | 5.69 | +2.10 |
| 8 | 7 | First Shield | 4.72 | -0.97 |
| 9 | 19 | First Ramp | 6.60 | +1.88 |
| 10 | 16 | Borrowed Time | 7.60 | +1.00 |
| 11 | 17 | U-Turn | 6.03 | -1.57 |
| 12 | 8 | New Horizon | 1.80 | -4.23 |
| 13 | 9 | Ascent | 5.98 | +4.18 |
| 14 | 23 | Breakthrough | 7.15 | +1.17 |
| 15 | 10 | Shortcut | 6.14 | -1.01 |
| 16 | 18 | Winding Road | 8.50 | +2.36 |
| 17 | 11 | Off the Map | 7.14 | -1.36 |
| 18 | 22 | First Switch | 5.20 | -1.94 |
| 19 | 12 | Turning Point | 5.14 | -0.06 |
| 20 | 13 | Change of Course | 6.39 | +1.25 |
| 21 | 24 | Rush Hour | 9.49 | +3.10 |
| 22 | 20 | Back Door | 9.30 | -0.19 |
| 23 | 14 | Boomerang | 7.93 | -1.37 |
| 24 | 21 | Grand Tour | 8.53 | +0.60 |

### The four gaps

New Horizon to Ascent (+4.18) is the largest step, but New Horizon is a breather
on purpose: the first two-screen level, with nothing in it but the new screen.
First Drift to First Pull (+2.87) is the very start. The four that were filled:

| Between | Step | Why | New level | Range |
|---|---|---|---|---|
| First Pull and First Blast | 4.27 to 6.84 | the third level is harder than the fifth to the eighth, and new players get stuck there | id 25, practice with two Pulls | 5.0 to 6.3 |
| First Extratime and First Unbound | 3.59 to 5.69 | two easy levels, then a jump | id 26, two known things together | 4.0 to 5.3 |
| Shortcut and Winding Road | 6.14 to 8.50 | Winding Road's second screen asks for three blocks at once | id 27, its second screen with two | 6.6 to 7.9 |
| Change of Course and Rush Hour | 6.39 to 9.49 | from no clock at all to limits of 2.3 s | id 28, a looser race | 7.3 to 8.7 |

A new level may use only what the levels before it have shown: id 25 (third)
Push, Pull and rocks; id 26 (eighth) those and Swirl, Shockwave, wormholes and
Extratime; id 27 (eighteenth) everything but Switch and operators; id 28
(twenty-fourth) everything but operators.

## Seesaw (id 25, level 3)

**Teaches:** two Pulls at once, one on x and one on y. First Pull swung the ship
about one line while a Push carried it along; here the second Pull does the
carrying, and how fast each one swings is what shapes the path. It may use only
Push, Pull and rocks: it is the third level.

**The natural solution:** F = (-1 - x, 9(-1 - y)). The pull toward x = -1 swings the
ship from x = -9 across to x = 7 once. The pull toward y = -1 is nine times as
strong, so it swings three times as fast: up to y = 3, down to y = -5, up to y = 3
again, all in the time of that one crossing. The path is an S: over a big rock on
the bottom edge, under a column that hangs from the top edge, up into the planet.

**Why one block cannot do it:** a Pull alone moves the ship along one axis only. A
Swirl turns one way only: to go over the rock it has to turn clockwise, and then it
comes down moving to the left, so it cannot pass under the column moving right.
A constant force runs into the big rock.

### Rounds

"Single" is criterion 4 (of 13,267,701), "no Pull" the two-block answers without a
Pull of criterion 3 (of 20,000), "random" criterion 6 (of 2,000). Every round had
all 12 neighbours arrive.

| Round | Change | Constants | No Pull | Single | Random | Index |
|---|---|---|---|---|---|---|
| 1 | A column of three rocks at x = -1, planet (6, -5); F = (-1 - x, 4(-1 - y)), an arch | 0 | 21 | 6,132 | 2 | 5.19 |
| 2 | New start: the pull on y nine times as strong, an S; F = (-x, 9(-1 - y)); a rock in the bottom middle, one over the planet at (4.6, -5), the bottom of the S | 3 | 82 | 54,789 | 5 | 4.53 |
| 3 | The rock in the middle becomes a column of two up to y = -0.4 | 0 | 11 | 1,188 | 1 | 4.94 |
| 4 | A second rock over the planet, a hood | 0 | 11 | 971 | 1 | 4.94 |
| 5 | New start for the planet: at the end of the S, (7, 3), hood above it; start (-9, -5) and F = (-1 - x, 9(-1 - y)) | 7 | 174 | 132,316 | 8 | 4.78 |
| 6 | The planet back near the bottom of the S, just past it at (4.2, -4.5), under a low hood | 0 | 11 | 406 | 0 | 5.60 |
| 7 | The column becomes one rock of radius 3 | 0 | 9 | 580 | 2 | 5.19 |
| 8 | New start for the rocks: over that rock, under a column of two that hangs from the top edge, planet (7, 3) | **0** | **0** | **0** | **0** | **5.60** |

Before round 1 one sketch, a single rock between start and planet, was flown for
criterion 4 alone to see where single Swirls go: under it and low over it.

**Round 1 to 2.** The two Pulls in 1:4 fly an arch that bends one way all the way,
and a clockwise Swirl flies the same arch: 6,132 did. The 1:9 S bends both ways.
**Rounds 2 to 4** put the planet at the bottom of the S and tried to let in only
ships that come in low. Low arcs over a low rock got in (round 2); a taller column
and a hood took that to 971, but the rest came down onto the planet along nearly
the same line as the answer. **Round 5** put the planet at the end of the S instead,
open on the right: far worse, the high planet is easy to reach from anywhere.
**Round 6** went back to the bottom of the S, the planet just past it where the ship
flies level, under a hood so low that only a level ship gets in: 406, every one
with two bounces or more. Reading their paths showed one trick: off the hood back to
the left, off the column's right side, and then level along the floor into the planet,
on the very line of the answer. A rock on the floor would have stopped them, but the
level may have four rocks. **Round 7** made the column one rock to free one, and was
worse (580). **Round 8** gave up the hood. What the answer does that a Swirl cannot
is to bend both ways, so the rocks now ask for exactly that and nothing else: over
one, under the other. It is also the plainest map of all eight.

The index needed the pull on x to have a line that is not 0: with F = (-x, ...) the
answer had only three sliders that are not zero, and with one lucky random answer
the index fell to 4.94, under the range.

### Result

Start (-9, -5), planet (7, 3) with radius 1, limit 9 s. Rocks: (-3.5, -4.4) radius 3,
(3, -0.4) radius 2.4, (3, 4.8) radius 2.8.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-1 - x, 9(-1 - y)) | arrives, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | two blocks without a Pull | 0 of 20,000 | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 12 of 12 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 2.88 s of 9.00 s | met |
| 8 | index | 5.60 (range 5.0 to 6.3) | met |

**How forgiving it is:** of 750 pairs of Pulls with whole numbers (line from -3 to 1,
strength 0.5, 1 or 2 on x and 1 to 10 on y) 32 arrive, among them every strength
from 7 to 10 on y with the reference's lines. A Push with a Pull on y, First Pull's
recipe, gets through in 2 of 1,470 tidy tries. So it is a level about the idea, not
about the exact numbers.

**How hard it is, in words:** harder to think of than First Pull, because it needs
the step "nine times as strong swings three times as fast", but once that is
seen almost any tidy numbers near it work. It should sit between First Pull and
First Blast, as the index says; First Blast's slanted line is still the bigger idea.

### Tried and dropped

- *An arch (1:4):* it is First Unbound's shape, and one Swirl flies it.
- *A planet that only a level ship can enter:* the ships that bounce back off its
  hood come in along the line of the answer itself.

## Jump Start (id 26, level 8)

**Reviews:** First Pull's swing and First Wormhole's jump, together. It may use
Push, Pull, Swirl, rocks, Shockwave, wormholes and Extratime, what the player has
seen by then.

**Why these two:** of the pairs on offer, these two need each other. A wormhole
keeps the ship's velocity, so *when* the ship goes in decides how it comes out; a
Pull's swing is the one block that makes "when" something the player sets with a
slider. The other pairs fall apart into two lessons in a row: a Shockwave clears a
rock wherever it is met, and an Extratime only adds seconds. A Swirl with a
wormhole would have been the other candidate, but one Swirl is exactly what the
single-block check flies, so it would have had to be beaten by its own answer.

**Main block and key element:** the key element is the wormhole (criterion 3 takes
it away); the main block is the Pull. A wall of rocks closes the map from edge to
edge, so without the wormhole nothing gets through, whatever the force.

**The natural solution:** F = (1, -4y). The ship swings up from (-9, -4) and, on its
way down from the top of the swing, falls into the black hole at (-6.4, 1.6). It
comes out of the white hole at (-2, 2) behind the wall, still moving down, dips
under a column that hangs from the top edge, and swings up to the planet at the top
of its next swing. F = (0.5, -2y) flies the very same path 1.41 times slower; the
doubled one has no half on a slider.

**Why one block cannot do it:** the ship has to enter the black hole moving down
and to the right, then dip and rise again behind the wall. One Swirl that comes
down to the right turns clockwise and keeps doing so after the jump, so it cannot
dip and rise again; one that turns the other way cannot come down to the right.
A constant force cannot rise and fall at all.

### Rounds

"Single" is criterion 4 (of 13,267,701), "random" criterion 6 (of 2,000). Without
the wormhole no answer arrived in any round (0 of 7,000) and the flood fill found no
way past the wall.

| Round | Change | Constants | Single | Near | Random | Index |
|---|---|---|---|---|---|---|
| 1 | A wall at x = 0; F = (1, -y) swings up into a black hole at (-3, 4), out of a white hole at (2.5, -4), up to the planet at (8.5, 0) | 17 | 121,048 | 10/10 | 15 | 4.27 |
| 2 | New start: in at the top of the swing moving level, out of a low white hole (0, -5) moving level; F = (1, 2(-1 - y)) | 0 | 13,527 | 9/10 | 3 | 5.38 |
| 3 | New start: in on the way down at (-6.4, 1.6), out at (-2, 2) still moving down, planet (4.6, 2); F = (0.5, -2y) | 8 | 61,004 | 9/10 | 6 | 5.17 |
| 4 | A column of three rocks hangs from the top edge at x = 1, between white hole and planet | 1 | 203 | 9/10 | 1 | 5.64 |
| 5 | A rock under the black hole, (-6.3, 0.1) r 0.9 | 0 | 41 | 9/10 | 2 | 5.49 |
| 6 | The answer doubled: F = (1, -4y), the same path | 0 | 41 | 10/10 | 2 | 4.89 |
| 7 | A rock under the column's foot, (1.2, -1.7) r 0.8 | 0 | 7 | 9/10 | 0 | 5.50 |
| 8 | That rock moved to (1.0, -1.6), r 0.75 | 0 | 14 | 10/10 | 0 | 5.30 |
| 9 | The planet up to (6.6, 3.7), the top of the next swing | 0 | 19 | 10/10 | 0 | 5.30 |
| 10 | The guard under the black hole moved to (-7.0, 0.2), r 1.0, closing the gap to the wall | **0** | **0** | **10/10** | **0** | **5.30** |

**Rounds 1 to 3.** In round 1 whatever left the white hole up and to the right saw
the planet. Round 2 made the jump level in, level out: Swirls bounced about left of
the wall until they found the black hole from some side. Round 3 used what a Swirl
cannot do: keep turning one way after the jump and still dip and rise. It failed
only because the white hole and the planet were at one height. **Round 4** hung a
column between them, and the singles fell to 203, all with bounces: they climbed
into the black hole from below and rattled about in the pocket between wall and
column. **Round 5** guarded the black hole from below (41). **Round 6** changed no
rock: the index was over the range because of the halves on the sliders, and the
doubled answer flies the same path. **Round 7** closed the lane along the foot of
the column, which half of the rest used, but the neighbour F = (0.9, -4y) swung up
into the new rock; **round 8** pulled the rock back from it. **Round 9** tried a
planet where the answer comes in flat: no help, the same clockwise Swirls got there.
Reading their entries into the black hole showed all 19 coming up from the lower left
at about 65 degrees, past the left side of the guard, while the answer falls in from
the upper left at -73 degrees. **Round 10** moved the guard to close that side too.

The index needs a few lucky random answers to stay low: with none at all (rounds 8
to 10) it is 5.30, the very top of the range, and only because every neighbour
arrives.

### Result

Start (-9, -4), planet (6.6, 3.7) with radius 1, limit 9 s. Wall: rocks of radius
1.6 at x = -4.5, y = -6, -3, 0, 3, 6. Column: radius 1.6 at x = 1, y = 0.4, 3.6,
6.8, and (1, -1.6) radius 0.75 at its foot. Guard: (-7, 0.2) radius 1. Black hole
(-6.4, 1.6), white hole (-2, 2), radius 0.5.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (1, -4y) | arrives through the wormhole, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the wormhole | 0 of 7,000, no way past the wall | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 10 of 10 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.39 s of 9.00 s | met |
| 8 | index | 5.30 (range 4.0 to 5.3) | met |

**How forgiving it is:** of 1,500 tidy Push + Pull answers (Push 0.5 to 3 on x and
-1 to 1 on y, a Pull on y with line -1 to 1 and strength 1 to 10), 178 arrive,
nearly all with the strength about four times the push: 0.5 and 2, 1 and 4, 1.5 and
6, 2 and 8, 2.5 and 10. Two Pulls, Seesaw's recipe, get through in 11 of 450. The
idea is "a swing whose downstroke meets the black hole", and the ratio is what sets
it.

**How hard it is, in words:** easier than Seesaw: one Pull, a plain wall, and the
wormhole's trick is the one First Wormhole taught. Its index is a little under
First Unbound's, as it should be.

### Tried and dropped

- *Coming out moving up (round 1):* anything that leaves a white hole upward sees
  an open planet.
- *A level jump (round 2):* a ship can find a level way into the black hole after
  bouncing about anywhere.
- *A planet where the answer comes in flat (round 9):* the Swirls that were left
  were not choosing the planet but the black hole.

## Leash (id 27, level 19, two screens)

Winding Road's second screen was the first to ask for three blocks at once: a Swirl
held back by two Pulls. Leash comes before it and teaches the step with two blocks, a
Swirl and one Pull, on its second screen. Its first screen is the easier one, with two
blocks the player knows well and a Shockwave.

### Section 2: rounds

**Teaches:** a Swirl that a Pull holds back, with two blocks. One Swirl from rest
spirals out, its radius growing about 2.7 times per radian turned; a Pull toward a line
through its center keeps the ship near that line, so the path can turn one way and then
the other. Winding Road's second screen asks for the same with two Pulls; this is the step
before it.

**The natural solution:** F = (-(y - 1), x - 2 + 4(1 - y)), a Swirl round (2, 1) and a
Pull toward the line y = 1, four times as strong. Main block: the Swirl; there is no
pickup or wormhole, so criterion 3 flies two-block answers without a Swirl.

The path was picked from a sweep over Swirl + Pull fields with whole numbers on an
empty map, started at rest at (-6, -6.5): it climbs to the upper left, turns sharply at
the top, drops almost straight down at x = 0, turns at the bottom and rises to the
upper right. A column on the bottom edge sits in the first bend and a column from the
top edge in the second, so the ship has to go round the first one clockwise and the
second anticlockwise.

| Round | Change | Constants | No Swirl | Single | Near | Random | Score |
|---|---|---|---|---|---|---|---|
| 1 | The layout as it is now | **0** | **1** | **1** | **10/14** | **0** | **6.97** |

The one single block is F = (5.25(1.2 - 0.4y - x), 0), a Pull on x that arrives after
16 bounces between the two columns: within the exception of criterion 4 (`--lucky 5`).
The one answer without a Swirl is F = (-7.35(x - 1.1), -7.55(y + 1.3)), two Pulls whose
lines cross under the high column: within the 5 allowed.

### Section 2: result

Start (-6, -6.5), planet (6.4, 4.2) with radius 1, limit 9 s. The low column: (-2.2, -6.8)
radius 1.6, (-2.2, -3.4) radius 2, (-1.9, -0.6) radius 1, (-1.5, 1.6) radius 0.9. The high
column: (2.2, 0) radius 1.3, (2.6, 3.2) radius 1.6, (2.8, 6.4) radius 1.6.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-(y - 1), x - 2 + 4(1 - y)) | arrives, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | two blocks without a Swirl | 1 of 20,000 (listed above) | met |
| 4 | single blocks | 1 of 13,267,701, with 16 bounces | met (exception) |
| 5 | neighbours | 10 of 14 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.17 s of 9.00 s | met |

### Section 1: rounds

**Teaches nothing new:** it is the easier screen, about as hard as Shortcut. Two blocks the
player has known since First Pull, a Push and a Pull, and a Shockwave as in First Blast.

**The natural solution:** F = (1.5, -4y), First Pull's swing. From rest at (-8, -5) the
ship swings up over a rock on the bottom edge, comes down to the Shockwave at the
bottom of the swing (-0.4, -4.9), whose blast opens the lower part of a wall that runs
from edge to edge at x = 1.4, and swings up through the gap to the checkpoint in the
top right corner. Key element: the Shockwave.

| Round | Change | Single | Of those, under 10 bounces | Near | Score |
|---|---|---|---|---|---|
| 1 | Big rock (-5, -5.4) r 2.6 and rock (-5.1, -1.4) r 1.2 by the start; the wall; the Shockwave | 9 | 2 | 9/10 | 5.90 |
| 2 | Without the upper rock | 8 | 5 | 9/10 | 5.90 |
| 3 | Instead of the big rock a thin column of three, radius 1, at x = -5 | 41 | 39 | 9/10 | 5.90 |
| 4 | The wall 0.45 m higher | 53 | 51 | 10/10 | 5.70 |
| 5 | Back to round 1, plus a rock (-2, 1.5) r 0.8 in front of the middle of the wall | 23 | 2 | 9/10 | 5.90 |
| 6 | The lower wall leans to the right | 564 | 99 | 9/10 | 5.90 |
| 7 | Back to round 5, the upper rock 0.2 m higher, (-5.1, -1.2) | 9 | 0 | 9/10 | 5.90 |
| 8 | The upper rock down onto the big rock, (-5.1, -1.6) | 34 | 5 | 9/10 | 5.90 |
| 9 | Back to round 7, plus a roof (-0.8, -2.4) r 0.7 over the Shockwave | 8 | 0 | 9/10 | 5.90 |
| 10 | A rock (-5.6, -2.4) r 0.6 in the mouth of the notch between the two rocks by the start | **3** | **0** | **9/10** | **5.90** |

Constants stayed at 0 of 1,681, random answers at 0 of 2,000 and answers without the
Shockwave at 0 of 7,000 in every round. In round 4 the flood fill found a slit of 0.2 m
between the lowest rock of the wall and the bottom edge, so criterion 3 was not met
there either. Every single block that arrived was a Swirl, nearly all anticlockwise.

**What the rounds showed:**

- *Rounds 1 to 4:* the single blocks bounced off the rocks by the start, flew to the
  middle of the wall and came back down to the Shockwave. Thinning the rocks (round 3)
  or moving the wall (round 4, meant as the first of two steps to make the blast gap
  smaller) only gave them more ways to do it.
- *Round 5* went back to round 1 and put a rock in the way to the middle of the wall:
  all nine of round 1 missed, and the 23 new ones needed 9 bounces or more.
- *Round 6:* leaning the lower wall to the right handed ships on under the wall.
  Dropped.
- *Rounds 7 to 10:* all the arrivals left now started the same way: a Swirl round the
  start rattling in the notch between the big rock and the rock above it, then let out
  over the upper rock. Changing the notch (rounds 7 and 8), roofing the Shockwave over
  so that it is taken only from the left, the way the answer comes (round 9), and filling
  the mouth of the notch (round 10) took them from 23 to 3.

The three left are F = (-6.45(y - 9.6), 5.85(x + 7.6)), F = (-7.05(y - 4.4), 7.25(x + 6.8))
and F = (-6.25(y - 6), 7.25(x + 6.8)), anticlockwise Swirls with 25, 12 and 11 bounces:
within the exception of criterion 4 (`--lucky 5`).

**Tried and dropped** before round 1, on the reference path only: the wall at x = 2. The
blast left its rock at (2, -1.95), and the answer bounced off it.

### Section 1: result

Start (-8, -5), checkpoint (8.4, 4.8) with radius 1, limit 9 s. Big rock (-5, -5.4) radius
2.6, (-5.1, -1.2) radius 1.2, (-5.6, -2.4) radius 0.6, (-2, 1.5) radius 0.8, roof (-0.8, -2.4)
radius 0.7; the wall at x = 1.4, radius 0.8, from y = -6.95 to 7 every 1.55 m; the Shockwave
at (-0.4, -4.9).

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (1.5, -4y) | arrives, no bounce, Shockwave taken | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Shockwave | 0 of 7,000 arrive (577 do with it); no way past the wall | met |
| 4 | single blocks | 3 of 13,267,701, with 11 bounces or more | met (exception) |
| 5 | neighbours | 9 of 10 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.51 s of 9.00 s | met |

Section score 5.90 (section 2: 6.97), so the level's index is 6.97 + 0.4 = 7.37.

## Second Wind (id 28, level 25, two screens)

Rush Hour asks for two things at once on every screen: a field that flies the right
path, and an Extratime against a clock far shorter than usual. Second Wind comes before
it and asks for them one at a time: its first screen is Rush Hour's Switch without any
clock, its second one an Extratime that the clock needs, with time to spare.

### Section 1: rounds

**Teaches:** the Switch's kick. First Switch showed a force that works only on one side
of a line; here it is used as a single push at the start, after which the ship coasts.

**The natural solution:** F = (-(x + 6) + |x + 6|, -3y), a Switch that pushes right only
left of x = -6, with k = 1, and a Pull toward y = 0. From rest at (-8.5, -4) the kick gives
the ship 3.54 m/s; from x = -6 on it coasts at that speed, so the tops and bottoms of the
swing are evenly spaced: top at (-3.5, 4) after 1.85 s, bottom at (2.9, -4) after 3.6 s,
checkpoint (8.4, 3.4) after 4.94 s. Main block: the Switch; there is no pickup or wormhole,
so criterion 3 flies two-block answers without a Switch.

**Why the Switch:** with a steady push instead, x grows with the square of the time, so
from a start at rest the second turn of the swing is four times as far from the start as
the first. A pillar under the first top and a column over the next bottom ask for evenly
spaced turns, and with the start at x = -8.5 a steady push that reaches the top over the
pillar would need the bottom at x = 11.5, off the map.

| Round | Change | Constants | No Switch | Single | Near | Random | Score |
|---|---|---|---|---|---|---|---|
| 1 | The layout as it is now | **0** | **2** | **0** | **10/10** | **0** | **5.20** |

The two answers without a Switch are F = (1.75(4y - x), 8.4(1 + 0.15x - y)) after 3 bounces
and F = (4.1, -5.65(y + 0.6) + 9.4) after 2: within the 5 allowed. Before round 1, 1,755
Push + Pull answers with tidy numbers were flown on this layout: 43 arrived, every one
of them only after bouncing off the pillar's top or the column's foot.

### Section 1: result

Start (-8.5, -4), checkpoint (8.4, 3.4) with radius 1, limit 9 s. The pillar: (-3.5, -6.2)
radius 1.8, (-3.5, -2.8) radius 1.8, (-3.5, 0.4) radius 2. The column: (2.9, 6) radius 1.8,
(2.9, 2.6) radius 1.8, (2.9, -0.4) radius 1.8. The answer passes 0.64 m from the pillar and
0.85 m from the column.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-(x + 6) + abs(x + 6), -3y) | arrives, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | two blocks without a Switch | 2 of 20,000 (listed above) | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 10 of 10 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.94 s of 9.00 s | met |

### Section 2: rounds

**Teaches:** an Extratime that the clock needs, taken with time to spare. Rush Hour takes
its three Extratimes 1.10, 0.44 and 0.16 s before the clock runs out; here the margin is
meant to be at least 0.8 s, so the player first meets the idea without the rush.

**The natural solution:** F = (1.5, 8(-3.5 - y)), a steady push right and a strong Pull
toward y = -3.5. From rest on the bottom edge at (-8.5, -6.9) the ship swings up to y = 0,
comes down into the gap at the bottom of the wall, where the Extratime lies (taken after
2.06 s of the 3.5 s, 1.44 s to spare), swings up over the pillar and down to the planet in
the bottom right corner (4.21 s). Key element: the Extratime, so criterion 3 is flown with
`--timed`. k = 8 is near the end of its slider: every force times 1.25 puts it at 10, and
the same path then takes 3.74 s, still longer than the limit. A stronger field cannot do
without the Extratime; another path can only if it is much shorter, and the wall and the
pillar leave no shorter one.

**Where the Extratime is:** in the only gap of a wall that runs from the top edge down, at
the bottom edge. A straight flight from the start would take it along the bottom edge and
go on to the planet along the same edge; from round 5 on, a rock on the bottom edge stands
in that straight way (design hint 6).

| Round | Change | Constants | Without the Extratime, in time | Single | Near | Random | Score |
|---|---|---|---|---|---|---|---|
| 1 | F = (1.5, 8(-0.2x - y)), Extratime at the top of a swing over a pillar | 0 | 1 of 7,000; 4,257 single; 42 of 20,000; a way past | 4,332 | 10/10 | 1 | 6.94 |
| 2 | Two rocks close the pillar into a wall with one gap | 0 | 0; 1,489; 11 | 1,888 | 10/10 | 0 | 7.20 |
| 3 | The column moves to x = 2.4 | 0 | 0; 2,728; 8 | 3,221 | 10/10 | 0 | 7.20 |
| 4 | New start: the gap at the bottom edge, F = (1.5, 8(-3.5 - y)) | 0 | 0; 6; 1 | 12 | 8/10 | 0 | 7.60 |
| 5 | A rock on the bottom edge, (-6.2, -7.4) r 0.5 | 0 | 1; 3; 1 | 6 | 8/10 | 0 | 7.60 |
| 6 | That rock to (-6.0, -7.2), r 0.6 | 0 | 0; 1; 0 | 3 | 8/10 | 0 | 7.60 |
| 7 | A rock above the way down to the planet, (5.6, -3.8) r 0.8 | 0 | 0; 1; 0 | 1 | 8/10 | 0 | 7.60 |
| 8 | A rock between the wall and the pillar, (-2.8, 0.2) r 0.8 | **0** | **0; 0; 0** | **0** | **8/10** | **0** | **7.60** |

"Without the Extratime, in time" lists, in order, the answers like the reference one (of
7,000), the single blocks (of 13,267,701) and the two-block answers (of 20,000) that arrive
before the 3.5 s run out when the Extratime is taken away.

- **Rounds 1 to 3** put the gap and its Extratime in the middle of the map, at the top of
  the second swing. Round 1 left the map open above the pillar; closing it into a wall
  (round 2) stopped the way past, but whatever came through the gap at a wrong angle
  bounced between the wall and the column until it found the planet, and moving the
  column away (round 3) only gave the Swirls more room: 3,221 single blocks.
- **Round 4** started over, as Rush Hour does: the gap at the edge of the map, so that a ship
  that comes in wrong leaves the map instead of bouncing on. The same push and the same
  strength of Pull, flown low around y = -3.5. Single blocks fell from 3,221 to 12, all of
  them anticlockwise Swirls that ran along the bottom edge from the start, took the
  Extratime in the gap, hit the foot of the pillar and dropped onto the planet.
- **Rounds 5 and 6** put a small rock on the bottom edge in that straight way; the answer
  comes down into the gap from above and passes 0.34 m from it. It also keeps a constant
  push from taking the Extratime. Round 5's rock was a little too small: five of its six
  single blocks slid just over it.
- **Round 7:** the three single blocks left each bounced 9 times around the gap and then
  dropped onto the planet more steeply than the answer comes down; a rock above that way
  down turned back two of them.
- **Round 8:** the last one, a Pull on x, climbed the empty space between the wall and the
  pillar to the top edge and came back down along the answer's own way to the planet,
  where nothing can stop it without stopping the answer. A rock in that climb, 1.01 m
  above the answer's way up from the gap, stops it. Of three places tried for this rock,
  (-2.6, 2.6) let 18 single blocks through and (-3.0, 1.5) one; (-2.8, 0.2) none.

### Section 2: result

Start (-8.5, -6.9), planet (6.0, -6.3) with radius 1, limit 3.5 s (6.5 s with the
Extratime). The wall: (-4.8, -5.6) radius 0.6 and (-4.8, y) radius 0.8 for y = -4.25,
-2.7, -1.15, 0.4, 1.95, 3.5, 5.05 and 6.6. The pillar: (-0.2, y) radius 0.8 for y = -1.9,
-3.45, -5.0 and -6.55. On the bottom edge before the gap: (-6.0, -7.2) radius 0.6. Above
the way down to the planet: (5.6, -3.8) radius 0.8. Between the wall and the pillar:
(-2.8, 0.2) radius 0.8. The Extratime: (-4.8, -6.95). The answer passes 0.32 m from the
nearest rock (the pillar).

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (1.5, 8(-3.5 - y)) | arrives, no bounce, Extratime after 2.06 s of 3.5 s | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Extratime (`--timed`) | 0 of 7,000; 0 of 13,267,701 single blocks; 0 of 20,000 two-block answers; no way past the wall but through it | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 8 of 10 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.21 s of 6.50 s | met |
| 8 | index | 7.60 + 0.4 = 8.00 (section 1: 5.20) | met |

The Extratime is taken 1.44 s before the 3.5 s run out, against Rush Hour's 1.10, 0.44 and
0.16 s.

### Tried and dropped

- Rocks right behind the answer's dive to the planet, at (3.2, -5.4) and nearby: the answer
  itself hit them.
- The planet moved up to (4.8, -5.2) with a pillar of 2 or 3 rocks: constant forces (up to 15)
  and thousands of single blocks arrived.
- The round 6 rock a little bigger, (-5.9, -7.3) radius 0.7: 5 single blocks, more than
  with radius 0.6.
- Other roofs over the planet ((6.3, -4.2), (6.0, -4.0) radius 1, (7.0, -4.6), (6.6, -3.9)
  radius 1.2): each turned back fewer of round 6's single blocks than (5.6, -3.8).

## Plan B (id 29, level 15, two screens)

New Horizon shows that a level can go on past the edge of the screen, but one formula,
F = (3, 0), flies both of its screens. Nothing tells the player yet that every section is
a new map with an answer of its own. Plan B is where that is learned: its two screens are
easy to read, each is solved by a field the player already knows, and the field of one is
useless on the other. It stands between New Horizon and Ascent because Ascent already
expects the player to change the formula and asks for a harder one at the same time.

Section 1 is for a Push and a Pull, section 2 for a Swirl. All numbers in the answers are
whole. Both screens are flown to the left, and the camera pans down and to the left, which
neither New Horizon (to the right) nor Ascent (up) does.

Rounds are measured with a fast copy of the flier; the numbers in the results tables are
those of `tools/check_level_design.py`.

### Section 1: rounds

**Teaches:** nothing new on its own: a Push with a Pull, First Pull's field, flown to the
left. It has to be a screen that a Swirl does not pass, so that section 2 can be one that a
Push with a Pull does not pass.

**The natural solution:** F = (-1, -3y). The ship starts at rest at (8.5, 4), swings down
under a column that hangs from the top edge (lowest near x = 6.8), up over a pillar that
stands on the bottom edge (highest near x = 1.9) and down again to the checkpoint. Main
block: the Pull. The way turns right under the column and left over the pillar, and a Swirl
turns one way only.

| Round | Change | Constants | No Pull | Single | Near | Random | Score |
|---|---|---|---|---|---|---|---|
| 1 | First layout, checkpoint (-6.3, -4) | 0 | 1 | 1 | 8/10 | 0 | 5.20 |
| 2 | The pillar's top rock smaller, (1.5, 0.9) r 1.6 | 0 | 1 | 1 | 8/10 | 0 | 5.20 |
| 3 | The column's lowest rock smaller, (6.5, -0.8) r 0.8 | 0 | 0 | 5 | 10/10 | 0 | 4.80 |
| 4 | The pillar's notch moved up: (1.6, -1.7) r 1.2, (1.7, -5) r 2.3 | 0 | 3 | 16 | 10/10 | 0 | 4.80 |
| 5 | Round 3 again, the pillar's middle rock (1.7, -2.9) r 2.3 | 0 | 0 | 1 | 10/10 | 0 | 4.80 |
| 6 | Checkpoint to (-7.2, -4) | 0 | 1 | 1 | 10/10 | 1 | 4.54 |
| 7 | Checkpoint to (-8.8, -3.3) | **0** | **1** | **2** | **10/10** | **1** | **4.54** |

"No Pull" is the number of 20,000 random two-block answers without a Pull that arrive,
"Single" that of the 13,267,701 single blocks. Every single block in the table bounces 10
times or more.

- **Rounds 1 to 3:** two of the ten neighbours failed. Making the pillar's top smaller did
  nothing; both brushed the column's lowest rock, and with that rock smaller all ten arrive.
- **Round 4** tried to put a rock's middle where the last Swirls came down between the
  pillar's rocks. The new notch faced the start and caught three times as many.
- **Round 5:** one big rock as the pillar's middle turns them down and off the map.
- **Rounds 6 and 7** move the checkpoint along the answer's own way to the left edge. The
  camera pans from the checkpoint to section 2's start; the closer the checkpoint is to the
  edge, the narrower the strip that both screens show, and section 2 has a rock at
  (5.8, 2.2) that would otherwise be seen from section 1.

### Section 1: result

Start (8.5, 4), checkpoint (-8.8, -3.3) with radius 1, limit 9 s. The column: (6.3, 6.4)
radius 1.6, (6.2, 3.6) radius 1.5, (6.5, 0.9) radius 1, (6.5, -0.8) radius 0.8. The pillar:
(1.5, 0.9) radius 1.6, (1.7, -2.9) radius 2.3, (1.2, -6.6) radius 1.6. The answer passes
0.30 m from the column and 0.43 m from the pillar.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-1, -3y) | arrives, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | two blocks without a Pull | 1 of 20,000: F = (-2.5, 0.1 - 5.5(y + 1.3)), 2 bounces | met |
| 4 | single blocks | 2 of 13,267,701: F = (-8.45(y + 5.2), 9.45(x - 7.2)), 24 bounces, and F = (-9.45(y + 4.8), 9.25(x - 8)), 22 bounces | met (5 allowed) |
| 5 | neighbours | 10 of 10 | met |
| 6 | random answers | 1 of 2,000 | met |
| 7 | time | 5.68 s of 9.00 s | met |

Section score 4.54.

### Section 2: rounds

**Teaches:** a new section is a new map. The field that flew section 1 is still in the
player's head; here it flies straight into the big rock and bounces there until the time
is up, because the ship starts on the line y = 0, where that Pull does nothing.

**The natural solution:** F = (-y, 2(x - 7)), an anticlockwise Swirl round (7, 0), 1 m to
the left of the start (8, 0). It lifts the ship off, turns it to the left once, over the big
rock, and brings it down at the planet. With both strengths equal, First Swirl's own
F = (-y, x - 7), the turn is too wide and the ship brushes the rock on the big one's
shoulder; Fy has to be stronger.

**Criterion 4 is another one here.** A single Swirl is the answer, so single Swirls must be
able to arrive. The measure is the grid with every 8th slider step (879,476 single blocks):
at most 2,600 may arrive, and no single Push or Pull even on the full grid. Main block: the
Swirl, so criterion 3 flies two-block answers without one.

| Round | Change | Constants | No Swirl | Single | Near | Random | Score |
|---|---|---|---|---|---|---|---|
| 1 | One big rock, planet (-6, -1) | 0 | | 4,970 | 6/8 | 6 | 3.97 |
| 2 | A rock closes the way below, (1.6, -5.6) r 2 | 0 | | 1,996 | 6/8 | 2 | 4.29 |
| 3 | Planet to (-5.2, -1) | 0 | 12 | 1,563 | 8/8 | 2 | 3.79 |
| 4 | A rock on the shoulder, (5.8, 2.2) r 0.9 | 0 | 6 | 376 | 8/8 | 0 | 4.20 |
| 5 | The shoulder rock against the big one, (5.2, 2.4) | 0 | 11 | 672 | 8/8 | 1 | 3.94 |
| 6 | Round 4 again, the big rock 0.5 m higher | 0 | 8 | 374 | 7/8 | 1 | 4.19 |
| 7 | Round 4 again, planet to (-6.4, -3) | **0** | **2** | **343** | **8/8** | **0** | **4.20** |
| 8 | A smaller shoulder rock, (5.5, 2.2) r 0.7 | 0 | 6 | 566 | 8/8 | 1 | 3.94 |

"No Swirl" is the number of 20,000 random two-block answers without a Swirl that arrive (not
flown in rounds 1 and 2, which failed on other criteria); "Single" is out of 879,476.

- **Rounds 1 to 3** make one way out of two and put the planet where the neighbours' ways
  lie. What is left is easy, but a Push with a Pull that slides over the big rock's top
  arrives as well, 12 times in 20,000.
- **Round 4:** the rock on the shoulder stands in that straight way. The answer swings out
  to the right of it, 0.48 m away.
- **Rounds 5 and 6** tried to win the last one or two answers without a Swirl with the rocks;
  both made it worse or no better.
- **Round 7:** the planet further along the answer's own curve, low behind the big rock. The
  slides over the top now come down short of it.
- **Round 8** asked if the screen could be kinder: a smaller shoulder rock lets more Swirls
  through (566), but also six answers without one. Dropped; the final layout is round 7's.

### Section 2: result

Start (8, 0), planet (-6.4, -3) with radius 1, limit 9 s. The big rock (1.6, 0) radius 3.4,
the rock below it (1.6, -5.6) radius 2, the shoulder rock (5.8, 2.2) radius 0.9. The answer
passes 0.48 m from the shoulder rock and 0.94 m from the big one.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-y, 2(x - 7)) | arrives, no bounce | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | two blocks without a Swirl | 2 of 20,000: F = (-7.5, 8.1(-8.2 + 1.1x - y)), 5 bounces, and F = (-8.3(x - 1), 10(-1.6 + 0.6x - y)), 2 bounces | met |
| 4 | single blocks | 343 of 879,476 (every 8th step), all Swirls; no Push or Pull of the full 262,701 | met (2,600 allowed) |
| 5 | neighbours | 8 of 8 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 3.87 s of 9.00 s | met |
| 8 | index | 4.54 + 0.4 = 4.94 (section 2: 4.20) | met |
| 9 | the other section's answer | (-1, -3y) runs out of time here, (-y, 2(x - 7)) leaves the map in section 1 | met |

The camera pans by (-16.8, -3.3). The strip both screens show, x >= 6.8 and y >= -4.2 of
section 2, holds the checkpoint and nothing else.

### Tried and dropped

- Checkpoint (-6.3, -4) and later (-7.2, -4) in section 1: the shoulder rock of section 2
  would have been in the strip both screens show.

## Homecoming (id 30, level 30, three screens)

The last level, after Grand Tour. Grand Tour asks for the newer field blocks one at a
time; Homecoming asks for everything together. Over its three screens the player needs
four of the five blocks (Ramp, Swirl, Switch, Pull) and four of the five key elements
(Unbound, wormhole, Shockwave, Shield), and every screen pairs them in a way no level
before it has: two Ramps with an Unbound, a Swirl and a Switch with a wormhole, a Swirl, a
Pull and a Switch with a Shockwave and a Shield.

It is meant to be hard to think of and not hard to hit: the numbers are whole or halves,
most neighbours of the answers arrive, and there is no clock to beat. Ideas for each screen
were looked for on an empty map first: a scan flew tidy fields and kept those whose path has a
shape that rocks can ask for and that small changes hardly move. Only then was a layout
built round the path, and every layout measured is a round.

Rounds are measured with a fast copy of the flier; the numbers in the results tables are
those of `tools/check_level_design.py`.

### Section 1: rounds

**Teaches:** First Ramp's dive, flown outside the map. Shape of the idea: "down on the left, up
on the right" is known, and so is "an Unbound lets the ship leave the map"; here the dive
is so deep that it needs one.

**The natural solution:** F = (1.5(y + 5), 4(x + 3)), two Ramps. High up the ship is pushed
right hard (13.5 N at the start) and down hard; the push right gets weaker on the way down
and turns round below y = -5. The ship takes the Unbound at (-0.4, -6.3), leaves the map
through the bottom edge, is lowest at (3.9, -9.7), right under the wall, and climbs behind
it to the checkpoint. Main block: the Ramp. Key element: the Unbound.

| Round | Change | Constants | No Unbound | Single | Near | Random | Score |
|---|---|---|---|---|---|---|---|
| 1 | The layout as it is now | **0** | **0** | **0** | **6/8** | **1** | **6.74** |

"No Unbound" is the number of answers, of 7,000 like the reference one and random ones, that
arrive without it; "Single" is out of the 13,267,701 single blocks. The first layout met
everything. A wall from edge to edge leaves only the way outside, and out there the foot of
the wall is the only thing to bounce off: a ship that is too fast or too slow just misses.

### Section 1: result

Start (-8, 4), checkpoint (8.1, 4.3) with radius 1, limit 8 s. The wall: (3.2, y) radius 0.8
for y = -7.4, -5.85, -4.3, -2.75, -1.2, 0.35, 1.9, 3.45, 5.0 and 6.55. The Unbound: (-0.4, -6.3).
The answer passes 0.83 m from the wall.

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (1.5(y + 5), 4(x + 3)) | arrives, no bounce, Unbound after 1.2 s | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Unbound | 0 of 7,000 (483 with it); no way past the wall inside the map | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 6 of 8 (not 1.45(y + 5) and 4(x + 2.9)) | met |
| 6 | random answers | 1 of 2,000 | met |
| 7 | time | 2.63 s of 8.00 s | met |

Section score 6.74.

### Section 2: rounds

**Teaches:** one field on both sides of a wormhole. The Swirl that brings the ship to the black
hole goes on working behind it, and there it is a different thing: a Swirl is stronger
the farther out the ship is. First Switch showed a force that comes on after a line;
here that line lies between the two halves of the flight, so the Switch mends the second
half and leaves the first one alone.

**The natural solution:** F = (-(y + 2), 2(x + 8) - 4((x - 1) + |x - 1|)), a Swirl round (-8, -2)
and a Switch at x = 1. The ship goes along the bottom edge, past the column's foot and up into the
black hole, comes out of the white one with its speed, climbs over the pillar and comes
down on the checkpoint right behind it. With the Swirl alone it goes through the
wormhole too, and leaves the map over the top edge at (5.9, 7.5). Main blocks: Swirl and
Switch. Key element: the wormhole.

| Round | Change | Constants | No wormhole | Single | Near | Random | Score |
|---|---|---|---|---|---|---|---|
| 1 | A wall from edge to edge, a column over the way to the black hole, a pillar under the arch | 0 | 0 | 105 | 12/12 | 0 | 6.90 |
| 2 | The wall 0.6 m lower, one rock's middle as high as the start | 0 | 0 | 148 | 12/12 | 1 | 6.64 |
| 3 | Round 1's wall; a guard rock (-1.6, -4.6) radius 1 at the black hole's right side | 0 | 0 | 15 | 12/12 | 0 | 6.90 |
| 4 | A second rock below it, (-1.6, -6.4) radius 1 | 0 | 0 | 92 | 12/12 | 0 | 6.90 |
| 5 | Without that one; a rock above the white hole, (2.2, 0.6) radius 1.2 | 0 | 0 | 14 | 12/12 | 0 | 6.90 |
| 6 | Without that one; the guard rock bigger, (-1.6, -5.2) radius 1.6 | 0 | 0 | 6 | 11/12 | 0 | 7.07 |
| 7 | The pillar 0.4 m higher | 0 | 0 | 2 | 11/12 | 0 | 7.07 |
| 8 | The rock above the white hole again | **0** | **0** | **0** | **12/12** | **0** | **6.90** |

The answer never changed, and it arrived in every round; all eight rounds are about ships that
bounce their way in. What they taught:

- **The wall is a mirror.** Round 1's 105 single blocks are mostly wide, flat Swirls. They run along
  the bottom edge, bounce off the wall's foot up into the black hole, and on the other
  side the same wall drops them onto the checkpoint.
- **Moving the wall did not help (round 2).** It threw other ships back, Pulls among them.
- **Closing the hole's right side did (round 3),** 148 to 15. A ship can enter the black hole from
  the left now, the way the answer does, and hardly any other way.
- **A rock near the hole can be a worse mirror than the wall (round 4).** The second rock stood
  right under the hole. One big rock instead of two (round 6) has its middle above the
  start's height, so it throws the ships that come along the bottom edge down and off the map.
- **A notch between two rocks throws a ship anywhere (round 7).** Five of the last six Swirls hit
  the pillar between its two top rocks. 0.4 m higher they meet a rock's middle.
- **An idea that failed alone can be right later.** The rock above the white hole took away only one
  of 15 in round 5; in round 8 it took away the last two.

### Section 2: result

Start (-8, -6), checkpoint (8.3, -1.8) with radius 1, limit 8 s, wormhole (-2.5, -3.2) to (2.5, -2),
radius 0.5. The wall: (0, y) radius 0.8 for y = -7, -5.45, ... 6.95. The column: (-5.2, y) radius 0.8 for
y = -3.9, -2.35, ... 6.95. The pillar: (6, y) radius 0.8 for y = 0.1, -1.45, ... -6.1. The guard rock
(-1.6, -5.2) radius 1.6 and the rock above the white hole (2.2, 0.6) radius 1.2. The pan from
section 1 is (16.1, 10.3).

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-(y + 2), 2(x + 8) - 4((x - 1) + abs(x - 1))) | arrives, no bounce, one jump | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the wormhole | 0 of 7,000 (333 with it); no way past the wall | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 12 of 12 | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 3.12 s of 8.00 s | met |

Section score 6.90, a little more than section 1's 6.74.

### Section 3: rounds

**Teaches:** planning a whole way before building its field. The planet lies 7 m from the start, right
behind the wall, and the player sees it all the time; the way there is one big loop. Boomerang's second
screen has a Shockwave and a Shield too, but there they are met one after the other on a
way that goes forward. Here the Shield lies on the far side of a rock, away from the planet, and the
field has to bring the ship back.

**The natural solution:** F = (-(y + 2) + (-6 - x), x + 8 - 3((y + 1) + |y + 1|)): a Swirl round (-8, -2), a
Pull toward x = -6 and a Switch that pulls down above y = -1. At the start the Switch is what sends the ship
down (the Swirl alone would push it left, off the map). It takes the Shockwave after
1.6 s, which opens the wall in front of it, goes through the gap, under the big rock and up on its
right side, takes the Shield at 3.68 s, and above y = -1 the Switch and the Pull turn it over to the
left, through one rock of the ring and home. Leave out any one of the three blocks and it does not arrive. Main
blocks: Swirl, Pull and Switch. Key elements: the Shockwave for the wall, the Shield for the ring.

| Round | Change | Constants | No Shockwave | No Shield | Single | Near | Random | Score |
|---|---|---|---|---|---|---|---|---|
| 1 | A wall, a ring of nine equal rocks round the planet, a big rock inside the loop | 0 | 0 | 0 | 0 | 3/18 | 0 | (10.37) |
| 2 | One big rock, (0.05, 3.9) radius 1.3, as the ring's door | 0 | 0 | 0 | 0 | 17/18 | 0 | 8.81 |
| 3 | The wall is the ring's left side: two rocks on top of it go, the one above moves 0.3 m left | **0** | **0** | **0** | **0** | **17/18** | **0** | **8.81** |

- **Round 1 looked right and did not work:** the answer itself does not arrive. A Shield passes one rock.
  The ship comes to the ring slantwise and touches two of its rocks, so it is thrown back by
  the second one and runs out of time. (The score in brackets is only high because hardly any
  neighbour arrives.)
- **Round 2 gives the ring a door.** One rock wide enough that a ship on this way meets no other, and
  seven that close the rest of the ring. It also tells the player where to go in.
- **Round 3 only tidies up.** In a picture of the screen two rocks of the ring lay on top of the wall. The wall
  closes that side alone, so they went; every number stayed the same.

Both keys are a must, and each one closes a different thing. Without the Shockwave the wall shuts off the
planet and the Shield as well, so the Shield cannot stand in for it. The Shockwave blasts four rocks of the wall and
none of the ring, so it cannot stand in for the Shield.

### Section 3: result

Start (-8.7, 0), planet (-2.4, 3.4) with radius 1, limit 8 s. The Shockwave: (-6.4, -4.2). The Shield: (1, -0.3).
The wall: (-5, y) radius 0.8 for y = -7.75, -6.2, ... 7.75. The big rock: (-2, -1.4) radius 2. The ring: (-1.5, 5.3),
(-3.3, 5.4), (-3.6, 1.7), (-2.2, 1.3) and (-0.8, 2) radius 0.8, the door (0.05, 3.9) radius 1.3, and the wall on
its left. The pan from section 2 is (17, -1.8).

| | Criterion | Result | |
|---|---|---|---|
| 1 | F = (-(y + 2) + (-6 - x), x + 8 - 3((y + 1) + abs(y + 1))) | arrives, no bounce, both pickups | met |
| 2 | constant forces | 0 of 1,681 | met |
| 3 | without the Shockwave | 0 of 7,000 (114 with both); no way past the wall, not even to the Shield | met |
| 3 | without the Shield | 0 of 7,000; no way into the ring once the wall is open | met |
| 4 | single blocks | 0 of 13,267,701 | met |
| 5 | neighbours | 17 of 18 (not the Pull with 1.05), 60 percent needed | met |
| 6 | random answers | 0 of 2,000 | met |
| 7 | time | 4.46 s of 8.00 s | met |

### The level

| | Criterion | Result | |
|---|---|---|---|
| 8 | difficulty index | 6.74, 6.90, 8.81: 8.81 + 0.8 = **9.61**, wanted 9.6 to 10.8 | met |
| 9 | each section needs its own answer | none of the three arrives on another screen | met |

9.61 is the highest index of the campaign; Rush Hour (9.49) is next. The two are hard in
different ways: Rush Hour is tight on time, Homecoming only asks for ideas.

### Not used

- **Extratime,** the fifth key element, and **Push,** the fifth block. Extratime is a must only against a tight clock,
  and the finale was not to be about hurry; Second Wind and Rush Hour are.
- **The three blocks of the last screen, one fewer.** Flown for this section: without the Swirl the ship falls off
  the map at the bottom edge, without the Pull or the Switch it leaves over the left edge.
- **The other fields of the scan.** For the last screen thousands of fields of a Swirl, a Pull and a Switch were
  flown on an empty map. Kept were only paths that turn by half a circle or more and cross one straight
  line where a wall can stand. This one has whole numbers only, and nearly all its neighbours stay close to it.
