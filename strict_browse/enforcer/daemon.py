"""Strict-browse enforcer daemon."""

from __future__ import annotations

import os
import sys
import threading
import time

from strict_browse.common.config import read_config
from strict_browse.common.paths import RUN_DIR, is_laptop_profile
from strict_browse.enforcer import apply_engine
from strict_browse.enforcer.api import _REQUEST_LOCK, serve_api
from strict_browse.enforcer.extension_server import extension_server_running, start_extension_server


def _watchdog_loop(interval: int = 30, *, monitor_extension: bool = True) -> None:
    while True:
        # Serialize recovery with API mode writes, including the health decision.
        with _REQUEST_LOCK:
            if (
                not apply_engine.is_paused()
                and (
                    not apply_engine.dnsmasq_running()
                    or not apply_engine.nftables_present()
                    or (
                        monitor_extension
                        and read_config().mode == "strict"
                        and not extension_server_running()
                    )
                )
            ):
                try:
                    apply_engine.apply_from_config(lock=True)
                except Exception:
                    pass
        time.sleep(interval)


def main() -> int:
    if os.geteuid() != 0:
        print("strict-browse-enforcer must run as root", file=sys.stderr)
        return 1

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    monitor_extension = not is_laptop_profile()
    apply_engine.apply_from_config(lock=read_config().mode == "strict")
    if monitor_extension:
        start_extension_server()
    threading.Thread(
        target=_watchdog_loop, kwargs={"monitor_extension": monitor_extension}, daemon=True
    ).start()
    serve_api()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
