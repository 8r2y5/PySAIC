import hashlib
import json
import os
import shutil
import sys
from datetime import timedelta
from pathlib import Path

from packaging.version import Version

START_OF_ACTOR_CHARACTER = "☻"
END_OF_ACTOR_CHARACTER = "☺"
VERSION = "1.0.0"
CURRENT_VERSION = Version(VERSION)
SUPPORTED_SCRIPT_VERSION = (21,)
APP_IDENTITY = f"PySAIC {VERSION}"
AFK_GAME_PING_TASK = "afk_game_ping_task"
AFK_SET_TASK = "afk_set_task"
AFK_TASK_SLEEP_SECONDS = 60
AFK_NO_RESPONSE_TIMEDELTA = timedelta(minutes=3)

# chat history kept for the game; keep equal to MAX_MESSAGE_LOG_LENGTH in
# gamedata/scripts/pysaic_config.script
MAX_MESSAGE_LOG_LENGTH = 100
# messages that arrived while the game was away (AFK, loading a save,
# changing map) are shown again as new ones, at most this many; the older
# ones only go to the history
MISSED_MESSAGES_POPUP_LIMIT = 15

# logs
MAX_BYTES = 2 * 1024 * 1024  # 2 mb
NUMBER_OF_BACKUPS = 2

# paths
avatar_images_path = (
    Path(os.path.abspath(os.path.dirname(__file__))) / "avatar"
)
# Frozen exe: use its own folder, not the working directory, which is
# C:\Windows when Windows starts it from a toast click (pysaic:// link)
if getattr(sys, "frozen", False):
    WORKDIR = Path(sys.executable).resolve().parent
else:
    WORKDIR = Path(os.getcwd())
PROJECT_PATH = Path(os.environ["APPDATA"]) / "PySAIC"
PROJECT_PATH.mkdir(parents=True, exist_ok=True)

# If running from src/pysaic directory, this only happens during development
if WORKDIR.parts[-2:] == ("src", "pysaic"):
    WORKDIR = (WORKDIR / ".." / "..").resolve()
    GAMEDATA_PATH = (WORKDIR / "gamedata").resolve()

elif (WORKDIR / "gamedata").exists():
    GAMEDATA_PATH = (WORKDIR / "gamedata").resolve()

else:
    # this happens during exe runtime
    GAMEDATA_PATH = (WORKDIR / ".." / "gamedata").resolve()

# res files that belong to the player (their own names, or files the app
# rewrites itself): copied only when missing, never replaced by an update
PLAYER_RES_FILES = frozenset(
    {"death_regions_custom.xml", "locations.yml", "factions.yml"}
)
# remembers the hash of every shipped res file as it was last copied, so an
# update can tell a file the player edited from one they never touched
RES_HASHES_FILE = "res_hashes.json"


def _file_hash(file_path: Path) -> str:
    return hashlib.sha256(file_path.read_bytes()).hexdigest()


