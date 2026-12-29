use serde::Deserialize;
use std::path::{Path, PathBuf};
use tauri::WebviewWindow;

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Picker {
    Files,
    Folder,
    Destination,
    Attachments,
    Archive,
    Staging,
}

impl Picker {
    pub fn directories(self) -> bool {
        matches!(self, Self::Folder | Self::Destination | Self::Staging)
    }

    fn multiple(self) -> bool {
        matches!(self, Self::Files | Self::Attachments)
    }

    fn title(self) -> &'static str {
        match self {
            Self::Files => "Add media files",
            Self::Folder => "Add a source folder",
            Self::Destination => "Choose the output folder",
            Self::Attachments => "Add attachments",
            Self::Archive => "Choose an archive",
            Self::Staging => "Choose the staging folder",
        }
    }
}

fn initial_folder(path: Option<&Path>) -> Option<&Path> {
    let path = path.filter(|path| path.is_absolute())?;
    if path.is_dir() {
        Some(path)
    } else {
        path.parent().filter(|parent| parent.is_dir())
    }
}

#[cfg(target_os = "linux")]
pub async fn choose(window: WebviewWindow, kind: Picker, start: Option<PathBuf>) -> Result<Vec<PathBuf>, String> {
    use gtk::prelude::*;
    let (sender, mut receiver) = tauri::async_runtime::channel(1);
    let parent = window.clone();
    window.run_on_main_thread(move || {
        let result = parent.gtk_window().map(|parent| {
            let action = if kind.directories() { gtk::FileChooserAction::SelectFolder } else { gtk::FileChooserAction::Open };
            let dialog = gtk::FileChooserDialog::with_buttons(Some(kind.title()), Some(&parent), action,
                &[("Cancel", gtk::ResponseType::Cancel), ("Select", gtk::ResponseType::Accept)]);
            dialog.set_default_response(gtk::ResponseType::Accept);
            dialog.set_modal(true);
            dialog.set_local_only(true);
            dialog.set_select_multiple(kind.multiple());
            if let Some(path) = initial_folder(start.as_deref()) {
                dialog.set_current_folder(path);
            }
            let selected = if dialog.run() == gtk::ResponseType::Accept {
                dialog.filenames()
            } else {
                Vec::new()
            };
            dialog.close();
            selected
        }).map_err(|error| error.to_string());
        let _ = sender.try_send(result);
    }).map_err(|error| error.to_string())?;
    receiver.recv().await.ok_or_else(|| "The file picker closed unexpectedly.".to_owned())?
}

#[cfg(windows)]
pub async fn choose(window: WebviewWindow, kind: Picker, start: Option<PathBuf>) -> Result<Vec<PathBuf>, String> {
    use std::os::windows::process::CommandExt;
    use std::process::{Command, Stdio};

    let owner = window.hwnd().map_err(|error| error.to_string())?.0 as isize;
    tauri::async_runtime::spawn_blocking(move || {
        let shell = std::env::var_os("SystemRoot").map(PathBuf::from).ok_or("Windows system directory unavailable.")?
            .join("System32/WindowsPowerShell/v1.0/powershell.exe");
        let mut command = Command::new(shell);
        command.args(["-NoProfile", "-NonInteractive", "-STA", "-Command", include_str!("picker.ps1")])
            .env("BATCHMUXER_PICK_OWNER", owner.to_string())
            .env("BATCHMUXER_PICK_TITLE", kind.title())
            .env("BATCHMUXER_PICK_FOLDER", if kind.directories() { "1" } else { "0" })
            .env("BATCHMUXER_PICK_MULTIPLE", if kind.multiple() { "1" } else { "0" })
            .env("BATCHMUXER_PICK_START", initial_folder(start.as_deref()).unwrap_or_else(|| Path::new("")))
            .creation_flags(0x08000000)
            .stdin(Stdio::null());
        let output = command.output().map_err(|error| error.to_string())?;
        if !output.status.success() {
            return Err(format!("Could not open the Windows file picker: {}", String::from_utf8_lossy(&output.stderr).trim()));
        }
        serde_json::from_slice(&output.stdout).map_err(|error| error.to_string())
    }).await.map_err(|error| error.to_string())?
}
