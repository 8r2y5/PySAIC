import argparse
import getpass
import logging
import os
import shutil
import subprocess
import sys
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import py7zr
import PyInstaller.__main__
from PIL import Image

from pysaic.avatar.avatar_maker import generate_avatar
from pysaic.settings import VERSION

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)


class BuildContext:
    """
    Maintains the shared state and configuration for the build pipeline.
    """

    def __init__(self, args: argparse.Namespace):
        self.root_dir = Path(__file__).parent.absolute()
        self.dist_path = Path("dist")
        self.upx_path = self.root_dir / "upx"

        nice_datetime = datetime.now(tz=UTC).strftime("%Y-%m-%d %H_%M_%S")
        self.result_name = f"pysaic-{VERSION} {nice_datetime}"
        self.archive_filename = f"{self.result_name}.7z"

        # Store all parsed arguments for strategies to access
        self.args = args

        # Filled in by CodeSigningCheckStrategy when the exe should be signed
        self.signing: "SigningConfig | None" = None


class BuildStrategy(ABC):
    """
    Abstract Base Class for all build phases.
    """

    @abstractmethod
    def add_arguments(self, parser: argparse.ArgumentParser):
        """Adds arguments specific to this strategy to the argparse parser."""
        pass

    @abstractmethod
    def execute(self, ctx: BuildContext) -> None:
        pass


class SetupDirectoryStrategy(BuildStrategy):
    """
    Prepares a clean distribution directory unless skipping compilation,
    in which case we preserve the existing build for partial asset updates.
    """

    def add_arguments(self, parser: argparse.ArgumentParser):
        parser.add_argument(
            "--skip-build",
            action="store_true",
            dest="skip_build",
            default=False,
            help="Skip PyInstaller compilation step (re-use existing exe package to speed up script tuning).",
        )

    def execute(self, ctx: BuildContext) -> None:
        if ctx.args.skip_build:
            self._restore_built_exe(ctx.dist_path)
            logger.info(
                "Skipping full directory wipe to preserve existing executable."
            )
            # Clean up everything except the exe folder and old archives
            for item in ctx.dist_path.iterdir():
                if item.name != "pysaic" and not item.name.endswith(".7z"):
                    if item.is_file():
                        item.unlink()
                    else:
                        shutil.rmtree(item)
            return

        if ctx.dist_path.exists():
            logger.info(f"Removing old {ctx.dist_path} directory")
            shutil.rmtree(ctx.dist_path)
        ctx.dist_path.mkdir(exist_ok=True)

    @staticmethod
    def _restore_built_exe(dist_path: Path) -> None:
        """
        A finished build has moved dist/pysaic into dist/00_Core. Move it
        back, or stop before anything is deleted when there is no exe.
        """
        exe_dir = dist_path / "pysaic"
        if (exe_dir / "pysaic.exe").is_file():
            return
        packaged_exe_dir = dist_path / "00_Core" / "pysaic"
        if not (packaged_exe_dir / "pysaic.exe").is_file():
            raise SystemExit(
                f"--skip-build: no pysaic.exe in {exe_dir} or "
                f"{packaged_exe_dir}. Run a build without --skip-build first."
            )
        if exe_dir.exists():
            shutil.rmtree(exe_dir)
        shutil.move(packaged_exe_dir, exe_dir)


