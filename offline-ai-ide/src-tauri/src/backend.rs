use serde::{Deserialize, Serialize};
use std::fs::{self, OpenOptions};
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

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct StartupConfig {
    pub host: String,
    pub port: u16,
    pub auto_start_backend: bool,
    pub auto_check_ollama: bool,
    pub ollama_base_url: String,
    pub offline_mode: bool,
    pub log_level: String,
    pub create_desktop_shortcut: bool,
}

impl Default for StartupConfig {
    fn default() -> Self {
        Self {
            host: "127.0.0.1".to_string(),
            port: 8000,
            auto_start_backend: true,
            auto_check_ollama: true,
            ollama_base_url: "http://127.0.0.1:11434".to_string(),
            offline_mode: true,
            log_level: "INFO".to_string(),
            create_desktop_shortcut: true,
        }
    }
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DesktopStatus {
    pub backend_running: bool,
    pub backend_managed: bool,
    pub backend_pid: Option<u32>,
    pub backend_url: String,
    pub backend_source: String,
    pub ollama_running: bool,
    pub ollama_base_url: String,
    pub data_dir: String,
    pub startup_config_path: String,
    pub last_error: Option<String>,
}

struct InnerState {
    child: Option<Child>,
    backend_source: String,
    last_error: Option<String>,
}

pub struct BackendManager {
    data_dir: PathBuf,
    config_path: PathBuf,
    log_path: PathBuf,
    inner: Mutex<InnerState>,
}

impl BackendManager {
    pub fn new(app_data_dir: PathBuf) -> Self {
        let data_dir = app_data_dir.join("data");
        let log_dir = data_dir.join("logs");
        let _ = fs::create_dir_all(&log_dir);

        let config_path = app_data_dir.join("startup.json");
        let log_path = log_dir.join("desktop-shell.log");

        let manager = Self {
            data_dir,
            config_path,
            log_path,
            inner: Mutex::new(InnerState {
                child: None,
                backend_source: "unstarted".to_string(),
                last_error: None,
            }),
        };

        // Ensure persistent startup.json exists on first launch.
        if !manager.config_path.exists() {
            let _ = manager.save_config(&StartupConfig::default());
        }
        manager
    }

    fn log_line(&self, message: &str) {
        if let Ok(mut f) = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&self.log_path)
        {
            let _ = writeln!(f, "[desktop-shell] {}", message);
        }
    }

    pub fn load_config(&self) -> StartupConfig {
        match fs::read_to_string(&self.config_path) {
            Ok(raw) => serde_json::from_str::<StartupConfig>(&raw).unwrap_or_default(),
            Err(_) => StartupConfig::default(),
        }
    }

    pub fn save_config(&self, cfg: &StartupConfig) -> Result<(), String> {
        let mut sanitized = cfg.clone();
        if !matches!(sanitized.host.as_str(), "127.0.0.1" | "localhost" | "::1") {
            return Err("Offline mode only allows loopback hosts (127.0.0.1, localhost, ::1).".into());
        }
        if sanitized.port == 0 {
            sanitized.port = 8000;
        }
        if !sanitized.ollama_base_url.starts_with("http://127.0.0.1")
            && !sanitized.ollama_base_url.starts_with("http://localhost")
            && !sanitized.ollama_base_url.starts_with("http://[::1]")
        {
            return Err("Ollama URL must point to localhost.".into());
        }
        if let Some(parent) = self.config_path.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        let body = serde_json::to_string_pretty(&sanitized).map_err(|e| e.to_string())?;
        fs::write(&self.config_path, body).map_err(|e| e.to_string())
    }

    pub fn api_base_url(&self) -> String {
        let cfg = self.load_config();
        format!("http://{}:{}", cfg.host, cfg.port)
    }

    fn http_request(host: &str, port: u16, method: &str, path: &str, timeout: Duration) -> Option<u16> {
        let addr_str = format!("{}:{}", host, port);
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
        let status_line = std::str::from_utf8(&buf[..n]).ok()?;
        status_line.split_whitespace().nth(1)?.parse::<u16>().ok()
    }

