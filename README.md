# BatchMuxer

<img src="logo.png" alt="BatchMuxer logo" width="80" height="80">

BatchMuxer assembles movies and series into MKV files, or extracts selected audio and subtitles into separate files. It runs locally on Linux and Windows. Video is always copied, and you can choose whether to copy or encode audio. BatchMuxer preserves your sources and asks you to review and approve the exact outputs before processing.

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

## 2. Add your media

Portable editions use the `media` folder beside the launcher and store their data in `state`. Installed editions create **BatchMuxer Media** in your home folder. Put a copy of an authorized source file there for your first run, or set `BATCHMUXER_ROOTS` before starting BatchMuxer to authorize existing folders. Separate multiple folders with `:` on Linux and `;` on Windows.

1. Open **Input**, select **Movie** for one film or **Series** for episodes, and add files or a folder.
2. Choose **Inspect & match**. Review matching issues for a series. Episode filenames like `Demo.S01E01.mkv` help BatchMuxer group sources.
3. Open **Tracks**. Check the tracks you want to keep and drag them into output order. For a series, select a reference episode and review exceptions for other episodes. Add fonts or other attachments below the track table.
4. Open **Output**, choose a destination, and review the generated filenames. Choose **Matroska file** for an MKV, or **Standalone audio and subtitle files** for individual tracks.
5. Choose **Review outputs**, read the paths and track choices, then approve and enqueue. Follow progress in **Queue**.

To name series outputs, try `{series} {episode_label} - {episode_title}`. Edit the title lookup values in **Metadata**. You can define track names, container titles, and embedded tags separately. **File → Export settings** saves an editable JSON file, which you can reopen using **Import settings**.

## 3. If something goes wrong

- **Missing media tool** — Open **Input → Media tools**. In a portable build, confirm the whole runtime was extracted. In an installed build, check the tools on `PATH` and restart BatchMuxer.
- **Path outside authorized roots** — Use the default media folder or configure `BATCHMUXER_ROOTS` before launching the backend. Keep service state outside media roots.
- **Output already exists** — Choose a fresh filename or destination and review the new plan.
- **Stopping the app** — Closing a desktop window or browser tab leaves the backend running. In a terminal running the Python service, press **Ctrl+C** to shut it down cleanly.

The [full guide](https://batchmuxer.github.io/BatchMuxer/) covers subtitles, audio conversion, TVmaze, command-line approval, Docker, and local development.

## Development and publishing

Use Python 3.12+, uv, Node.js 24, and the media tools on `PATH`. Run `uv sync --all-packages --locked`, then `npm ci --prefix apps/frontend` and `npm run build --prefix apps/frontend`. For basic diagnostics run `uv run batchmuxer doctor`. The [developer guide](https://batchmuxer.github.io/BatchMuxer/#development) lists build commands and packaging checks.

BatchMuxer uses one UI-independent Python engine for the CLI and FastAPI server. React and Tauri share the UI. Preserve video stream copy, read-only sources, immutable exact-plan approval, and non-overwriting output publication. Keep tool arguments in vectors with timeouts, and keep FFprobe stream indices distinct from MKVMerge track IDs. Use small local fixtures and require approval before running media-writing tests. Keep credentials, caches, databases, and generated media out of Git. Push only with the project owner's approval.

To publish the documentation, select **GitHub Actions** as the source in **Settings → Pages**, then run **Documentation website** on the default branch. The workflow publishes the static `docs/` directory. [GitHub Pages setup](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)
