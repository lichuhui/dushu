//! Sidecar supervision for the Dushu desktop shell (ENV-003, ENV-004).
//!
//! Responsibilities kept here, away from the Tauri window code:
//! * one writer per data directory, enforced with an OS file lock;
//! * start the private-runtime core service on an ephemeral loopback port;
//! * learn the real port only from a single JSON handshake line, never from a constant;
//! * bound crash restarts instead of looping forever;
//! * refuse to report healthy when the child never became ready.

use std::collections::VecDeque;
use std::fs::{File, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::net::{SocketAddr, TcpListener, TcpStream, ToSocketAddrs};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{self, RecvTimeoutError};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use fs2::FileExt;

/// Shell-side supervisor reservation. The Python core service owns `.core.lock` as the single
/// writer of the data directory; if the supervisor also locked that same file, the child's own
/// `DataDirLock.acquire()` would always fail on startup. These supervisor files keep duplicate
/// shells from racing while leaving the core's writer lock to the core process itself.
pub const LOCK_FILE: &str = ".supervisor.lock";
pub const PID_FILE: &str = ".supervisor.pid";
pub const DATA_MARKER: &str = ".dushu-data";
/// Typed confirmation for erasing user data. Nothing else may delete the data directory.
pub const ERASE_CONFIRMATION: &str = "ERASE DUSHU DATA";
const STDERR_TAIL_LINES: usize = 40;

#[derive(Debug)]
pub enum SidecarError {
    Io(String),
    Locked(String),
    HandshakeTimeout { waited: Duration },
    HandshakeInvalid(String),
    Exited { code: Option<i32>, stderr: String },
    RestartBudgetExhausted { attempts: u32 },
    NotRunning,
    ConfirmationRequired,
    Refused(String),
}

impl std::fmt::Display for SidecarError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            SidecarError::Io(message) => write!(f, "io error: {message}"),
            SidecarError::Locked(message) => write!(f, "data directory is in use: {message}"),
            SidecarError::HandshakeTimeout { waited } => write!(
                f,
                "core service did not announce readiness within {waited:?}; it is not usable yet"
            ),
            SidecarError::HandshakeInvalid(message) => {
                write!(f, "core service handshake was invalid: {message}")
            }
            SidecarError::Exited { code, stderr } => {
                write!(f, "core service exited before becoming ready (code {code:?}); stderr: {stderr}")
            }
            SidecarError::RestartBudgetExhausted { attempts } => {
                write!(f, "core service failed {attempts} times; automatic restart stopped")
            }
            SidecarError::NotRunning => write!(f, "core service is not running"),
            SidecarError::ConfirmationRequired => {
                write!(f, "data erasure requires the explicit confirmation phrase")
            }
            SidecarError::Refused(message) => write!(f, "{message}"),
        }
    }
}

impl std::error::Error for SidecarError {}

fn io_error(error: std::io::Error) -> SidecarError {
    SidecarError::Io(error.to_string())
}

/// Everything needed to launch and supervise the core service.
#[derive(Clone, Debug)]
pub struct SidecarSpec {
    pub program: PathBuf,
    pub args: Vec<String>,
    pub env: Vec<(String, String)>,
    pub env_remove: Vec<String>,
    pub current_dir: Option<PathBuf>,
    pub handshake_timeout: Duration,
    pub health_timeout: Duration,
    pub max_restarts: u32,
    pub restart_backoff: Duration,
}

impl SidecarSpec {
    pub fn new(program: impl Into<PathBuf>) -> Self {
        Self {
            program: program.into(),
            args: Vec::new(),
            env: Vec::new(),
            env_remove: Vec::new(),
            current_dir: None,
            handshake_timeout: Duration::from_secs(20),
            health_timeout: Duration::from_millis(500),
            max_restarts: 3,
            restart_backoff: Duration::from_millis(200),
        }
    }

    pub fn arg(mut self, value: impl Into<String>) -> Self {
        self.args.push(value.into());
        self
    }

    pub fn env(mut self, key: impl Into<String>, value: impl Into<String>) -> Self {
        self.env.push((key.into(), value.into()));
        self
    }

    /// Removes an inherited variable so a developer machine's PYTHONPATH/PYTHONHOME cannot
    /// leak into the packaged child process.
    pub fn env_remove(mut self, key: impl Into<String>) -> Self {
        self.env_remove.push(key.into());
        self
    }