    fn is_backend_healthy(&self, cfg: &StartupConfig) -> bool {
        Self::http_request(&cfg.host, cfg.port, "GET", "/api/health/live", Duration::from_millis(1200))
            .map(|code| code == 200)
            .unwrap_or(false)
    }

    pub fn check_ollama_running(&self, cfg: &StartupConfig) -> bool {
        let trimmed = cfg
            .ollama_base_url
            .trim_start_matches("http://")
            .trim_start_matches("https://")
            .split('/')
            .next()
            .unwrap_or("127.0.0.1:11434");
        let mut parts = trimmed.split(':');
        let host = parts.next().unwrap_or("127.0.0.1");
        let port = parts
            .next()
            .and_then(|p| p.parse::<u16>().ok())
            .unwrap_or(11434);
        Self::http_request(host, port, "GET", "/api/tags", Duration::from_millis(600))
            .map(|code| code == 200)
            .unwrap_or(false)
    }

    fn resolve_sidecar_binary() -> Option<PathBuf> {
        let exe = std::env::current_exe().ok()?;
        let dir = exe.parent()?;
        #[cfg(windows)]
        let candidates = [
            dir.join("offline-ai-ide-backend.exe"),
            dir.join("binaries").join("offline-ai-ide-backend.exe"),
        ];
        #[cfg(not(windows))]
        let candidates = [
            dir.join("offline-ai-ide-backend"),
            dir.join("binaries").join("offline-ai-ide-backend"),
        ];
        candidates.into_iter().find(|p| p.is_file())
    }

    fn resolve_dev_python_command() -> Option<(PathBuf, PathBuf)> {
        let cwd = std::env::current_dir().ok()?;
        let roots = [cwd.clone(), cwd.parent().map(Path::to_path_buf).unwrap_or(cwd)];
        for root in roots {
            let run_script = root.join("backend").join("run_server.py");
            if !run_script.is_file() {
                continue;
            }
            #[cfg(windows)]
            let py = root.join("backend").join(".venv").join("Scripts").join("python.exe");
            #[cfg(not(windows))]
            let py = root.join("backend").join(".venv").join("bin").join("python");
            if py.is_file() {
                return Some((py, run_script));
            }
        }
        None
    }

    pub fn ensure_started(&self) -> Result<(), String> {
        let cfg = self.load_config();
        if !cfg.auto_start_backend {
            self.log_line("autoStartBackend=false; skipping backend spawn.");
            return Ok(());
        }

        if self.is_backend_healthy(&cfg) {
            self.log_line("Existing healthy backend detected on configured port; attaching.");
            if let Ok(mut guard) = self.inner.lock() {
                guard.backend_source = "external".to_string();
                guard.last_error = None;
            }
            return Ok(());
        }

        let mut cmd = if let Some(sidecar) = Self::resolve_sidecar_binary() {
            self.log_line(&format!("Launching bundled sidecar: {}", sidecar.display()));
            if let Ok(mut guard) = self.inner.lock() {
                guard.backend_source = "sidecar".to_string();
            }
            Command::new(sidecar)
        } else if let Some((python, script)) = Self::resolve_dev_python_command() {
            self.log_line(&format!(
                "Sidecar missing; launching Python venv backend: {} {}",
                python.display(),
                script.display()
            ));
            if let Ok(mut guard) = self.inner.lock() {
                guard.backend_source = "python_venv".to_string();
            }
            let mut c = Command::new(python);
            c.arg(script);
            c
        } else {
            let msg = "Could not locate offline-ai-ide-backend sidecar or backend/.venv Python interpreter.";
            self.log_line(msg);
            if let Ok(mut guard) = self.inner.lock() {
                guard.last_error = Some(msg.to_string());
            }
            return Err(msg.to_string());
        };

        let _ = fs::create_dir_all(&self.data_dir);
        cmd.arg("--host")
            .arg(&cfg.host)
            .arg("--port")
            .arg(cfg.port.to_string())
            .arg("--data-dir")
            .arg(&self.data_dir)
            .arg("--ollama-url")
            .arg(&cfg.ollama_base_url)
            .arg("--log-level")
            .arg(&cfg.log_level)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());

