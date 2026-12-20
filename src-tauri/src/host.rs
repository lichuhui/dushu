use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use dushu_lifecycle::{
    ensure_data_dir, erase_data_dir, Health, Sidecar, SidecarSpec, ERASE_CONFIRMATION,
};
use serde::Serialize;

/// What the UI is allowed to know about the core service. `state` is never "ready" unless the
/// supervisor has a live handshake and the child answered its health probe.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct CoreStatus {
    pub state: String,
    pub host: Option<String>,
    pub port: Option<u16>,
    pub version: Option<String>,
    pub restarts: u32,
    pub message: Option<String>,
}

impl CoreStatus {
    fn starting() -> Self {
        Self {
            state: "starting".to_string(),
            host: None,
            port: None,
            version: None,
            restarts: 0,
            message: None,
        }
    }

    fn unavailable(message: impl Into<String>) -> Self {
        Self {
            state: "unavailable".to_string(),
            host: None,
            port: None,
            version: None,
            restarts: 0,
            message: Some(message.into()),
        }
    }
}

/// Where the packaged private runtime lives inside the installed application.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RuntimeLayout {
    pub root: PathBuf,
    pub python: PathBuf,
    pub app: PathBuf,
    pub site_packages: PathBuf,
}

impl RuntimeLayout {
    pub fn resolve(resource_dir: &Path) -> Result<Self, String> {
        let root = resource_dir.join("runtime");
        let layout = Self {
            python: root.join("python").join("python.exe"),
            app: root.join("app"),
            site_packages: root.join("site-packages"),
            root,
        };
        let required = [
            (&layout.python, "private python.exe"),
            (&layout.app.join("__main__.py"), "core app entry point"),
            (&layout.site_packages, "locked site-packages"),
        ];
        for (path, what) in required {
            if !path.exists() {
                return Err(format!(
                    "packaged runtime is incomplete: missing {what} at {}",
                    path.display()
                ));
            }
        }
        Ok(layout)
    }
}

/// Tauri identifier; also the per-user application directory name.
pub const APP_IDENTIFIER: &str = "com.dushu.desktop";

/// Default data directory: %APPDATA%\com.dushu.desktop\dushu, kept outside the install directory
/// (%LOCALAPPDATA%\Dushu) so uninstalling the program never touches user data.
/// `DUSHU_DATA_DIR` overrides it for disposable test runs only.
pub fn resolve_data_dir(roaming_base: &Path, override_dir: Option<&str>) -> PathBuf {
    match override_dir {
        Some(value) if !value.trim().is_empty() => PathBuf::from(value),
        _ => roaming_base.join(APP_IDENTIFIER).join("dushu"),
    }
}

/// Small pointer file outside the data directory so the shell can remember a relocated data
/// directory across restarts without touching the install or data directories themselves.
pub fn data_location_file(roaming_base: &Path) -> PathBuf {
    roaming_base.join(APP_IDENTIFIER).join("data-location.json")
}

pub fn resolve_active_data_dir(roaming_base: &Path, override_dir: Option<&str>) -> PathBuf {
    if override_dir.is_some_and(|value| !value.trim().is_empty()) {
        return resolve_data_dir(roaming_base, override_dir);
    }
    let default = resolve_data_dir(roaming_base, None);
    let Ok(text) = std::fs::read_to_string(data_location_file(roaming_base)) else {
        return default;
    };
    let Ok(value) = serde_json::from_str::<serde_json::Value>(&text) else {
        return default;
    };
    let Some(configured) = value.get("data_dir").and_then(|item| item.as_str()) else {
        return default;
    };
    let path = PathBuf::from(configured);
    if path.is_absolute() && path.join(".dushu-data").exists() {
        path
    } else {
        default
    }
}

pub fn write_data_location(roaming_base: &Path, data_dir: &Path) -> Result<(), String> {
    let target = data_location_file(roaming_base);
    let parent = target
        .parent()
        .ok_or_else(|| "无法定位数据目录指针文件".to_string())?;
    std::fs::create_dir_all(parent).map_err(|error| format!("无法创建配置目录：{error}"))?;
    let payload = serde_json::json!({ "data_dir": data_dir.to_string_lossy() }).to_string();
    let temporary = parent.join(format!(".data-location-{}.tmp", std::process::id()));
    std::fs::write(&temporary, payload).map_err(|error| format!("无法写入数据目录指针：{error}"))?;
    std::fs::rename(&temporary, &target).map_err(|error| {
        let _ = std::fs::remove_file(&temporary);
        format!("无法保存数据目录指针：{error}")
    })
}

