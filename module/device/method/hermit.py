import json
import time
from functools import wraps

import requests
from adbutils.errors import AdbError

from module.base.decorator import cached_property
from module.base.timer import Timer
from module.base.utils import point2str, random_rectangle_point
from module.device.method.adb import Adb
from module.device.method.utils import (RETRY_TRIES, handle_unknown_host_service, retry_sleep,
                                        HierarchyButton, handle_adb_error)
from module.exception import RequestHumanTakeover
from module.logger import logger


class HermitError(Exception):
    pass


def retry(func):
    @wraps(func)
    def retry_wrapper(self, *args, **kwargs):
        """
        Args:
            self (Hermit):
        """
        init = None
        for _ in range(RETRY_TRIES):
            try:
                if callable(init):
                    time.sleep(retry_sleep(_))
                    init()
                return func(self, *args, **kwargs)
            # Can't handle
            except RequestHumanTakeover:
                break
            # When adb server was killed
            except ConnectionResetError as e:
                logger.error(e)

                def init():
                    self.hermit_recover()
            # When unable to send requests
            except requests.exceptions.ConnectionError as e:
                logger.error(e)

                def init():
                    self.hermit_recover()
            # AdbError
            except AdbError as e:
                if handle_adb_error(e):
                    def init():
                        self.adb_reconnect()
                elif handle_unknown_host_service(e):
                    def init():
                        self.adb_start_server()
                        self.adb_reconnect()
                else:
                    break
            # HermitError: {"code":-1,"msg":"error"}
            except HermitError as e:
                logger.error(e)

                def init():
                    self.hermit_recover(force_restart=True)
            # Unknown, probably a trucked image
            except Exception as e:
                logger.exception(e)

                def init():
                    pass

        logger.critical(f'Retry {func.__name__}() failed')
        raise RequestHumanTakeover

    return retry_wrapper


