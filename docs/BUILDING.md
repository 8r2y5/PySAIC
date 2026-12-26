# Building a release
*This page is only for people who build PySAIC from source. To install PySAIC, see [Installation and troubleshooting](INSTALLATION.md).*

`build.py` in the repo root builds a release of the mod: the `pysaic.exe` app, the game scripts and a FOMOD installer layout, packed into one `.7z` archive.

## Requirements
* Windows, Python 3.14+ and the project's virtual environment with the dev dependencies (`poetry install`). PyInstaller must also be installed in it.
* `upx` in the repo root (used by PyInstaller to compress the exe).
* `lupa` (a dev dependency) for the Lua syntax check. Without it the check is skipped with a warning.
* `signtool.exe` from the Windows SDK, only if you sign the exe (see below).

## Running it
Run it from the repo root with the virtual environment active and `src` on the Python path:
```powershell
$env:PYTHONPATH = "src"
python build.py              # full build, signed, packed into a .7z
python build.py --no-sign    # full build without code signing
```

## What it does
1. Wipes `dist/` and checks that the app and the game script both use port 8008.
2. Checks the signing certificate (before the slow part, so a bad certificate fails early).
3. Builds `dist/pysaic/pysaic.exe` with PyInstaller, then signs it.
4. Copies `bin`, `gamedata`, `res`, `docs`, `LICENSE`, `README.md` and the `preview` pictures into `dist/` and generates the player avatar texture.
5. Removes `printf` debug lines from the copied `.script` files and checks that each cleaned script still compiles.
6. Lays out the FOMOD installer (everything goes into `00_Core`, the version is written into `fomod/info.xml`).
7. Packs `dist/` into `dist/pysaic-<version> <date time>.7z`.

## Arguments
| Argument | What it does |
|---|---|
| `--skip-build` | Reuses the `pysaic.exe` already in `dist/` instead of running PyInstaller. Handy when you only changed scripts or assets. Also skips signing. Stops with an error if there is no exe yet. |
| `--no-sign` | Doesn't code sign `pysaic.exe`. |
| `--no-script-cleaning` | Leaves `printf` lines in the release scripts. |
| `--no-script-validation` | Skips the Lua syntax check of the cleaned scripts. |
| `--no-archive` | Stops before packing, leaving the result unpacked in `dist/`. |
| `--compression-level 0-9` | 7-Zip compression level, default 9 (highest). |

## Code signing (optional)
By default the exe is signed with a `.pfx` certificate file and a DigiCert timestamp. If you don't have a certificate, build with `--no-sign`. These environment variables are all optional:

| Variable | Meaning |
|---|---|
| `PYSAIC_PFX` | Path to the `.pfx` file. Default: `pysaic.pfx` in the repo root (it's in `.gitignore`, never commit it). |
| `PYSAIC_PFX_PASS` | The `.pfx` password. If it's not set, the build asks for it. |
| `PYSAIC_SIGNTOOL` | Full path to `signtool.exe`. Default: found on `PATH`, else the newest Windows 10 SDK. |

The build warns when the certificate has less than 60 days left and stops if it has expired. In both cases it prints the PowerShell commands to make a new self-signed certificate.

## Debug printf in Lua scripts
The release build removes every line that **starts** with `printf` (after indentation) from the scripts in `dist/`, so debug `printf` calls can stay in the source. Keep each `printf` as its own statement on its own line. A `printf` after other code on the same line (for example `if x then printf(...) end`) is not removed. A `printf` call that continues over several lines is removed whole, and the syntax check fails the build if cleaning ever breaks a script.

## Contributing
Run this once, so the same checks run for everyone:
```powershell
pre-commit install --hook-type pre-commit --hook-type pre-push
```
* **On commit:** formatting, Lua syntax, and whether the text files in `res/` match their copies in `src/pysaic/crc_strings/`. Edit the ones in `res/`, then copy them over.
* **On push:** the tests.