class PyInstallerBuildStrategy(BuildStrategy):
    """
    Handles executable compilation using PyInstaller.
    """

    EXCLUDED_MODULES = [
        "py7zr",
        "unittest",
        "pydoc",
        "setuptools",
        "pip",
        "distutils",
        "bleak",
        "pyinstaller",
        "ipdb",
        "ipython",
        "ruff",
        "black",
        "mccabe",
        "pytest-asyncio",
        "distribute",
        # Pulled in by optional imports only (PIL, aiohttp); pysaic uses none
        "numpy",
        "brotli",
        "backports.zstd",
        "doctest",
        "PIL._avif",
        "PIL.AvifImagePlugin",
        "PIL._webp",
        "PIL.WebPImagePlugin",
    ]

    def add_arguments(self, parser: argparse.ArgumentParser):
        # This strategy doesn't need specific arguments, as skip_build is handled by SetupDirectoryStrategy
        pass

    def execute(self, ctx: BuildContext) -> None:
        if (
            ctx.args.skip_build
        ):  # Changed from ctx.skip_exe_build to ctx.args.skip_build
            logger.info(">>> Skipping PyInstaller build compilation.")
            return

        logger.info("Building PyInstaller executable...")

        pyinstaller_args = [
            "--noconsole",
            "-F",
            "--noconfirm",
            "--name=pysaic",
            "--add-data=src\\pysaic\\crc_strings\\fnames.xml;pysaic\\crc_strings",
            "--add-data=src\\pysaic\\crc_strings\\snames.xml;pysaic\\crc_strings",
            "--add-data=src\\pysaic\\ui\\pysaic_icon.ico;pysaic\\ui",
            "--add-data=src\\pysaic\\avatar\\layers;pysaic\\avatar\\layers",
            "--add-data=src\\pysaic\\ui\\JetBrainsMono-Regular.ttf;pysaic\\ui",
            "-i=src\\pysaic\\ui\\pysaic_icon.ico",
            "--collect-all=ssl",
            "--hidden-import=ssl",
            f"--upx-dir={ctx.upx_path}",
            "--upx-exclude=python3.dll",
            ".\\src\\pysaic\\main.py",
        ] + [f"--exclude-module={m}" for m in self.EXCLUDED_MODULES]

        PyInstaller.__main__.run(pyinstaller_args)

        # Organize the generated executable
        exe_src = ctx.dist_path / "pysaic.exe"
        if exe_src.exists():
            pysaic_dir = ctx.dist_path / "pysaic"
            pysaic_dir.mkdir(exist_ok=True)
            shutil.move(str(exe_src), str(pysaic_dir / "pysaic.exe"))


# --- Code signing -----------------------------------------------------------
#
# The exe is signed from a .pfx file (never from the Windows cert store, so
# an old or expired cert in the store can't be picked by accident).
#
#   PYSAIC_PFX       path to the .pfx (default: DEFAULT_PFX_PATH below)
#   PYSAIC_PFX_PASS  its password (asked interactively when not set)
#   PYSAIC_SIGNTOOL  optional full path to signtool.exe

DEFAULT_PFX_PATH = (Path(".") / "pysaic.pfx").absolute()
TIMESTAMP_URL = "http://timestamp.digicert.com"
CERT_WARN_DAYS = 60
SIGN_ATTEMPTS = 3

REGENERATE_HELP = r"""
To make a new self-signed code signing certificate, run in PowerShell:

  $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject "CN=PySAIC" `
      -KeyAlgorithm RSA -KeyLength 3072 -HashAlgorithm SHA256 `
      -CertStoreLocation Cert:\CurrentUser\My -NotAfter (Get-Date).AddYears(3)
  $pw = Read-Host -AsSecureString "New PFX password"
  Export-PfxCertificate -Cert $cert -FilePath "{pfx}" -Password $pw `
      -CryptoAlgorithmOption AES256_SHA256
  Remove-Item "Cert:\CurrentUser\My\$($cert.Thumbprint)"

Then set PYSAIC_PFX_PASS to the new password and run the build again.
"""


class SigningError(RuntimeError):
    pass


@dataclass
class SigningConfig:
    signtool: Path
    pfx_path: Path
    pfx_password: str
    subject: str
    not_after: datetime


def _version_key(name: str) -> tuple[int, ...]:
    return tuple(
        int(part) if part.isdigit() else 0 for part in name.split(".")
    )


def find_signtool() -> Path:
    env_path = os.environ.get("PYSAIC_SIGNTOOL")
    if env_path:
        path = Path(env_path)
        if not path.is_file():
            raise SigningError(
                f"PYSAIC_SIGNTOOL points to {path}, which does not exist."
            )
        return path

    on_path = shutil.which("signtool")
    if on_path:
        return Path(on_path)

    program_files = os.environ.get(
        "ProgramFiles(x86)", r"C:\Program Files (x86)"
    )
    kits_bin = Path(program_files) / "Windows Kits" / "10" / "bin"
    candidates = sorted(
        kits_bin.glob("10.*/x64/signtool.exe"),
        key=lambda p: _version_key(p.parent.parent.name),
    )
    if candidates:
        return candidates[-1]

    raise SigningError(
        "signtool.exe not found. Install the Windows SDK signing tools, or "
        "set PYSAIC_SIGNTOOL to the full path of signtool.exe."
    )


