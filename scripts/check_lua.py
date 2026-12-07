"""Pre-commit check for the game's Lua scripts.

Fails when a .script file does not compile, or when a printf( call does
not close on the line it starts on (build2.py strips printf from the
release build line by line, so a multi-line printf breaks the release).

Usage: python scripts/check_lua.py <file.script> [<file.script> ...]
"""

import sys
from pathlib import Path

from lupa import LuaRuntime

PRINTF_CALL = "printf("


def paren_balance(line: str) -> int:
    """Open minus closed parentheses, ignoring strings and -- comments.

    Same rules as build2._paren_balance (kept separate so this hook does
    not import build2, which needs PyInstaller and Pillow).
    """
    depth = 0
    quote = None
    index = 0
    while index < len(line):
        char = line[index]
        if quote:
            if char == "\\":
                index += 1
            elif char == quote:
                quote = None
        elif char in ("'", '"'):
            quote = char
        elif char == "-" and line.startswith("--", index):
            break
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        index += 1
    return depth


def find_multiline_printf(source: str) -> list[int]:
    """Line numbers (1-based) of printf( calls left open at line end."""
    line_numbers = []
    for line_number, line in enumerate(source.splitlines(), start=1):
        code = line.lstrip()
        if code.startswith("--"):
            continue
        start = code.find(PRINTF_CALL)
        if start == -1:
            continue
        if paren_balance(code[start:]) > 0:
            line_numbers.append(line_number)
    return line_numbers


def make_compiler():
    lua = LuaRuntime()
    return lua.eval(
        "function(source, name) "
        "local chunk, error = (loadstring or load)(source, name) "
        "return error end"
    )


def check_file(path: Path, compile_lua) -> list[str]:
    source = path.read_bytes().decode("latin-1")
    problems = []
    error = compile_lua(source, "@" + path.name)
    if error:
        problems.append(f"{path}: syntax error: {error}")
    for line_number in find_multiline_printf(source):
        problems.append(
            f"{path}:{line_number}: printf call must fit on one line "
            "(build2.py strips printf line by line)"
        )
    return problems


def main(paths: list[str]) -> int:
    compile_lua = make_compiler()
    problems = []
    for path in paths:
        problems.extend(check_file(Path(path), compile_lua))
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
