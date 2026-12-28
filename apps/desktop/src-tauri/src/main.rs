#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;

use std::net::{SocketAddr, TcpStream};
use std::process::{Command, Stdio};
use std::thread;
use std::time::{Duration, Instant};
use tauri::{Manager, Url};

fn development_backend() -> std::io::Result<()> {
    if backend::healthy(8000, None) {
        return Ok(());
    }
    let addr = SocketAddr::from(([127, 0, 0, 1], 8000));
    if TcpStream::connect_timeout(&addr, Duration::from_millis(300)).is_ok() {
        return Err(std::io::Error::other("Port 8000 is occupied by another service."));
    }
    let executable = std::env::var_os("BATCHMUXER_SERVER_EXECUTABLE")
        .unwrap_or_else(|| "batchmuxer-server".into());
    let mut child = Command::new(executable).args(["--host", "127.0.0.1", "--port", "8000"])
        .stdin(Stdio::null()).spawn()?;
    let deadline = Instant::now() + Duration::from_secs(15);
    while Instant::now() < deadline && child.try_wait()?.is_none() {
        if backend::healthy(8000, None) {
            return Ok(());
        }
        thread::sleep(Duration::from_millis(200));
    }
    let _ = child.kill();
    let _ = child.wait();
    Err(std::io::Error::other("The development backend did not become ready."))
}

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let executable = std::env::current_exe()?;
            let portable = executable.with_file_name("PORTABLE").is_file();
            let default_media = app.path().home_dir()?.join("BatchMuxer Media");
            let base = if portable {
                executable.parent().expect("executable has a parent").to_path_buf()
            } else {
                app.path().app_local_data_dir()?
            };
            let runtime = backend::packaged_runtime(&executable, &app.path().resource_dir()?);
            let Some(window) = app.get_webview_window("main") else { return Ok(()) };
            thread::spawn(move || {
                let connection = match runtime {
                    Some(runtime) => {
                        let state = std::env::var_os("BATCHMUXER_DATA_DIR").filter(|path| !path.is_empty())
                            .map(std::path::PathBuf::from).unwrap_or_else(|| base.join("state"));
                        let media = if portable { base.join("media") } else { default_media };
                        backend::start(&runtime, &state, &media).map(|(port, token)| (port, Some(token)))
                    }
                    None => development_backend().map(|()| (8000, None)),
                };
                match connection {
                    Ok((port, token)) => {
                        let mut url = Url::parse(&format!("http://127.0.0.1:{port}/")).expect("valid loopback URL");
                        if let Some(token) = token {
                            url.query_pairs_mut().append_pair("desktop-token", &token);
                            let fragment = url.query().map(str::to_owned);
                            url.set_query(None);
                            url.set_fragment(fragment.as_deref());
                        }
                        if let Err(error) = window.navigate(url) {
                            eprintln!("Could not open BatchMuxer: {error}");
                        }
                    }
                    Err(error) => {
                        eprintln!("Could not start BatchMuxer: {error}");
                        let _ = window.set_title(&format!("BatchMuxer — {error}"));
                    }
                }
            });
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("failed to run BatchMuxer desktop");
}