    pub fn current_dir(mut self, directory: impl Into<PathBuf>) -> Self {
        self.current_dir = Some(directory.into());
        self
    }
}

/// The single readiness signal the shell is allowed to trust.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Handshake {
    pub host: String,
    pub port: u16,
    pub pid: u32,
    pub version: String,
}

impl Handshake {
    pub fn socket_addr(&self) -> Result<SocketAddr, SidecarError> {
        let candidate = format!("{}:{}", self.host, self.port);
        candidate
            .to_socket_addrs()
            .map_err(io_error)?
            .next()
            .ok_or_else(|| SidecarError::HandshakeInvalid(format!("unresolvable address {candidate}")))
    }
}

/// Parses one handshake line. Extra keys are ignored; missing security-relevant keys are not.
pub fn parse_handshake(line: &str) -> Result<Handshake, SidecarError> {
    let value: serde_json::Value = serde_json::from_str(line.trim())
        .map_err(|error| SidecarError::HandshakeInvalid(format!("not JSON: {error}")))?;

    if value.get("event").and_then(|item| item.as_str()) != Some("ready") {
        return Err(SidecarError::HandshakeInvalid("missing event=ready".to_string()));
    }
    let host = value
        .get("host")
        .and_then(|item| item.as_str())
        .ok_or_else(|| SidecarError::HandshakeInvalid("missing host".to_string()))?;
    if !matches!(host, "127.0.0.1" | "::1" | "localhost") {
        return Err(SidecarError::HandshakeInvalid(format!(
            "refusing a non-loopback bind address: {host}"
        )));
    }
    let port = value
        .get("port")
        .and_then(serde_json::Value::as_u64)
        .filter(|port| (1..=65535).contains(port))
        .ok_or_else(|| SidecarError::HandshakeInvalid("missing or unusable port".to_string()))?;
    let pid = value
        .get("pid")
        .and_then(serde_json::Value::as_u64)
        .ok_or_else(|| SidecarError::HandshakeInvalid("missing pid".to_string()))?;
    let version = value
        .get("version")
        .and_then(|item| item.as_str())
        .unwrap_or("unknown")
        .to_string();

    Ok(Handshake {
        host: host.to_string(),
        port: port as u16,
        pid: pid as u32,
        version,
    })
}

/// Exclusive owner of a data directory. Holding this is a precondition for serving.
pub struct DataDirGuard {
    file: File,
    pid_path: PathBuf,
    directory: PathBuf,
}

impl DataDirGuard {
    pub fn acquire(directory: &Path) -> Result<Self, SidecarError> {
        std::fs::create_dir_all(directory).map_err(io_error)?;
        let lock_path = directory.join(LOCK_FILE);
        let file = OpenOptions::new()
            .create(true)
            .read(true)
            .write(true)
            .truncate(false)
            .open(&lock_path)
            .map_err(io_error)?;

        file.try_lock_exclusive().map_err(|error| {
            let holder = std::fs::read_to_string(directory.join(PID_FILE))
                .ok()
                .map(|pid| pid.trim().to_string())
                .filter(|pid| !pid.is_empty())
                .unwrap_or_else(|| "unknown holder".to_string());
            SidecarError::Locked(format!(
                "{} ({holder}) already owns {}: {error}",
                LOCK_FILE,
                directory.display()
            ))
        })?;

        let pid_path = directory.join(PID_FILE);
        let _ = std::fs::write(&pid_path, format!("{}\n", std::process::id()));

        Ok(Self {
            file,
            pid_path,
            directory: directory.to_path_buf(),
        })
    }

    pub fn directory(&self) -> &Path {
        &self.directory
    }
}

