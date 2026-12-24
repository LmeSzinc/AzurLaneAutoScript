# Deploy

This directory holds the Alas installer.

Install Alas by running `python -m deploy.installer` in Alas root folder.

## Windows ADB recovery

If the bundled ADB 29.0.6 repeatedly exits with `fdevent.cpp:96` in
`%TEMP%\adb.log` (see [#6267](https://github.com/LmeSzinc/AzurLaneAutoScript/issues/6267)),
close Alas and record the current `AdbExecutable` and `ReplaceAdb` settings in
`config/deploy.yaml`. Run these commands from the Alas root in the Windows bundle.

```bat
toolkit\python.exe -m deploy.Windows.adb_update
toolkit\python.exe -m deploy.set AdbExecutable=./toolkit/adb-36.0.0/adb.exe ReplaceAdb=false
```

The first command downloads the pinned adbutils Windows wheel, checks its SHA-256
and installs only ADB 36.0.0 and its two DLLs in a separate directory.
The second selects it for Alas and disables copying ADB over emulator executables.
The Python package stays at 0.11.0. Neither command stops a shared ADB server.
If another program has already started the old server, close it when safe and
start Alas first. Check the active server with `toolkit\adb-36.0.0\adb.exe server-status`.
To roll back, restore both settings before starting Alas again.



# Launcher

Launcher `Alas.exe` is a `.bat` file converted to `.exe` file by [Bat To Exe Converter](https://f2ko.de/programme/bat-to-exe-converter/).

If you have warnings from your anti-virus software, replace `alas.exe` with `deploy/launcher/Alas.bat`. They should do the same thing.