pub fn generate_token() -> Result<String, String> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).map_err(|error| format!("could not obtain randomness: {error}"))?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}

pub fn build_spec(layout: &RuntimeLayout, data_dir: &Path, token: &str) -> SidecarSpec {
    let python_path = std::env::join_paths([layout.app.as_path(), layout.site_packages.as_path()])
        .map(|joined| joined.to_string_lossy().into_owned())
        .unwrap_or_default();

    SidecarSpec::new(&layout.python)
        .arg("-m")
        .arg("app")
        .current_dir(&layout.root)
        .env("DUSHU_LAUNCH_TOKEN", token)
        .env("DUSHU_DATA_DIR", data_dir.to_string_lossy().into_owned())
        .env("DUSHU_BIND_HOST", "127.0.0.1")
        .env("DUSHU_PORT", "0")
        .env("PYTHONPATH", python_path)
        // The packaged runtime must not see a developer machine's Python configuration.
        .env("PYTHONNOUSERSITE", "1")
        .env("PYTHONDONTWRITEBYTECODE", "1")
        // Exit on stdin EOF: the shell holds the pipe open, so if it dies the core exits too.
        .env("DUSHU_EXIT_ON_STDIN_EOF", "1")
        .env_remove("PYTHONHOME")
        .env_remove("PYTHONSTARTUP")
        .env_remove("VIRTUAL_ENV")
}

/// CLI request understood before any window is created.
#[derive(Debug, PartialEq, Eq)]
pub enum CliAction {
    Run,
    /// Full erasure. The confirmation is what the user typed after `--confirm-erase`.
    EraseData { confirmation: Option<String> },
}

pub fn parse_cli(args: &[String]) -> CliAction {
    let mut erase = false;
    let mut confirmation = None;
    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--erase-data" => erase = true,
            "--confirm-erase" => {
                confirmation = args.get(index + 1).cloned();
                index += 1;
            }
            _ => {}
        }
        index += 1;
    }
    if erase {
        CliAction::EraseData { confirmation }
    } else {
        CliAction::Run
    }
}

/// Runs the CLI-only paths. Returns `Some(exit_code)` when the process should exit without a window.
pub fn run_cli_action(action: &CliAction, data_dir: &Path) -> Option<i32> {
    match action {
        CliAction::Run => None,
        CliAction::EraseData { confirmation } => {
            match erase_data_dir(data_dir, confirmation.as_deref().unwrap_or("")) {
                Ok(()) => println!(
                    "Dushu data directory erased: {} (confirmation matched \"{ERASE_CONFIRMATION}\")",
                    data_dir.display()
                ),
                Err(error) => eprintln!(
                    "Dushu data was NOT erased: {error}. To erase permanently, pass --erase-data --confirm-erase \"{ERASE_CONFIRMATION}\"."
                ),
            }
            Some(0)
        }
    }
}

/// Loopback connection details for the bundled webview. Only returned while the core is ready.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct CoreConnection {
    pub base_url: String,
    pub token: String,
}

struct Inner {
    sidecar: Option<Sidecar>,
    status: CoreStatus,
    token: Option<String>,
    stopped: bool,
    layout: Option<RuntimeLayout>,
    data_dir: Option<PathBuf>,
}

/// Owns the supervising thread's view of the core service. Cloneable so the Tauri state and the
/// monitor thread share one supervisor (and therefore one data-directory lock).
#[derive(Clone)]
pub struct CoreHost {
    inner: Arc<Mutex<Inner>>,
}

impl CoreHost {
    /// A host whose core service has not finished starting yet. The window can paint and report
    /// a truthful "starting" state while the sidecar handshake runs off the UI thread.
    pub fn starting() -> Self {
        Self {
            inner: Arc::new(Mutex::new(Inner {
                sidecar: None,
                status: CoreStatus::starting(),
                token: None,
                stopped: false,
                layout: None,
                data_dir: None,
            })),
        }
    }

