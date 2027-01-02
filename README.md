# BatchMuxer

<img src="logo.png" alt="BatchMuxer logo" width="80" height="80">

BatchMuxer is a local-first batch media multiplexer for Linux and Windows. It assembles Matroska files with MKVMerge, optionally encodes audio with FFmpeg, and fetches series and episode metadata from TVmaze. Video always stays stream-copy, and source files stay intact.

[Download from GitHub Releases](https://github.com/batchmuxer/BatchMuxer/releases) · [Read the documentation](https://batchmuxer.github.io/BatchMuxer/) · [Browse the local guide](docs/index.html)

## Features

- **Batch muxing and episode matching**
  - Use Single Mux for a movie or a selected episode, and Batch Mux for a series. Video stays stream-copy.
  - Open separate job tabs to prepare several movies, episode batches, or metadata edits at the same time.
  - Match episodes by filename markers such as `S01E02` or `1x02`, or assign them manually.
  - Apply track settings from a reference episode, make per-episode overrides, and choose how to handle ambiguous matches by season.

- **Sources and acquisition**
  - Add files, scan folders recursively, and inspect tracks and codecs with FFprobe.
  - Queue multiple local archives or direct URLs. Aria2 reports live download speed, and 7-Zip handles split and password-protected archives. Finished acquisition entries can be removed while keeping staged files.

- **Tracks, audio, and attachments**
  - Select tracks from any matched source, drag them into output order, and edit names, languages, flags, timing, and advanced Matroska options.
  - Copy audio or encode it with FFmpeg to Opus, AAC, AC-3, E-AC-3, FLAC, Vorbis, MP3, or PCM. Adjust codec settings and save encoder presets.
  - Keep embedded attachments or add external fonts and files. Extract standalone audio or subtitles, or assemble track-only MKVs.

- **TVmaze, metadata, and naming**
  - Use MKVPropEdit to edit container titles, global tags, and track headers on Matroska copies. Apply selected TVmaze fields to an episode batch, with the option to retain other global tags.
  - Find a series by name or ID and fetch episode titles, descriptions, ratings, and release dates. Choose, rename, and reorder the tags to embed.
  - Edit reference titles individually or in bulk. Set container titles, episode tags, and global tags XML separately.
  - Use format tokens in names and metadata. Preview filenames and folder layouts, choose filename separators, and flag path collisions.

- **Review and queue**
  - Review and approve the exact output plan before enqueueing. Changes require fresh approval.
  - Follow persistent jobs, view progress and logs, and cancel queued or running work. Import or export editable batch settings as JSON.
  - Open History to review completed jobs or clear their entries while keeping media files.

- **Desktop, WebUI, and automation**
  - Run Desktop or WebUI on Linux and Windows as a portable executable or installer. The same engine is available through the CLI, Python, FastAPI, and Docker.
  - Customize tab names, order, and width, along with interface and font sizes. Run in the foreground or start the service with `--daemon`.
  - Choose Classic (Qt Fusion), Dark, or Light from the Theme menu. Classic is the default for a fresh workspace.

## Downloads

| Platform | Portable | Installer |
| --- | --- | --- |
| Linux x86-64 | Make the `-desktop-portable` or `-webui-portable` file executable and run it | Install the edition’s `.deb` |
| Windows x86-64 | Run the edition’s `-portable.exe` | Run the edition’s `-setup.exe` |

Desktop opens a native window with system file pickers. Standalone WebUI prints the browser address and access token in its terminal. On Linux, the installed browser launcher is `batchmuxer-web`. Desktop also offers **File → Open WebUI…** to open its own queue in the browser.

Use `--daemon` on either edition’s executable to start its background browser service. Normal Desktop launches close their backend with the window, and normal WebUI launches run until their terminal process stops. [Foreground and daemon commands](docs/deployment.html#process-mode)

Supply **FFmpeg**, **FFprobe**, and **MKVToolNix** through `PATH` or the portable executable’s adjacent `tools/` folder. Add Aria2 for URL downloads and 7-Zip for archives. Check **Input → Media tools** after starting BatchMuxer. [Installation and requirements](docs/installation.html)

## First batch

1. Open **Input**. Choose **Mux**, select **Movie** or **Series**, and choose **Single Mux** or **Batch Mux**. Add source paths and select **Inspect & match**.
2. Check **Matching**. Open **Tracks**, select a reference episode for a series, and choose the tracks, attachments, and audio processing.
3. Use **Metadata** for reference values and optional embedded tags. Set the destination and naming rules in **Output**.
4. Select **Review outputs**, verify paths and track settings, then approve and enqueue. Open **Queue** to follow processing.

Series names can use `{series} {episode_label} - {episode_title}`. Use **File → Export settings** to save the editable configuration. [Batch workflow](docs/workflow.html) · [Metadata and TVmaze](docs/metadata.html) · [Naming, approval, and queue](docs/output.html)

For metadata edits on existing MKVs, choose **Edit Metadata**, select the file or files, and set a destination for the copies. Review the container title, global tags, and track header changes before enqueueing. [Metadata-only editing](docs/metadata.html#edit-existing)

## Documentation

- [Installation, tools, and troubleshooting](docs/installation.html)
- [Batch sources and episode matching](docs/workflow.html)
- [Tracks, attachments, audio, and extraction](docs/tracks.html)
- [Metadata, TVmaze, and Matroska tags](docs/metadata.html)
- [Output naming, approval, and jobs](docs/output.html)
- [Web service, environment settings, and Docker](docs/deployment.html)
- [CLI, HTTP API, and Python library](docs/reference.html)
- [Repository layout, testing, and release builds](docs/development.html)
