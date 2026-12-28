"""
main.py
~~~~~~~
Point d'entrée de Gemula Atlas.

    python main.py              Ouvre Atlas dans le navigateur
    python main.py --demo       Même chose avec une entreprise fictive (tes données ne sont pas touchées)
    python main.py --classic    Ancienne interface de bureau (CustomTkinter)
    python main.py --test       Tests automatiques

Options : --port 8765, --no-browser
"""
from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser

# Les matrices des prévisions sont petites : plusieurs fils par calcul se gênent au lieu d'accélérer.
# À régler avant le premier import de numpy.
for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(name, "1")

from utils.patches import apply_patches, suppress_warnings  # noqa: E402

DEFAULT_PORT = 8765


def free_port(wanted: int) -> int:
    for port in range(wanted, wanted + 20):
        with socket.socket() as probe:
            if sys.platform != "win32":  # comme uvicorn : un port tout juste libéré est réutilisable
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit(f"Aucun port libre entre {wanted} et {wanted + 19}")


def open_window(url: str) -> None:
    """Fenêtre d'application (sans onglets) avec Edge ou Chrome, sinon le navigateur habituel."""
    folders = [os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    candidates = [os.path.join(folder, *path) for path in (("Microsoft", "Edge", "Application", "msedge.exe"),
                                                         ("Google", "Chrome", "Application", "chrome.exe")) for folder in folders if folder]
    candidates += [f"/Applications/{name}.app/Contents/MacOS/{name}" for name in ("Google Chrome", "Microsoft Edge")]
    candidates += [shutil.which(name) for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")]
    for browser in candidates:
        if browser and os.path.isfile(browser):
            try:
                subprocess.Popen([browser, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except OSError:
                continue
    webbrowser.open(url)


def run_web(port: int, browser: bool) -> None:
    import uvicorn

    from server import create_app

    app = create_app()
    port = free_port(port)
    url = f"http://127.0.0.1:{port}"
    print(f"\n  Gemula Atlas est ouvert sur {url}\n  Pour l'arrêter : Ctrl+C dans cette fenêtre.\n")
    if browser:
        threading.Timer(1.0, open_window, (url,)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def main() -> None:
    parser = argparse.ArgumentParser(description="Gemula Atlas")
    parser.add_argument("--classic", action="store_true", help="ancienne interface de bureau")
    parser.add_argument("--demo", action="store_true", help="entreprise fictive, dans data/demo")
    parser.add_argument("--test", action="store_true", help="tests automatiques")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    apply_patches()
    suppress_warnings()

    if args.test:
        import pytest
        raise SystemExit(pytest.main(["-q", os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests")]))

    if args.demo:  # avant l'import de config, qui lit l'emplacement des données
        os.environ["ATLAS_DATA_DIR"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "demo")

    from config import AtlasConfig
    os.makedirs(AtlasConfig.DATA_DIR, exist_ok=True)
    os.makedirs(AtlasConfig.REPORTS_DIR, exist_ok=True)

    if args.demo:
        from utils.demo import prepare_demo
        prepare_demo()

    if args.classic:
        from gui.app import DataikosAtlasApp
        DataikosAtlasApp().mainloop()
    else:
        run_web(args.port, not args.no_browser)


if __name__ == "__main__":
    main()