    /// A host that never launched: used when the packaged runtime itself is missing.
    pub fn from_unavailable(message: impl Into<String>) -> Self {
        Self {
            inner: Arc::new(Mutex::new(Inner {
                sidecar: None,
                status: CoreStatus::unavailable(message),
                token: None,
                stopped: false,
                layout: None,
                data_dir: None,
            })),
        }
    }

    /// Remembers the runtime layout and active data directory so the shell can relaunch the
    /// core against a relocated data directory after moving the files.
    pub fn attach_context(&self, layout: RuntimeLayout, data_dir: PathBuf) {
        if let Ok(mut inner) = self.inner.lock() {
            inner.layout = Some(layout);
            inner.data_dir = Some(data_dir);
        }
    }

    pub fn context(&self) -> Option<(RuntimeLayout, PathBuf)> {
        let inner = self.inner.lock().ok()?;
        Some((inner.layout.clone()?, inner.data_dir.clone()?))
    }

    /// Stops the sidecar and releases its locks but leaves the host restartable.
    pub fn pause(&self) {
        let sidecar = match self.inner.lock() {
            Ok(mut inner) => {
                if inner.stopped {
                    return;
                }
                inner.token = None;
                inner.status = CoreStatus::starting();
                inner.sidecar.take()
            }
            Err(_) => return,
        };
        if let Some(mut sidecar) = sidecar {
            sidecar.stop();
            drop(sidecar);
        }
    }

    /// Starts the core again after `pause`, optionally against a new data directory.
    pub fn resume(&self, layout: RuntimeLayout, data_dir: PathBuf) {
        if let Ok(mut inner) = self.inner.lock() {
            if inner.stopped {
                return;
            }
            inner.status = CoreStatus::starting();
            inner.token = None;
            inner.layout = Some(layout.clone());
            inner.data_dir = Some(data_dir.clone());
        } else {
            return;
        }
        let worker = self.clone();
        std::thread::spawn(move || worker.start(&layout, data_dir));
    }

    /// Blocking convenience used by unit tests; the desktop shell uses `starting()` + `start()`.
    #[cfg(test)]
    pub fn launch(layout: &RuntimeLayout, data_dir: PathBuf) -> Self {
        let host = Self::starting();
        host.start(layout, data_dir);
        host
    }

    /// Starts the sidecar and waits for its handshake. This can take several seconds on a cold
    /// Python runtime, so the desktop shell calls it on a worker thread via `starting()`.
    pub fn start(&self, layout: &RuntimeLayout, data_dir: PathBuf) {
        let outcome = (|| -> Result<(Sidecar, String), String> {
            ensure_data_dir(&data_dir).map_err(|error| error.to_string())?;
            let token = generate_token()?;
            let spec = build_spec(layout, &data_dir, &token);
            let sidecar =
                Sidecar::start(spec, &data_dir).map_err(|error| error.to_string())?;
            Ok((sidecar, token))
        })();

        // Wait for the handshake before taking the lock: the UI polls `core_status` /
        // `core_connection` while the core is starting and must never block on this thread.
        let prepared = outcome.map(|(sidecar, token)| {
            let status = match sidecar.handshake() {
                Ok(handshake) => CoreStatus {
                    state: "ready".to_string(),
                    host: Some(handshake.host.clone()),
                    port: Some(handshake.port),
                    version: Some(handshake.version.clone()),
                    restarts: 0,
                    message: None,
                },
                Err(error) => CoreStatus::unavailable(error.to_string()),
            };
            (sidecar, token, status)
        });

        let mut inner = self.inner.lock().expect("core host lock");
        if inner.stopped {
            // The window closed while the handshake was in flight; never leave an orphan child.
            drop(inner);
            if let Ok((mut sidecar, _, _)) = prepared {
                sidecar.stop();
            }
            return;
        }
        match prepared {
            Ok((sidecar, token, status)) => {
                inner.token = Some(token);
                inner.status = status;
                inner.layout = Some(layout.clone());
                inner.data_dir = Some(data_dir.clone());
                inner.sidecar = Some(sidecar);
            }
            Err(message) => inner.status = CoreStatus::unavailable(message),
        }
    }