def _read_pfx_with_cryptography(
    pfx_path: Path, password: str
) -> tuple[str, datetime]:
    from cryptography.hazmat.primitives.serialization import pkcs12

    key, cert, _ = pkcs12.load_key_and_certificates(
        pfx_path.read_bytes(), password.encode() if password else None
    )
    if cert is None:
        raise SigningError(f"{pfx_path} contains no certificate.")
    if key is None:
        raise SigningError(
            f"{pfx_path} has no private key. Export it again with the "
            "private key included (Export-PfxCertificate does this)."
        )
    not_after = getattr(cert, "not_valid_after_utc", None)
    if not_after is None:  # cryptography < 42
        not_after = cert.not_valid_after.replace(tzinfo=UTC)
    return cert.subject.rfc4514_string(), not_after


def _read_pfx_with_powershell(
    pfx_path: Path, password: str
) -> tuple[str, datetime]:
    # Path and password go through env vars so the password never ends up
    # on a command line.
    script = (
        "$ErrorActionPreference = 'Stop';"
        "$c = New-Object System.Security.Cryptography.X509Certificates"
        ".X509Certificate2($env:PYSAIC_CHECK_PFX, $env:PYSAIC_CHECK_PASS);"
        "if (-not $c.HasPrivateKey) { throw 'The pfx has no private key.' };"
        "$c.Subject;"
        "$c.NotAfter.ToUniversalTime().ToString('yyyy-MM-dd HH:mm:ss')"
    )
    env = dict(
        os.environ,
        PYSAIC_CHECK_PFX=str(pfx_path),
        PYSAIC_CHECK_PASS=password,
    )
    try:
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SigningError(
            f"Could not run PowerShell to read the pfx: {e}"
        ) from e

    lines = [ln.strip() for ln in result.stdout.splitlines() if ln.strip()]
    if result.returncode != 0 or len(lines) < 2:
        details = (result.stderr or result.stdout).strip()
        raise SigningError(
            f"Could not open {pfx_path}. Wrong password, or not a valid "
            f".pfx file.\n{details}"
        )
    not_after = datetime.strptime(lines[-1], "%Y-%m-%d %H:%M:%S")
    return lines[-2], not_after.replace(tzinfo=UTC)


def read_pfx_certificate(
    pfx_path: Path, password: str
) -> tuple[str, datetime]:
    """Returns (subject, expiry in UTC) of the certificate in the pfx."""
    try:
        return _read_pfx_with_cryptography(pfx_path, password)
    except ImportError:
        logger.info("cryptography not installed, reading pfx via PowerShell")
    except ValueError as e:
        # Wrong password, or an older pfx encryption that OpenSSL 3 won't
        # open. PowerShell reads both kinds, so let it have a go.
        logger.info(
            f"cryptography could not open the pfx ({e}), trying PowerShell"
        )
    except OSError as e:
        raise SigningError(f"Could not read {pfx_path}: {e}") from e
    return _read_pfx_with_powershell(pfx_path, password)


def load_signing_config() -> SigningConfig:
    pfx_path = Path(os.environ.get("PYSAIC_PFX") or DEFAULT_PFX_PATH)
    if not pfx_path.is_file():
        raise SigningError(
            f"Certificate file {pfx_path} not found. Set PYSAIC_PFX to the "
            "path of your .pfx, or build with --no-sign.\n"
            + REGENERATE_HELP.format(pfx=pfx_path)
        )

    password = os.environ.get("PYSAIC_PFX_PASS")
    if password is None:
        if not sys.stdin.isatty():
            raise SigningError(
                "PYSAIC_PFX_PASS is not set. Set it to the pfx password."
            )
        password = getpass.getpass(f"Password for {pfx_path}: ")

    signtool = find_signtool()
    subject, not_after = read_pfx_certificate(pfx_path, password)

    remaining = not_after - datetime.now(tz=UTC)
    expiry_text = not_after.strftime("%Y-%m-%d")
    if remaining <= timedelta(0):
        raise SigningError(
            f"The certificate in {pfx_path} ({subject}) expired on "
            f"{expiry_text}.\n" + REGENERATE_HELP.format(pfx=pfx_path)
        )
    if remaining < timedelta(days=CERT_WARN_DAYS):
        logger.warning(
            f"WARNING: code signing certificate {subject} expires on "
            f"{expiry_text} ({remaining.days} days left). Make a new one "
            "soon:\n" + REGENERATE_HELP.format(pfx=pfx_path)
        )
    else:
        logger.info(
            f"Code signing certificate {subject} valid until {expiry_text}"
        )

    return SigningConfig(signtool, pfx_path, password, subject, not_after)


