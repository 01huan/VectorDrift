"""The level select's top-left corner: coins and chest shards, the player level, Check-in.

Three rows from the top left:

1. the coin balance, then the chest shard counter ("7 / 10") right after it,
   so a longer balance pushes the counter along instead of running into it;
2. the player level and its XP bar (xp_ui.draw_level_row);
3. the Check-in button.
"""

from .. import config
from ..config import px
from ..i18n import verbatim
from ..image_assets import CHEST_SHARD_ICON
from ..ui import draw_icon_row

SHARD_GAP = 18          # from the end of the coin balance to the shard counter (logical px)
FONT_SIZE = 16


def shard_text(shards):
    return verbatim(f"{int(shards)} / {config.SHARDS_PER_CHEST}")


def draw_shard_counter(surface, shards, balance_rect):
    """The shard icon and "N / 10" on the balance's row, just right of it. Returns its rect."""
    pos = (balance_rect.right + px(SHARD_GAP), balance_rect.centery)
    return draw_icon_row(surface, [CHEST_SHARD_ICON, (shard_text(shards), config.TEXT)], pos,
                         FONT_SIZE, anchor="midleft")
