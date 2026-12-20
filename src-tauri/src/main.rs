#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod host;

use std::path::{Path, PathBuf};
use std::thread;
use std::time::Duration;

use host::{
    parse_cli, resolve_active_data_dir, run_cli_action, write_data_location, CoreConnection,
    CoreHost, CoreStatus, RuntimeLayout,
};
use tauri::{Manager, State, WindowEvent};

#[tauri::command]
fn core_status(host: State<'_, CoreHost>) -> CoreStatus {
    host.status()
}

#[tauri::command]
fn core_connection(host: State<'_, CoreHost>) -> Option<CoreConnection> {
    host.connection()
}

// The window has no native title bar (tauri.conf.json: decorations=false), so the UI's own
// top bar drives the three window controls through these commands.
#[tauri::command]
fn window_minimize(window: tauri::Window) -> Result<(), String> {
    window.minimize().map_err(|error| error.to_string())
}

#[tauri::command]
fn window_toggle_maximize(window: tauri::Window) -> Result<bool, String> {
    let maximized = window.is_maximized().map_err(|error| error.to_string())?;
    if maximized {
        window.unmaximize().map_err(|error| error.to_string())?;
    } else {
        window.maximize().map_err(|error| error.to_string())?;
    }
    Ok(!maximized)
}

#[tauri::command]
fn window_is_maximized(window: tauri::Window) -> Result<bool, String> {
    window.is_maximized().map_err(|error| error.to_string())
}

#[tauri::command]
fn window_close(window: tauri::Window) -> Result<(), String> {
    window.close().map_err(|error| error.to_string())
}

