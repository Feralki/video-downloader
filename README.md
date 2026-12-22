# Kura

A desktop app for saving videos from YouTube, Twitch, TikTok, Instagram and X as MP4 or MP3, whole or just a part. It uses yt-dlp.

**Install:** download `Kura-Setup.exe` from the newest release and open it.

Every push to `main` builds the installer on Windows, installs it, tests it, and publishes a release.

- `app.py` - downloads and settings
- `winframe.py` - moving and resizing the window
- `ui/index.html` - how it looks
- `installer/setup.iss` - the installer
- `tests/windows_check.py` - the test that runs on Windows
