"""Language preferences and translation lookup."""

from __future__ import annotations

import json
import locale
import os
import sys
import uuid
import re
from functools import lru_cache
from pathlib import Path
from typing import Mapping

from .translations import ZH_TW
from .translations_ja import JA
from .translations_ko import KO

DEFAULT_LANGUAGE = "en"


class Verbatim(str):
    """Text that display code must show exactly as supplied.

    Player-authored strings (names, search terms, saved formulas) may happen
    to equal a catalog key.  Wrapping them in :class:`Verbatim` makes
    :func:`translate` a no-op, so the draw helpers render the player's text
    unchanged while fixed UI labels keep being translated.  It is a ``str``
    subclass, so every existing string operation still works.
    """


def verbatim(value: object) -> Verbatim:
    """Mark ``value`` as player text that must never be translated."""
    if isinstance(value, Verbatim):
        return value
    return Verbatim(value if isinstance(value, str) else "" if value is None else str(value))


def verbatim_or(value: object, fallback: str) -> object:
    """A player value verbatim, or a translated UI fallback when it is empty.

    Lets call sites write ``verbatim_or(info.name, "Community")`` so a custom
    name is shown as typed while the built-in fallback still follows the
    selected language.
    """
    return verbatim(value) if value else translate(fallback)

# Every supported language: code -> name in that language.
# Add a new language here and give it a catalog in _CATALOGS below; missing
# entries deliberately fall back to the original English string, so a partial
# translation never breaks the UI.  Nothing else in the app hardcodes a list
# of languages: read SUPPORTED_LANGUAGES / LANGUAGE_NAMES instead.
LANGUAGES: dict[str, str] = {
    "en": "English",
    "zh-TW": "繁體中文",
    "ja": "日本語",
    "ko": "한국어",
}
SUPPORTED_LANGUAGES: tuple[str, ...] = tuple(LANGUAGES)
# Backwards-compatible alias; same mapping as LANGUAGES.
LANGUAGE_NAMES = LANGUAGES
# Languages whose script needs CJK glyphs: they get the bundled pan-CJK face
# (or a platform CJK face when it is missing) and character-based wrapping
# (no spaces between words).  Add new locales here, plus a font list in
# CJK_FONTS, when adding a language.
CJK_LANGUAGES: frozenset[str] = frozenset({"zh-TW", "ja", "ko"})
# Comma-separated system font candidates per CJK language, used in order until
# one exists (pygame's SysFont falls back to its built-in face if none do).
# ui_fonts.get_font first tries real font files (the bundled pan-CJK face in
# assets/fonts, then known paths and a scan of the standard font directories),
# so these names are the fallback when no file could be verified - keep them
# broad and platform-neutral.
CJK_FONTS: dict[str, str] = {
    "zh-TW": "microsoftjhenghei,microsoftjhengheiui,pingfangtc,pingfangsc,"
             "stheitisc,heititc,songtisc,notosanscjktc,notosanscjksc,"
             "sourcehansanstc,wenquanyizenhei,wqyzenhei,droidsansfallback,"
             "arplumingcn,arplukaicn,notosanscjk,notosans",
    "ja": "hiraginosansw3,hiraginosansw6,hiraginosans,yu gothic,yugothic,"
          "yugothicui,meiryo,ms gothic,notosanscjkjp,sourcehansansjp,"
          "wenquanyizenhei,wqyzenhei,droidsansfallback,notosanscjk,notosans",
    "ko": "malgun gothic,applesdgothicneo,nanumgothic,gulim,dotum,batang,"
          "notosanscjkkr,sourcehansanskr,wenquanyizenhei,wqyzenhei,"
          "droidsansfallback,notosanscjk,notosans",
}
# Broad pan-CJK stack for glyphs that are not part of the active language.
# Without it, English mode finds no CJK_FONTS entry and native language names
# ("繁體中文", "日本語", "한국어") render as empty squares.
CJK_FALLBACK_FONTS: str = (
    "notosanscjktc,notosanscjkjp,notosanscjkr,notosanscjksc,notosanscjk,"
    "sourcehansanstc,sourcehansansjp,sourcehansanskr,wenquanyizenhei,wqyzenhei,"
    "microsoftyahei,microsoftjhenghei,yugothic,meiryo,malgun gothic,"
    "applesdgothicneo,pingfangtc,pingfangsc,hiraginosans,stheitisc,heititc,"
    "songtisc,droidsansfallback,arplumingcn,arplukaicn,notosans"
)

