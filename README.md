# BatchMuxer

<img src="logo.png" alt="BatchMuxer logo" width="80" height="80">

BatchMuxer is a local batch media authoring tool for Linux and Windows. Set up tracks on a reference episode, apply those choices across a series, and review the entire batch before it enters the queue. Use it to assemble MKVs, extract subtitles or audio, and convert audio across many files. A single movie works with the same tools. Video is always copied, and your original files stay intact.

[Full documentation](https://batchmuxer.github.io/BatchMuxer/) · [Local documentation source](docs/index.html) · [Build downloads](https://github.com/batchmuxer/BatchMuxer/actions/workflows/desktop.yml)

## 1. Get BatchMuxer

Open **Actions → Desktop and WebUI builds**, select a successful run, and download the artifact for your operating system. Extract GitHub's outer artifact ZIP first. Choose the installer or the portable archive. Each package contains Desktop, WebUI, and one shared Python service.

| Platform | Portable | Installer |
| --- | --- | --- |
| Linux x86-64 | Extract the `-portable.tar.xz` and launch `BatchMuxer` | Install the `.deb` with your package manager |
| Windows x86-64 | Extract the `-portable.zip` and run `BatchMuxer.exe` | Run the `-setup.exe` installer |

Both editions use media tools supplied separately. Put them on your system's `PATH`, or place your own tool binaries next to the portable launcher or in its adjacent `tools/` folder. Keep `batchmuxer-runtime/` and the `PORTABLE` marker beside the extracted launcher.

- **Linux** uses the host's GTK 3 and WebKitGTK 4.1. On Ubuntu 24.04, the media packages are `ffmpeg` and `mkvtoolnix`, with optional `aria2` for URLs and `7zip` for archives.
- **Windows** uses Microsoft Edge WebView2. Add the tool directories for `ffmpeg.exe`, `ffprobe.exe`, `mkvmerge.exe`, and `mkvextract.exe` to your Path. Add `aria2c.exe` and `7z.exe` for downloads and archives. The installer can fetch WebView2 if the desktop runtime is missing. [Microsoft WebView2 Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/)

## 2. Choose Desktop or WebUI

Launch BatchMuxer normally for Desktop. Choose **File → Open WebUI…** to open that same service in your browser. To start directly in the browser from the extracted folder, run `./BatchMuxer --web` on Linux or `.\BatchMuxer.exe --web` in Windows PowerShell. For an installed build, run `batchmuxer-desktop --web` on Linux or `.\batchmuxer-desktop.exe --web` from the Windows installation folder.

| Interface | Sign-in | File selection |
| --- | --- | --- |
| Desktop | Opens its local workspace automatically | **Add files…** opens the OS multi-file dialog. **Add folder…** opens the folder picker. Use the native pickers for output, attachments, and archives as well. |
| WebUI | Enter the service's access token | Browse authorized directories on the machine running BatchMuxer, or enter a server-side path. Configure those directories with `BATCHMUXER_ROOTS`. |

Desktop and WebUI share the same queue. Paste the contents of `access-token` in the WebUI sign-in form. Portable editions keep it in `state/` beside the launcher. Installed editions usually keep it in `~/.local/share/io.batchmuxer.desktop/state/` on Linux or `%LOCALAPPDATA%\io.batchmuxer.desktop\state\` on Windows. On Linux, add `--no-open` after `--web` to print the local URL and token in the terminal.

If your Linux desktop has no default browser configured, open the URL printed by `--web` in your browser.

The native pickers grant the backend access to files and folders you select. BatchMuxer remembers those locations beside its job state.

Both interfaces start in dark mode. Use **Light theme** in the toolbar to switch. BatchMuxer remembers your choice.

## 3. Run your first batch

1. Open **Input**. Select **Series** to process episodes, or **Movie** for a single film. Add the video and any companion audio or subtitles.
2. Choose **Inspect & match**. Episode filenames like `Demo.S01E01.mkv` help group sources. Resolve any matching issues before proceeding.
3. Open **Tracks**. Select a reference episode for a series. Keep and reorder the tracks you want, choose audio processing, and add per-episode overrides or attachments as needed.
4. Open **Output**. Choose **Matroska file** for one MKV per episode or **Standalone audio and subtitle files** to extract individual tracks. Pick a destination and check the generated filenames.
5. Choose **Review outputs**, confirm the exact paths and settings, then approve and enqueue. Follow each item in **Queue** for progress, cancellation, and logs.

To name series outputs, try `{series} {episode_label} - {episode_title}`. Edit the title lookup values in **Metadata**. You can define track names, container titles, and embedded tags separately. **File → Export settings** saves an editable JSON file, which you can reopen using **Import settings**.

## 4. If something goes wrong

- **Missing media tool** — Open **Input → Media tools**. Check your media tools on `PATH`, or check the adjacent `tools/` folder in a portable copy. Restart the backend after changing `PATH`.
- **Location rejected** — On Desktop, select it with the appropriate native picker. In the WebUI, select a server path inside a configured root. Keep media and outputs outside the service state directory.
- **Output already exists** — Choose a fresh filename or destination and review the new plan.
- **Stopping the app** — Closing a desktop window or browser tab leaves the backend running. In a terminal running the Python service, press **Ctrl+C** to shut it down cleanly.

The full guide covers [Desktop and WebUI setup](https://batchmuxer.github.io/BatchMuxer/#interfaces), [series matching and per-episode overrides](https://batchmuxer.github.io/BatchMuxer/#series), [track extraction and audio encoding](https://batchmuxer.github.io/BatchMuxer/#tracks), [metadata and TVmaze](https://batchmuxer.github.io/BatchMuxer/#metadata), [command-line approval](https://batchmuxer.github.io/BatchMuxer/#cli), and [Docker deployment](https://batchmuxer.github.io/BatchMuxer/#server).

## Development and publishing

Use Python 3.12+, uv, Node.js 24, and the media tools on `PATH`. Run `uv sync --all-packages --locked`, then `npm ci --prefix apps/frontend` and `npm run build --prefix apps/frontend`. For basic diagnostics run `uv run batchmuxer doctor`. The [developer guide](https://batchmuxer.github.io/BatchMuxer/#development) lists build commands and packaging checks.

BatchMuxer uses one UI-independent Python engine for the CLI and FastAPI server. React and Tauri share the UI. Preserve video stream copy, read-only sources, immutable exact-plan approval, and non-overwriting output publication. Keep tool arguments in vectors with timeouts, and keep FFprobe stream indices distinct from MKVMerge track IDs. Use small local fixtures and require approval before running media-writing tests. Keep credentials, caches, databases, and generated media out of Git. Push only with the project owner's approval.

To publish the documentation, select **GitHub Actions** as the source in **Settings → Pages**, then run **Documentation website** on the default branch. The workflow publishes the static `docs/` directory. [GitHub Pages setup](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)
