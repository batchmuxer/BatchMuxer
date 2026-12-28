use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::thread;
use std::time::{Duration, Instant};
#[cfg(windows)]
use std::os::windows::process::CommandExt;

const LOOPBACK: &str = "127.0.0.1";

pub fn healthy(port: u16, token: Option<&str>) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(300)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(300)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(300)));
    let (path, authorization, marker) = match token {
        Some(value) if !value.is_empty() && !value.contains(['\r', '\n']) => {
            ("/api/config", format!("Authorization: Bearer {value}\r\n"), "\"roots\":")
        }
        Some(_) => return false,
        None => ("/health", String::new(), "\"phase\":\"mvp\""),
    };
    let request = format!("GET {path} HTTP/1.1\r\nHost: {LOOPBACK}\r\n{authorization}Connection: close\r\n\r\n");
    if stream.write_all(request.as_bytes()).is_err() {
        return false;
    }
    let mut response = String::new();
    let _ = stream.take(16384).read_to_string(&mut response);
    response.starts_with("HTTP/1.1 200 ") && response.contains(marker)
}

fn token_from(state: &Path) -> Option<String> {
    std::env::var("BATCHMUXER_TOKEN").ok().filter(|token| !token.is_empty())
        .or_else(|| fs::read_to_string(state.join("access-token")).ok())
        .map(|token| token.trim().to_owned())
}

fn existing(state: &Path, release: &str) -> io::Result<Option<(u16, String)>> {
    let mut info = String::new();
    if let Ok(value) = fs::read_to_string(state.join("desktop-service")) {
        info = value;
    }
    let mut fields = info.lines();
    let Some(port) = fields.next().and_then(|value| value.parse::<u16>().ok()) else {
        return Ok(None);
    };
    let Some(token) = token_from(state).filter(|token| healthy(port, Some(token))) else {
        return Ok(None);
    };
    if fields.next() != Some(release) {
        return Err(io::Error::other("A previous release is using the state directory. Stop its service before launching the update."));
    }
    Ok(Some((port, token)))
}

pub fn start(runtime: &Path, state: &Path, media: &Path) -> io::Result<(u16, String)> {
    let release = fs::read_to_string(runtime.join("VERSION"))?;
    if let Some(connection) = existing(state, release.trim())? {
        return Ok(connection);
    }
    fs::create_dir_all(state)?;
    let reservation = TcpListener::bind((LOOPBACK, 0))?;
    let port = reservation.local_addr()?.port();

    #[cfg(windows)]
    let python = {
        let mut command = Command::new(runtime.join("python/python.exe"));
        command.creation_flags(0x08000000); // CREATE_NO_WINDOW
        command.arg("-I");
        command
    };
    #[cfg(not(windows))]
    let python = Command::new(runtime.join("bin/python"));

    let child_log = File::create(state.join(format!("launcher-{}.log", std::process::id())))?;
    let mut command = python;
    command.arg(runtime.join("launch.py"))
        .args(["--no-open", "--quiet", "--port", &port.to_string(), "--state-dir"])
        .arg(state)
        .stdin(Stdio::null()).stdout(child_log.try_clone()?).stderr(child_log);
    if std::env::var_os("BATCHMUXER_ROOTS").is_none_or(|roots| roots.is_empty()) {
        fs::create_dir_all(media)?;
        command.arg("--media-dir").arg(media);
    }
    drop(reservation);
    let mut child = command.spawn()?;
    let deadline = Instant::now() + Duration::from_secs(20);
    while Instant::now() < deadline {
        if let Some(token) = token_from(state).filter(|token| healthy(port, Some(token))) {
            fs::write(state.join("desktop-service"), format!("{port}\n{release}"))?;
            return Ok((port, token));
        }
        if child.try_wait()?.is_some() {
            for _ in 0..10 {
                if let Some(connection) = existing(state, release.trim())? {
                    return Ok(connection);
                }
                thread::sleep(Duration::from_millis(100));
            }
            break;
        }
        thread::sleep(Duration::from_millis(150));
    }
    let _ = child.kill();
    let _ = child.wait();
    Err(io::Error::other(format!("The bundled backend did not start. See the launcher log in {}.", state.display())))
}

pub fn packaged_runtime(executable: &Path, resources: &Path) -> Option<PathBuf> {
    let adjacent = executable.parent().map(|parent| parent.join("batchmuxer-runtime"));
    adjacent.into_iter().chain([resources.join("batchmuxer-runtime")])
        .find(|path| path.join("launch.py").is_file())
}