# Parameterized text that cannot be listed as exact catalog keys.  Each
# language maps to (pattern, replacement) pairs; named groups keep the
# replacements readable and independent of the match order.  Patterns are
# deliberately strict: a loose "Level (\d+)" once turned the XP toast
# "Level 5" into the campaign wording "第 5 關".
_PATTERNS: dict[str, tuple[tuple[str, str], ...]] = {
    "zh-TW": (
        # "Level N" is ambiguous (campaign level vs player level). Callers use
        # t("Campaign level {level}") / t("Level {level}") instead, so no
        # blanket pattern is needed here.
        (r"Lv (?P<level>\d+)", "等級 {level}"),
        (r"Daily (?P<day>\d{4}-\d{2}-\d{2})", "每日挑戰 {day}"),
        (r"Ln (?P<line>\d+)", "第 {line} 行"),
        (r"Hint (?P<page>\d+) / (?P<total>\d+)", "提示 {page} / {total}"),
        (r"Page (?P<page>\d+) / (?P<total>\d+)", "第 {page} / {total} 頁"),
        (r"Tutorial (?P<step>\d+) / (?P<total>\d+)", "教學 {step} / {total}"),
        (r"Section (?P<section>\d+) / (?P<total>\d+)", "區段 {section} / {total}"),
        (r"LV(?P<level>\d+)", "第 {level} 關"),        # the game panel: a campaign level
        (r"Mass: (?P<mass>[\d.]+) kg", "質量：{mass} kg"),
        (r"Undefined at launch point \((?P<x>-?[\d.]+), (?P<y>-?[\d.]+)\)",
         "起點 ({x}, {y}) 處無法定義"),
        (r"Streak bonus \+(?P<xp>\d+) \((?P<days>\d+) days?\)", "連續獎勵 +{xp}（{days} 天）"),
        (r"(?P<n>\d+) (?:life|lives) left · back to start", "剩餘 {n} 條生命 · 回到起點"),
        (r"(?P<n>\d+) (?:life|lives) left · resume from \((?P<x>-?[\d.]+), (?P<y>-?[\d.]+)\)",
         "剩餘 {n} 條生命 · 從 ({x}, {y}) 繼續"),
        (r"Daily (?P<day>\d{4}-\d{2}-\d{2}) · section (?P<n>\d+)/(?P<total>\d+)",
         "每日挑戰 {day} · 區段 {n}/{total}"),
        (r"uses (?P<uses>\d+) · users (?P<users>\d+)", "使用 {uses} 次 · 玩家 {users} 人"),
        (r"Uses (?P<uses>\d+) · successful (?P<ok>\d+) \((?P<pct>\d+)%\)",
         "使用 {uses} 次 · 成功 {ok} 次（{pct}%）"),
        (r"(?P<avg>\d+\.\d) · (?P<count>\d+) ratings? · you: (?P<mine>\d+)",
         "{avg} · {count} 則評分 · 你的評分：{mine}"),
        (r"(?P<avg>\d+\.\d) · (?P<count>\d+) ratings?", "{avg} · {count} 則評分"),
    ),
    "ja": (
        # "Level N" is ambiguous; callers use t() templates instead.
        (r"Lv (?P<level>\d+)", "レベル {level}"),
        (r"Daily (?P<day>\d{4}-\d{2}-\d{2})", "デイリー {day}"),
        (r"Ln (?P<line>\d+)", "{line} 行目"),
        (r"Hint (?P<page>\d+) / (?P<total>\d+)", "ヒント {page} / {total}"),
        (r"Page (?P<page>\d+) / (?P<total>\d+)", "{page} / {total} ページ"),
        (r"Tutorial (?P<step>\d+) / (?P<total>\d+)", "チュートリアル {step} / {total}"),
        (r"Section (?P<section>\d+) / (?P<total>\d+)", "セクション {section} / {total}"),
        (r"LV(?P<level>\d+)", "第 {level} ステージ"),
        (r"Mass: (?P<mass>[\d.]+) kg", "質量：{mass} kg"),
        (r"Undefined at launch point \((?P<x>-?[\d.]+), (?P<y>-?[\d.]+)\)",
         "発射地点 ({x}, {y}) で未定義"),
        (r"Streak bonus \+(?P<xp>\d+) \((?P<days>\d+) days?\)", "連続ボーナス +{xp}（{days} 日）"),
        (r"(?P<n>\d+) (?:life|lives) left · back to start", "残り {n} 機 · スタート地点へ戻る"),
        (r"(?P<n>\d+) (?:life|lives) left · resume from \((?P<x>-?[\d.]+), (?P<y>-?[\d.]+)\)",
         "残り {n} 機 · ({x}, {y}) から再開"),
        (r"Daily (?P<day>\d{4}-\d{2}-\d{2}) · section (?P<n>\d+)/(?P<total>\d+)",
         "デイリー {day} · セクション {n}/{total}"),
        (r"uses (?P<uses>\d+) · users (?P<users>\d+)", "使用 {uses} 回 · ユーザー {users} 人"),
        (r"Uses (?P<uses>\d+) · successful (?P<ok>\d+) \((?P<pct>\d+)%\)",
         "使用 {uses} 回 · 成功 {ok} 回（{pct}%）"),
        (r"(?P<avg>\d+\.\d) · (?P<count>\d+) ratings? · you: (?P<mine>\d+)",
         "{avg} · {count} 件の評価 · あなた：{mine}"),
        (r"(?P<avg>\d+\.\d) · (?P<count>\d+) ratings?", "{avg} · {count} 件の評価"),
    ),
    "ko": (
        # "Level N" is ambiguous; callers use t() templates instead.
        (r"Lv (?P<level>\d+)", "레벨 {level}"),
        (r"Daily (?P<day>\d{4}-\d{2}-\d{2})", "데일리 {day}"),
        (r"Ln (?P<line>\d+)", "{line} 행"),
        (r"Hint (?P<page>\d+) / (?P<total>\d+)", "힌트 {page} / {total}"),
        (r"Page (?P<page>\d+) / (?P<total>\d+)", "{page} / {total} 페이지"),
        (r"Tutorial (?P<step>\d+) / (?P<total>\d+)", "튜토리얼 {step} / {total}"),
        (r"Section (?P<section>\d+) / (?P<total>\d+)", "구역 {section} / {total}"),
        (r"LV(?P<level>\d+)", "{level}단계"),
        (r"Mass: (?P<mass>[\d.]+) kg", "질량: {mass} kg"),
        (r"Undefined at launch point \((?P<x>-?[\d.]+), (?P<y>-?[\d.]+)\)",
         "발사 지점 ({x}, {y})에서 정의되지 않음"),
        (r"Streak bonus \+(?P<xp>\d+) \((?P<days>\d+) days?\)", "연속 보너스 +{xp} ({days}일)"),
        (r"(?P<n>\d+) (?:life|lives) left · back to start", "남은 목숨 {n}개 · 시작 지점으로"),
        (r"(?P<n>\d+) (?:life|lives) left · resume from \((?P<x>-?[\d.]+), (?P<y>-?[\d.]+)\)",
         "남은 목숨 {n}개 · ({x}, {y})에서 다시 시작"),
        (r"Daily (?P<day>\d{4}-\d{2}-\d{2}) · section (?P<n>\d+)/(?P<total>\d+)",
         "데일리 {day} · 구역 {n}/{total}"),
        (r"uses (?P<uses>\d+) · users (?P<users>\d+)", "사용 {uses}회 · 사용자 {users}명"),
        (r"Uses (?P<uses>\d+) · successful (?P<ok>\d+) \((?P<pct>\d+)%\)",
         "사용 {uses}회 · 성공 {ok}회 ({pct}%)"),
        (r"(?P<avg>\d+\.\d) · (?P<count>\d+) ratings? · you: (?P<mine>\d+)",
         "{avg} · {count}개 평가 · 내 평점: {mine}"),
        (r"(?P<avg>\d+\.\d) · (?P<count>\d+) ratings?", "{avg} · {count}개 평가"),
    ),
}

