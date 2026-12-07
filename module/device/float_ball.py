import re
import time

from module.base.timer import Timer
from module.device.method.adb import Adb
from module.logger import logger

WINDOW_BLOCK = re.compile(r'^  Window #\d+ Window\{', re.M)
FRAME_RE = re.compile(r'mFrame=\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]')
PACKAGE_RE = re.compile(r'\bpackage=(\S+)')
VISIBLE_RE = re.compile(r'^\s+isVisible=(\w+)', re.M)
BOUNDS_RE = re.compile(r'bounds="\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]"')
NODE_RE = re.compile(r'<node\b[^>]*/>')
ATTR_RE = re.compile(r'\b([\w-]+)="([^"]*)"')

# 悬浮球窗口的尺寸范围，超出就不认为是悬浮球
BALL_MIN_SIZE = 20
BALL_MAX_SIZE = 200
# 拖动到屏幕下方中部即可触发"拖动到此关闭"
DROP_RATIO = (0.504, 0.857)
# uiautomator 不可用时，对话框"坚持关闭"的兜底位置
CONFIRM_RATIO = (0.4125, 0.603)
# 腾讯 YSDK 悬浮球的关闭对话框
CONFIRM_BUTTON_TEXTS = ('坚持关闭',)
CONFIRM_BUTTON_IDS = ('com_tencent_ysdk_icon_confirm_close',)
CONFIRM_DIALOG_TEXTS = ('确定要关闭悬浮球',)
UI_DUMP_PATH = '/sdcard/alas_float_ball.xml'


def _attrs(tag):
    return dict(ATTR_RE.findall(tag))


def parse_windows(text):
    """
    Parse `dumpsys window windows` output.

    Args:
        text (str):

    Returns:
        list[dict]: [{'name': str, 'package': str, 'frame': tuple, 'visible': bool}, ...]
    """
    windows = []
    for block in WINDOW_BLOCK.split(text)[1:]:
        name = block.split('}', 1)[0]
        parts = name.split(' ', 2)
        if len(parts) == 3:
            # "Window{8c6ef7e u0 Panel:xxx}" -> "Panel:xxx"
            name = parts[2]
        frame = FRAME_RE.search(block)
        if not frame:
            continue
        l, t, r, b = [int(x) for x in frame.groups()]
        if r <= l or b <= t:
            continue
        package = PACKAGE_RE.search(block)
        visible = VISIBLE_RE.search(block)
        windows.append({
            'name': name,
            'package': package.group(1) if package else '',
            'frame': (l, t, r, b),
            'visible': bool(visible) and visible.group(1) == 'true',
        })
    return windows


def parse_nodes(xml):
    """
    Parse uiautomator dump result.

    Args:
        xml (str):

    Returns:
        list[dict]: [{'text': str, 'desc': str, 'id': str, 'bounds': tuple}, ...]
    """
    nodes = []
    for tag in NODE_RE.findall(xml):
        attrs = _attrs(tag)
        bounds = BOUNDS_RE.search(tag)
        if not bounds:
            continue
        l, t, r, b = [int(x) for x in bounds.groups()]
        if r <= l or b <= t:
            continue
        nodes.append({
            'text': attrs.get('text', ''),
            'desc': attrs.get('content-desc', ''),
            'id': attrs.get('resource-id', ''),
            'bounds': (l, t, r, b),
        })
    return nodes


