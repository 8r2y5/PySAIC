import winreg
from hashlib import md5
from pathlib import Path
from uuid import uuid4

from pysaic.settings import PROJECT_PATH

# Wine and Proton show the Linux disk as drive Z:
LINUX_MACHINE_ID_PATH = Path("Z:/etc/machine-id")
SAVED_USER_ID_PATH = PROJECT_PATH / "irc_user_id.txt"


def get_windows_product_id() -> str | None:
    arch_keys = [0, winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY]
    for arch in arch_keys:
        try:
            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
                0,
                winreg.KEY_READ | arch,
            )
            value, _ = winreg.QueryValueEx(key, "DigitalProductId")
        except (FileNotFoundError, TypeError):
            continue
        # the same for everyone on Linux: Wine has only zeros, Proton a text
        if isinstance(value, bytes) and any(value):
            return value.decode("utf-8", errors="ignore")
    return None


def get_linux_machine_id() -> str | None:
    try:
        return LINUX_MACHINE_ID_PATH.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None


def get_saved_user_id() -> str:
    if not SAVED_USER_ID_PATH.exists():
        SAVED_USER_ID_PATH.write_text(uuid4().hex, encoding="utf-8")
    return SAVED_USER_ID_PATH.read_text(encoding="utf-8")


def get_user_for_irc():
    user_id = (
        get_windows_product_id()
        or get_linux_machine_id()
        or get_saved_user_id()
    )
    return md5(user_id.encode()).hexdigest()[:8]
