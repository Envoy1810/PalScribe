"""Desktop launcher: runs the local server and shows PalScribe in its own window.

This is the entry point of the packaged PalScribe.exe (see `packaging/`). It:
1. starts the API + built UI on a free port on 127.0.0.1 (never reachable from other PCs),
2. opens a native window with Edge WebView2, which ships with Windows 10/11,
3. falls back to the default browser if WebView2 is missing (or PALSCRIBE_BROWSER=1),
   with a small dialog to quit.

Logs go to ~/.palscribe/palscribe.log, because the windowed exe has no console.
"""

from __future__ import annotations

import logging
import os
import socket
import sys
import threading
import time
import traceback
import webbrowser

TITLE = "PalScribe"


def _setup_logging() -> None:
    from palscribe.history import data_dir

    # A windowed exe has no stdout/stderr; libraries that print would crash.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    log_dir = data_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=log_dir / "palscribe.log",
        filemode="w",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _message(text: str, error: bool = False) -> None:
    """A plain Windows message box (no extra libraries needed)."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x10 if error else 0x40)
    else:
        print(text)


def _start_server(port: int):
    import uvicorn

    from palscribe.api.app import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, access_log=False))
    thread = threading.Thread(target=server.run, name="palscribe-server", daemon=True)
    thread.start()
    deadline = time.time() + 30
    while not server.started:
        if not thread.is_alive() or time.time() > deadline:
            raise RuntimeError("The PalScribe server did not start. See ~/.palscribe/palscribe.log.")
        time.sleep(0.05)
    return server


def _open_window(url: str) -> bool:
    """Show the UI in a native window. False if no WebView2 is available."""
    try:
        import webview

        webview.create_window(TITLE, url, width=1440, height=920, min_size=(900, 600), background_color="#0b0f14")
        webview.start(gui="edgechromium" if sys.platform == "win32" else None)
        return True
    except Exception:
        logging.exception("Native window unavailable; falling back to the browser")
        return False


def main() -> None:
    _setup_logging()
    try:
        port = int(os.environ.get("PALSCRIBE_PORT") or _free_port())
        server = _start_server(port)
        url = f"http://127.0.0.1:{port}/"
        logging.info("PalScribe running at %s", url)
        if os.environ.get("PALSCRIBE_BROWSER") == "1" or not _open_window(url):
            webbrowser.open(url)
            _message(f"PalScribe is open in your web browser at\n{url}\n\nKeep this box open while you use it. Click OK to quit PalScribe.")
        server.should_exit = True
    except Exception as e:
        logging.error("Startup failed:\n%s", traceback.format_exc())
        _message(f"PalScribe couldn't start:\n\n{e}", error=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
