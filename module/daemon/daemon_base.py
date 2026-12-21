from functools import wraps

from module.base.base import ModuleBase


class DaemonBase(ModuleBase):
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        # Automatic screenshot selection calls the benchmark directly.
        for name in ('run', 'run_simple_screenshot_benchmark'):
            method = cls.__dict__.get(name)
            if method is not None:
                setattr(cls, name, DaemonBase._with_stuck_detection_disabled(method))

    @staticmethod
    def _with_stuck_detection_disabled(method):
        @wraps(method)
        def wrapped(self, *args, **kwargs):
            device = self.device
            previous = device.stuck_detection_enabled
            try:
                device.disable_stuck_detection()
                return method(self, *args, **kwargs)
            finally:
                device.stuck_detection_enabled = previous
                device.click_record_clear()
                device.stuck_record_clear()

        return wrapped
