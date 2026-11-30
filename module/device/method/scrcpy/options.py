import typing as t


class ScrcpyOptions:
    # Screenshots wait for the next frame, so a higher frame rate directly lowers
    # screenshot latency (~33ms measured at 30fps, ~167ms at 6fps on Android 17).
    frame_rate = 30
    server_version = '5.2'

    @classmethod
    def codec_options(cls) -> str:
        """
        Custom codec options passing through scrcpy.
        https://developer.android.com/reference/android/media/MediaFormat

        Returns:
            key_profile=1,key_level=4096,...
        """
        options = dict(
            # H.264 profile and level
            # https://developer.android.com/reference/android/media/MediaCodecInfo.CodecProfileLevel
            # Baseline, which only has I/P frames
            key_profile=1,
            # Level 4.1, for 1280x720@30fps
            key_level=4096,
            # Max quality
            key_quality=100,
            # https://developer.android.com/reference/android/media/MediaCodecInfo.EncoderCapabilities
            # Constant quality
            key_bitrate_mode=0,
            # A zero value means a stream containing all key frames is requested.
            key_i_frame_interval=0,
            # https://developer.android.com/reference/android/media/MediaCodecInfo.CodecCapabilities
            # COLOR_Format24bitBGR888
            key_color_format=12,
            # The same as output frame rate to lower CPU consumption
            key_capture_rate=cls.frame_rate,
            # 20Mbps, the maximum output bitrate of scrcpy
            key_bit_rate=20000000,
        )
        return ','.join([f'{k}={v}' for k, v in options.items()])

    @classmethod
    def command_v5(cls, jar_path='/data/local/tmp/scrcpy-server.jar') -> t.List[str]:
        """
        Generate the commands to run scrcpy server v5.x (tested on v5.2).

        Differences from v1.20:
        - Arguments are `key=value` pairs instead of positional arguments.
        - `video_codec_options` is used instead of `codec_options`.
        - Audio is disabled so that only the video and control sockets are created.
        - `send_stream_meta=false` and `send_frame_meta=false` keep the video stream as raw
          H.264, without codec/session metadata or frame headers.
        - `cleanup=false` prevents the server from deleting the jar when it exits.

        Returns:
            ['CLASSPATH=...', 'app_process', '/', 'com.genymobile.scrcpy.Server', '5.2', ...]
        """
        return [
            f'CLASSPATH={jar_path}',
            'app_process',
            '/',
            'com.genymobile.scrcpy.Server',
            cls.server_version,
            'log_level=info',
            'video=true',
            'audio=false',
            'control=true',
            # Server listens on the abstract socket, client connects via adb forward
            'tunnel_forward=true',
            'send_dummy_byte=true',
            'send_device_meta=true',
            # Raw H.264: no codec/session metadata and no frame headers
            'send_stream_meta=false',
            'send_frame_meta=false',
            'max_size=1280',
            'video_bit_rate=20000000',
            f'max_fps={cls.frame_rate}',
            'display_id=0',
            'video_codec=h264',
            f'video_codec_options={cls.codec_options()}',
            'clipboard_autosync=false',
            'power_off_on_close=false',
            'cleanup=false',
        ]


if __name__ == '__main__':
    print(' '.join(ScrcpyOptions.command_v5()))
