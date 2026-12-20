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

## Borrowed Time (id 16, level 9)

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

## U-Turn (id 17, level 10)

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
