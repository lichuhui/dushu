use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Duration;

use dushu_lifecycle::{
    ensure_data_dir, erase_data_dir, parse_handshake, probe_free_port, Health, Sidecar,
    SidecarError, SidecarSpec, ERASE_CONFIRMATION,
};

const STUB: &str = env!("CARGO_BIN_EXE_stub-sidecar");
static COUNTER: AtomicUsize = AtomicUsize::new(0);

fn scratch_dir(label: &str) -> PathBuf {
    let unique = COUNTER.fetch_add(1, Ordering::SeqCst);
    let dir = std::env::temp_dir().join(format!(
        "dushu-lifecycle-{}-{unique}-{label}",
        std::process::id()
    ));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).expect("scratch dir");
    dir
}

fn spec() -> SidecarSpec {
    let mut spec = SidecarSpec::new(STUB);
    spec.handshake_timeout = Duration::from_secs(5);
    spec.health_timeout = Duration::from_millis(400);
    spec.max_restarts = 2;
    spec.restart_backoff = Duration::from_millis(50);
    spec
}

#[test]
fn starts_and_announces_a_live_loopback_port() {
    let dir = scratch_dir("start");
    let mut sidecar = Sidecar::start(spec(), &dir).expect("sidecar starts");

    let handshake = sidecar.handshake().expect("handshake").clone();
    assert_eq!(handshake.host, "127.0.0.1");
    assert!(handshake.port > 0);
    assert_eq!(handshake.version, "stub");
    assert_eq!(sidecar.check().expect("healthy"), Health::Ok);
    assert!(sidecar.pid().is_some());

    sidecar.stop();
    assert!(matches!(sidecar.check(), Err(SidecarError::NotRunning)));
}

#[test]
fn second_writer_for_the_same_data_directory_is_refused() {
    let dir = scratch_dir("lock");
    let first = Sidecar::start(spec(), &dir).expect("first sidecar starts");

    let error = Sidecar::start(spec(), &dir).expect_err("second writer must be refused");
    assert!(matches!(error, SidecarError::Locked(_)), "{error}");

    drop(first);
    Sidecar::start(spec(), &dir).expect("lock is released with the first sidecar");
}

#[test]
fn restarts_a_crashed_child_within_the_budget() {
    let dir = scratch_dir("restart");
    let marker = dir.join("crashed.once");
    let spec = spec()
        .arg("--crash-once-after-handshake")
        .arg(marker.to_string_lossy().to_string());

    let mut sidecar = Sidecar::start(spec, &dir).expect("sidecar starts");
    let first_pid = sidecar.pid().expect("pid");

    // Wait for the deliberate post-handshake crash to become visible.
    std::thread::sleep(Duration::from_millis(400));

    let health = sidecar.check().expect("restart is bounded and succeeds");
    assert_eq!(health, Health::Restarted { restarts: 1 });
    assert_ne!(sidecar.pid(), Some(first_pid), "a new process must replace the dead one");
    assert_eq!(sidecar.check().expect("healthy after restart"), Health::Ok);
}

#[test]
fn stops_restarting_once_the_budget_is_spent() {
    let dir = scratch_dir("budget");
    let spec = spec().arg("--exit-after").arg("1");

    let mut sidecar = Sidecar::start(spec, &dir).expect("first launch hands over a ready child");

    let mut exhausted = None;
    for _ in 0..12 {
        match sidecar.check() {
            Ok(_) => std::thread::sleep(Duration::from_millis(60)),
            Err(error) => {
                exhausted = Some(error);
                break;
            }
        }
    }
    match exhausted {
        Some(SidecarError::RestartBudgetExhausted { attempts }) => assert_eq!(attempts, 2),
        other => panic!("expected the restart budget to run out, got {other:?}"),
    }
}

#[test]
fn a_child_that_never_handshakes_is_a_startup_failure_not_a_ready_app() {
    let dir = scratch_dir("timeout");
    let spec = spec().arg("--no-handshake");
    let mut tight = spec;
    tight.handshake_timeout = Duration::from_millis(400);

    let error = Sidecar::start(tight, &dir).expect_err("no handshake means no readiness");
    assert!(matches!(error, SidecarError::HandshakeTimeout { .. }), "{error}");
}

