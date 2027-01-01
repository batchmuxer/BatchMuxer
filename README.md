# BatchMuxer

<img src="logo.png" alt="BatchMuxer logo" width="80" height="80">

BatchMuxer is a local-first batch media multiplexer for Linux and Windows. It assembles Matroska files with MKVMerge, optionally encodes audio with FFmpeg, and fetches series and episode metadata from TVmaze. Video always stays stream-copy, and source files stay intact.

[Download from GitHub Releases](https://github.com/batchmuxer/BatchMuxer/releases) · [Read the documentation](https://batchmuxer.github.io/BatchMuxer/) · [Browse the local guide](docs/index.html)

## Features

- Multiplex one movie or process an entire season with one output per episode.
- Add individual files, directories, local archives, and direct media or archive URLs.
- Scan nested directories and inspect codecs, stream properties, and source metadata with FFprobe.
- Download with Aria2 and extract with 7-Zip through background acquisition jobs.
- Match series inputs by episode markers such as `S01E02` or `1x02`.
- Supply manual episode assignments, primary selections, or expected episodes through advanced matching options.
- Select tracks from any matched source, including groups with multiple video files.
- Apply reference episode track settings to other episodes using stream properties and source identity.
- Override, add, replace, or omit tracks for individual episodes.
- Set a season’s ambiguity policy to review, prefer a named source, use the first match, or omit the track.
- Reorder output tracks by dragging or using the move controls.
- Select, filter, and bulk-edit tracks and attachments in one workspace.
- Edit track names, languages, flags, delay, and synchronization.
- Set compatible MKV track options for timestamps, tags, cues, subtitles, display, color, HDR, and projection.
- Copy audio or encode it to Opus, AAC, AC-3, E-AC-3, FLAC, Vorbis, MP3, or PCM.
- Adjust codec-specific rate control, bitrate or quality, channel count, sample rate, gain, and filters.
- Save and reuse audio encoder presets.
- Include embedded attachments or add external fonts and other attachment files.
- Extract audio or subtitles as standalone files, or assemble track-only Matroska files.
- Set movie titles and years, series names, and individual episode reference values.
- Enter episode reference titles in bulk with a configurable separator.
- Find a series by TVmaze ID or name and select which episode names, descriptions, ratings, or dates to apply.
- Choose and order TVmaze-derived tags independently of reference values.
- Rename selected TVmaze fields before embedding them as Matroska tags.
- Edit batch and per-episode container titles, embedded Matroska tags, and global tags XML.
- Use format tokens in track names, reference titles, container titles, tags, filenames, and directory layouts.
- Preview generated paths, choose filename separators, and detect existing or duplicate output paths.
- Approve the exact resolved batch before enqueueing, with fresh approval required after changes.
- Follow persistent jobs, progress, warnings, output paths, and logs, and cancel queued or running work.
- Export and import editable batch settings as JSON.
- Customize tab names and order, tab width, interface size, and font size in **View**.
- Run in the foreground by default or start a background service with `--daemon`.
- Run the same engine through Desktop, WebUI, CLI, Python, FastAPI, or Docker.

## Downloads

| Platform | Portable | Installer |
| --- | --- | --- |
| Linux x86-64 | Make the `-desktop-portable` or `-webui-portable` file executable and run it | Install the edition’s `.deb` |
| Windows x86-64 | Run the edition’s `-portable.exe` | Run the edition’s `-setup.exe` |

Desktop opens a native window with system file pickers. Standalone WebUI prints the browser address and access token in its terminal. On Linux, the installed browser launcher is `batchmuxer-web`. Desktop also offers **File → Open WebUI…** to open its own queue in the browser.

Use `--daemon` on either edition’s executable to start its background browser service. Normal Desktop launches close their backend with the window, and normal WebUI launches run until their terminal process stops. [Foreground and daemon commands](docs/deployment.html#process-mode)

Supply **FFmpeg**, **FFprobe**, and **MKVToolNix** through `PATH` or the portable executable’s adjacent `tools/` folder. Add Aria2 for URL downloads and 7-Zip for archives. Check **Input → Media tools** after starting BatchMuxer. [Installation and requirements](docs/installation.html)

## First batch

1. Open **Input**, choose **Movie** or **Series**, add source paths, and select **Inspect & match**.
2. Check **Matching**. Open **Tracks**, select a reference episode for a series, and choose the tracks, attachments, and audio processing.
3. Use **Metadata** for reference values and optional embedded tags. Set the destination and naming rules in **Output**.
4. Select **Review outputs**, verify paths and track settings, then approve and enqueue. Open **Queue** to follow processing.

Series names can use `{series} {episode_label} - {episode_title}`. Use **File → Export settings** to save the editable configuration. [Batch workflow](docs/workflow.html) · [Metadata and TVmaze](docs/metadata.html) · [Naming, approval, and queue](docs/output.html)

## Documentation

- [Installation, tools, and troubleshooting](docs/installation.html)
- [Batch sources and episode matching](docs/workflow.html)
- [Tracks, attachments, audio, and extraction](docs/tracks.html)
- [Metadata, TVmaze, and Matroska tags](docs/metadata.html)
- [Output naming, approval, and jobs](docs/output.html)
- [Web service, environment settings, and Docker](docs/deployment.html)
- [CLI, HTTP API, and Python library](docs/reference.html)
- [Repository layout, testing, and release builds](docs/development.html)
