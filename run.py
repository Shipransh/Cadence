#!/usr/bin/env python3.9
import os
import sys
import threading
import webbrowser


def _open_browser():
    webbrowser.open("http://localhost:5001")


if __name__ == "__main__":
    # When running as a PyInstaller bundle, add the _MEIPASS dir (unpacked
    # app code) to sys.path so Flask can find templates, modules, routes, etc.
    if getattr(sys, "frozen", False):
        bundle_dir = sys._MEIPASS
        if bundle_dir not in sys.path:
            sys.path.insert(0, bundle_dir)
        # Set cwd to the exe's directory so ../data/ resolves correctly
        os.chdir(os.path.dirname(sys.executable))

    from app import create_app
    app = create_app()

    threading.Timer(1.5, _open_browser).start()
    app.run(debug=False, host="127.0.0.1", port=5001, use_reloader=False)