    /// Connection details only while the handshake is live; unavailable hosts expose none.
    pub fn connection(&self) -> Option<CoreConnection> {
        let inner = self.inner.lock().ok()?;
        if inner.status.state != "ready" {
            return None;
        }
        let host = inner.status.host.as_deref()?;
        let port = inner.status.port?;
        let token = inner.token.clone()?;
        let base_url = if host.contains(':') {
            format!("http://[{host}]:{port}")
        } else {
            format!("http://{host}:{port}")
        };
        Some(CoreConnection { base_url, token })
    }

    /// Health tick. Restarts a crashed child via the supervisor; never invents readiness.
    pub fn check(&self) {
        let mut inner = match self.inner.lock() {
            Ok(guard) => guard,
            Err(_) => return,
        };
        let Some(sidecar) = inner.sidecar.as_mut() else {
            return;
        };
        match sidecar.check() {
            Ok(Health::Ok) => {}
            Ok(Health::Restarted { restarts }) => {
                if let Ok(handshake) = sidecar.handshake() {
                    inner.status = CoreStatus {
                        state: "ready".to_string(),
                        host: Some(handshake.host.clone()),
                        port: Some(handshake.port),
                        version: Some(handshake.version.clone()),
                        restarts,
                        message: Some("核心服务已自动恢复".to_string()),
                    };
                }
            }
            Err(error) => {
                inner.sidecar = None;
                inner.status = CoreStatus::unavailable(error.to_string());
            }
        }
    }

    pub fn status(&self) -> CoreStatus {
        self.inner
            .lock()
            .map(|inner| inner.status.clone())
            .unwrap_or_else(|_| CoreStatus::unavailable("内部状态不可用"))
    }

