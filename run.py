import logging
import sys

import uvicorn

from backend.config import ROOT, load_settings
from backend.main import create_app

if __name__ == "__main__":
    settings = load_settings()
    if sys.stdout is None:  # started without a window: write messages to a log file
        sys.stdout = sys.stderr = open(ROOT / "data" / "jarvis.log", "w", encoding="utf-8", buffering=1)
    else:
        print("\nOpen J.A.R.V.I.S with this private link:")
        print(f"  http://127.0.0.1:{settings.port}/#token={settings.token}\n")
    # The extension, the page and the widget ask every few seconds, so leave those lines out of the log.
    logging.getLogger("uvicorn.access").addFilter(lambda record: not any(path in record.getMessage() for path in ("/ext/poll", "/wake/wait")))
    uvicorn.run(create_app(settings, reminders=True), host="127.0.0.1", port=settings.port)
