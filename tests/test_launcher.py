"""The Windows launcher keeps the bits cmd.exe depends on."""

import os
import re
import subprocess
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parent.parent / "run.bat"


def _text():
    return LAUNCHER.read_text(encoding="utf-8")


def test_launcher_ships_with_the_project():
    assert LAUNCHER.is_file()


def test_launcher_is_plain_ascii_without_a_bom():
    raw = LAUNCHER.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")       # a BOM breaks cmd.exe
    assert all(byte < 128 for byte in raw)            # no code page surprises


def test_launcher_uses_crlf_line_endings():
    if os.name != "nt":
        return
    raw = LAUNCHER.read_bytes()
    assert raw.count(b"\r\n") == raw.count(b"\n")    # no bare LF


def test_launcher_probes_the_common_python_commands():
    text = _text()
    for candidate in ("py -3", "python", "python3"):
        assert f"call :try_python {candidate}" in text


def test_launcher_requires_python_311_or_newer():
    assert "version_info >= (3,11)" in _text()


def test_launcher_prepares_a_private_environment_and_the_dependencies():
    text = _text()
    assert "-m venv --system-site-packages" in text
    assert "import pygame, numpy, supabase, dotenv" in text
    assert "pip install" in text
    for package in ("pygame", "numpy", "supabase", "python-dotenv"):
        assert package in text


def test_launcher_installs_only_the_missing_packages():
    text = _text()
    assert '-c "import %~1"' in text         # skips packages that already import
    assert "pygame-ce" in text               # fallback for Pythons without wheels


def test_launcher_starts_the_game_and_reports_failures():
    text = _text()
    assert '"%PY_RUN%" main.py %*' in text
    assert "pause" in text                            # keep the window open on error


def test_launcher_quotes_the_interpreter_path():
    # An interpreter below "C:\\Program Files\\..." only runs when it is quoted.
    text = _text()
    assert not re.findall(r'^\s*%(?:PY_RUN|PY_EXE|PY_READY|VENV_PY)%\s', text, re.M)
    for variable in ("%PY_RUN%", "%PY_EXE%", "%VENV_PY%"):
        assert f'"{variable}"' in text


def test_launcher_echoes_a_path_with_cmd_metacharacters_safely(tmp_path):
    # A project below "C:\\Games\\Fun & Stuff" puts cmd metacharacters in the
    # interpreter path: an unquoted echo stops at the & and cmd.exe runs the
    # rest of the path as a command.  The echoes and the refusal message are
    # run for real, like the launcher runs them.
    if os.name != "nt":
        return
    text = _text()
    echoes = [line for line in text.splitlines()
              if line.startswith("echo") and "%PY_RUN%" in line]
    assert echoes
    start = text.index("\n:remove_venv") + 1
    remove_venv = text[start:text.index("\n:", start)]
    script = tmp_path / "echo.bat"
    script.write_text(
        "@echo off\r\n"
        'pushd "%~dp0"\r\n'
        'set "PY_RUN=C:\\Games\\Fun & Stuff\\.venv\\Scripts\\python.exe"\r\n'
        + "\r\n".join(echoes) + "\r\n"
        'call :remove_venv "C:\\Games\\Fun & Stuff\\elsewhere"\r\n'
        "popd\r\n"
        + remove_venv.replace("\n", "\r\n"),
        encoding="ascii",
    )

    result = subprocess.run(
        ["cmd", "/c", str(script)],
        capture_output=True, text=True, timeout=60,
        stdin=subprocess.DEVNULL,
    )

    path = r"C:\Games\Fun & Stuff"
    assert result.stdout.count(path) == len(echoes) + 1, result.stdout + result.stderr


def test_launcher_calls_the_candidate_interpreter():
    # A python.bat wrapper ends the script when it returns without "call".
    text = _text()
    assert "call %* -c" in text
    assert not re.search(r'^\s*%\*\s+-c', text, re.M)


def test_launcher_never_builds_a_package_from_source_first():
    # Building pygame from source takes minutes and fails on the newest
    # Pythons, so a wheel is always tried before a source build.
    text = _text()
    assert "--only-binary=:all:" in text
    assert ":pip_install --only-binary=:all: pygame" in text
    assert ":pip_install --only-binary=:all: pygame-ce" in text


def test_launcher_keeps_the_test_dependencies_optional():
    # pytest is only needed for the test suite, so it must never block the game.
    text = _text()
    assert '-c "import pytest"' in text
    optional = text.index('-c "import pytest"')
    assert text.index("deps_failed") > optional


def test_launcher_explains_a_missing_pip():
    assert ":no_pip" in _text()


def test_launcher_keeps_the_console_code_page_a_plain_number():
    # "chcp" prints a localized sentence ("Active code page: 437."), and the
    # trailing dot is not a valid code page: "chcp 437." fails, so the
    # console would stay on UTF-8 instead of being restored.
    text = _text()
    assert ":clean_codepage" in text
    assert 'set "OLD_CP=%OLD_CP:.=%"' in text
    assert 'delims=0123456789' in text


def test_launcher_does_not_need_pip_when_the_dependencies_are_installed():
    # The fast path only has to start the game: a Python without pip (a
    # Debian system Python, for example) must not stop the launcher.
    block = _text().split("\n:use_system", 1)[1].split("\n:", 1)[0]
    assert "goto :run" in block
    assert "goto :deps" not in block


def test_launcher_only_takes_the_fast_path_when_every_dependency_imports():
    # A system Python that is missing the cloud packages still goes through
    # the dependency step, so supabase/python-dotenv are installed there too.
    block = _text().split("\n:use_system", 1)[1].split("\n:", 1)[0]
    check = 'import pygame, numpy, supabase, dotenv'
    assert check in block
    assert block.index(check) < block.index("goto :run")


def test_launcher_continues_without_pip_when_pygame_and_numpy_import():
    # pip is only needed to install something: a Python that can already run
    # the game continues in guest mode instead of aborting.
    block = _text().split("\n:deps", 1)[1].split("\n:", 1)[0]
    assert "ensurepip" in block
    assert block.index('import pygame, numpy') < block.index("goto :no_pip")