class CodeSigningCheckStrategy(BuildStrategy):
    """
    Checks the signing certificate before the slow PyInstaller build, so an
    expired or unreadable pfx fails the build straight away.
    """

    def add_arguments(self, parser: argparse.ArgumentParser):
        parser.add_argument(
            "--no-sign",
            action="store_true",
            dest="skip_sign",
            default=False,
            help="Don't code sign pysaic.exe.",
        )

    def execute(self, ctx: BuildContext) -> None:
        if ctx.args.skip_sign:
            logger.warning("Code signing disabled (--no-sign).")
            return
        if ctx.args.skip_build:
            logger.info("Not signing: --skip-build reuses the existing exe.")
            return
        try:
            ctx.signing = load_signing_config()
        except SigningError as e:
            raise SystemExit(f"Code signing failed: {e}") from e


class SignExecutableStrategy(BuildStrategy):
    """
    Signs pysaic.exe from the pfx with a SHA256 signature and an RFC 3161
    timestamp, so the signature stays valid after the certificate expires.
    """

    def add_arguments(self, parser: argparse.ArgumentParser):
        pass

    def execute(self, ctx: BuildContext) -> None:
        cfg = ctx.signing
        if cfg is None:
            return

        exe = (ctx.dist_path / "pysaic" / "pysaic.exe").absolute()
        if not exe.is_file():
            raise SystemExit(f"Code signing failed: {exe} not found.")

        cmd = [
            str(cfg.signtool),
            "sign",
            "/f", str(cfg.pfx_path),
            "/p", cfg.pfx_password,
            "/fd", "SHA256",
            "/tr", TIMESTAMP_URL,
            "/td", "SHA256",
            "/d", "PySAIC",
            str(exe),
        ]  # fmt: skip
        logger.info(f"Signing {exe} with {cfg.pfx_path}")
        output = ""
        for attempt in range(1, SIGN_ATTEMPTS + 1):
            result = subprocess.run(cmd, capture_output=True, text=True)
            output = (result.stdout + result.stderr).strip()
            if cfg.pfx_password:
                output = output.replace(cfg.pfx_password, "***")
            if result.returncode == 0:
                logger.info(output)
                return
            # Usually the timestamp server being briefly unreachable
            logger.warning(
                f"signtool failed (attempt {attempt}/{SIGN_ATTEMPTS}):\n"
                f"{output}"
            )
            if attempt < SIGN_ATTEMPTS:
                time.sleep(5)
        raise SystemExit(f"Code signing failed:\n{output}")


class CopyAssetsStrategy(BuildStrategy):
    """
    Copies external mod folders and documents into the build target.
    """

    def add_arguments(self, parser: argparse.ArgumentParser):
        # This strategy doesn't need specific arguments, but provides the hook.
        pass

    def _skip_ignored_files(self, _src, names):
        return [
            name
            for name in names
            if name.endswith(".xcf")
            or name.endswith(".html")
            or name.endswith(".png")
            or name.endswith(".zip")
            or name.endswith(".alao-bak")
        ]

    def execute(self, ctx: BuildContext) -> None:
        logger.info("Copying assets to distribution...")
        items_to_copy = (
            "bin",
            "gamedata",
            "res",
            "LICENSE",
            "README.md",
            "preview1.png",
            "preview2.png",
            "preview3.png",
            "docs",
        )

        for item in items_to_copy:
            src_item = ctx.root_dir / item
            if not src_item.exists():
                continue

            dst_item = ctx.dist_path / item
            if src_item.is_file():
                shutil.copyfile(src_item, dst_item)
            else:
                # the guides in docs show their .png screenshots
                ignore = None if item == "docs" else self._skip_ignored_files
                shutil.copytree(src_item, dst_item, ignore=ignore)


