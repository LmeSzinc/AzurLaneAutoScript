# Windows desktop focus stutters

Some Windows systems can experience delayed mouse, keyboard, and taskbar responses
when switching back to the ALAS desktop window. Issue [#5387](https://github.com/LmeSzinc/AzurLaneAutoScript/issues/5387)
includes a report that disabling Chromium renderer accessibility avoids these stalls.
This is an optional workaround, rather than a confirmed fix for every cause of stuttering.

To try it, set the following option under the existing `Webui` section in
`config/deploy.yaml`:

~~~yaml
Deploy:
  Webui:
    DisableRendererAccessibility: true
~~~

Completely exit and restart the desktop application after changing the setting.
The option defaults to false and only applies to the Windows desktop application.
It does not configure browsers used to open the WebUI separately.

Enabling this option disables renderer accessibility and may prevent screen readers
and other accessibility tools from reading the desktop application's web content.
Keep it disabled if you rely on those tools. To restore the default behavior, set
`DisableRendererAccessibility` to `false` and restart the desktop application.
