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
            checks = ('click_record_check', 'stuck_record_check')
            previous = {name: device.__dict__[name] for name in checks if name in device.__dict__}
            try:
                device.disable_stuck_detection()
                return method(self, *args, **kwargs)
            finally:
                for name in checks:
                    device.__dict__.pop(name, None)
                device.__dict__.update(previous)
                device.click_record_clear()
                device.stuck_record_clear()

        return wrapped
