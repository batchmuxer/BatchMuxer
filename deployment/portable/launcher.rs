// Small release launcher. The portable form has a compressed runtime appended after the executable.
use std::env;
use std::fs::{self, File};
use std::io::{self, Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::process::{self, Command, Stdio};
use std::time::{SystemTime, UNIX_EPOCH};

const MAGIC: &[u8; 8] = b"BMUXAR01";
const FOOTER_LEN: u64 = 48;
const EDITION: &str = if cfg!(desktop) { "desktop" } else { "web" };

fn data_home() -> io::Result<PathBuf> {
    #[cfg(windows)]
    let path = env::var_os("LOCALAPPDATA").map(PathBuf::from);
    #[cfg(not(windows))]
    let path = env::var_os("XDG_DATA_HOME").map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .or_else(|| env::var_os("HOME").map(|home| PathBuf::from(home).join(".local/share")));
    path.ok_or_else(|| io::Error::other("Could not locate the local data directory."))
}

fn portable_cache() -> io::Result<PathBuf> {
    #[cfg(windows)]
    let path = data_home()?.join("BatchMuxer/c").join(if cfg!(desktop) { "d" } else { "w" });
    #[cfg(not(windows))]
    let path = env::var_os("XDG_CACHE_HOME").map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .or_else(|| env::var_os("HOME").map(|home| PathBuf::from(home).join(".cache")))
        .ok_or_else(|| io::Error::other("Could not locate the user cache directory."))?
        .join("batchmuxer").join(EDITION);
    Ok(path)
}

fn extract(mut archive: impl Read, destination: &Path) -> io::Result<()> {
    #[cfg(windows)]
    let tar = PathBuf::from(env::var_os("SystemRoot").unwrap_or_else(|| r"C:\Windows".into()))
        .join("System32/tar.exe");
    #[cfg(not(windows))]
    let tar = PathBuf::from("/usr/bin/tar");

    let flags = if cfg!(windows) { "-xf" } else { "-xJf" };
    let mut child = Command::new(tar)
        .args([flags, "-", "-C"]).arg(destination)
        .stdin(Stdio::piped()).spawn()?;
    let written = io::copy(&mut archive, &mut child.stdin.take().expect("piped standard input"));
    let status = child.wait()?;
    if status.success() {
        written?;
        Ok(())
    } else {
        Err(io::Error::other("Could not unpack the BatchMuxer runtime."))
    }
}

fn unpack(executable: &Path) -> io::Result<Option<PathBuf>> {
    let mut file = File::open(executable)?;
    let size = file.metadata()?.len();
    if size <= FOOTER_LEN {
        return Ok(None);
    }
    file.seek(SeekFrom::End(-(FOOTER_LEN as i64)))?;
    let mut footer = [0; FOOTER_LEN as usize];
    file.read_exact(&mut footer)?;
    if &footer[..8] != MAGIC {
        return Ok(None);
    }
    let length = u64::from_le_bytes(footer[8..16].try_into().unwrap());
    let offset = size.checked_sub(FOOTER_LEN).and_then(|end| end.checked_sub(length))
        .filter(|offset| *offset > 0 && length > 0)
        .ok_or_else(|| io::Error::other("The BatchMuxer portable payload is damaged."))?;
    // Leave space below Windows MAX_PATH for Python's nested native extension paths.
    #[cfg(windows)]
    let digest = &footer[16..28];
    #[cfg(not(windows))]
    let digest = &footer[16..];
    let identifier: String = digest.iter().map(|byte| format!("{byte:02x}")).collect();
    let cache = portable_cache()?;
    let runtime = cache.join(identifier);
    if runtime.join("batchmuxer-runtime/launch.py").is_file() {
        return Ok(Some(runtime));
    }

    fs::create_dir_all(&cache)?;
    let nonce = SystemTime::now().duration_since(UNIX_EPOCH)
        .map_err(io::Error::other)?.as_nanos();
    let staging = cache.join(format!(".t-{:x}-{:08x}", process::id(), nonce as u32));
    fs::create_dir(&staging)?;
    let result = (|| {
        file.seek(SeekFrom::Start(offset))?;
        extract(file.take(length), &staging)?;
        if !staging.join("batchmuxer-runtime/launch.py").is_file() {
            return Err(io::Error::other("The extracted BatchMuxer runtime is incomplete."));
        }
        match fs::rename(&staging, &runtime) {
            Ok(()) => Ok(()),
            Err(_) if runtime.join("batchmuxer-runtime/launch.py").is_file() => Ok(()),
            Err(error) => Err(error),
        }
    })();
    if staging.exists() {
        let _ = fs::remove_dir_all(staging);
    }
    result?;
    Ok(Some(runtime))
}

fn run() -> io::Result<i32> {
    let executable = env::current_exe()?;
    let parent = executable.parent().ok_or_else(|| io::Error::other("The launcher has no parent folder."))?;
    let portable = unpack(&executable)?;
    let installed_home;
    let home = if portable.is_some() {
        parent
    } else {
        installed_home = data_home()?.join("batchmuxer-web");
        installed_home.as_path()
    };
    let args: Vec<_> = env::args_os().skip(1).collect();
    let runtime_home = if let Some(portable) = &portable {
        portable.clone()
    } else if cfg!(desktop) {
        return Err(io::Error::other("Download a complete Desktop portable executable."));
    } else if cfg!(windows) {
        parent.to_owned()
    } else {
        parent.join("../lib/batchmuxer-web")
    };

    let mut command = if cfg!(desktop) {
        Command::new(runtime_home.join(if cfg!(windows) { "BatchMuxer.exe" } else { "BatchMuxer" }))
    } else {
        let runtime = runtime_home.join("batchmuxer-runtime");
        let mut python = Command::new(runtime.join(if cfg!(windows) { "python/python.exe" } else { "bin/python" }));
        if cfg!(windows) {
            python.arg("-I");
        }
        python.arg(runtime.join("launch.py"))
            .env("BATCHMUXER_DEFAULT_MEDIA", home.join("media"));
        python
    };
    if portable.is_some() {
        command.env("BATCHMUXER_PORTABLE_HOME", parent);
    }
    if env::var_os("BATCHMUXER_DATA_DIR").is_none_or(|path| path.is_empty()) {
        let state = if portable.is_some() { home.join(format!("batchmuxer-{EDITION}-state")) } else { home.join("state") };
        command.env("BATCHMUXER_DATA_DIR", state);
    }
    command.args(&args);

    #[cfg(not(windows))]
    {
        use std::os::unix::process::CommandExt;
        Err(command.exec())
    }
    #[cfg(windows)]
    {
        if cfg!(desktop) && !args.iter().any(|argument| argument == "--web" || argument == "--daemon" || argument == "--version") {
            command.spawn()?;
            Ok(0)
        } else {
            Ok(command.status()?.code().unwrap_or(1))
        }
    }
}

fn main() {
    match run() {
        Ok(code) => process::exit(code),
        Err(error) => {
            eprintln!("BatchMuxer {EDITION}: {error}");
            process::exit(1);
        }
    }
}