# Add new locales here.  Missing entries deliberately fall back to the
# original English string, so a partial translation never breaks the UI.
_CATALOGS: dict[str, Mapping[str, str]] = {
    "zh-TW": {
        # Bulk translations (hints, story, achievements, statuses, ...) live in
        # their own module so this file stays about language selection and
        # lookup.  Explicit entries below override them when a shorter or more
        # context-appropriate wording is needed.
        **ZH_TW,
        "Start": "開始", "Quit": "離開", "Login": "登入", "Account": "帳號",
        "Replays": "重播紀錄", "Achievements": "成就", "Settings": "設定",
        "Language": "語言", "Language Settings": "語言設定",
        "Choose the language used by Vector Drift.": "選擇 Vector Drift 使用的語言。",
        "Back": "返回", "Main Menu": "主選單", "Levels": "關卡", "Shop": "商店",
        "Daily": "每日挑戰", "Level Editor": "關卡編輯器", "Block Workshop": "積木工作坊",
        "Tutorial": "教學", "Cancel": "取消", "Save": "儲存", "Play": "開始遊玩",
        "Pause": "暫停", "Resume": "繼續", "Retry": "再試一次",
        "Prev": "上一頁", "Exit": "離開", "Buy": "購買",
        "Continue": "繼續", "Close": "關閉", "Delete": "刪除",
        "Apply": "套用", "Shape the field, guide the ship": "塑造力場，引導飛船",
        "Enter: launch   L: login/account   Ctrl+M: mute": "Enter：開始   L：登入／帳號   Ctrl+M：靜音",
        "English": "English", "繁體中文": "繁體中文",
        "日本語": "日本語", "한국어": "한국어",   # native names, never translated
        "ACCOUNT": "帳號", "SHOP": "商店", "REPLAY": "重播", "REPLAYS": "重播紀錄",
        "MISSION COMPLETE": "任務完成", "ACHIEVEMENT UNLOCKED": "解鎖成就",
        "LEVEL UP": "等級提升", "Level": "關卡", "Time": "時間", "Position": "位置",
        "Velocity": "速度", "Force": "力", "Force formula": "力的公式", "Ship": "飛船",
        "Record": "紀錄", "Last flight": "上次飛行", "Attempts": "嘗試次數",
        "Lives left": "剩餘生命", "Total flight time": "總飛行時間",
        "Coins earned": "獲得金幣", "XP earned": "獲得 XP", "Price": "價格",
        "Owned": "已擁有",
        "No launch records saved yet.": "尚未儲存任何飛行紀錄。",
        "slow down": "減速", "speed up": "加速", "Refresh": "重新整理",
        "Refresh profile": "重新整理個人資料", "Logout": "登出", "Display name": "顯示名稱",
        "Status": "狀態", "Sync": "同步", "User": "使用者", "Records": "紀錄",
        "Change Account Name": "更改帳號名稱", "change name": "更改名稱",
        "new name": "新名稱", "save": "儲存", "cancel": "取消",
        "Delete local data": "刪除本機資料", "Email": "電子郵件", "Password": "密碼",
        "Confirm password": "確認密碼", "Create account": "建立帳號", "Confirm": "確認",
        "Forgot password": "忘記密碼", "Sign in": "登入", "Sign up": "註冊",
        "Use Local": "使用本機資料", "Use Cloud": "使用雲端資料",
        "Paused": "已暫停", "Restart": "重新開始", "Abort flight": "中止飛行",
        "Music: On": "音樂：開", "Music: Off": "音樂：關",
        "Sound: On": "音效：開", "Sound: Off": "音效：關",
        "Quit VectorDrift?": "要離開 Vector Drift 嗎？", "Skip": "跳過",
        "Hint": "提示", "Show answer": "顯示答案", "Show the answer?": "要顯示答案嗎？",
        "No problems": "沒有問題", "PROBLEMS": "問題", "Element guide": "元素指南",
        "Click a row to watch": "點擊項目觀看示範", "Obstacles": "障礙物",
        "Rock": "岩石", "Portals": "傳送門", "Black / white hole": "黑洞／白洞",
        "Pickups": "拾取物", "Shockwave": "震波", "Extratime": "延長時間",
        "Unbound": "解除邊界", "Shield": "護盾", "Start playing": "開始遊玩",
        "Fly home": "飛回家", "Time's up": "時間到", "Out of bounds": "超出範圍",
        "Help": "說明", "OK": "確定", "ARRIVED": "已抵達", "HOLD": "暫停等待",
        "DESCRIPTION": "說明", "TAGS": "標籤", "AVERAGE RATING": "平均評分",
        "NAME": "名稱", "Functions": "函數", "Public Levels": "公開關卡",
        "Import": "匯入", "Favorite": "收藏", "Edit": "編輯", "Upload": "上傳",
        "Search": "搜尋", "Reset": "重設", "Previous": "上一頁", "Next": "下一頁",
        "Loading...": "載入中…", "Coming soon": "即將推出", "Locked": "尚未解鎖",
        "Rocks bounce the ship off. The bounce keeps its speed.": "岩石會彈開飛船，反彈後會保持速率。",
        "Enter the black hole, come out of the white hole, at the same speed.": "進入黑洞後會從白洞出來，速率維持不變。",
        "Blasts every rock within 3 m.": "摧毀 3 m 內的所有岩石。",
        "Adds 3 seconds to this flight.": "本次飛行增加 3 秒。",
        "For the rest of this life the ship can leave the map.": "在這條生命剩餘期間，飛船可以飛出地圖。",
        "Lasts 3 s. Stops the next hit: pass through one rock...": "持續 3 秒。抵擋下一次碰撞：穿過一塊岩石…",
        "...or bounce off the map edge once.": "…或在地圖邊緣反彈一次。",
        "Home! Reach the planet to clear a level.": "到家了！抵達星球即可通關。",
        # object_guide.py — hover notes on map objects during play
        "Planet": "星球", "Checkpoint": "檢查點", "Launch point": "發射點",
        "Reach the planet to clear the level.": "抵達星球即可通關。",
        "Reaching it moves you to the next section and restores one life. "
        "It becomes the next launch point.": "抵達後會進入下一區段並恢復一條生命，同時成為下一次的發射點。",
        "Your ship launches here from rest.": "飛船從這裡由靜止出發。",
        "Restores one life, up to the level's maximum.": "恢復一條生命，最多至關卡上限。",
        "Collects one coin.": "獲得一枚金幣。",
        "Lasts 3 s. Stops the next hit: pass through one rock or bounce off the map edge once.":
            "持續 3 秒，抵擋下一次碰撞：穿過一塊岩石，或在地圖邊緣反彈一次。",
        "It flew on from where it stopped.": "飛船會從停止的位置繼續飛行。",
        "Out of bounds. The ship left the map.": "超出範圍，飛船已離開地圖。",
        "Main engine offline. Fuel: zero.": "主引擎離線。燃料：零。",
        "No thrust. Home is out of reach.": "沒有推力，家園遙不可及。",
        "Broadcasting on all frequencies… Can anyone hear me?": "正在向所有頻率廣播…有人聽得到嗎？",
        "Someone answers. Not a ship. Not a station. The one who shapes space itself.": "有人回應了。不是飛船，也不是太空站，而是塑造空間本身的存在。",
        "You can bend space… You are the Cosmic Architect.": "你能扭曲空間…你就是宇宙建築師。",
        "I can't move on my own. Write the field, Architect. Guide me home.": "我無法自行移動。建築師，寫下力場，引導我回家。",
        "SHIP": "飛船",
        "Daily Challenge": "每日挑戰",
        # Parameterized templates: translate the English template first, then
        # fill the placeholders (see t() below).  Reordering is allowed here.
        "Player level {level}": "等級 {level}",
        # Both render as "Level N" in English; distinct keys keep the Chinese
        # wording unambiguous (player level vs campaign level).
        "Level {level}": "等級 {level}",
        "Campaign level {level}": "第 {level} 關",
        "Owned ×{count}": "已擁有 ×{count}",
        "+{coins} coins": "+{coins} 金幣",
        "+{coins} coin": "+{coins} 金幣",
        "plays {plays} · clears {clears} · players {players}":
            "遊玩 {plays} 次 · 通關 {clears} 次 · 玩家 {players} 人",
    },
    "ja": JA,
    "ko": KO,
}