class FloatBall(Adb):
    """
    Remove the float ball of channel SDKs, such as the Tencent YSDK ball
    shipped with 应用宝 (com.tencent.android.qqdownloader) co-operated game clients.

    The ball is an APPLICATION_PANEL window created by the game process itself,
    so its position can be read from `dumpsys window windows`. Long press then drag
    it to the bottom area of the screen, a dialog "确定要关闭悬浮球" shows up,
    click "坚持关闭" and the ball is hidden until the game restarts.
    """

    float_ball_screen = None

    def float_ball_windows(self):
        text = self.adb_shell(['dumpsys', 'window', 'windows'], timeout=20)
        return parse_windows(text if isinstance(text, str) else text.decode('utf-8', 'ignore'))

    def float_ball_find(self, windows=None):
        """
        Find the float ball window.

        Returns:
            dict | None: {'name': str, 'frame': tuple} or None if not found
        """
        windows = windows if windows else self.float_ball_windows()
        if not windows:
            return None
        # Take the biggest window as the screen, it's more reliable than `wm size`
        # because the game is in landscape while `wm size` reports the portrait base size.
        biggest = max(windows, key=lambda w: (w['frame'][2] - w['frame'][0]) * (w['frame'][3] - w['frame'][1]))
        self.float_ball_screen = (biggest['frame'][2] - biggest['frame'][0], biggest['frame'][3] - biggest['frame'][1])

        for window in windows:
            if not window['visible']:
                continue
            if not window['name'].startswith('Panel:'):
                continue
            if window['package'] and window['package'] != self.package:
                continue
            l, t, r, b = window['frame']
            width, height = r - l, b - t
            if BALL_MIN_SIZE <= width <= BALL_MAX_SIZE and BALL_MIN_SIZE <= height <= BALL_MAX_SIZE:
                return window
        return None

    def float_ball_grab_point(self, frame):
        """
        A ball sticking to the screen edge is half outside the screen,
        take the center of the visible part as the press point.
        """
        l, t, r, b = frame
        width, height = self.float_ball_screen
        left, right = max(l, 0), min(r, width)
        top, bottom = max(t, 0), min(b, height)
        return (left + right) // 2, (top + bottom) // 2

    def float_ball_drag_to_hide(self, frame):
        x1, y1 = self.float_ball_grab_point(frame)
        width, height = self.float_ball_screen
        x2, y2 = int(width * DROP_RATIO[0]), int(height * DROP_RATIO[1])
        logger.info(f'Float ball: drag ({x1}, {y1}) -> ({x2}, {y2})')
        # A slow swipe works as long press then drag
        self.adb_shell(['input', 'swipe', x1, y1, x2, y2, 1500], timeout=20)
        time.sleep(1)

    def float_ball_nodes(self):
        try:
            self.adb_shell(['uiautomator', 'dump', UI_DUMP_PATH], timeout=30)
            xml = self.adb_shell(['cat', UI_DUMP_PATH], timeout=15)
        except Exception as e:
            logger.warning(f'Float ball: uiautomator dump failed: {e}')
            return []
        if not isinstance(xml, str):
            xml = xml.decode('utf-8', 'ignore')
        if '<hierarchy' not in xml:
            logger.warning('Float ball: uiautomator dump is empty')
            return []
        return parse_nodes(xml)

    def float_ball_confirm_close(self):
        """
        Click "坚持关闭" on the dialog.

        Returns:
            bool: True if clicked.
        """
        nodes = self.float_ball_nodes()
        if not nodes:
            return False
        if not any(text in node['text'] for node in nodes for text in CONFIRM_DIALOG_TEXTS):
            logger.warning('Float ball: close dialog not found')
            return False

        for node in nodes:
            if node['text'].strip() in CONFIRM_BUTTON_TEXTS:
                break
            if any(key in node['id'] for key in CONFIRM_BUTTON_IDS):
                break
        else:
            node = None

        if node:
            l, t, r, b = node['bounds']
            x, y = (l + r) // 2, (t + b) // 2
            logger.info(f'Float ball: click "{node["text"] or node["id"]}" at ({x}, {y})')
        else:
            width, height = self.float_ball_screen
            x, y = int(width * CONFIRM_RATIO[0]), int(height * CONFIRM_RATIO[1])
            logger.info(f'Float ball: click fallback position ({x}, {y})')

        self.adb_shell(['input', 'tap', x, y], timeout=20)
        time.sleep(1)
        return True

    def float_ball_dismiss(self, retry=1):
        """
        Close the float ball if it is on screen.

        Args:
            retry (int): Retry times if failed.

        Returns:
            bool: True if a float ball was found and closed.
        """
        self.float_ball_screen = None
        for _ in range(retry + 1):
            ball = self.float_ball_find()
            if ball is None:
                return False
            logger.info(f'Float ball: found {ball["name"]} frame={ball["frame"]}')
            self.float_ball_drag_to_hide(ball['frame'])
            if not self.float_ball_confirm_close():
                logger.warning('Float ball: failed to confirm close')
                continue
            self.float_ball_screen = None
            if self.float_ball_find() is None:
                logger.info('Float ball: closed')
                return True
            logger.warning('Float ball: still on screen, retry')
        logger.warning('Float ball: unable to close')
        return False

    @property
    def float_ball_enabled(self):
        try:
            return bool(self.config.FloatBallClean_Enable)
        except AttributeError:
            return True

    def float_ball_dismiss_if_enabled(self):
        """
        Close the float ball if the option is on. Never raises, so it's always safe
        to call it inside a task.

        Returns:
            bool: True if a float ball was found and closed.
        """
        if not self.float_ball_enabled:
            return False
        try:
            return self.float_ball_dismiss()
        except Exception as e:
            logger.warning(f'Float ball: {e}')
            return False

    def float_ball_clean_after_start(self, timeout=30):
        """
        The ball shows up a few seconds after the game starts, and it covers the
        screenshots of the login handler. Wait for it and close it.

        Args:
            timeout (int): Seconds to wait.

        Returns:
            bool: True if closed.
        """
        if not self.float_ball_enabled:
            return False
        timer = Timer(timeout).start()
        while 1:
            if self.float_ball_dismiss_if_enabled():
                return True
            if timer.reached():
                logger.info('Float ball: not found after app start')
                return False
            time.sleep(1)
