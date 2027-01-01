use serde::Serialize;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::thread;
use std::time::{Duration, Instant};
#[cfg(windows)]
use std::os::windows::process::CommandExt;
#[cfg(unix)]
use std::os::unix::process::CommandExt;

const LOOPBACK: &str = "127.0.0.1";

#[derive(Clone, Serialize)]
pub struct Connection {
    port: u16,
    token: String,
    #[serde(skip)]
    desktop_key: String,
}

pub struct Service {
    pub connection: Connection,
    pub child: Option<Child>,
    pub pid: u32,
    daemon: bool,
}

impl Connection {
    pub fn url(&self) -> String {
        format!("http://{LOOPBACK}:{}", self.port)
    }

    pub fn token(&self) -> &str {
        &self.token
    }

    fn request(&self, head: &str, body: &[u8], timeout: Duration) -> io::Result<String> {
        let addr = SocketAddr::from(([127, 0, 0, 1], self.port));
        let mut stream = TcpStream::connect_timeout(&addr, timeout)?;
        stream.set_read_timeout(Some(timeout))?;
        stream.set_write_timeout(Some(timeout))?;
        stream.write_all(head.as_bytes())?;
        stream.write_all(body)?;
        let mut response = String::new();
        stream.take(4 * 1024 * 1024).read_to_string(&mut response)?;
        Ok(response)
    }

    fn healthy(&self) -> bool {
        let request = format!(
            "GET /api/config HTTP/1.1\r\nHost: {LOOPBACK}\r\nAuthorization: Bearer {}\r\nConnection: close\r\n\r\n",
            self.token
        );
        self.request(&request, &[], Duration::from_millis(350)).is_ok_and(|response| {
            response.starts_with("HTTP/1.1 200 ") && response.contains("\"roots\":")
        })
    }

    pub fn grant(&self, paths: Vec<PathBuf>, directories: bool) -> Result<Vec<String>, String> {
        if paths.is_empty() {
            return Ok(Vec::new());
        }
        let body = serde_json::to_vec(&serde_json::json!({ "paths": paths, "directories": directories }))
            .map_err(|error| error.to_string())?;
        let head = format!(
            "POST /api/desktop/selection HTTP/1.1\r\nHost: {LOOPBACK}\r\nAuthorization: Bearer {}\r\nX-BatchMuxer-Desktop-Key: {}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
            self.token, self.desktop_key, body.len()
        );
        let response = self.request(&head, &body, Duration::from_secs(8)).map_err(|error| error.to_string())?;
        let (_, payload) = response.split_once("\r\n\r\n").ok_or("The backend returned an incomplete response.")?;
        if !response.starts_with("HTTP/1.1 200 ") {
            let detail = serde_json::from_str::<serde_json::Value>(payload).ok()
                .and_then(|value| value["detail"].as_str().map(str::to_owned));
            return Err(detail.unwrap_or_else(|| "The backend could not open the selected locations.".into()));
        }
        serde_json::from_str(payload).map_err(|error| error.to_string())
    }
}

fn credentials(state: &Path, port: u16) -> Option<Connection> {
    let token = std::env::var("BATCHMUXER_TOKEN").ok().filter(|token| !token.is_empty())
        .or_else(|| fs::read_to_string(state.join("access-token")).ok())?;
    let desktop_key = fs::read_to_string(state.join("desktop-key")).unwrap_or_default();
    let token = token.trim();
    let desktop_key = desktop_key.trim();
    if token.is_empty() || token.contains(['\r', '\n']) || desktop_key.contains(['\r', '\n']) {
        return None;
    }
    Some(Connection { port, token: token.to_owned(), desktop_key: desktop_key.to_owned() })
}

fn existing(state: &Path, release: &str) -> io::Result<Option<Service>> {
    let info = fs::read_to_string(state.join("desktop-service")).unwrap_or_default();
    let mut fields = info.lines();
    let Some(port) = fields.next().and_then(|value| value.parse::<u16>().ok()) else {
        return Ok(None);
    };
    let Some(connection) = credentials(state, port).filter(Connection::healthy) else {
        return Ok(None);
    };
    if fields.next() != Some(release) || connection.desktop_key.is_empty() {
        return Err(io::Error::other("A previous release is using the state directory. Stop its backend before launching this update."));
    }
    let pid = fields.next().and_then(|value| value.parse::<u32>().ok()).unwrap_or(0);
    let daemon = fields.next() == Some("daemon");
    Ok(Some(Service { connection, child: None, pid, daemon }))
}