        #[cfg(windows)]
        cmd.creation_flags(CREATE_NO_WINDOW);

        let child = cmd.spawn().map_err(|e| {
            let msg = format!("Failed to spawn local backend: {}", e);
            self.log_line(&msg);
            if let Ok(mut guard) = self.inner.lock() {
                guard.last_error = Some(msg.clone());
            }
            msg
        })?;

        let pid = child.id();
        self.log_line(&format!("Spawned backend process (pid={}). Waiting for /api/health...", pid));
        if let Ok(mut guard) = self.inner.lock() {
            guard.child = Some(child);
            guard.last_error = None;
        }

        let deadline = Instant::now() + Duration::from_secs(30);
        while Instant::now() < deadline {
            if self.is_backend_healthy(&cfg) {
                self.log_line("Backend reported healthy.");
                return Ok(());
            }
            std::thread::sleep(Duration::from_millis(250));
        }

        let msg = "Timed out waiting for local backend /api/health (30s).";
        self.log_line(msg);
        if let Ok(mut guard) = self.inner.lock() {
            guard.last_error = Some(msg.to_string());
        }
        Err(msg.to_string())
    }

    pub fn shutdown_gracefully(&self) {
        let cfg = self.load_config();
        let has_managed = self
            .inner
            .lock()
            .map(|g| g.child.is_some())
            .unwrap_or(false);

        if !has_managed {
            return;
        }

        self.log_line("Requesting graceful backend shutdown via POST /api/system/shutdown...");
        let _ = Self::http_request(
            &cfg.host,
            cfg.port,
            "POST",
            "/api/system/shutdown",
            Duration::from_secs(2),
        );

        let deadline = Instant::now() + Duration::from_secs(5);
        while Instant::now() < deadline {
            let exited = self
                .inner
                .lock()
                .ok()
                .and_then(|mut g| {
                    g.child
                        .as_mut()
                        .and_then(|c| c.try_wait().ok().flatten().map(|_| true))
                })
                .unwrap_or(false);
            if exited {
                self.log_line("Backend exited gracefully.");
                if let Ok(mut g) = self.inner.lock() {
                    g.child = None;
                }
                return;
            }
            std::thread::sleep(Duration::from_millis(150));
        }

        // Fallback termination if backend ignored graceful signal.
        if let Ok(mut g) = self.inner.lock() {
            if let Some(mut child) = g.child.take() {
                self.log_line(&format!("Graceful shutdown timed out; terminating pid={}.", child.id()));
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }

    pub fn restart(&self) -> Result<(), String> {
        self.shutdown_gracefully();
        self.ensure_started()
    }

    pub fn status(&self) -> DesktopStatus {
        let cfg = self.load_config();
        let healthy = self.is_backend_healthy(&cfg);
        let ollama = if cfg.auto_check_ollama {
            self.check_ollama_running(&cfg)
        } else {
            false
        };
        let (managed, pid, source, last_error) = match self.inner.lock() {
            Ok(g) => (
                g.child.is_some(),
                g.child.as_ref().map(|c| c.id()),
                g.backend_source.clone(),
                g.last_error.clone(),
            ),
            Err(_) => (false, None, "error".to_string(), Some("Lock poisoned".to_string())),
        };
        DesktopStatus {
            backend_running: healthy,
            backend_managed: managed,
            backend_pid: pid,
            backend_url: format!("http://{}:{}", cfg.host, cfg.port),
            backend_source: source,
            ollama_running: ollama,
            ollama_base_url: cfg.ollama_base_url,
            data_dir: self.data_dir.display().to_string(),
            startup_config_path: self.config_path.display().to_string(),
            last_error,
        }
    }
}