/// Opens the native Windows folder picker (IFileOpenDialog + FOS_PICKFOLDERS).
/// Returns the chosen absolute path, or `None` when the user cancels.
#[tauri::command]
fn pick_directory(window: tauri::Window, title: Option<String>) -> Result<Option<String>, String> {
    use std::os::windows::ffi::OsStringExt;
    use windows::core::PCWSTR;
    use windows::Win32::System::Com::{
        CoCreateInstance, CoInitializeEx, CoTaskMemFree, CoUninitialize, CLSCTX_INPROC_SERVER,
        COINIT_APARTMENTTHREADED, COINIT_DISABLE_OLE1DDE,
    };
    use windows::Win32::UI::Shell::{
        FileOpenDialog, IFileOpenDialog, FOS_FORCEFILESYSTEM, FOS_PATHMUSTEXIST, FOS_PICKFOLDERS,
        SIGDN_FILESYSPATH,
    };

    const CANCELLED_HRESULT: u32 = 0x8007_04C7;

    unsafe {
        // COM must be initialized on this thread before creating the shell dialog. If the thread
        // already has a different apartment model, keep using it and skip CoUninitialize.
        let init = CoInitializeEx(None, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
        let should_uninitialize = init.is_ok();
        let result = (|| -> Result<Option<String>, String> {
            let dialog: IFileOpenDialog =
                CoCreateInstance(&FileOpenDialog, None, CLSCTX_INPROC_SERVER)
                    .map_err(|error| format!("无法创建目录选择窗口：{error}"))?;
            let options = dialog
                .GetOptions()
                .map_err(|error| format!("无法读取目录选择窗口设置：{error}"))?;
            dialog
                .SetOptions(options | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST)
                .map_err(|error| format!("无法配置目录选择窗口：{error}"))?;
            if let Some(label) = title.filter(|value| !value.trim().is_empty()) {
                let wide: Vec<u16> = label.encode_utf16().chain(std::iter::once(0)).collect();
                dialog
                    .SetTitle(PCWSTR(wide.as_ptr()))
                    .map_err(|error| format!("无法设置目录选择窗口标题：{error}"))?;
            }
            let owner = window.hwnd().map_err(|error| error.to_string())?;
            if let Err(error) = dialog.Show(Some(owner)) {
                if error.code().0 as u32 == CANCELLED_HRESULT {
                    return Ok(None);
                }
                return Err(format!("目录选择窗口打开失败：{error}"));
            }
            let item = dialog
                .GetResult()
                .map_err(|error| format!("无法读取所选目录：{error}"))?;
            let raw = item
                .GetDisplayName(SIGDN_FILESYSPATH)
                .map_err(|error| format!("无法读取所选目录路径：{error}"))?;
            let path = std::ffi::OsString::from_wide(raw.as_wide())
                .to_string_lossy()
                .into_owned();
            CoTaskMemFree(Some(raw.0 as *const core::ffi::c_void));
            Ok(Some(path))
        })();
        if should_uninitialize {
            CoUninitialize();
        }
        result
    }
}

fn strip_verbatim(path: PathBuf) -> PathBuf {
    let text = path.to_string_lossy();
    if let Some(rest) = text.strip_prefix(r"\\?\") {
        PathBuf::from(rest)
    } else {
        path
    }
}

fn canonical_or_absolute(path: &Path) -> PathBuf {
    match std::fs::canonicalize(path) {
        Ok(value) => strip_verbatim(value),
        Err(_) => path.to_path_buf(),
    }
}

fn lower_path(path: &Path) -> String {
    path.to_string_lossy()
        .replace('/', "\\")
        .trim_end_matches('\\')
        .to_lowercase()
}

fn paths_equal(left: &Path, right: &Path) -> bool {
    lower_path(left) == lower_path(right)
}

fn path_is_within(child: &Path, parent: &Path) -> bool {
    let child = lower_path(child);
    let parent = lower_path(parent);
    child != parent && child.starts_with(&format!("{parent}\\"))
}

fn copy_dir_contents(source: &Path, target: &Path) -> Result<(), String> {
    std::fs::create_dir_all(target).map_err(|error| format!("无法创建新数据目录：{error}"))?;
    let entries = std::fs::read_dir(source)
        .map_err(|error| format!("无法读取当前数据目录：{error}"))?;
    for entry in entries {
        let entry = entry.map_err(|error| format!("读取数据目录内容失败：{error}"))?;
        let name = entry.file_name();
        let name_text = name.to_string_lossy();
        if matches!(
            name_text.as_ref(),
            ".core.lock" | ".core.pid" | ".supervisor.lock" | ".supervisor.pid" | ".write-probe"
        ) {
            continue;
        }
        let from = entry.path();
        let to = target.join(&name);
        let kind = entry
            .file_type()
            .map_err(|error| format!("读取文件类型失败：{error}"))?;
        if kind.is_dir() {
            copy_dir_contents(&from, &to)?;
        } else if kind.is_file() {
            std::fs::copy(&from, &to)
                .map_err(|error| format!("复制 {} 失败：{error}", from.display()))?;
        }
    }
    Ok(())
}

fn rewrite_relocated_paths(new_dir: &Path, old_dir: &Path) -> Result<(), String> {
    let config_path = new_dir.join("space-config.json");
    if !config_path.exists() {
        return Err("当前数据目录缺少空间配置文件，无法完成迁移".to_string());
    }
    let text = std::fs::read_to_string(&config_path)
        .map_err(|error| format!("无法读取空间配置：{error}"))?;
    let mut value: serde_json::Value = serde_json::from_str(&text)
        .map_err(|error| format!("空间配置格式无效：{error}"))?;
    let object = value
        .as_object_mut()
        .ok_or_else(|| "空间配置格式无效".to_string())?;
    let new_text = new_dir.to_string_lossy().into_owned();
    for key in ["data_dir", "backup_dir", "model_dir", "log_dir"] {
        let Some(current) = object.get(key).and_then(|item| item.as_str()) else {
            continue;
        };
        if key == "data_dir" {
            object.insert(key.to_string(), serde_json::Value::String(new_text.clone()));
            continue;
        }
        let path = Path::new(current);
        if let Ok(relative) = path.strip_prefix(old_dir) {
            let relocated = if relative.as_os_str().is_empty() {
                new_dir.to_path_buf()
            } else {
                new_dir.join(relative)
            };
            object.insert(
                key.to_string(),
                serde_json::Value::String(relocated.to_string_lossy().into_owned()),
            );
        }
    }
    let serialized = serde_json::to_string_pretty(&value)
        .map_err(|error| format!("写入空间配置失败：{error}"))?;
    let temporary = new_dir.join(".space-config-relocating.tmp");
    std::fs::write(&temporary, serialized)
        .map_err(|error| format!("无法保存新空间配置：{error}"))?;
    std::fs::rename(&temporary, &config_path)
        .map_err(|error| format!("无法替换空间配置：{error}"))
}

/// Copies the whole data directory to a new, empty location, rewrites its space config and
/// pointer file, then restarts the local core service against the new directory.
#[tauri::command]
fn relocate_data_dir(
    app: tauri::AppHandle,
    host: State<'_, CoreHost>,
    new_dir: String,
) -> Result<String, String> {
    let raw = new_dir.trim().trim_matches('"');
    if raw.is_empty() {
        return Err("请选择新的数据目录".to_string());
    }
    let requested = PathBuf::from(raw);
    if !requested.is_absolute() {
        return Err("数据目录必须是绝对路径".to_string());
    }
    if host.status().state != "ready" {
        return Err("本地核心服务尚未就绪，请稍后重试".to_string());
    }
    let (layout, old_dir) = host
        .context()
        .ok_or_else(|| "本地核心服务尚未就绪，请稍后重试".to_string())?;
    let old_canonical = canonical_or_absolute(&old_dir);

    let parent = requested
        .parent()
        .ok_or_else(|| "无效的数据目录".to_string())?;
    std::fs::create_dir_all(parent).map_err(|error| format!("无法创建目标位置的上级目录：{error}"))?;
    let parent_canonical = canonical_or_absolute(parent);
    let folder_name = requested
        .file_name()
        .ok_or_else(|| "无效的数据目录".to_string())?
        .to_os_string();
    let target_dir = parent_canonical.join(folder_name);

    if paths_equal(&old_canonical, &target_dir) {
        return Err("新数据目录与当前数据目录相同".to_string());
    }
    if path_is_within(&target_dir, &old_canonical)
        || path_is_within(&old_canonical, &target_dir)
    {
        return Err("新数据目录不能与当前数据目录互为子目录".to_string());
    }
    let existed = target_dir.exists();
    if existed {
        if !target_dir.is_dir() {
            return Err("新数据目录不是文件夹".to_string());
        }
        let mut entries = std::fs::read_dir(&target_dir)
            .map_err(|error| format!("无法读取新数据目录：{error}"))?;
        if entries.next().is_some() {
            return Err("新数据目录必须为空文件夹或尚不存在，以免覆盖已有文件".to_string());
        }
    }

    let roaming_base = app.path().data_dir().map_err(|error| error.to_string())?;
    host.pause();
    let migration = (|| -> Result<(), String> {
        copy_dir_contents(&old_canonical, &target_dir)?;
        rewrite_relocated_paths(&target_dir, &old_canonical)?;
        write_data_location(&roaming_base, &target_dir)?;
        Ok(())
    })();
    if let Err(message) = migration {
        let _ = std::fs::remove_dir_all(&target_dir);
        if existed {
            let _ = std::fs::create_dir_all(&target_dir);
        }
        host.resume(layout, old_dir);
        return Err(message);
    }

    // The new copy and pointer are committed; retire the previous directory if possible.
    let _ = std::fs::remove_dir_all(&old_canonical);
    host.resume(layout, target_dir.clone());
    Ok(target_dir.to_string_lossy().into_owned())
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let action = parse_cli(&args);

    // Resolve the data directory before Tauri starts so the CLI erase path works without a window.
    let roaming_base = std::env::var_os("APPDATA")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(std::env::temp_dir);
    let data_dir = resolve_active_data_dir(&roaming_base, std::env::var("DUSHU_DATA_DIR").ok().as_deref());

    if let Some(exit_code) = run_cli_action(&action, &data_dir) {
        std::process::exit(exit_code);
    }

    let host: std::sync::Arc<std::sync::Mutex<Option<CoreHost>>> =
        std::sync::Arc::new(std::sync::Mutex::new(None));
    let host_in_setup = std::sync::Arc::clone(&host);

    tauri::Builder::default()
        // The window starts hidden so a slow webview load (especially the Vite dev server's
        // cold dependency scan) never shows a blank white frame. It is revealed only after
        // the page finished loading and React has rendered the first screen.
        .on_page_load(|webview, payload| {
            if matches!(payload.event(), tauri::webview::PageLoadEvent::Finished) {
                let _ = webview.window().show();
            }
        })
        .invoke_handler(tauri::generate_handler![
            core_status,
            core_connection,
            window_minimize,
            window_toggle_maximize,
            window_is_maximized,
            window_close,
            pick_directory,
            relocate_data_dir
        ])
        .setup(move |app| {
            // Resource dir is <install>/resources on Windows; the packaged runtime sits at
            // <resource_dir>/runtime. A missing runtime is reported as unavailable, never hidden.
            let resource_dir = app.path().resource_dir()?;
            // Roaming AppData base; resolve_data_dir appends the identifier so data never sits
            // inside the per-user install directory.
            let data_dir = resolve_active_data_dir(
                &app.path().data_dir()?,
                std::env::var("DUSHU_DATA_DIR").ok().as_deref(),
            );

            let core_host = match RuntimeLayout::resolve(&resource_dir) {
                Ok(layout) => {
                    // Never block window creation or the webview on the sidecar handshake: a
                    // cold bundled Python runtime takes seconds, which used to leave the window
                    // blank while `setup` waited. Start it on a worker thread and let the UI
                    // show a truthful "starting" state until the handshake is live.
                    let host = CoreHost::starting();
                    host.attach_context(layout.clone(), data_dir.clone());
                    let worker = host.clone();
                    thread::spawn(move || worker.start(&layout, data_dir));
                    host
                }
                Err(message) => CoreHost::from_unavailable(message),
            };
            app.manage(core_host.clone());

            *host_in_setup.lock().expect("host slot") = Some(core_host.clone());

            // Health tick: keeps the supervisor honest and restarts a crashed child within budget.
            let monitor_host = core_host.clone();
            thread::spawn(move || loop {
                thread::sleep(Duration::from_secs(2));
                monitor_host.check();
            });

            Ok(())
        })
        .on_window_event(move |window, event| {
            if let WindowEvent::Destroyed = event {
                if let Ok(slot) = host.lock() {
                    if let Some(core_host) = slot.as_ref() {
                        core_host.stop();
                    }
                }
                let _ = window;
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running Dushu desktop shell");
}