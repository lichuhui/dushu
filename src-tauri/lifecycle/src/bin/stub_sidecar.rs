//! Test double for the core service, used by `tests/sidecar_lifecycle.rs`.
//!
//! It mimics the real contract exactly where it matters: bind a loopback port, print one JSON
//! handshake line, then accept connections. Failure modes are switchable so the supervisor can be
//! tested against a child that never becomes ready, a child that dies, and a child that cannot bind.

use std::io::Write;
use std::net::TcpListener;
use std::process::ExitCode;
use std::thread;
use std::time::Duration;

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let flag = |name: &str| args.iter().position(|arg| arg == name);
    let value = |name: &str| {
        args.iter()
            .position(|arg| arg == name)
            .and_then(|index| args.get(index + 1))
            .cloned()
    };

    if let Some(marker) = value("--fail-once") {
        let marker_path = std::path::Path::new(&marker);
        if !marker_path.exists() {
            let _ = std::fs::write(marker_path, b"crashed once");
            eprintln!("stub-sidecar: deliberate first-run crash");
            return ExitCode::from(7);
        }
    }

    if flag("--no-handshake").is_some() {
        thread::sleep(Duration::from_secs(60));
        return ExitCode::SUCCESS;
    }

    if let Some(marker) = value("--crash-once-after-handshake") {
        // Ready first, then die: this is the crash the supervisor is supposed to recover from.
        let listener = TcpListener::bind(("127.0.0.1", 0)).expect("bind");
        let port = listener.local_addr().expect("addr").port();
        let handshake = serde_json::json!({
            "event": "ready",
            "host": "127.0.0.1",
            "port": port,
            "pid": std::process::id(),
            "version": "stub",
        });
        println!("{handshake}");
        let _ = std::io::stdout().flush();
        let marker_path = std::path::Path::new(&marker);
        if !marker_path.exists() {
            let _ = std::fs::write(marker_path, b"crashed after handshake");
            thread::sleep(Duration::from_millis(80));
            eprintln!("stub-sidecar: deliberate crash after handshake");
            return ExitCode::from(7);
        }
        thread::spawn(move || {
            for stream in listener.incoming() {
                if stream.is_err() {
                    break;
                }
            }
        });
        thread::sleep(Duration::from_secs(3600));
        return ExitCode::SUCCESS;
    }

    if flag("--bad-handshake").is_some() {
        println!("not-a-json-handshake");
        let _ = std::io::stdout().flush();
        thread::sleep(Duration::from_secs(5));
        return ExitCode::SUCCESS;
    }

    let requested_port: u16 = value("--bind-port")
        .and_then(|port| port.parse().ok())
        .unwrap_or(0);

    let listener = match TcpListener::bind(("127.0.0.1", requested_port)) {
        Ok(listener) => listener,
        Err(error) => {
            eprintln!("stub-sidecar: bind failed: {error}");
            return ExitCode::from(9);
        }
    };
    let port = listener.local_addr().expect("bound socket has an address").port();

    if flag("--announce-wrong-port").is_some() {
        // Announce a real, immediately-closed port: the supervisor must not trust a handshake
        // that nothing is listening on. Dropping the listener makes the probe deterministic
        // instead of depending on whether some unrelated process happens to own a port.
        let handshake = serde_json::json!({
            "event": "ready",
            "host": "127.0.0.1",
            "port": port,
            "pid": std::process::id(),
            "version": "stub",
        });
        println!("{handshake}");
        let _ = std::io::stdout().flush();
        drop(listener);
        thread::sleep(Duration::from_secs(5));
        return ExitCode::SUCCESS;
    }

    let handshake = serde_json::json!({
        "event": "ready",
        "host": "127.0.0.1",
        "port": port,
        "pid": std::process::id(),
        "version": "stub",
    });
    println!("{handshake}");
    let _ = std::io::stdout().flush();

    thread::spawn(move || {
        for stream in listener.incoming() {
            if stream.is_err() {
                break;
            }
        }
    });

    if let Some(delay) = value("--exit-after").and_then(|ms| ms.parse::<u64>().ok()) {
        thread::sleep(Duration::from_millis(delay));
        return ExitCode::SUCCESS;
    }

    // Idle until the supervisor kills the process.
    thread::sleep(Duration::from_secs(3600));
    ExitCode::SUCCESS
}