# Many call sites build a message with an f-string and draw it directly, so
# translate() receives the *formatted* text ("Show today's answer for 10
# coins? ...") rather than the catalog's template key ("... {price} ...").
# Build reverse patterns from those template keys once so such messages are
# translated too.  The explicit _PATTERNS above still take precedence; these
# patterns are only a fallback, and a malformed translation is skipped.
_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_.]*)(?::[^}]*)?\}")
# A few placeholders hold a UI noun rather than arbitrary data ("community
# {label}", "this {where}").  Their values are catalog keys in their own right,
# so translate them too; error text and user-supplied names stay untouched.
_LABEL_PLACEHOLDERS = frozenset({"label", "item", "where", "which"})
# (is_literal, literal text or group name, source placeholder name)
_Pieces = list[tuple[bool, str, str]]
_TEMPLATE_PATTERNS: dict[str, dict[str, list[tuple[re.Pattern[str], _Pieces]]]] = {}
# A reference to another campaign level in hint text: {level:ID}, ID being
# the level's id (its identity in saves).  The player sees "Level N" with the
# level's current number, so the text stays right when levels are reordered.
# See render_level_tags / hint_text.
LEVEL_TAG_RE = re.compile(r"\{level:(\d+)\}")


def _build_template_patterns() -> None:
    """Index catalog templates by a literal anchor for fast lookup."""
    for language, catalog in _CATALOGS.items():
        index: dict[str, list[tuple[re.Pattern[str], _Pieces]]] = {}
        for key, value in catalog.items():
            if "{" not in key or "{" not in value:
                continue
            if LEVEL_TAG_RE.search(key):
                # Hint text with {level:ID} tags is looked up by its exact
                # key; a tag is not a value to capture from rendered text.
                continue
            names: list[str] = []
            regex_parts: list[str] = []
            literals: list[str] = []
            last = 0
            for match in _PLACEHOLDER_RE.finditer(key):
                regex_parts.append(re.escape(key[last:match.start()]))
                literals.append(key[last:match.start()])
                names.append(match.group(1))
                # A captured value must not cross a sentence boundary: without
                # this guard, a template could swallow a following sentence and
                # produce a half-translated hybrid.
                regex_parts.append(r"(?P<g%d>(?:(?!\.\s).)+?)" % (len(names) - 1))
                last = match.end()
            regex_parts.append(re.escape(key[last:]))
            literals.append(key[last:])
            if not names:
                continue
            # The translated value may reorder placeholders; map by name.
            pieces: _Pieces = []
            last = 0
            used: set[str] = set()
            for match in _PLACEHOLDER_RE.finditer(value):
                name = match.group(1)
                if name not in names:
                    break
                pieces.append((True, value[last:match.start()], ""))
                pieces.append((False, f"g{names.index(name)}", name))
                used.add(name)
                last = match.end()
            else:
                if used != set(names):
                    continue
                pieces.append((True, value[last:], ""))
                anchor = max(literals, key=len)
                if len(anchor) < 3:
                    continue
                compiled = re.compile("^" + "".join(regex_parts) + "$", re.DOTALL)
                index.setdefault(anchor, []).append((compiled, pieces))
        _TEMPLATE_PATTERNS[language] = index


