# FrameBus 截图和控制

适用于同一台计算机上提供 FB02 画面或 INP1 单指输入的设备，分辨率为 1280×720。仍需正常的 ADB 连接，用于管理应用、输入文字和回退。普通 ADB 设备不会自动提供 FrameBus 服务。

## 启用

1. 先启动设备的 FrameBus 服务，确认其私有目录和对应的 ADB 序列号。每台设备使用独立的目录，只使用可信的本机服务。
2. 在启动 Alas 的同一环境设置 `FRAMEBUS_DEVICES`。值是 JSON 对象，键为实际连接的 ADB 序列号，值为服务端的绝对目录。以下地址和目录仅为示例，请按实际设备替换。
3. 在模拟器设置里分别选择截图方案或控制方案 `FrameBus`。可以只启用其中之一。自动测速不会选择 FrameBus。

Linux 示例，目录中应有 `capture.sock` 或 `input.sock`。服务端进程应属于当前用户或 root，截图使用带写入和尺寸保护的 memfd。

```sh
export FRAMEBUS_DEVICES='{"127.0.0.1:5555":"/run/user/1000/framebus-1"}'
```

Windows PowerShell 示例，目录中应有 `framebus.win`。请使用本地磁盘上的私有目录。命名管道和共享内存对象的前缀取决于服务端，默认值为 `framebus`。前缀不同的服务需要同时设置 `FRAMEBUS_WIN_PREFIX`。

```powershell
$env:FRAMEBUS_DEVICES = '{"127.0.0.1:5555":"C:/FrameBus/device-1"}'
$env:FRAMEBUS_WIN_PREFIX = 'framebus'
```

## 行为和排错

- 截图复制共享内存中的 RGB888 像素后才确认本帧，历史截图保持独立。空闲连接断开时尝试重连一次，画面无效或服务不可用时回退 ADB。
- 控制支持点击、长按、滑动和拖动。在发送按下事件之前无法连接或握手失败时回退 ADB。按下后如果无法确认事件是否送达，会停止当前操作并提示人工接管，以免重复点击。
- 如日志显示回退，请核对实际序列号、目录、权限、Windows 前缀及服务端分辨率。改回原截图或控制方案即可停用，无需移除 ADB 设备。
