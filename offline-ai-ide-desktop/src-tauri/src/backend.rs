use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x08000000;

pub const BACKEND_HOST: &str = "127.0.0.1";
pub const BACKEND_PORT: u16 = 8010;

pub struct HardwareBackendManager {
    data_dir: PathBuf,
    child: Mutex<Option<Child>>,
}

impl HardwareBackendManager {
    pub fn new(data_dir: PathBuf) -> Self {
        Self {
            data_dir,
            child: Mutex::new(None),
        }
    }

    pub fn base_url(&self) -> String {
        format!("http://{}:{}", BACKEND_HOST, BACKEND_PORT)
    }

    fn http_request(method: &str, path: &str, timeout: Duration) -> Option<u16> {
        let addr_str = format!("{}:{}", BACKEND_HOST, BACKEND_PORT);
        let addr: SocketAddr = addr_str.parse().ok()?;
        let mut stream = TcpStream::connect_timeout(&addr, timeout).ok()?;
        let _ = stream.set_read_timeout(Some(timeout));
        let _ = stream.set_write_timeout(Some(timeout));
        let req = format!(
            "{} {} HTTP/1.1\r\nHost: {}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n",
            method, path, addr_str
        );
        stream.write_all(req.as_bytes()).ok()?;
        let mut buf = [0u8; 64];
        let n = stream.read(&mut buf).ok()?;
        if n < 12 {
            return None;
        }
        std::str::from_utf8(&buf[..n])
            .ok()?
            .split_whitespace()
            .nth(1)?
            .parse::<u16>()
            .ok()
    }

    fn is_live() -> bool {
        Self::http_request("GET", "/api/health/live", Duration::from_millis(800))
            .map(|c| c == 200)
            .unwrap_or(false)
    }

    fn find_sidecar() -> Option<PathBuf> {
        let exe = std::env::current_exe().ok()?;
        let dir = exe.parent()?;
        #[cfg(windows)]
        let candidates = [
            dir.join("offline-ai-ide-hw-backend.exe"),
            dir.join("binaries").join("offline-ai-ide-hw-backend.exe"),
        ];
        #[cfg(not(windows))]
        let candidates = [
            dir.join("offline-ai-ide-hw-backend"),
            dir.join("binaries").join("offline-ai-ide-hw-backend"),
        ];
        candidates.into_iter().find(|p| p.is_file())
    }

    fn find_dev_python() -> Option<(PathBuf, PathBuf)> {
        let cwd = std::env::current_dir().ok()?;
        let roots = [cwd.clone(), cwd.parent().map(Path::to_path_buf).unwrap_or(cwd)];
        for root in roots {
            let script = root.join("backend").join("run_server.py");
            if !script.is_file() {
                continue;
            }
            #[cfg(windows)]
            let py = root.join("backend").join(".venv").join("Scripts").join("python.exe");
            #[cfg(not(windows))]
            let py = root.join("backend").join(".venv").join("bin").join("python");
            if py.is_file() {
                return Some((py, script));
            }
        }
        None
    }

    pub fn start(&self) {
        if Self::is_live() {
            return;
        }
        let mut cmd = if let Some(sidecar) = Self::find_sidecar() {
            Command::new(sidecar)
        } else if let Some((py, script)) = Self::find_dev_python() {
            let mut c = Command::new(py);
            c.arg(script);
            c
        } else {
            return;
        };

        cmd.arg("--host")
            .arg(BACKEND_HOST)
            .arg("--port")
            .arg(BACKEND_PORT.to_string())
            .arg("--data-dir")
            .arg(&self.data_dir)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());

        #[cfg(windows)]
        cmd.creation_flags(CREATE_NO_WINDOW);

        if let Ok(child) = cmd.spawn() {
            if let Ok(mut guard) = self.child.lock() {
                *guard = Some(child);
            }
            let deadline = Instant::now() + Duration::from_secs(15);
            while Instant::now() < deadline {
                if Self::is_live() {
                    break;
                }
                std::thread::sleep(Duration::from_millis(200));
            }
        }
    }

    pub fn shutdown(&self) {
        let has_child = self.child.lock().map(|g| g.is_some()).unwrap_or(false);
        if !has_child {
            return;
        }
        let _ = Self::http_request("POST", "/api/system/shutdown", Duration::from_secs(2));
        let deadline = Instant::now() + Duration::from_secs(4);
        while Instant::now() < deadline {
            let done = self
                .child
                .lock()
                .ok()
                .and_then(|mut g| g.as_mut().and_then(|c| c.try_wait().ok().flatten().map(|_| true)))
                .unwrap_or(false);
            if done {
                if let Ok(mut g) = self.child.lock() {
                    *g = None;
                }
                return;
            }
            std::thread::sleep(Duration::from_millis(120));
        }
        if let Ok(mut g) = self.child.lock() {
            if let Some(mut child) = g.take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}