def update_res_files(shipped_res: Path, app_data_res: Path) -> None:
    """
    Copy shipped res files to the player's res folder. New files are copied,
    files the player never edited are replaced when an update changes them,
    edited files and PLAYER_RES_FILES are left alone.
    """
    app_data_res.mkdir(parents=True, exist_ok=True)
    hashes_path = app_data_res / RES_HASHES_FILE
    try:
        copied_hashes = json.loads(hashes_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # first start with this feature: any file that differs from the
        # shipped one is replaced once
        copied_hashes = {}
    if not isinstance(copied_hashes, dict):
        copied_hashes = {}
    hashes_before = dict(copied_hashes)

    for shipped_file in shipped_res.iterdir():
        if not shipped_file.is_file() or shipped_file.name == RES_HASHES_FILE:
            continue
        installed_file = app_data_res / shipped_file.name
        if not installed_file.exists():
            shutil.copy2(shipped_file, installed_file)
            copied_hashes[shipped_file.name] = _file_hash(shipped_file)
            continue
        if shipped_file.name in PLAYER_RES_FILES:
            continue
        shipped_hash = _file_hash(shipped_file)
        installed_hash = _file_hash(installed_file)
        if installed_hash == shipped_hash:
            copied_hashes[shipped_file.name] = shipped_hash
            continue
        last_copied_hash = copied_hashes.get(shipped_file.name)
        if last_copied_hash is None or installed_hash == last_copied_hash:
            shutil.copy2(shipped_file, installed_file)
            copied_hashes[shipped_file.name] = shipped_hash

    if copied_hashes != hashes_before or not hashes_path.exists():
        hashes_path.write_text(
            json.dumps(copied_hashes, indent=1, sort_keys=True),
            encoding="utf-8",
        )


RES_PATH = (GAMEDATA_PATH / ".." / "res").resolve()
if RES_PATH.exists():
    app_data_res = PROJECT_PATH / "res"
    update_res_files(RES_PATH, app_data_res)
    RES_PATH = app_data_res

LOCATIONS_FOR_ENUM_PATH = RES_PATH / "locations.yml"
FACTIONS_FOR_ENUM_PATH = RES_PATH / "factions.yml"
THEMES_PATH = PROJECT_PATH / "themes"


def find_shared_path(name: str, environment_variable: str) -> Path:
    """Files players and mod packs share (bounty rules and prices), never
    in config.yml: the environment variable if set, else next to the app,
    the folder above it, then AppData."""
    if chosen := os.environ.get(environment_variable, "").strip():
        return Path(chosen)
    for folder in (WORKDIR, WORKDIR.parent):
        if (folder / name).exists():
            return folder / name
    return PROJECT_PATH / name


# bounty rule profiles (the player lists in them stay in config.yml)
BOUNTY_RULES_PATH = find_shared_path("bounty_rules.yml", "PYSAIC_BOUNTY_RULES")
# one file per bounty price profile, easy to share
BOUNTY_PRICES_PATH = find_shared_path("bounty_prices", "PYSAIC_BOUNTY_PRICES")
# local chat history (messages and who sent them)
HISTORY_DB_PATH = PROJECT_PATH / "history.db"

ANOMALY_DIR_PATH = (os.environ.get("ANOMALY_DIR_PATH") or "").strip()
if ANOMALY_DIR_PATH:
    ANOMALY_DIR_PATH = Path(ANOMALY_DIR_PATH)
DEBUG = os.environ.get("PYSAIC_DEBUG", "0") == "1"


def get_log_config():
    log_dir = os.path.join(PROJECT_PATH, "logs")
    log_file_path = os.path.join(log_dir, "pysaic.log")
    error_log_file_path = os.path.join(log_dir, "pysaic_error.log")
    reader_log_file_path = os.path.join(log_dir, "pysaic_reader.log")

    if not os.path.exists(log_dir):
        os.makedirs(log_dir)

    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "format": "%(asctime)s - %(levelname)-9s - %(name)-30s - %(message)s"
            }
        },
        "handlers": {
            "default": {
                "level": "DEBUG",
                "formatter": "standard",
                "class": "logging.StreamHandler",
            },
            "app": {
                "level": "DEBUG",
                "formatter": "standard",
                "class": "pysaic.log.handlers.PySAICRotatingFileHandler",
                "filename": log_file_path,
                "maxBytes": MAX_BYTES,
                "backupCount": NUMBER_OF_BACKUPS,
            },
            "error": {
                "level": "ERROR",
                "formatter": "standard",
                "class": "pysaic.log.handlers.PySAICRotatingFileHandler",
                "filename": error_log_file_path,
                "maxBytes": MAX_BYTES,
                "backupCount": NUMBER_OF_BACKUPS,
            },
            "reader_log": {
                "level": "INFO",
                "formatter": "standard",
                "class": "pysaic.log.handlers.PySAICRotatingFileHandler",
                "filename": reader_log_file_path,
                "maxBytes": MAX_BYTES,
                "backupCount": NUMBER_OF_BACKUPS,
            },
        },
        "loggers": {
            "pysaic": {
                "handlers": ["default", "app", "error"],
                "level": "INFO",
                "propagate": True,
            },
            "pysaic.tasks.outgoing_queue": {
                "handlers": ["default", "app", "error"],
                "level": "INFO",
                "propagate": False,
            },
            "pysaic.script_reader": {
                "handlers": ["default", "reader_log"],
                "level": "INFO",
                "propagate": False,
            },
            "pysaic.ui.options": {
                "handlers": ["default"],
                "level": "INFO",
                "propagate": False,
            },
            "pysaic.ui.hyper_links": {
                "handlers": ["default"],
                "level": "INFO",
                "propagate": False,
            },
            "pysaic.controllers.game": {
                "handlers": ["default"],
                "level": "INFO",
                "propagate": False,
            },
            "pysaic.irc_protocol": {
                "handlers": ["default", "app", "error"],
                "level": "INFO",
                "propagate": False,
            },
            "pysaic.router": {
                "handlers": ["default", "app", "error"],
                "level": "INFO",
                "propagate": False,
            },
            "pysaic.use_cases": {
                "handlers": ["default", "app", "error"],
                "level": "INFO",
                "propagate": False,
            },
        },
    }