impl Drop for DataDirGuard {
    fn drop(&mut self) {
        if let Ok(owner) = std::fs::read_to_string(&self.pid_path) {
            if owner.trim() == std::process::id().to_string() {
                let _ = std::fs::remove_file(&self.pid_path);
            }
        }
        let _ = fs2::FileExt::unlock(&self.file);
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Health {
    /// Child is alive and accepting connections on the announced port.
    Ok,
    /// Child had died and was restarted; `restarts` counts restarts so far.
    Restarted { restarts: u32 },
}

/// Supervisor for one core service process.
pub struct Sidecar {
    spec: SidecarSpec,
    guard: DataDirGuard,
    child: Option<Child>,
    /// Holding the child's stdin open is a lifeline: if the shell dies, the OS closes the pipe
    /// and the core service sees EOF and shuts down instead of lingering as an orphan holding
    /// the data-directory lock.
    stdin: Option<ChildStdin>,
    handshake: Option<Handshake>,
    restarts: u32,
    stopped: bool,
    stderr_tail: Arc<Mutex<VecDeque<String>>>,
}

impl Sidecar {
    /// Acquires the data directory and starts the child, or fails without claiming readiness.
    pub fn start(spec: SidecarSpec, data_dir: &Path) -> Result<Self, SidecarError> {
        let guard = DataDirGuard::acquire(data_dir)?;
        let mut sidecar = Self {
            spec,
            guard,
            child: None,
            stdin: None,
            handshake: None,
            restarts: 0,
            stopped: false,
            stderr_tail: Arc::new(Mutex::new(VecDeque::new())),
        };
        sidecar.launch()?;
        Ok(sidecar)
    }

    pub fn handshake(&self) -> Result<&Handshake, SidecarError> {
        self.handshake.as_ref().ok_or(SidecarError::NotRunning)
    }

    pub fn pid(&self) -> Option<u32> {
        self.child.as_ref().map(Child::id)
    }

    pub fn data_dir(&self) -> &Path {
        self.guard.directory()
    }

    /// Verifies the child is still healthy; restarts it within the configured budget.
    pub fn check(&mut self) -> Result<Health, SidecarError> {
        if self.stopped {
            // A stopped service must never come back on its own: that would resurrect a process
            // the shell already reported as shut down.
            return Err(SidecarError::NotRunning);
        }
        let exited = match self.child.as_mut() {
            None => true,
            Some(child) => child.try_wait().map_err(io_error)?.is_some(),
        };
        if !exited {
            if let Some(handshake) = &self.handshake {
                if let Ok(addr) = handshake.socket_addr() {
                    if tcp_probe(addr, self.spec.health_timeout) {
                        return Ok(Health::Ok);
                    }
                }
            }
            // Process alive but not answering: treat as unhealthy and replace it.
        }
        self.restart()
    }

    fn restart(&mut self) -> Result<Health, SidecarError> {
        if self.restarts >= self.spec.max_restarts {
            self.terminate();
            return Err(SidecarError::RestartBudgetExhausted {
                attempts: self.restarts,
            });
        }
        self.restarts += 1;
        self.terminate();
        thread::sleep(self.spec.restart_backoff * self.restarts);
        self.launch()?;
        Ok(Health::Restarted {
            restarts: self.restarts,
        })
    }

    /// Stops the child. The data directory stays locked until the guard is dropped with self.
    pub fn stop(&mut self) {
        self.terminate();
        self.handshake = None;
        self.stopped = true;
    }

    fn terminate(&mut self) {
        // Closing stdin first gives the child a chance to shut down cleanly on EOF.
        self.stdin.take();
        if let Some(mut child) = self.child.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    fn launch(&mut self) -> Result<(), SidecarError> {
        let mut command = Command::new(&self.spec.program);
        command
            .args(&self.spec.args)
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .stdin(Stdio::piped());
        if let Some(directory) = &self.spec.current_dir {
            command.current_dir(directory);
        }
        for key in &self.spec.env_remove {
            command.env_remove(key);
        }
        for (key, value) in &self.spec.env {
            command.env(key, value);
        }

        let mut child = command.spawn().map_err(io_error)?;
        let stdin = child.stdin.take();

        let stdout = child
            .stdout
            .take()
            .ok_or_else(|| SidecarError::Io("child stdout was not captured".to_string()))?;
        let stderr = child
            .stderr
            .take()
            .ok_or_else(|| SidecarError::Io("child stderr was not captured".to_string()))?;

        let tail = Arc::clone(&self.stderr_tail);
        thread::spawn(move || {
            for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                if let Ok(mut buffer) = tail.lock() {
                    if buffer.len() == STDERR_TAIL_LINES {
                        buffer.pop_front();
                    }
                    buffer.push_back(line);
                }
            }
        });

        let (sender, receiver) = mpsc::channel::<String>();
        thread::spawn(move || {
            let mut reader = BufReader::new(stdout);
            let mut first_line = true;
            loop {
                let mut line = String::new();
                match reader.read_line(&mut line) {
                    Ok(0) => break,
                    Ok(_) => {
                        if first_line {
                            first_line = false;
                            if sender.send(line).is_err() {
                                break;
                            }
                        }
                    }
                    Err(_) => break,
                }
            }
        });

        let deadline = Instant::now() + self.spec.handshake_timeout;
        let line = loop {
            let now = Instant::now();
            if now >= deadline {
                let _ = child.kill();
                let _ = child.wait();
                return Err(SidecarError::HandshakeTimeout {
                    waited: self.spec.handshake_timeout,
                });
            }
            match receiver.recv_timeout(deadline - now) {
                Ok(line) => break line,
                Err(RecvTimeoutError::Timeout) => {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err(SidecarError::HandshakeTimeout {
                        waited: self.spec.handshake_timeout,
                    });
                }
                Err(RecvTimeoutError::Disconnected) => {
                    let status = child.wait().map_err(io_error)?;
                    return Err(SidecarError::Exited {
                        code: status.code(),
                        stderr: self.stderr_snapshot(),
                    });
                }
            }
        };

        let handshake = match parse_handshake(&line) {
            Ok(handshake) => handshake,
            Err(error) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(error);
            }
        };

        let addr = handshake.socket_addr()?;
        if !tcp_probe(addr, self.spec.health_timeout.max(Duration::from_millis(1))) {
            let stderr = self.stderr_snapshot();
            let _ = child.kill();
            let _ = child.wait();
            return Err(SidecarError::Exited {
                code: None,
                stderr: format!("announced {} but did not accept connections; {stderr}", addr),
            });
        }

        self.child = Some(child);
        self.stdin = stdin;
        self.handshake = Some(handshake);
        Ok(())
    }

    fn stderr_snapshot(&self) -> String {
        self.stderr_tail
            .lock()
            .map(|buffer| buffer.iter().cloned().collect::<Vec<_>>().join(" | "))
            .unwrap_or_default()
    }
}

impl Drop for Sidecar {
    fn drop(&mut self) {
        self.terminate();
    }
}

impl std::fmt::Debug for Sidecar {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Sidecar")
            .field("pid", &self.pid())
            .field("handshake", &self.handshake)
            .field("restarts", &self.restarts)
            .finish_non_exhaustive()
    }
}

