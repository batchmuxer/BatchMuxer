#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;
mod picker;

use std::path::PathBuf;
use std::sync::OnceLock;
use std::thread;
use tauri::{AppHandle, Manager, State, WebviewWindow};

#[derive(Default)]
struct Desktop {
    connection: OnceLock<Result<backend::Connection, String>>,
    picking: tauri::async_runtime::Mutex<()>,
}

fn local_window(window: &WebviewWindow) -> Result<(), String> {
    let url = window.url().map_err(|error| error.to_string())?;
    let local = matches!((url.scheme(), url.host_str()),
        ("tauri", Some("localhost")) | ("http" | "https", Some("tauri.localhost")));
    if window.label() == "main" && local && url.port().is_none() {
        Ok(())
    } else {
        Err("This action requires the BatchMuxer desktop window.".into())
    }
}

#[tauri::command]
async fn desktop_connect(app: AppHandle, window: WebviewWindow) -> Result<backend::Connection, String> {
    local_window(&window)?;
    tauri::async_runtime::spawn_blocking(move || app.state::<Desktop>().connection.wait().clone())
        .await.map_err(|error| error.to_string())?
}

#[tauri::command]
async fn desktop_pick(window: WebviewWindow, state: State<'_, Desktop>, kind: picker::Picker, start: Option<PathBuf>) -> Result<Vec<String>, String> {
    local_window(&window)?;
    let connection = state.connection.get().ok_or("BatchMuxer is starting.")?.clone()?;
    let _picker = state.picking.try_lock().map_err(|_| "A file picker is already open.")?;
    let paths = picker::choose(window, kind, start).await?;
    tauri::async_runtime::spawn_blocking(move || connection.grant(paths, kind.directories()))
        .await.map_err(|error| error.to_string())?
}

fn main() {
    tauri::Builder::default()
        .manage(Desktop::default())
        .invoke_handler(tauri::generate_handler![desktop_connect, desktop_pick])
        .setup(|app| {
            let executable = std::env::current_exe()?;
            let portable = executable.with_file_name("PORTABLE").is_file();
            let base = if portable {
                executable.parent().expect("executable has a parent").to_path_buf()
            } else {
                app.path().app_local_data_dir()?
            };
            let state = std::env::var_os("BATCHMUXER_DATA_DIR").filter(|path| !path.is_empty())
                .map(PathBuf::from).unwrap_or_else(|| base.join("state"));
            let media = if portable { base.join("media") } else { app.path().home_dir()?.join("BatchMuxer Media") };
            let runtime = backend::packaged_runtime(&executable, &app.path().resource_dir()?);
            let handle = app.handle().clone();
            thread::spawn(move || {
                let connection = backend::start(runtime.as_deref(), &state, &media).map_err(|error| error.to_string());
                let _ = handle.state::<Desktop>().connection.set(connection);
            });
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("failed to run BatchMuxer desktop");
}