class GenerateAvatarStrategy(BuildStrategy):
    """
    Generates the custom player profile texture directly into the target gamedata.
    """

    def add_arguments(self, parser: argparse.ArgumentParser):
        # This strategy doesn't need specific arguments, but provides the hook.
        pass

    def execute(self, ctx: BuildContext) -> None:
        logger.info("Creating player avatar...")
        avatar_src = ctx.root_dir / "src/pysaic/ui/pysaic_icon.ico"
        avatar_dst = ctx.dist_path / "gamedata/textures/ui/pysaic_player.dds"

        avatar_dst.parent.mkdir(parents=True, exist_ok=True)
        avatar_img = generate_avatar(Image.open(avatar_src))
        avatar_img.save(avatar_dst)


def _paren_balance(line: str) -> int:
    """
    Returns opened minus closed parentheses in a Lua line, ignoring the ones
    inside "..." / '...' strings and after a -- comment.
    """
    depth = 0
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "-" and line.startswith("--", i):
            break
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        i += 1
    return depth


def strip_printf_lines(lines: list[str]) -> list[str]:
    """
    Removes printf statements from Lua source lines, including printf calls
    that continue over several lines (the continuation lines are removed too).
    """
    result = []
    depth = 0
    for line in lines:
        if depth > 0:
            depth += _paren_balance(line)
            continue
        if line.strip().startswith("printf"):
            depth = max(_paren_balance(line), 0)
            continue
        result.append(line)
    return result


def check_lua_syntax(name: str, source: str) -> None:
    """
    Compiles a cleaned script with lupa (if installed) so a broken release
    script fails the build instead of crashing the game.
    """
    try:
        import lupa
    except ImportError:
        logger.warning(f"lupa not installed, skipping syntax check of {name}")
        return
    lua = lupa.LuaRuntime()
    compile_ = lua.eval(
        "function(s, n) local f, e = (loadstring or load)(s, n) return e end"
    )
    error = compile_(source, name)
    if error:
        raise RuntimeError(f"Cleaned script does not compile: {error}")


class CleanScriptsStrategy(BuildStrategy):
    """
    Cleans debug syntax out of production scripts line by line.
    """

    def add_arguments(self, parser: argparse.ArgumentParser):
        parser.add_argument(
            "--no-script-cleaning",
            action="store_true",
            dest="no_script_cleaning",
            default=False,
            help="Skips cleaning scripts line by line",
        )
        parser.add_argument(
            "--no-script-validation",
            action="store_true",
            dest="no_script_validation",
            default=False,
            help="Skips scripts validation.",
        )

    def execute(self, ctx: BuildContext) -> None:
        if ctx.args.no_script_cleaning is True:
            return
        logger.info("Cleaning scripts (removing printf)...")
        # Process files directly inside the dist directory to avoid mutating workspace files
        target_scripts_dir = ctx.dist_path / "gamedata" / "scripts"

        if not target_scripts_dir.exists():
            raise RuntimeError("No scripts dir found.")

        for script_name in os.listdir(target_scripts_dir):
            if script_name.endswith(".script") and "dik_" not in script_name:
                file_path = target_scripts_dir / script_name
                logger.info(f"Cleaning script: {script_name}")

                with open(file_path, "r", encoding="windows-1250") as f:
                    lines = f.readlines()

                cleaned = strip_printf_lines(lines)
                with open(file_path, "w", encoding="windows-1250") as f:
                    f.writelines(cleaned)

                if ctx.args.no_script_validation is False:
                    check_lua_syntax(script_name, "".join(cleaned))


class SignAndFomodStrategy(BuildStrategy):
    """
    Triggers external distribution code signing hooks and sets up FOMOD structures.
    """

    def add_arguments(self, parser: argparse.ArgumentParser):
        # This strategy doesn't need specific arguments, but provides the hook.
        pass

    def execute(self, ctx: BuildContext) -> None:
        logger.info("Copy fomod base files")
        fomod = ctx.root_dir / "fomod"
        if fomod.exists():
            for path in fomod.iterdir():
                shutil.copytree(
                    path, ctx.dist_path / path.name, dirs_exist_ok=True
                )

        logger.info("Moving assets into 00_Core")
        core_dir = ctx.dist_path / "00_Core"
        core_dir.mkdir(exist_ok=True)

        for directory in ("bin", "gamedata", "pysaic", "res"):
            target = ctx.dist_path / directory
            if target.exists():
                shutil.move(str(target), str(core_dir / directory))

        logger.info("Updating info.xml version")
        info_xml_path = ctx.dist_path / "fomod" / "info.xml"
        if info_xml_path.exists():
            text = info_xml_path.read_text(encoding="utf-8")
            text = text.replace("pysaicversion", VERSION)
            info_xml_path.write_text(text, encoding="utf-8")


