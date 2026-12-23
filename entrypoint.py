"""
BergdoktorBot – Single-container entrypoint.

Starts the Flask web interface in a background thread and
runs the bot check loop in the main thread.
"""
import os
import sys
import time
import threading
import traceback
from datetime import datetime

# Ensure /app is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import database as db


def log(message):
    print(f"[{datetime.now()}] {message}", flush=True)


def run_web(run_server):
    """Serve the web interface (blocking) and end the whole process if it ever stops."""
    try:
        log(f"Starting web interface on port {os.getenv('WEB_PORT', '8080')}...")
        run_server()
        log("Web interface stopped – exiting")
    except Exception:
        log(f"Web interface failed – exiting\n{traceback.format_exc()}")
    # sys.exit() would only end this thread; the container must stop so it gets restarted
    os._exit(1)


def run_bot_loop():
    """Run the bot check loop in the main thread."""
    from notifyDoctolibDoctorsAppointment import main as bot_main

    log("Starting bot loop...")

    while True:
        log("Starting bot execution...")
        try:
            bot_main()
        except Exception as e:
            log(f"Bot error: {e}")

        # Read interval fresh from DB each cycle so web UI changes take effect immediately
        try:
            settings = db.get_settings()
            interval = int(settings.get('interval_minutes', '5'))
            if interval < 1:
                interval = 5
        except Exception:
            interval = 5

        log(f"Sleeping for {interval} minute(s)...")
        time.sleep(interval * 60)


if __name__ == '__main__':
    # Initialise DB before anything starts
    db.init_db()
    log("BergdoktorBot starting...")

    # Import in the main thread so an invalid configuration aborts the startup
    from web.app import run_server

    # Start Flask web interface in background thread
    web_thread = threading.Thread(target=run_web, args=(run_server,), daemon=True, name='web')
    web_thread.start()

    # Bot loop runs in main thread (handles KeyboardInterrupt / SIGTERM cleanly)
    run_bot_loop()
