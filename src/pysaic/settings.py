import os
import shutil
from datetime import timedelta
from pathlib import Path

from packaging.version import Version

START_OF_ACTOR_CHARACTER = "☻"
END_OF_ACTOR_CHARACTER = "☺"
VERSION = "0.3.0b17"
CURRENT_VERSION = Version(VERSION)
SUPPORTED_SCRIPT_VERSION = (20,)
APP_IDENTITY = f"PySAIC {VERSION}"
AFK_GAME_PING_TASK = "afk_game_ping_task"
AFK_SET_TASK = "afk_set_task"
AFK_TASK_SLEEP_SECONDS = 60
AFK_NO_RESPONSE_TIMEDELTA = timedelta(minutes=3)

# chat history kept for the game; keep equal to MAX_MESSAGE_LOG_LENGTH in
# gamedata/scripts/pysaic_config.script
MAX_MESSAGE_LOG_LENGTH = 50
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

RES_PATH = (GAMEDATA_PATH / ".." / "res").resolve()
if RES_PATH.exists():
    app_data_res = PROJECT_PATH / "res"
    app_data_res.mkdir(parents=True, exist_ok=True)
    # Copy files that are new in this version. Files the player already has
    # are never overwritten, so their own edits survive updates.
    for res_file in RES_PATH.iterdir():
        if res_file.is_file() and not (app_data_res / res_file.name).exists():
            shutil.copy2(res_file, app_data_res / res_file.name)
    RES_PATH = app_data_res

LOCATIONS_FOR_ENUM_PATH = RES_PATH / "locations.yml"
FACTIONS_FOR_ENUM_PATH = RES_PATH / "factions.yml"
THEMES_PATH = PROJECT_PATH / "themes"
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
