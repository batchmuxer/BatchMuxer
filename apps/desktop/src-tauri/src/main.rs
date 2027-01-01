#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;
mod picker;

use std::env;
use std::io;
use std::path::PathBuf;
use std::process::ChildStdin;
use std::sync::{Mutex, OnceLock};
use std::thread;
use tauri::{AppHandle, Manager, State, WebviewWindow};

#[derive(Default)]
struct Desktop {
    connection: OnceLock<Result<backend::Connection, String>>,
    backend_stdin: Mutex<Option<ChildStdin>>,
    picking: tauri::async_runtime::Mutex<()>,
}

struct ServicePaths {
    runtime: Option<PathBuf>,
    state: PathBuf,
    media: PathBuf,
}

impl ServicePaths {
    fn resolve(context: &tauri::Context<impl tauri::Runtime>) -> Result<Self, Box<dyn std::error::Error>> {
        let executable = env::current_exe()?;
        let directory = executable.parent().ok_or_else(|| io::Error::other("The executable has no parent directory."))?;
        let resources = tauri::utils::platform::resource_dir(context.package_info(), &tauri::Env::default())?;
        let runtime = backend::packaged_runtime(&executable, &resources);
        let portable_home = env::var_os("BATCHMUXER_PORTABLE_HOME").filter(|path| !path.is_empty()).map(PathBuf::from);
        let (base, media) = if let Some(home) = portable_home {
            let media = home.join("media");
            (home, media)
        } else if directory.join("PORTABLE").is_file() {
            (directory.to_path_buf(), directory.join("media"))
        } else {
            let data = dirs::data_local_dir().ok_or_else(|| io::Error::other("The local data directory could not be found."))?;
            let home = dirs::home_dir().ok_or_else(|| io::Error::other("The home directory could not be found."))?;
            (data.join(&context.config().identifier), home.join("BatchMuxer Media"))
        };
        let state = env::var_os("BATCHMUXER_DATA_DIR").filter(|path| !path.is_empty())
            .map(PathBuf::from).unwrap_or_else(|| base.join("state"));
        Ok(Self { runtime, state, media })
    }

    fn start(&self, daemon: bool) -> io::Result<backend::Service> {
        backend::start(self.runtime.as_deref(), &self.state, &self.media, daemon)
    }
}

#[cfg(target_os = "linux")]
fn open_browser(url: &str) -> io::Result<()> {
    use std::process::{Command, Stdio};
    use std::time::{Duration, Instant};

    for (program, prefix) in [("xdg-open", None), ("gio", Some("open"))] {
        let mut command = Command::new(program);
        command.args(prefix).arg(url)
            .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
        let Ok(mut child) = command.spawn() else {
            continue;
        };

        // Some launchers wait for the browser to close. Only wait for immediate failures.
        let deadline = Instant::now() + Duration::from_millis(400);
        loop {
            match child.try_wait()? {
                Some(status) if status.success() => return Ok(()),
                Some(_) => break,
                None if Instant::now() >= deadline => {
                    thread::spawn(move || {
                        let _ = child.wait();
                    });
                    return Ok(());
                }
                None => thread::sleep(Duration::from_millis(20)),
            }
        }
    }
    Err(io::Error::other("No desktop browser launcher is available or could open the URL."))
}

#[cfg(windows)]
fn open_browser(url: &str) -> io::Result<()> {
    use std::ptr::{null, null_mut};
    use windows_sys::Win32::UI::{Shell::ShellExecuteW, WindowsAndMessaging::SW_SHOWNORMAL};

    let url: Vec<u16> = url.encode_utf16().chain([0]).collect();
    // With a null verb, Windows uses the registered handler for the loopback URL.
    let result = unsafe { ShellExecuteW(null_mut(), null(), url.as_ptr(), null(), null(), SW_SHOWNORMAL) };
    if result as isize <= 32 {
        return Err(io::Error::other("Windows could not open the default browser."));
    }
    Ok(())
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

#[tauri::command]
async fn desktop_open_web(window: WebviewWindow, state: State<'_, Desktop>) -> Result<String, String> {
    local_window(&window)?;
    let connection = state.connection.get().ok_or("BatchMuxer is starting.")?.clone()?;
    let url = connection.url();
    tauri::async_runtime::spawn_blocking(move || {
        open_browser(&url).map_err(|_| format!("Open {url} in your browser."))?;
        Ok(url)
    }).await.map_err(|error| error.to_string())?
}

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let context = tauri::generate_context!();
    let paths = ServicePaths::resolve(&context)?;
    let arguments: Vec<_> = env::args_os().skip(1).collect();
    let daemon = arguments.iter().any(|argument| argument == "--daemon");
    let web = arguments.iter().any(|argument| argument == "--web");
    let version = arguments.iter().any(|argument| argument == "--version");
    if daemon || web || version {
        #[cfg(windows)]
        unsafe {
            use windows_sys::Win32::System::Console::{AttachConsole, ATTACH_PARENT_PROCESS};
            AttachConsole(ATTACH_PARENT_PROCESS);
        }
        if version {
            println!("BatchMuxer {}", context.package_info().version);
            return Ok(());
        }
        let backend::Service { connection, child, pid, .. } = paths.start(daemon)?;
        let url = connection.url();
        println!("BatchMuxer WebUI: {url} (PID {pid})");
        if daemon || arguments.iter().any(|argument| argument == "--no-open") {
            println!("Access token: {}", connection.token());
        } else if open_browser(&url).is_err() {
            eprintln!("WebUI is running. Open {url} in your browser.");
        }
        if let Some(mut child) = child {
            // Child::wait closes its stdin first. Hold the pipe until the CLI exits.
            let _owner = child.stdin.take();
            let status = child.wait()?;
            if !status.success() {
                return Err(io::Error::other(format!("BatchMuxer service exited with {status}.")).into());
            }
        }
        return Ok(());
    }
    tauri::Builder::default()
        .manage(Desktop::default())
        .invoke_handler(tauri::generate_handler![desktop_connect, desktop_pick, desktop_open_web])
        .setup(move |app| {
            let handle = app.handle().clone();
            thread::spawn(move || {
                let connection = paths.start(false).map(|service| {
                    if let Some(mut child) = service.child {
                        *handle.state::<Desktop>().backend_stdin.lock().unwrap() = child.stdin.take();
                        thread::spawn(move || { let _ = child.wait(); });
                    }
                    service.connection
                }).map_err(|error| error.to_string());
                let _ = handle.state::<Desktop>().connection.set(connection);
            });
            Ok(())
        })
        .build(context)?
        .run(|app, event| {
            if matches!(event, tauri::RunEvent::Exit) {
                app.state::<Desktop>().backend_stdin.lock().unwrap().take();
            }
        });
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("BatchMuxer: {error}");
        std::process::exit(1);
    }
}