    pub fn stop(&self) {
        if let Ok(mut inner) = self.inner.lock() {
            inner.stopped = true;
            if let Some(mut sidecar) = inner.sidecar.take() {
                sidecar.stop();
            }
            inner.status.state = "stopped".to_string();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use dushu_lifecycle::DataDirGuard;
    use std::fs;

    fn fake_layout(root: &Path) -> RuntimeLayout {
        let dir = root.join("runtime");
        fs::create_dir_all(dir.join("python")).unwrap();
        fs::create_dir_all(dir.join("app")).unwrap();
        fs::create_dir_all(dir.join("site-packages")).unwrap();
        fs::write(dir.join("python/python.exe"), b"stub").unwrap();
        fs::write(dir.join("app/__main__.py"), b"print('hi')").unwrap();
        RuntimeLayout::resolve(root).expect("complete layout resolves")
    }

    #[test]
    fn runtime_layout_requires_all_three_parts() {
        let root = std::env::temp_dir().join(format!("dushu-host-layout-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        fs::create_dir_all(&root).unwrap();
        assert!(RuntimeLayout::resolve(&root).is_err(), "empty dir must not resolve");

        let layout = fake_layout(&root);
        assert!(layout.python.ends_with("runtime/python/python.exe"));
        fs::remove_file(root.join("runtime/app/__main__.py")).unwrap();
        let error = RuntimeLayout::resolve(&root).expect_err("missing entry point");
        assert!(error.contains("core app entry point"), "{error}");
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn data_dir_defaults_under_roaming_app_data_and_honours_override() {
        let base = Path::new(r"C:\Users\demo\AppData\Roaming");
        assert_eq!(
            resolve_data_dir(base, None),
            base.join("com.dushu.desktop").join("dushu")
        );
        assert_eq!(
            resolve_data_dir(base, Some("")),
            base.join("com.dushu.desktop").join("dushu")
        );
        assert_eq!(
            resolve_data_dir(base, Some(r"D:\tmp\dushu-test")),
            PathBuf::from(r"D:\tmp\dushu-test")
        );
    }

    #[test]
    fn generated_tokens_are_64_hex_chars_and_unique() {
        let first = generate_token().expect("token");
        let second = generate_token().expect("token");
        assert_eq!(first.len(), 64);
        assert!(first.chars().all(|c| c.is_ascii_hexdigit()));
        assert_ne!(first, second);
    }

    #[test]
    fn spec_isolates_the_child_from_system_python_configuration() {
        let root = std::env::temp_dir().join(format!("dushu-host-spec-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        fs::create_dir_all(&root).unwrap();
        let layout = fake_layout(&root);
        let spec = build_spec(&layout, Path::new(r"D:\data"), "token-0123456789");

        assert_eq!(spec.program, layout.python);
        assert_eq!(spec.args, vec!["-m", "app"]);
        assert_eq!(spec.current_dir.as_deref(), Some(layout.root.as_path()));
        assert!(spec.env_remove.iter().any(|key| key == "PYTHONHOME"));
        assert!(spec.env_remove.iter().any(|key| key == "PYTHONSTARTUP"));
        assert!(spec.env_remove.iter().any(|key| key == "VIRTUAL_ENV"));
        let env = spec.env.iter().cloned().collect::<std::collections::HashMap<_, _>>();
        assert_eq!(env.get("DUSHU_LAUNCH_TOKEN").map(String::as_str), Some("token-0123456789"));
        assert_eq!(env.get("DUSHU_PORT").map(String::as_str), Some("0"));
        assert_eq!(env.get("PYTHONNOUSERSITE").map(String::as_str), Some("1"));
        assert!(env.get("PYTHONPATH").unwrap().contains("app"));
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn cli_requires_explicit_erase_flag_and_confirmation() {
        let args = |items: &[&str]| items.iter().map(|item| item.to_string()).collect::<Vec<_>>();
        assert_eq!(parse_cli(&args(&["dushu.exe"])), CliAction::Run);
        assert_eq!(
            parse_cli(&args(&["dushu.exe", "--erase-data"])),
            CliAction::EraseData { confirmation: None }
        );
        assert_eq!(
            parse_cli(&args(&["dushu.exe", "--erase-data", "--confirm-erase", ERASE_CONFIRMATION])),
            CliAction::EraseData {
                confirmation: Some(ERASE_CONFIRMATION.to_string())
            }
        );
    }

    #[test]
    fn cli_erase_without_confirmation_keeps_data() {
        let dir = std::env::temp_dir().join(format!("dushu-host-erase-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        ensure_data_dir(&dir).unwrap();
        fs::write(dir.join("notes.md"), b"not deleted").unwrap();

        let action = CliAction::EraseData {
            confirmation: Some("nope".to_string()),
        };
        assert_eq!(run_cli_action(&action, &dir), Some(0));
        assert!(dir.join("notes.md").exists(), "wrong confirmation must not delete");

        let confirmed = CliAction::EraseData {
            confirmation: Some(ERASE_CONFIRMATION.to_string()),
        };
        assert_eq!(run_cli_action(&confirmed, &dir), Some(0));
        assert!(!dir.exists());
    }

    #[test]
    fn launch_without_a_runtime_reports_unavailable_not_ready() {
        let host = CoreHost::launch(
            &RuntimeLayout {
                root: PathBuf::from(r"Z:\definitely-missing"),
                python: PathBuf::from(r"Z:\definitely-missing\python.exe"),
                app: PathBuf::from(r"Z:\definitely-missing\app"),
                site_packages: PathBuf::from(r"Z:\definitely-missing\site-packages"),
            },
            std::env::temp_dir().join(format!("dushu-host-missing-{}", std::process::id())),
        );
        let status = host.status();
        assert_eq!(status.state, "unavailable");
        assert!(status.message.is_some());
    }

    #[test]
    fn lifecycle_maps_start_failures_to_unavailable() {
        // Locked directory → status must carry the refusal, never a fake ready.
        let dir = std::env::temp_dir().join(format!("dushu-host-locked-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        ensure_data_dir(&dir).unwrap();
        let layout = fake_layout(&dir);
        let _guard = DataDirGuard::acquire(&dir).expect("holder");

        let host = CoreHost::launch(&layout, dir.clone());
        let status = host.status();
        assert_eq!(status.state, "unavailable");
        assert!(
            status.message.as_deref().unwrap_or("").contains("data directory is in use"),
            "{:?}",
            status.message
        );
        drop(_guard);
        let _ = fs::remove_dir_all(&dir);
    }
}