_build_template_patterns()


def _translate_template(text: str, language: str) -> str | None:
    """Translate a formatted message using a catalog template key, if any."""
    for anchor, patterns in _TEMPLATE_PATTERNS.get(language, {}).items():
        if anchor not in text:
            continue
        for pattern, pieces in patterns:
            match = pattern.fullmatch(text)
            if match is not None:
                rendered = []
                for is_literal, value, name in pieces:
                    if is_literal:
                        rendered.append(value)
                    else:
                        captured = match.group(value)
                        rendered.append(translate(captured) if name in _LABEL_PLACEHOLDERS else captured)
                return "".join(rendered)
    return None


def _settings_path() -> Path:
    return Path.home() / ".vector_drift" / "settings.json"


def _atomic_write(path: Path, text: str) -> None:
    """Write preferences without coupling startup to optional account modules."""
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    except OSError:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def _match_language(candidate: object) -> str | None:
    """The supported language code a locale/tag names, or None.

    Accepts OS spellings (``zh_TW``, ``en-US``, ``zh-Hant`` ...): underscores
    become hyphens, matching is case-insensitive, and a region/script suffix
    falls back to its base language.  Chinese variants map to a supported
    Chinese language when one exists.
    """
    value = str(candidate or "").strip().replace("_", "-").lower()
    if not value:
        return None
    supported = {code.lower(): code for code in SUPPORTED_LANGUAGES}
    if value in supported:
        return supported[value]
    base = value.split("-", 1)[0]
    if base in supported:
        return supported[base]
    # e.g. zh-CN / zh-Hans / zh -> a supported zh-* language (zh-TW today).
    if value.startswith("zh"):
        for code in SUPPORTED_LANGUAGES:
            if code.lower().startswith("zh"):
                return code
    # Two-letter locale spellings some platforms use for Japanese/Korean.
    aliases = {"jp": "ja", "kr": "ko"}
    if base in aliases and aliases[base] in supported:
        return supported[aliases[base]]
    return None