class ArchivingStrategy(BuildStrategy):
    """
    Compresses the final distribution directory using 7-Zip.
    """

    def add_arguments(self, parser: argparse.ArgumentParser):
        parser.add_argument(
            "--no-archive",
            action="store_true",
            dest="skip_archive",
            default=False,
            help="Skip packing the final environment into a 7z file.",
        )
        parser.add_argument(
            "--compression-level",
            type=int,
            default=9,  # Set default to the highest compression
            choices=range(0, 10),  # 0-9 are valid 7-zip compression levels
            metavar="[0-9]",
            help="Set the 7-zip compression level (0-9). Default is 9 (highest).",
        )

    def execute(self, ctx: BuildContext) -> None:
        if ctx.args.skip_archive:
            logger.info(">>> Skipping final archiving stage.")
            return

        archive_path = ctx.dist_path / ctx.archive_filename
        logger.info(
            f"Creating archive: {ctx.archive_filename} with compression level {ctx.args.compression_level}"
        )

        # Correctly pass compression level using filters
        filters = [
            {"id": py7zr.FILTER_LZMA2, "preset": ctx.args.compression_level}
        ]

        with py7zr.SevenZipFile(
            archive_path, mode="w", filters=filters
        ) as archive:
            for root, _dirs, files in os.walk(ctx.dist_path):
                for f in files:
                    if f.endswith(".zip") or f.endswith(".7z"):
                        continue

                    file_path = Path(root) / f
                    logger.info(
                        f"Compressing: {file_path.relative_to(ctx.dist_path)}"
                    )
                    archive.write(
                        file_path, file_path.relative_to(ctx.dist_path)
                    )

        logger.info(
            f"Build completed successfully. {ctx.archive_filename!r} created."
        )


class GamePortValidator(BuildStrategy):
    def add_arguments(self, parser: argparse.ArgumentParser):
        pass

    def execute(self, ctx: BuildContext) -> None:
        with open(
            Path("src") / "pysaic" / "use_cases" / "local_server.py"
        ) as f:
            for line in f:
                line = line.strip()
                if line.startswith("GAME_PORT ="):
                    var = line.split("=")[1].split(" ")[1].strip()
                    assert var == "8008", line
                    logger.info("GAME_PORT line found and validated")
                    break
            else:
                raise AssertionError("GAME_PORT line not found")

        with open(Path("bin") / "lua" / "pysaic_cm.lua") as f:
            for line in f:
                line = line.strip()
                if line.startswith("socket"):
                    assert (
                        line.split("=")[1].strip()
                        == 'pollnet_raw.open_tcp("127.0.0.1:8008")'
                    ), line
                    logger.info("socket line found and validated")
                    break
            else:
                raise AssertionError("socket line not found")


class BuildPipeline:
    """
    Executes a list of strategy phases in sequence.
    """

    def __init__(self, context: BuildContext):
        self.context = context
        self._strategies = []

    def add_strategy(self, strategy: BuildStrategy) -> "BuildPipeline":
        self._strategies.append(strategy)
        return self

    def run(self) -> None:
        for strategy in self._strategies:
            logger.info(
                "--- Strategy Phase: %s ---", strategy.__class__.__name__
            )
            strategy.execute(self.context)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="PySAIC Mod Build Pipeline System"
    )

    # Define all strategies
    all_strategies = [
        SetupDirectoryStrategy(),
        GamePortValidator(),
        CodeSigningCheckStrategy(),
        PyInstallerBuildStrategy(),
        SignExecutableStrategy(),
        CopyAssetsStrategy(),
        GenerateAvatarStrategy(),
        CleanScriptsStrategy(),
        SignAndFomodStrategy(),
        ArchivingStrategy(),
    ]

    # Allow each strategy to add its own arguments to the parser
    for strategy in all_strategies:
        strategy.add_arguments(parser)

    args = parser.parse_args()

    # Initialize execution context with all parsed arguments
    pipeline_context = BuildContext(args=args)

    # Initialize and execute pipeline with strategies
    pipeline = BuildPipeline(pipeline_context)
    for strategy in all_strategies:
        pipeline.add_strategy(strategy)

    pipeline.run()
