from threading import Lock
from typing import Iterable, Tuple

from module.webui.setting import State


class TrayStatus:
    def __init__(self):
        self.config_name = "alas"
        self._last_status = None
        self._lock = Lock()

    def select(self, config_name: str):
        with self._lock:
            self.config_name = config_name

    def update_from_desktop(self, states: Iterable[Tuple[str, int]]):
        with self._lock:
            state = 0
            if State.deploy_config.TrayStatusBadge:
                state = next((state for name, state in states if name == self.config_name), 0)
            self._publish(state)

    def reset(self):
        with self._lock:
            self._publish(0)

    def _publish(self, state: int):
        if state == self._last_status:
            return
        self._last_status = state

        # Electron reads this from the Python child process's private stdout pipe.
        try:
            print(f"ALAS_TRAY_STATUS {state}", flush=True)
        except BrokenPipeError:
            pass
