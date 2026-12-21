"""Daily check-in: one draw from CHECKIN_REWARDS per day.

The day is the daily challenge's (daily_level.daily_today, Taiwan time), so
both roll over at the same midnight. A day's draw is kept in
session.checkin_days under its ISO date; a day found there is checked in and
cannot draw again. There is no streak: every day stands alone.

Pure rules on the Session: no pygame, no scenes.
"""

from dataclasses import dataclass

from . import config, rewards
from .daily_level import daily_today
from .daily_records import day_key


@dataclass(frozen=True)
class CheckIn:
    """What one check-in paid out."""
    reward: rewards.Reward
    level_up: object = None     # progression.LevelUp its XP reached, else None
    chests: int = 0             # chests its shards completed


def _today(day):
    return day if day is not None else daily_today()


def checked_in(session, day=None):
    """True when ``day`` (default: today) already has its check-in."""
    days = getattr(session, "checkin_days", None)
    return isinstance(days, dict) and day_key(_today(day)) in days


def check_in(session, day=None, rng=None, save=None):
    """Check in for ``day`` (default: today): draw, pay out, remember the day, save.

    The draw happens here and is paid at once; ``save`` (called with no
    arguments) writes the session afterwards. Returns a CheckIn, or None
    when the day was already checked in (nothing is drawn or saved).
    """
    day = _today(day)
    if checked_in(session, day):
        return None
    if not isinstance(getattr(session, "checkin_days", None), dict):
        session.checkin_days = {}
    reward = rewards.roll_reward(config.CHECKIN_REWARDS, rng)
    chests_before = int(getattr(session, "chests_ready", 0) or 0)
    level_up = rewards.apply_reward(session, reward)
    session.checkin_days[day_key(day)] = rewards.reward_to_saved(reward)
    if save is not None:
        save()
    return CheckIn(reward, level_up, int(session.chests_ready or 0) - chests_before)