fn backend_command(runtime: Option<&Path>) -> Command {
    if let Some(runtime) = runtime {
        #[cfg(windows)]
        let mut command = Command::new(runtime.join("python/python.exe"));
        #[cfg(not(windows))]
        let mut command = Command::new(runtime.join("bin/python"));
        #[cfg(windows)]
        command.arg("-I");
        command.arg(runtime.join("launch.py")).args(["--no-open", "--quiet"]);
        command
    } else {
        let executable = std::env::var_os("BATCHMUXER_SERVER_EXECUTABLE")
            .unwrap_or_else(|| "batchmuxer-server".into());
        let mut command = Command::new(executable);
        command.args(["--host", LOOPBACK]);
        command
    }
}

pub fn start(runtime: Option<&Path>, state: &Path, media: &Path, daemon: bool) -> io::Result<Service> {
    let release = match runtime {
        Some(runtime) => fs::read_to_string(runtime.join("VERSION"))?.trim().to_owned(),
        None => "desktop-development".to_owned(),
    };
    fs::create_dir_all(state)?;
    // Desktop and WebUI can be launched together. Only one backend may open this state.
    let lock = OpenOptions::new().write(true).create(true).truncate(false).open(state.join("desktop-start.lock"))?;
    lock.lock()?;
    if let Some(service) = existing(state, &release)? {
        if daemon && !service.daemon {
            return Err(io::Error::other("Close the foreground BatchMuxer instance before starting its daemon."));
        }
        return Ok(service);
    }
    let reservation = TcpListener::bind((LOOPBACK, 0))?;
    let port = reservation.local_addr()?.port();
    let mut command = backend_command(runtime);
    #[cfg(windows)]
    command.creation_flags(if daemon { 0x00000208 } else { 0x08000000 }); // detached group or hidden console
    #[cfg(unix)]
    if daemon {
        command.process_group(0);
    }
    let child_log = File::create(state.join(format!("launcher-{}.log", std::process::id())))?;
    command.args(["--desktop", "--port", &port.to_string()])
        .env("BATCHMUXER_DATA_DIR", state)
        .stdout(child_log.try_clone()?).stderr(child_log);
    if daemon {
        command.stdin(Stdio::null());
    } else {
        command.arg("--parent-stdin").stdin(Stdio::piped());
    }
    if std::env::var_os("BATCHMUXER_ROOTS").is_none_or(|roots| roots.is_empty()) {
        fs::create_dir_all(media)?;
        command.env("BATCHMUXER_ROOTS", media);
    }
    drop(reservation);
    let mut child = command.spawn()?;
    let deadline = Instant::now() + Duration::from_secs(20);
    while Instant::now() < deadline {
        if let Some(connection) = credentials(state, port).filter(|connection| !connection.desktop_key.is_empty() && connection.healthy()) {
            let pid = child.id();
            let mode = if daemon { "daemon" } else { "foreground" };
            fs::write(state.join("desktop-service"), format!("{port}\n{release}\n{pid}\n{mode}\n"))?;
            return Ok(Service { connection, child: if daemon { None } else { Some(child) }, pid, daemon });
        }
        if child.try_wait()?.is_some() {
            for _ in 0..10 {
                if let Some(connection) = existing(state, &release)? {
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
    Err(io::Error::other(format!("The desktop backend did not start. See the launcher log in {}.", state.display())))
}

pub fn packaged_runtime(executable: &Path, resources: &Path) -> Option<PathBuf> {
    let adjacent = executable.parent().map(|parent| parent.join("batchmuxer-runtime"));
    adjacent.into_iter().chain([resources.join("batchmuxer-runtime")])
        .find(|path| path.join("launch.py").is_file())
}
