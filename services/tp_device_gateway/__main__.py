"""CLI entry point for tp-device-gateway."""
from __future__ import annotations

import logging
import signal
import sys
import threading

from .config import GatewayConfig
from .server import DeviceGatewayRuntime


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    config = GatewayConfig.from_env()
    runtime = DeviceGatewayRuntime(config)
    stop_event = threading.Event()

    def _handle_sig(_signum, _frame):
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    runtime.start(start_forwarder=True)
    logging.getLogger("tp_device_gateway").info(
        "tp-device-gateway ready (id=%s, device=%s:%s, admin=%s:%s, allowed_serials=%s)",
        config.gateway_id,
        config.device_bind_host,
        config.device_port,
        config.admin_bind_host,
        config.admin_port,
        ",".join(config.allowed_device_serials),
    )
    try:
        while not stop_event.is_set():
            stop_event.wait(timeout=1.0)
    finally:
        runtime.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