#[test]
fn a_non_json_handshake_is_rejected() {
    let dir = scratch_dir("bad-handshake");
    let spec = spec().arg("--bad-handshake");

    let error = Sidecar::start(spec, &dir).expect_err("garbage must not be treated as ready");
    assert!(matches!(error, SidecarError::HandshakeInvalid(_)), "{error}");
}

#[test]
fn an_announced_port_that_is_not_listening_is_not_ready() {
    let dir = scratch_dir("wrong-port");
    let spec = spec().arg("--announce-wrong-port");

    let error = Sidecar::start(spec, &dir).expect_err("a handshake alone is not proof of health");
    match error {
        SidecarError::Exited { .. } => {}
        other => panic!("expected the probe to fail, got {other:?}"),
    }
}

#[test]
fn a_port_conflict_is_reported_instead_of_faked() {
    let dir = scratch_dir("port-conflict");
    let occupied = std::net::TcpListener::bind(("127.0.0.1", 0)).expect("bind blocker");
    let port = occupied.local_addr().expect("addr").port();

    let spec = spec()
        .arg("--bind-port")
        .arg(port.to_string())
        .env("DUSHU_TEST_PORT", port.to_string());

    let error = Sidecar::start(spec, &dir).expect_err("bind conflict must surface");
    match error {
        SidecarError::Exited { code, .. } => assert_eq!(code, Some(9)),
        other => panic!("expected the child's bind failure, got {other:?}"),
    }
}

#[test]
fn handshake_parsing_rejects_non_loopback_hosts() {
    let public = r#"{"event":"ready","host":"0.0.0.0","port":1234,"pid":1,"version":"x"}"#;
    assert!(parse_handshake(public).is_err());

    let good = r#"{"event":"ready","host":"127.0.0.1","port":1234,"pid":1,"version":"x"}"#;
    let handshake = parse_handshake(good).expect("loopback handshake parses");
    assert_eq!(handshake.port, 1234);

    let no_ready = r#"{"host":"127.0.0.1","port":1234,"pid":1,"version":"x"}"#;
    assert!(parse_handshake(no_ready).is_err());
}

#[test]
fn erasing_data_requires_the_typed_confirmation_and_our_marker() {
    let dir = scratch_dir("erase");
    ensure_data_dir(&dir).expect("data dir");
    std::fs::write(dir.join("document.txt"), b"keep me").expect("fixture");

    let refused = erase_data_dir(&dir, "yes").expect_err("no confirmation, no erase");
    assert!(matches!(refused, SidecarError::ConfirmationRequired));
    assert!(dir.join("document.txt").exists(), "nothing may be deleted without confirmation");

    erase_data_dir(&dir, ERASE_CONFIRMATION).expect("confirmed erase");
    assert!(!dir.exists());

    // An arbitrary directory that merely exists is never treated as our data directory.
    let foreign = scratch_dir("foreign");
    std::fs::write(foreign.join("important.txt"), b"user file").expect("fixture");
    let refused = erase_data_dir(&foreign, ERASE_CONFIRMATION).expect_err("foreign dir refused");
    assert!(matches!(refused, SidecarError::Refused(_)));
    assert!(foreign.join("important.txt").exists());
}

#[test]
fn erasing_is_refused_while_a_writer_holds_the_data_directory() {
    let dir = scratch_dir("erase-in-use");
    let sidecar = Sidecar::start(spec(), &dir).expect("sidecar starts");
    ensure_data_dir(&dir).expect("marker");
    let refused = erase_data_dir(&dir, ERASE_CONFIRMATION).expect_err("in-use dir refused");
    assert!(matches!(refused, SidecarError::Refused(_)));
    drop(sidecar);
    erase_data_dir(&dir, ERASE_CONFIRMATION).expect("erasable after stop");
}

#[test]
fn probe_free_port_returns_usable_port() {
    let port = probe_free_port().expect("free port");
    assert!(port > 0);
    let listener = std::net::TcpListener::bind(("127.0.0.1", port));
    assert!(listener.is_ok(), "the reported port should be bindable");
}