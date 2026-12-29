# BatchMuxer

<img src="logo.png" alt="BatchMuxer logo" width="80" height="80">

BatchMuxer is a local batch media authoring tool for Linux and Windows. Set up tracks on a reference episode, apply those choices across a series, and review the entire batch before it enters the queue. Use it to assemble MKVs, extract subtitles or audio, and convert audio across many files. A single movie works with the same tools. Video is always copied, and your original files stay intact.

[Full documentation](https://batchmuxer.github.io/BatchMuxer/) · [Local documentation source](docs/index.html) · [Build downloads](https://github.com/batchmuxer/BatchMuxer/actions/workflows/desktop.yml)

## 1. Get BatchMuxer

Open **Actions → Desktop builds**, select a successful run, and download the artifact for your operating system. Extract GitHub's outer artifact ZIP first. Inside are the portable archive, the installer, and their SHA-256 checksums.

| Platform | Portable | Installer |
| --- | --- | --- |
| Linux x86-64 | Extract the `-portable.tar.xz` and launch `BatchMuxer` | Install the `.deb` with your package manager |
| Windows x86-64 | Extract the `-portable.zip` and run `BatchMuxer.exe` | Run the `-setup.exe` installer |

The **portable** edition includes FFmpeg, FFprobe, MKVToolNix, Aria2, and 7-Zip in `batchmuxer-runtime/tools/`. Keep that folder beside the application as part of its extracted runtime. The **installer** is smaller and uses media tools from your system's `PATH`. Both editions include the local Python backend.

- **Linux** uses the host's GTK 3 and WebKitGTK 4.1. For the installer, put FFmpeg and MKVToolNix on `PATH`. On Ubuntu 24.04, the packages are `ffmpeg` and `mkvtoolnix`. Aria2 and 7-Zip are optional for URL and archive workflows.
- **Windows** uses Microsoft Edge WebView2. For the installer, add the directories containing `ffmpeg.exe`, `ffprobe.exe`, `mkvmerge.exe`, and `mkvextract.exe` to `PATH`. Add `aria2c.exe` and `7z.exe` if you use downloads or archives. Restart the BatchMuxer backend after changing `PATH`. [Microsoft WebView2 Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/)

## 2. Choose Desktop or WebUI

| Interface | Sign-in | File selection |
| --- | --- | --- |
| Desktop | Opens its local workspace automatically | **Add files…** opens the OS multi-file dialog. **Add folder…** opens the folder picker. Use the native pickers for output, attachments, and archives as well. |
| WebUI | Enter the service's access token | Browse authorized directories on the machine running BatchMuxer, or enter a server-side path. Configure those directories with `BATCHMUXER_ROOTS`. |

The desktop pickers let you select your existing media in place. Each pick grants the local backend access to that file or folder. BatchMuxer remembers those locations beside its job state. Portable editions keep state in `state/` beside the launcher, while installed editions store it in the platform’s app-data directory.

Both interfaces start in dark mode. Use **Light theme** in the toolbar to switch. BatchMuxer remembers your choice.

## 3. Run your first batch

1. Open **Input**. Select **Series** to process episodes, or **Movie** for a single film. Add the video and any companion audio or subtitles.
2. Choose **Inspect & match**. Episode filenames like `Demo.S01E01.mkv` help group sources. Resolve any matching issues before proceeding.
3. Open **Tracks**. Select a reference episode for a series. Keep and reorder the tracks you want, choose audio processing, and add per-episode overrides or attachments as needed.
4. Open **Output**. Choose **Matroska file** for one MKV per episode or **Standalone audio and subtitle files** to extract individual tracks. Pick a destination and check the generated filenames.
5. Choose **Review outputs**, confirm the exact paths and settings, then approve and enqueue. Follow each item in **Queue** for progress, cancellation, and logs.

To name series outputs, try `{series} {episode_label} - {episode_title}`. Edit the title lookup values in **Metadata**. You can define track names, container titles, and embedded tags separately. **File → Export settings** saves an editable JSON file, which you can reopen using **Import settings**.

## 4. If something goes wrong

- **Missing media tool** — Open **Input → Media tools**. In a portable build, confirm the whole runtime was extracted. In an installed build, check the tools on `PATH` and restart BatchMuxer.
- **Location rejected** — On Desktop, select it with the appropriate native picker. In the WebUI, select a server path inside a configured root. Keep media and outputs outside the service state directory.
- **Output already exists** — Choose a fresh filename or destination and review the new plan.
- **Stopping the app** — Closing a desktop window or browser tab leaves the backend running. In a terminal running the Python service, press **Ctrl+C** to shut it down cleanly.

The full guide covers [Desktop and WebUI setup](https://batchmuxer.github.io/BatchMuxer/#interfaces), [series matching and per-episode overrides](https://batchmuxer.github.io/BatchMuxer/#series), [track extraction and audio encoding](https://batchmuxer.github.io/BatchMuxer/#tracks), [metadata and TVmaze](https://batchmuxer.github.io/BatchMuxer/#metadata), [command-line approval](https://batchmuxer.github.io/BatchMuxer/#cli), and [Docker deployment](https://batchmuxer.github.io/BatchMuxer/#server).

## Development and publishing

Use Python 3.12+, uv, Node.js 24, and the media tools on `PATH`. Run `uv sync --all-packages --locked`, then `npm ci --prefix apps/frontend` and `npm run build --prefix apps/frontend`. For basic diagnostics run `uv run batchmuxer doctor`. The [developer guide](https://batchmuxer.github.io/BatchMuxer/#development) lists build commands and packaging checks.

BatchMuxer uses one UI-independent Python engine for the CLI and FastAPI server. React and Tauri share the UI. Preserve video stream copy, read-only sources, immutable exact-plan approval, and non-overwriting output publication. Keep tool arguments in vectors with timeouts, and keep FFprobe stream indices distinct from MKVMerge track IDs. Use small local fixtures and require approval before running media-writing tests. Keep credentials, caches, databases, and generated media out of Git. Push only with the project owner's approval.

To publish the documentation, select **GitHub Actions** as the source in **Settings → Pages**, then run **Documentation website** on the default branch. The workflow publishes the static `docs/` directory. [GitHub Pages setup](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)