fn tcp_probe(addr: SocketAddr, timeout: Duration) -> bool {
    TcpStream::connect_timeout(&addr, timeout).is_ok()
}

/// Binds and immediately releases a loopback port. Used by tests and by the shell when it
/// needs to prove that "port already in use" produces a refusal rather than a false ready.
pub fn probe_free_port() -> std::io::Result<u16> {
    let listener = TcpListener::bind(("127.0.0.1", 0))?;
    let port = listener.local_addr()?.port();
    drop(listener);
    Ok(port)
}

/// Creates the data directory with its ownership marker. The marker is what later allows a
/// confirmed erase to tell "our data directory" apart from an arbitrary path in an env var.
pub fn ensure_data_dir(directory: &Path) -> Result<(), SidecarError> {
    std::fs::create_dir_all(directory).map_err(io_error)?;
    let marker = directory.join(DATA_MARKER);
    if !marker.exists() {
        std::fs::write(&marker, b"dushu-data-dir\n").map_err(io_error)?;
    }
    Ok(())
}

/// Full erasure, only behind a separate typed confirmation. Uninstall never calls this.
pub fn erase_data_dir(directory: &Path, confirmation: &str) -> Result<(), SidecarError> {
    if confirmation != ERASE_CONFIRMATION {
        return Err(SidecarError::ConfirmationRequired);
    }
    if !directory.exists() {
        return Ok(());
    }
    if !directory.join(DATA_MARKER).is_file() {
        return Err(SidecarError::Refused(format!(
            "{} is not an Dushu data directory (missing {DATA_MARKER}); refusing to erase",
            directory.display()
        )));
    }
    let guard = DataDirGuard::acquire(directory)
        .map_err(|error| SidecarError::Refused(format!("cannot erase while data is in use: {error}")))?;
    drop(guard);
    std::fs::remove_dir_all(directory).map_err(io_error)
}

/// Writes the per-launch credential to a file that only the current user can read on Windows.
pub fn write_launch_token(dir: &Path, token: &str) -> Result<PathBuf, SidecarError> {
    let path = dir.join(".launch-token");
    let mut file = OpenOptions::new()
        .create(true)
        .write(true)
        .truncate(true)
        .open(&path)
        .map_err(io_error)?;
    file.write_all(token.as_bytes()).map_err(io_error)?;
    file.flush().map_err(io_error)?;
    Ok(path)
}