def system_language() -> str:
    """Return the closest supported language for the operating system locale."""
    candidates = []
    if sys.platform == "win32":
        try:
            import ctypes
            buffer = ctypes.create_unicode_buffer(85)
            if ctypes.windll.kernel32.GetUserDefaultLocaleName(buffer, len(buffer)):
                candidates.append(buffer.value)
        except (AttributeError, OSError):
            pass
    try:
        candidates.append(locale.getlocale()[0])
    except (TypeError, ValueError):
        pass
    for candidate in candidates:
        matched = _match_language(candidate)
        if matched is not None:
            return matched
    return DEFAULT_LANGUAGE


def match_language(language: object) -> str | None:
    """The canonical supported code for any locale spelling, or None.

    Unlike :func:`normalize_language`, an unknown code returns None instead of
    silently becoming English.  Callers that must not overwrite a valid saved
    preference (e.g. profile sync) use this to tell "unsupported" apart from
    "not set".
    """
    return _match_language(language)


def normalize_language(language: object) -> str:
    """A supported language code, or DEFAULT_LANGUAGE for anything unknown."""
    return _match_language(language) or DEFAULT_LANGUAGE


class LanguagePreferences:
    """Local fallback until an account profile supplies a synced preference."""

    def __init__(self, path: Path | None = None, system_locale=None) -> None:
        self.path = Path(path) if path is not None else _settings_path()
        self._system_locale = system_locale or system_language
        self.language = self._load_or_initialize()

    def _load_or_initialize(self) -> str:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8")).get("language")
        except (AttributeError, OSError, ValueError, RecursionError, json.JSONDecodeError):
            value = None
        matched = _match_language(value)
        if matched is not None:
            return matched
        language = normalize_language(self._system_locale())
        self._write(language)
        return language

    def set_language(self, language: str) -> bool:
        matched = _match_language(language)
        if matched is None:
            raise ValueError(f"Unsupported language: {language}")
        changed = matched != self.language
        self.language = matched
        self._write(matched)
        return changed

    def _write(self, language: str) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(self.path, json.dumps({"language": language}, ensure_ascii=False))
        except OSError:
            pass


