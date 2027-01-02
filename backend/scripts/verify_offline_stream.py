"""Exercise both fictional buffered adapters over real local WebSockets."""
import asyncio
import json

from app.live.staging.socket_acceptance import verify_offline_sockets


def main():
    try:
        result = asyncio.run(verify_offline_sockets())
    except (ValueError, TimeoutError, OSError):
        # Neither private payloads nor socket details are emitted on failure.
        print(json.dumps({"classification": "fictional_loopback_websocket_acceptance",
                          "passed": False, "reason": "offline_socket_acceptance_failed"}))
        return 1
    print(json.dumps(result, allow_nan=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
