//! Application-level worker protocol and data-only cache regression.
use std::process::Command;
use vanity_pro::storage;

fn benchmark(cache: &std::path::Path, tuning: &str) -> serde_json::Value {
    let result = Command::new(env!("CARGO_BIN_EXE_vanity"))
        .args([
            "benchmark",
            "--backend",
            "cpu",
            "--chain",
            "ethereum",
            "--threads",
            "1",
            "--prefix",
            "0000000000000000",
            "--seconds",
            "0.02",
            "--warmup",
            "0",
            "--runs",
            "1",
            "--tuning",
            tuning,
            "--tuning-cache",
        ])
        .arg(cache)
        .output()
        .unwrap();
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    serde_json::from_slice(&result.stdout).unwrap()
}
#[test]
#[ignore = "runs approximately30seconds of real CPU first-use calibration; run sequentially"]
fn owned_worker_calibrates_then_reuses_private_cache_outside_measured_windows() {
    let root = tempfile::tempdir().unwrap();
    storage::private(root.path()).unwrap();
    let cache = root.path().join("calibration");
    let first = benchmark(&cache, "auto");
    assert_eq!(first["calibration"]["locally_calibrated"], true);
    assert!(first["calibration"]["pairs"].as_array().unwrap().len() == 5);
    let second = benchmark(&cache, "off");
    assert_eq!(
        second["calibration"]["origin"],
        "validated local calibration cache"
    );
    assert_eq!(
        first["calibration"]["choice"],
        second["calibration"]["choice"]
    );
    storage::assert_private_directory(&cache).unwrap();
    assert!(!root.path().join("job.json").exists());
    assert!(!root.path().join("seed.keystore.json").exists());
}
#[test]
fn malformed_private_worker_input_fails_without_starting_normal_commands() {
    use std::io::Write;
    let mut child = Command::new(env!("CARGO_BIN_EXE_vanity"))
        .arg("--internal-calibration-worker")
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(b"{}").unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(!output.status.success());
    assert!(output.stdout.is_empty());
}