_preferences: LanguagePreferences | None = None


def preferences() -> LanguagePreferences:
    global _preferences
    if _preferences is None:
        _preferences = LanguagePreferences()
    return _preferences


def set_language(language: str) -> bool:
    return preferences().set_language(language)


def current_language() -> str:
    """The code currently in use; use it to invalidate cached, translated layout."""
    return preferences().language


@lru_cache(maxsize=4096)
def _translate(text: str, language: str) -> str:
    """The lookup pipeline for one string and language (memoized)."""
    translated = _CATALOGS.get(language, {}).get(text)
    if translated is not None:
        return translated
    # Parameterized strings that cannot be enumerated in the catalog. The
    # explicit patterns are tried first (they distinguish ambiguous forms such
    # as "Level N"); the template fallback then covers f-string messages that
    # correspond to catalog keys with {placeholders}. Both loops are anchored
    # to literal text, so ordinary prose returns quickly even on hot HUD paths.
    for pattern, replacement in _PATTERNS.get(language, ()):
        if match := re.fullmatch(pattern, text):
            return replacement.format(**match.groupdict())
    return _translate_template(text, language) or text


def translate(text: object) -> object:
    """Render ``text`` in the current language; unknown strings stay as-is.

    Only string keys are looked up; anything already translated, unknown, or
    not a string is returned unchanged, so calling translate twice is safe.
    The result is memoized per (text, language): the HUD translates hundreds
    of unchanged labels every frame.
    """
    if not isinstance(text, str):
        return text
    if isinstance(text, Verbatim):
        # Player-authored text: show it exactly as supplied.
        return text
    return _translate(text, preferences().language)


