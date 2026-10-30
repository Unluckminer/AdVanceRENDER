import webbrowser
import uvicorn
from .config import API_BASE_URL, HOST, OPEN_BROWSER, PORT
from .web import app


def run():
    # Database initialization and Discord bot startup are handled by the
    # ASGI lifespan configured in run.py. This keeps Wispbyte's `uvicorn
    # run:app` launcher and a direct `python run.py` launch on the same path.
    if OPEN_BROWSER and API_BASE_URL.startswith(("http://127.0.0.1", "http://localhost")):
        import threading
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
