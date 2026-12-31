import asyncio
import subprocess
from unittest.mock import AsyncMock, MagicMock

import pytest

import plugin as plugin_module
from plugin import SteamPlugin, _is_safe_executable_path


@pytest.fixture
def make_steam_exe(tmp_path):
    def function(folder):
        exe = tmp_path / folder / "Steam" / "steam.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        return str(exe)
    return function


@pytest.mark.parametrize("folder", ["Program Files (x86)", "Games", "Tom & Jerry's $games;"])
def test_accepts_legal_windows_folder_names(make_steam_exe, folder):
    assert _is_safe_executable_path(make_steam_exe(folder))


def test_rejects_relative_and_missing_paths(tmp_path):
    assert not _is_safe_executable_path("steam.exe")
    assert not _is_safe_executable_path(str(tmp_path / "steam.exe"))
    assert not _is_safe_executable_path(str(tmp_path))


def test_shutdown_runs_steam_from_default_folder(mocker, make_steam_exe):
    exe = make_steam_exe("Program Files (x86)")
    process = MagicMock(communicate=AsyncMock())
    create_process = mocker.patch(
        "plugin.asyncio.create_subprocess_exec", new=AsyncMock(return_value=process)
    )
    mocker.patch.object(plugin_module, "is_windows", return_value=True)
    mocker.patch.object(plugin_module, "get_client_executable", return_value=exe)

    asyncio.run(SteamPlugin.shutdown_platform_client(MagicMock(_last_launch=0)))

    create_process.assert_awaited_once_with(
        exe, "-shutdown", "-silent", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