def render_level_tags(text: str) -> str:
    """Replace every {level:ID} tag in ``text`` with that level's current name.

    English shows "Level N"; other languages use their catalog's "Campaign
    level {level}" wording ("第 N 關", "第 N ステージ", "N단계").  N is
    data.level_number(ID), the level's place in the campaign today.
    """
    if not isinstance(text, str) or "{level:" not in text:
        return text
    from .data import level_number      # lazy: data does not need i18n
    language = preferences().language
    template = "Level {level}"
    if language != DEFAULT_LANGUAGE:
        template = _CATALOGS.get(language, {}).get("Campaign level {level}", template)
    return LEVEL_TAG_RE.sub(lambda match: template.format(level=level_number(int(match.group(1)))),
                            text)


def hint_text(text: object) -> object:
    """Hint text for display: translated by its tagged key, then the tags filled in."""
    if isinstance(text, Verbatim) or not isinstance(text, str):
        return text
    return render_level_tags(translate(text))


def t(template: str, **values: object) -> str:
    """Translate a parameterized English template, then fill its placeholders.

    Templates are their own English keys, so the untranslated call already
    reads correctly.  Translated catalogs may reword or reorder placeholders;
    if a translation is malformed, the English template is used instead so a
    partially translated catalog can never break the UI.
    """
    language = preferences().language
    translated = _CATALOGS.get(language, {}).get(template, template)
    try:
        return translated.format(**values)
    except (KeyError, IndexError, ValueError, TypeError, AttributeError):
        # A malformed translation (wrong placeholder, bad format spec) must
        # never break the UI: fall back to the English template.
        return template.format(**values)
