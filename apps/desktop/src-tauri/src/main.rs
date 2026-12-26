#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};
use tauri::Manager;

struct Backend(Mutex<Option<Child>>);

fn healthy() -> bool {
    let addr: SocketAddr = "127.0.0.1:8000".parse().expect("valid loopback address");
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(400)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(400)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(400)));
    if stream.write_all(b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n").is_err() {
        return false;
    }
    let mut response = String::new();
    let _ = stream.take(16384).read_to_string(&mut response);
    response.starts_with("HTTP/1.1 200") && response.contains("\"phase\":\"mvp\"")
}

fn main() {
    tauri::Builder::default()
        .manage(Backend(Mutex::new(None)))
        .setup(|app| {
            let addr: SocketAddr = "127.0.0.1:8000".parse()?;
            if !healthy() {
                // Never launch into an already occupied port or expose app IPC remotely.
                if TcpStream::connect_timeout(&addr, Duration::from_millis(300)).is_ok() {
                    eprintln!("Port 8000 is occupied by an unrecognized service.");
                    return Ok(());
                }
                let executable = std::env::var_os("BATCHMUXER_SERVER_EXECUTABLE")
                    .unwrap_or_else(|| "batchmuxer-server".into());
                match Command::new(executable)
                    .args(["--host", "127.0.0.1", "--port", "8000"])
                    .stdin(Stdio::null()).spawn() {
                    Ok(child) => { *app.state::<Backend>().0.lock().unwrap() = Some(child); }
                    Err(error) => { eprintln!("Start the Python backend first: {error}"); return Ok(()); }
                }
                let deadline = Instant::now() + Duration::from_secs(15);
                while Instant::now() < deadline && !healthy() {
                    thread::sleep(Duration::from_millis(250));
                }
            }
            if healthy() {
                if let Some(window) = app.get_webview_window("main") {
                    window.navigate("http://127.0.0.1:8000/".parse()?)?;
                }
            } else {
                eprintln!("Backend did not become ready. Check BatchMuxer configuration.");
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to build BatchMuxer desktop")
        .run(|_handle, event| {
            if let tauri::RunEvent::Exit = event {
                // Do not kill the shared service during a mux. Queued jobs continue
                // while the desktop window is closed; stop the service explicitly.
                eprintln!("BatchMuxer service remains running independently of the desktop window.");
            }
        });
}
