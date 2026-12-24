"""A native "choose folder" dialog, shown by the local server on this PC.

Inside the desktop app, the pywebview window's own dialog is used. Otherwise
(browser or dev mode) Windows' folder dialog is opened through PowerShell,
which every Windows install has.
"""

from __future__ import annotations

import os
import subprocess
import sys

TITLE = "Choose your Palworld save folder"

_PS = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$d = New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description = $env:PALSCRIBE_PICK_TITLE
$d.ShowNewFolderButton = $false
if ($env:PALSCRIBE_PICK_START -and (Test-Path -LiteralPath $env:PALSCRIBE_PICK_START)) { $d.SelectedPath = $env:PALSCRIBE_PICK_START }
$owner = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true; ShowInTaskbar = $false }
if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write($d.SelectedPath) }
"""


_PS_SAVE = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$d = New-Object System.Windows.Forms.SaveFileDialog
$d.Title = "Save breeding chains"
$d.Filter = "JSON files (*.json)|*.json"
$d.FileName = $env:PALSCRIBE_SAVE_NAME
$d.InitialDirectory = [Environment]::GetFolderPath("MyDocuments")
$d.OverwritePrompt = $true
$owner = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true; ShowInTaskbar = $false }
if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write($d.FileName) }
"""


def pick_save_file(name: str) -> str | None:
    """Ask where to save a .json file. None if they cancel or no dialog is available."""
    try:
        import webview

        if webview.windows:
            result = webview.windows[0].create_file_dialog(
                webview.FileDialog.SAVE, save_filename=name, file_types=("JSON files (*.json)",)
            )
            if isinstance(result, (list, tuple)):
                result = result[0] if result else None
            return result or None
    except ImportError:
        pass
    if sys.platform != "win32":
        return None
    out = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-STA", "-Command", _PS_SAVE],
        capture_output=True,
        env={**os.environ, "PALSCRIBE_SAVE_NAME": name},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=600,
    )
    path = out.stdout.decode("utf-8", "replace").strip()
    return path or None


def pick_folder(start: str | None = None) -> str | None:
    """Ask the user for a folder. None if they cancel or no dialog is available."""
    try:
        import webview

        if webview.windows:
            result = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER, directory=start or "")
            return result[0] if result else None
    except ImportError:
        pass
    if sys.platform != "win32":
        return None
    env = {**os.environ, "PALSCRIBE_PICK_TITLE": TITLE, "PALSCRIBE_PICK_START": start or ""}
    out = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-STA", "-Command", _PS],
        capture_output=True,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=600,
    )
    path = out.stdout.decode("utf-8", "replace").strip()
    return path or None
