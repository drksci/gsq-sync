# Sound effects

Drop these WAV files in here (public-domain Win95 media, sourced from
archive.org or a Win95 install):

| file            | event                       |
|-----------------|-----------------------------|
| `tada.wav`      | sync / batch complete       |
| `chimes.wav`    | new reports found           |
| `ding.wav`      | rescan complete             |
| `chord.wav`     | error / warning             |
| `recycle.wav`   | delete                      |
| `startup.wav`   | splash screen               |
| `shutdown.wav`  | quit                        |
| `notify.wav`    | confirm dialog open         |
| `click.wav`     | button press                |

If a WAV isn't present, `sounds.play()` silently no-ops — sounds are flavour,
never load-bearing.

Set `GSQ_SYNC_MUTE=1` to disable playback globally.

A quick sourcing line for the lazy:

```bash
# archive.org mirror of Win95 system sounds
curl -L https://archive.org/download/win95sounds/win95sounds.zip -o /tmp/w95.zip
unzip -j /tmp/w95.zip -d .
```

(Or: grab them from a Windows 95 install under `C:\Windows\Media\`.)