class Hermit(Adb):
    """
    Hermit, https://github.com/LookCos/hermit.
    API docs: https://www.lookcos.cn/docs/hermit#/zh-cn/API

    True, Hermit has other control APIs and screenshot APIs but they ALL WORK LIKE SHIT.
    Hermit screenshot is slower than ADB and you are likely to get request timeout or trucked images.
    Thus, it requests root permission every time,
    so you will get a toast showing forever: Superuser granted to Hermit.

    Hermit is added to Alas in order to have a better performance in vmos which can't run uiautomator2 and minitouch.
    Note that Hermit requires Android>=7.0
    """
    _hermit_port = 9999
    _hermit_package_name = 'com.lookcos.hermit'
    _hermit_accessibility_component = 'com.lookcos.hermit/com.lookcos.hermit.AccessbilityCore'
    _hermit_activity_name = '.MainActivity'

    @property
    def _hermit_url(self):
        return f'http://127.0.0.1:{self._hermit_port}'

    def hermit_accessibility_settings(self):
        services = self.adb_shell(['settings', 'get', 'secure', 'enabled_accessibility_services']).strip()
        enabled = self.adb_shell(['settings', 'get', 'secure', 'accessibility_enabled']).strip()
        return services, enabled

    def hermit_accessibility_enabled(self):
        services, enabled = self.hermit_accessibility_settings()
        return self._hermit_package_name in services and enabled == '1'

    def hermit_accessibility_bound(self):
        result = self.adb_shell(['dumpsys', 'accessibility'])
        for line in result.splitlines():
            if 'Bound services' in line and 'Hermit' in line:
                return True
        return False

    def hermit_wait_accessibility_bound(self, timeout=5):
        timer = Timer(timeout).start()
        while 1:
            if self.hermit_accessibility_bound():
                return True
            if timer.reached():
                return False
            time.sleep(0.3)

    def hermit_enable_accessibility_by_settings(self):
        services, _ = self.hermit_accessibility_settings()
        if self._hermit_package_name not in services:
            if services in ('', 'null'):
                services = self._hermit_accessibility_component
            else:
                services = f'{services},{self._hermit_accessibility_component}'
            self.adb_shell(['settings', 'put', 'secure', 'enabled_accessibility_services', services])
        self.adb_shell(['settings', 'put', 'secure', 'accessibility_enabled', '1'])
        if self.hermit_wait_accessibility_bound():
            return True

        logger.warning('Hermit accessibility service is enabled but not bound, restarting Hermit')
        self.app_stop_adb(self._hermit_package_name)
        self.app_start_adb(self._hermit_package_name, allow_failure=True)
        return self.hermit_wait_accessibility_bound()

    def hermit_wait_ready(self, timeout=5):
        timer = Timer(timeout).start()
        while 1:
            try:
                self.hermit_session.get(self._hermit_url, timeout=1)
                return True
            except requests.exceptions.RequestException:
                if timer.reached():
                    return False
                time.sleep(0.2)

    def hermit_ready(self, timeout=1):
        return (self.hermit_wait_ready(timeout=timeout)
                and self.hermit_accessibility_enabled()
                and self.hermit_accessibility_bound())

    def hermit_reset_session(self):
        if 'hermit_session' in self.__dict__:
            local_port = self._hermit_port
            if local_port != 9999:
                try:
                    self.adb_forward_remove(f'tcp:{local_port}')
                except Exception as e:
                    logger.warning(f'Unable to remove Hermit forward: {e}')
            self.__dict__.pop('hermit_session', None)
        self._hermit_port = 9999

    def hermit_recover(self, force_restart=False):
        if not force_restart and self.hermit_ready(timeout=1):
            return
        self.hermit_reset_session()
        if not force_restart and self.hermit_ready(timeout=2):
            return
        self.hermit_init()
        if not self.hermit_ready(timeout=2):
            raise HermitError('Hermit HTTP service is not ready after recovery')

    def hermit_init(self):
        logger.hr('Hermit init')

        self.app_stop_adb(self._hermit_package_name)
        # self.uninstall_hermit()

        logger.info('Try to start hermit')
        if self.app_start_adb(self._hermit_package_name, allow_failure=True):
            # Success to start hermit
            logger.info('Success to start hermit')
        else:
            # Hermit not installed
            logger.warning(f'{self._hermit_package_name} not found, installing hermit')
            self.adb_command(['install', '-t', self.config.HERMIT_FILEPATH_LOCAL])
            self.app_start_adb(self._hermit_package_name)

        # Enable accessibility service
        self.hermit_enable_accessibility()

        # Hermit's HTTP server lives in MainActivity; after enabling accessibility
        # via settings the app may still be on the accessibility page.
        # Use a plain component start. `am start` with MAIN/LAUNCHER may return
        # "Warning: Activity not started" and leave the HTTP server unstarted.
        self.adb_shell(['am', 'start', '-n', f'{self._hermit_package_name}/{self._hermit_activity_name}'])
        if not self.hermit_wait_ready():
            logger.warning('Hermit HTTP service is not ready after init')

        # Hide Hermit
        # 0 -->  "KEYCODE_UNKNOWN"
        # 1 -->  "KEYCODE_MENU"
        # 2 -->  "KEYCODE_SOFT_RIGHT"
        # 3 -->  "KEYCODE_HOME"
        # 4 -->  "KEYCODE_BACK"
        # 5 -->  "KEYCODE_CALL"
        # 6 -->  "KEYCODE_ENDCALL"
        self.adb_shell(['input', 'keyevent', '3'])

        # Switch back to AzurLane
        self.app_start_adb()

    def uninstall_hermit(self):
        self.adb_command(['uninstall', self._hermit_package_name])

    def hermit_enable_accessibility(self):
        """
        Turn on accessibility service for Hermit.

        Raises:
            RequestHumanTakeover: If failed and user should do it manually.
        """
        logger.hr('Enable accessibility service')
        if self.hermit_accessibility_enabled() and self.hermit_accessibility_bound():
            logger.info('Hermit accessibility service already enabled')
            return

        try:
            if self.hermit_enable_accessibility_by_settings():
                logger.info('Hermit accessibility service enabled by settings')
                return
        except AdbError as e:
            logger.warning(f'Unable to enable Hermit accessibility by settings: {e}')

        interval = Timer(0.3)
        timeout = Timer(10, count=10).start()
        while 1:
            h = self.dump_hierarchy_adb()
            interval.wait()
            interval.reset()

            def appear(xpath):
                return bool(HierarchyButton(h, xpath))

            def appear_then_click(xpath):
                b = HierarchyButton(h, xpath)
                if b:
                    point = random_rectangle_point(b.button)
                    logger.info(f'Click {point2str(*point)} @ {b}')
                    self.click_adb(*point)
                    return True
                else:
                    return False

            if appear_then_click('//*[@text="Hermit" and @resource-id="android:id/title"]'):
                continue
            if appear_then_click('//*[@class="android.widget.Switch" and @checked="false"]'):
                continue
            if appear_then_click('//*[@resource-id="android:id/button1"]'):
                # Just plain click here
                # Can't use uiautomator once hermit has access to accessibility service,
                # or uiautomator will get the access.
                break
            if appear('//*[@class="android.widget.Switch" and @checked="true"]'):
                logger.info('Hermit accessibility service already enabled')
                break

            # End
            if timeout.reached():
                logger.critical('Unable to turn on accessibility service for Hermit')
                logger.critical(
                    '\n\n'
                    'Please do this manually:\n'
                    '1. Find "Hermit" in accessibility setting and click it\n'
                    '2. Turn it ON and click OK\n'
                    '3. Switch back to AzurLane\n'
                )
                raise RequestHumanTakeover

    @cached_property
    def hermit_session(self):
        session = requests.Session()
        session.trust_env = False  # Ignore proxy
        self._hermit_port = self.adb_forward('tcp:9999')
        return session

    def hermit_send(self, url, **kwargs):
        """
        Args:
            url (str):
            **kwargs:

        Returns:
            dict: Usually to be {"code":0,"msg":"ok"}
        """
        result = self.hermit_session.get(f'{self._hermit_url}{url}', params=kwargs, timeout=3).text
        try:
            result = json.loads(result, encoding='utf-8')
            if result['code'] != 0:
                # {"code":-1,"msg":"error"}
                raise HermitError(result)
        except (json.decoder.JSONDecodeError, KeyError):
            e = HermitError(result)
            if 'GestureDescription$Builder' in result:
                logger.error(e)
                logger.critical('Hermit cannot run on current device, hermit requires Android>=7.0')
                raise RequestHumanTakeover
            if 'accessibilityservice' in result:
                # Attempt to invoke virtual method
                # 'boolean android.accessibilityservice.AccessibilityService.dispatchGesture(
                #     android.accessibilityservice.GestureDescription,
                #     android.accessibilityservice.AccessibilityService$GestureResultCallback,
                #     android.os.Handler
                # )' on a null object reference
                logger.error('Unable to access accessibility service')
            raise e

        # Hermit only takes 2-4ms
        # Add a 50ms delay because game can't response quickly.
        self.sleep(0.05)
        return result

    @retry
    def click_hermit(self, x, y):
        self.hermit_send('/click', x=x, y=y)
