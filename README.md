# BatchMuxer

<img src="logo.png" alt="BatchMuxer logo" width="80" height="80">

BatchMuxer is a local-first batch media multiplexer for Linux and Windows. It assembles Matroska files with MKVMerge, supports optional audio encoding with FFmpeg, and fetches series and episode metadata automatically from TVmaze when you request it. Review the fetched metadata and choose the fields to include.

Configure tracks on one reference episode, apply those settings across a season, and make per-episode adjustments where needed. BatchMuxer also handles single movies and standalone audio or subtitle extraction. Review the exact outputs before queuing a batch. Video is always copied, and the original media stays intact.

[Full documentation](https://batchmuxer.github.io/BatchMuxer/) · [Local documentation source](docs/index.html) · [Build downloads](https://github.com/batchmuxer/BatchMuxer/actions/workflows/desktop.yml)

## 1. Get BatchMuxer

Open **Actions → Desktop and WebUI builds** and choose a successful run. Download the **Desktop** or **WebUI** artifact for your operating system. GitHub wraps the two package options and their checksums in an outer ZIP.

| Platform | Single-file portable | Installer |
| --- | --- | --- |
| Linux x86-64 | Make the `-desktop-portable` or `-webui-portable` file executable and run it | Install the edition's `.deb` with your package manager |
| Windows x86-64 | Run the edition's `-portable.exe` | Run the edition's `-setup.exe` |

The portable executable unpacks its runtime into your user cache on first launch. It uses the operating system's `tar` and keeps job state beside the launcher in `batchmuxer-desktop-state/` or `batchmuxer-web-state/`. Keep the executable in a writable directory.

Supply FFmpeg, FFprobe, MKVToolNix, Aria2, and 7-Zip separately through `PATH` or the portable launcher's adjacent `tools/` folder. Aria2 and 7-Zip are needed for URL downloads and archive extraction respectively.

## 2. Choose Desktop or WebUI

Both editions use the same compact workspace and Python engine.

| Edition | How to start | File selection |
| --- | --- | --- |
| Desktop | Run the Desktop executable or open **BatchMuxer** from the app menu | Native file and folder pickers grant access to selected locations |
| WebUI | Run the WebUI executable, or use `batchmuxer-web` on installed Linux and **BatchMuxer WebUI** from the Windows Start menu | Enter a server-side path or use **Browse server files or directories** |

Desktop requires GTK 3 and WebKitGTK 4.1 on Linux, or WebView2 on Windows. Standalone WebUI runs in your browser, including when the service is launched on a Linux host without a graphical desktop.

WebUI prints a local address and an access token. Paste the token into the sign-in form. If the browser does not open automatically, visit the printed address. You can use `--no-open` to start the standalone service without opening a browser. Configure authorized directories with `BATCHMUXER_ROOTS` or repeat the `--media-dir` option.

The editions keep separate queues. Desktop also offers **File → Open WebUI…** to view its own queue in a browser. For an installed Desktop copy, the token is usually in `~/.local/share/io.batchmuxer.desktop/state/access-token` on Linux or `%LOCALAPPDATA%/io.batchmuxer.desktop/state/access-token` on Windows.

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
