# BatchMuxer desktop

The Tauri window hosts the same Tracks, Metadata, Output, Review, and Queue workspaces as the browser. The native portable archive and installer include the Python backend and the media tools.

| Platform | Portable | Installer |
| --- | --- | --- |
| Linux x86-64 (Ubuntu) | Extract the `.tar.xz` and launch `BatchMuxer` | Install the `.deb` with your package manager |
| Windows x86-64 | Extract the `.zip` and run `BatchMuxer.exe` | Run the NSIS `-setup.exe` |

Linux uses the host's WebKitGTK 4.1 and GTK 3. The Windows portable build needs Microsoft Edge WebView2 Runtime. The NSIS installer uses the standard Tauri WebView2 bootstrapper when the runtime is missing. The builds are unsigned.

Keep the portable launcher's `batchmuxer-runtime` folder and `PORTABLE` file beside the executable. Portable builds authorize the adjacent `media/` directory and write job data in `state/`. Installed builds authorize `BatchMuxer Media` in your home directory and keep state under the application's platform data directory. Create or move media into an authorized folder, or set `BATCHMUXER_ROOTS` before starting the launcher to authorize other existing directories. The path separator is a colon on Linux and a semicolon on Windows. Close any earlier backend using the same state before changing its roots or upgrading an installed build. Closing the window leaves the backend running so jobs can finish.

## GitHub Actions

Run **Desktop builds** using **Run workflow**, or push a version tag (`v*`) when publishing is authorized. Each hosted runner tests the shared frontend, stages and checks its local Python and media runtime, and builds the portable artifact and installer. The artifacts and SHA-256 checksums appear on the workflow run under **Artifacts**. The workflow uses Ubuntu 24.04 and Windows Server 2025 x86-64 runners.

## Local Linux build

With the documented project dependencies, x86-64 Ubuntu tools, and Tauri build libraries installed, from the repository root run:

```sh
npm run build --prefix apps/frontend
uv run --offline --no-sync python deployment/portable/build.py --stage apps/desktop/src-tauri/release-runtime
uv run --offline --no-sync python deployment/desktop/smoke_runtime.py apps/desktop/src-tauri/release-runtime
npm run build --prefix apps/desktop -- --ci --bundles deb --config src-tauri/tauri.release.conf.json
uv run --offline --no-sync python deployment/desktop/collect.py
```

Pass `--sevenzip /path/to/7z` when 7-Zip is already installed outside the default system directories. The staging directory must be new. `collect.py` takes `--target` for a custom Cargo target directory. With no bundled runtime, the development build can still connect to a configured external local service at port 8000.

The Windows workflow stages media binaries from the FFmpeg, MKVToolNix, Aria2, and 7-Zip packages installed on the CI runner. Bundled tool notices, when supplied by those distributions, are in the runtime's `licenses` directory.

## App branding

The root `logo.png` is the source for the Linux and Windows app icons, the Windows installer and uninstaller icon, and the shared UI and favicon. To regenerate the tracked variants with the installed Tauri CLI, run from the repository root:

```sh
icons=$(mktemp -d)
npm --prefix apps/desktop run tauri -- icon ../../logo.png --output "$icons"
cp "$icons"/*.png "$icons/icon.ico" "$icons/icon.icns" apps/desktop/src-tauri/icons/
cp "$icons/128x128.png" apps/frontend/src/assets/batchmuxer-logo.png
```
