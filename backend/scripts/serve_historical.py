"""Run one bounded historical API process; no live provider or ML activation."""
import argparse
import os

import uvicorn
from app.config.settings import settings, validate_runtime_settings


def server_options(config, env):
    validate_runtime_settings(config)
    raw = env.get("PORT", str(config.api_port))
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 5 or not 1024 <= int(raw) <= 65535:
        raise ValueError("PORT must be an integer from 1024 to 65535")
    return {
        "host": "0.0.0.0", "port": int(raw), "workers": 1,
        "proxy_headers": False, "access_log": False,
        "limit_concurrency": 64, "backlog": 128,
        "timeout_keep_alive": 5, "timeout_graceful_shutdown": 15,
        "ws_max_size": 4096, "ws_max_queue": 1,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate local configuration only")
    args = parser.parse_args(argv)
    try:
        options = server_options(settings, os.environ)
    except ValueError:
        parser.exit(2, "Historical service configuration rejected. Check environment settings.\n")
    if args.check:
        print("Historical service configuration accepted; no connection attempted.")
        return
    uvicorn.run("app.main:app", **options)


if __name__ == "__main__":
    main()
