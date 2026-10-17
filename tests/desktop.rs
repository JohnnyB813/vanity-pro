use std::{
    path::Path,
    time::{Duration, Instant},
};
use vanity_pro::{
    coordinator::Mode,
    desktop::{self, Controller, State},
    storage,
};
use zeroize::Zeroizing;

const SEED_PASSWORD: &str = "Throwaway session passphrase 2026";
const WALLET_PASSWORD: &str = "Different throwaway wallet passphrase";
fn secret(s: &str) -> Zeroizing<String> {
    Zeroizing::new(s.to_owned())
}
fn wait(controller: &mut Controller, condition: impl Fn(&Controller) -> bool) {
    let deadline = Instant::now() + Duration::from_secs(120);
    loop {
        controller.poll();
        if condition(controller) {
            return;
        }
        assert!(
            Instant::now() < deadline,
            "workflow timed out: {:?}: {:?}",
            controller.state,
            controller.error
        );
        std::thread::sleep(Duration::from_millis(10));
    }
}
fn cpu(data: &Path) -> Controller {
    let mut c = Controller::new(data.to_owned());
    c.settings.mode = Mode::Cpu;
    c.settings.threads = 2;
    c.settings.tuning = vanity_pro::backend::calibration::TuningMode::Off;
    c
}

#[test]
fn prefix_validation_and_live_difficulty() {
    for input in ["", "0x", "0xGH", "0x00/../", "é", "ab cd"] {
        assert!(desktop::validate_prefix(input).is_err());
    }
    assert!(desktop::validate_prefix(&"a".repeat(41)).is_err());
    assert_eq!(desktop::validate_prefix(" 0XAbC ").unwrap().prefix, "abc");
    let p = desktop::validate_prefix("0x00000").unwrap();
    assert_eq!(p.prefix, "00000");
    assert_eq!(
        desktop::difficulty(&p, Some(1_048_576.0)),
        (1_048_576.0, Some(1.0))
    );
    assert_eq!(desktop::difficulty(&p, None).1, None);
    assert!(desktop::validate_password("short", "short").is_err());
    assert!(desktop::validate_password(SEED_PASSWORD, "mismatch").is_err());
}

#[test]
fn legacy_preferences_default_to_automatic_calibration_without_secrets() {
    let temp = tempfile::tempdir().unwrap();
    let settings = desktop::Settings::defaults(temp.path());
    let mut legacy = serde_json::to_value(&settings).unwrap();
    legacy.as_object_mut().unwrap().remove("tuning");
    let loaded: desktop::Settings = serde_json::from_value(legacy).unwrap();
    assert_eq!(
        loaded.tuning,
        vanity_pro::backend::calibration::TuningMode::Auto
    );
    let mut off = loaded;
    off.tuning = vanity_pro::backend::calibration::TuningMode::Off;
    desktop::save_settings(temp.path(), &off).unwrap();
    let saved: serde_json::Value = storage::read_json(&temp.path().join("settings.json")).unwrap();
    assert_eq!(saved["tuning"], "off");
    assert!(saved.get("password").is_none());
    assert_eq!(
        desktop::read_settings(temp.path()).unwrap().tuning,
        off.tuning
    );
}

#[test]
fn desktop_lifecycle_password_failures_and_verified_export() {
    let temp = tempfile::tempdir().unwrap();
    let data = temp.path().join("AppData");
    let mut c = cpu(&data);
    assert!(c.search().is_err());
    assert!(c.unlock(secret(SEED_PASSWORD)).is_err());
    c.create("0xf", secret(SEED_PASSWORD), SEED_PASSWORD)
        .unwrap();
    assert_eq!(c.state, State::CreatingSession);
    assert!(
        c.create("0xf", secret(SEED_PASSWORD), SEED_PASSWORD)
            .is_err()
    );
    wait(&mut c, |c| !c.busy() && c.state == State::MatchFound);
    assert!(c.error.is_none(), "{:?}", c.error);
    let directory = c.session.as_ref().unwrap().directory.clone();
    let initial = c.session.as_ref().unwrap().job.public_key.clone();
    assert!(c.progress.as_ref().unwrap().candidate.is_some());
    assert_eq!(c.history.len(), 1);
    c.unlock(secret("wrong password")).unwrap();
    wait(&mut c, |c| !c.busy());
    assert!(c.error.is_some());
    assert!(c.unlocked_password.is_none());
    assert_eq!(c.state, State::MatchFound);
    c.unlock(secret(SEED_PASSWORD)).unwrap();
    wait(&mut c, |c| !c.busy());
    assert_eq!(c.state, State::Finalizing);
    assert!(c.unlocked_password.is_some());
    assert!(c.delete(directory.clone(), "DELETE").is_err());
    assert!(directory.exists());
    assert!(c.unlocked_password.is_some());
    let out = temp.path().join("wallet.json");
    std::fs::write(&out, "existing file").unwrap();
    assert!(
        c.export(out.clone(), secret(WALLET_PASSWORD), WALLET_PASSWORD)
            .is_err()
    );
    assert_eq!(std::fs::read_to_string(&out).unwrap(), "existing file");
    std::fs::remove_file(&out).unwrap();
    c.export(out.clone(), secret(WALLET_PASSWORD), WALLET_PASSWORD)
        .unwrap();
    wait(&mut c, |c| !c.busy());
    assert_eq!(c.state, State::Completed);
    assert!(c.unlocked_password.is_none());
    let verified = vanity_pro::verify_wallet(
        &out,
        WALLET_PASSWORD,
        Some(&desktop::validate_prefix("f").unwrap()),
    )
    .unwrap();
    assert!(verified.to_lowercase().starts_with("0xf"));
    assert!(vanity_pro::verify_wallet(&out, SEED_PASSWORD, None).is_err());
    assert_eq!(
        desktop::load_session(&directory).unwrap().job.public_key,
        initial
    );
    let (sessions, rejected) = desktop::discover_sessions(&data.join("Sessions")).unwrap();
    assert_eq!(rejected, 0);
    assert_eq!(sessions[0].state, State::Completed);
    assert_eq!(sessions[0].receipt.as_ref().unwrap().address, verified);
    c.select_session(sessions[0].clone()).unwrap();
    assert!(!c.verified_this_run);
    c.verify_saved_wallet(secret("wrong password")).unwrap();
    wait(&mut c, |c| !c.busy());
    assert!(!c.verified_this_run);
    assert!(c.error.is_some());
    c.verify_saved_wallet(secret(WALLET_PASSWORD)).unwrap();
    wait(&mut c, |c| !c.busy());
    assert!(c.verified_this_run);
    // Removing an unrelated saved session must preserve the verified wallet.
    let past = desktop::create_session(
        &c.settings.sessions_root,
        desktop::validate_prefix("0xab").unwrap(),
        SEED_PASSWORD,
        Mode::Cpu,
    )
    .unwrap();
    c.delete(past.directory.clone(), "DELETE").unwrap();
    wait(&mut c, |c| !c.busy());
    assert!(c.error.is_none(), "{:?}", c.error);
    assert!(!past.directory.exists());
    assert_eq!(c.session.as_ref().unwrap().directory, directory);
    assert_eq!(c.state, State::Completed);
    assert!(c.verified_this_run);
    std::fs::remove_file(&out).unwrap();
    let missing = desktop::load_session(&directory).unwrap();
    assert_eq!(missing.state, State::Completed);
    assert!(missing.receipt.is_some());
    c.select_session(missing).unwrap();
    c.verify_saved_wallet(secret(WALLET_PASSWORD)).unwrap();
    wait(&mut c, |c| !c.busy());
    assert!(!c.verified_this_run);
    assert!(c.error.is_some());
    // Receipt discovery is purely lexical: neither unreachable nor malformed
    // public paths can cause a network query or prevent recovery of the session.
    let meta_path = directory.join("gui-session.json");
    let mut meta: desktop::SessionMeta = storage::read_json(&meta_path).unwrap();
    for path in [
        r"\\unreachable.invalid\share\wallet.json",
        r"\\?\UNC\unreachable.invalid\share\wallet.json",
        r"\\.\GLOBALROOT\Device\wallet",
    ] {
        meta.receipt.as_mut().unwrap().wallet = path.into();
        storage::write_json(&meta_path, &meta, true).unwrap();
        let restored = desktop::load_session(&directory).unwrap();
        assert_eq!(restored.state, State::MatchFound);
        assert!(restored.receipt.is_none());
    }
    desktop::save_settings(&data, &c.settings).unwrap();
    for path in [
        data.join("settings.json"),
        directory.join("gui-session.json"),
        directory.join("logs/events.log"),
    ] {
        let text = std::fs::read_to_string(path).unwrap();
        assert!(!text.contains(SEED_PASSWORD));
        assert!(!text.contains(WALLET_PASSWORD));
        assert!(!text.contains("ciphertext"));
    }
}

#[test]
fn pause_resume_stop_and_restart_keep_the_same_seed() {
    let temp = tempfile::tempdir().unwrap();
    let data = temp.path().join("Data");
    let mut c = cpu(&data);
    c.create(&"0".repeat(32), secret(SEED_PASSWORD), SEED_PASSWORD)
        .unwrap();
    wait(&mut c, |c| {
        c.state == State::Searching && c.progress.as_ref().is_some_and(|p| p.candidates > 0.0)
    });
    let point = c.session.as_ref().unwrap().job.public_key.clone();
    let dir = c.session.as_ref().unwrap().directory.clone();
    c.pause(false).unwrap();
    assert_eq!(c.state, State::Pausing);
    wait(&mut c, |c| !c.busy());
    assert_eq!(c.state, State::Paused);
    let paused = desktop::load_session(&dir).unwrap();
    assert_ne!(paused.candidates, "0");
    let before = paused.candidates.parse::<u64>().unwrap();
    drop(c);
    let mut restarted = cpu(&data);
    restarted.refresh_history().unwrap();
    wait(&mut restarted, |c| !c.busy());
    assert_eq!(restarted.history.len(), 1);
    restarted
        .select_session(restarted.history[0].clone())
        .unwrap();
    assert_eq!(restarted.session.as_ref().unwrap().job.public_key, point);
    restarted.search().unwrap();
    assert!(restarted.search().is_err());
    wait(&mut restarted, |c| {
        c.progress
            .as_ref()
            .is_some_and(|p| p.candidates > before as f64)
    });
    restarted.pause(true).unwrap();
    wait(&mut restarted, |c| !c.busy());
    assert_eq!(restarted.state, State::Paused);
    assert!(restarted.notice.contains("Stopped"));
    restarted.search().unwrap();
    assert!(
        restarted.progress.is_none(),
        "a new run cannot expose stale live statistics"
    );
    restarted.shutdown();
    wait(&mut restarted, |c| !c.busy());
    assert_eq!(desktop::load_session(&dir).unwrap().job.public_key, point);
}

#[test]
fn unique_directories_discovery_and_corruption_rejection() {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path().join("nested/Sessions");
    let p = desktop::validate_prefix("0xAB").unwrap();
    let first = desktop::create_session(&root, p.clone(), SEED_PASSWORD, Mode::Cpu).unwrap();
    let second = desktop::create_session(&root, p, SEED_PASSWORD, Mode::Auto).unwrap();
    assert_ne!(first.directory, second.directory);
    assert_ne!(first.job.session_id, second.job.session_id);
    assert_ne!(first.job.public_key, second.job.public_key);
    let meta_path = second.directory.join("gui-session.json");
    let mut legacy: serde_json::Value = storage::read_json(&meta_path).unwrap();
    legacy["last_backend"] = serde_json::json!("hybrid");
    storage::write_json(&meta_path, &legacy, true).unwrap();
    let migrated = desktop::load_session(&second.directory).unwrap();
    assert_eq!(migrated.last_backend, Some(Mode::Auto));
    assert_eq!(migrated.job.public_key, second.job.public_key);
    let junk = root.join("corrupt");
    std::fs::create_dir(&junk).unwrap();
    std::fs::write(junk.join("job.json"), "not json").unwrap();
    let (sessions, rejected) = desktop::discover_sessions(&root).unwrap();
    assert_eq!(sessions.len(), 2);
    assert_eq!(rejected, 1);
    let mut cp =
        storage::load_checkpoint(&first.directory.join("checkpoint.json"), &first.job).unwrap();
    cp.job_hash = "wrong".into();
    storage::save_checkpoint(&first.directory.join("checkpoint.json"), &cp).unwrap();
    assert!(desktop::load_session(&first.directory).is_err());
    assert!(desktop::remove_session(&root, &second.directory, "yes").is_err());
    assert!(desktop::remove_session(temp.path(), &second.directory, "DELETE").is_err());
    assert!(second.directory.exists());
    desktop::remove_session(&root, &second.directory, "DELETE").unwrap();
    assert!(!second.directory.exists());
}

#[test]
fn settings_and_filesystem_errors_fail_without_starting_search() {
    let temp = tempfile::tempdir().unwrap();
    let data = temp.path().join("Data");
    let mut c = cpu(&data);
    c.settings.threads = 0;
    assert!(
        c.create("ab", secret(SEED_PASSWORD), SEED_PASSWORD)
            .is_err()
    );
    assert!(!c.busy());
    assert!(!data.exists());
    c.settings.threads = 1;
    let file = temp.path().join("not-a-folder");
    std::fs::write(&file, "unchanged").unwrap();
    c.settings.sessions_root = file.clone();
    c.create("ab", secret(SEED_PASSWORD), SEED_PASSWORD)
        .unwrap();
    wait(&mut c, |c| !c.busy());
    assert_eq!(c.state, State::Error);
    assert!(c.session.is_none());
    assert_eq!(std::fs::read_to_string(file).unwrap(), "unchanged");
    let settings = desktop::Settings::defaults(&data);
    desktop::save_settings(&data, &settings).unwrap();
    let mut value = serde_json::to_value(&settings).unwrap();
    value["mode"] = serde_json::json!("hybrid");
    storage::write_json(&data.join("settings.json"), &value, true).unwrap();
    let migrated = desktop::read_settings(&data).unwrap();
    assert_eq!(migrated.mode, Mode::Auto);
    desktop::save_settings(&data, &migrated).unwrap();
    let saved: serde_json::Value = storage::read_json(&data.join("settings.json")).unwrap();
    assert_eq!(saved["mode"], "auto");
    value["password"] = serde_json::json!(SEED_PASSWORD);
    storage::write_json(&data.join("settings.json"), &value, true).unwrap();
    assert!(desktop::read_settings(&data).is_err());
    let restored = Controller::new(data);
    assert!(restored.error.is_some());
    assert_eq!(restored.state, State::Idle);
}

#[cfg(all(windows, feature = "gui"))]
#[test]
fn windows_distribution_uses_gui_subsystem_and_known_folder() {
    let bytes = std::fs::read(env!("CARGO_BIN_EXE_VanityPro")).unwrap();
    let pe = u32::from_le_bytes(bytes[0x3c..0x40].try_into().unwrap()) as usize;
    assert_eq!(&bytes[pe..pe + 4], b"PE\0\0");
    let optional = pe + 24;
    assert_eq!(
        u16::from_le_bytes(bytes[optional + 68..optional + 70].try_into().unwrap()),
        2,
        "GUI executable must not attach a console"
    );
    let data = desktop::default_data_directory().unwrap();
    assert!(data.is_absolute());
    assert_eq!(data.file_name().unwrap(), "VanityPro");
    assert_ne!(data, std::env::current_dir().unwrap());
}

#[test]
fn unavailable_gpu_does_not_persist_a_job_and_cpu_retry_succeeds() {
    let temp = tempfile::tempdir().unwrap();
    let mut c = cpu(temp.path());
    c.settings.mode = Mode::Opencl;
    c.settings.excluded_devices = (0..256).collect();
    c.create("ab", secret(SEED_PASSWORD), SEED_PASSWORD)
        .unwrap();
    wait(&mut c, |c| !c.busy());
    assert_eq!(c.state, State::Error);
    assert!(c.error.is_some());
    // Backend resolution precedes creating a job or encrypted seed.
    assert!(c.session.is_none());
    c.settings.mode = Mode::Cpu;
    c.create("ab", secret(SEED_PASSWORD), SEED_PASSWORD)
        .unwrap();
    wait(&mut c, |c| !c.busy());
    assert_eq!(c.state, State::MatchFound);
    assert!(c.error.is_none());
    assert!(c.session.is_some());
}

#[cfg(windows)]
#[test]
#[ignore = "requires real OpenCL hardware; run explicitly"]
fn desktop_real_gpu_and_cpu_fallback_startup() {
    for mode in [Mode::Auto, Mode::Opencl] {
        let temp = tempfile::tempdir().unwrap();
        let mut c = cpu(temp.path());
        c.settings.mode = mode;
        c.create("ab", secret(SEED_PASSWORD), SEED_PASSWORD)
            .unwrap();
        wait(&mut c, |c| !c.busy() && c.state != State::CreatingSession);
        assert_eq!(c.state, State::MatchFound, "{:?}", c.error);
        assert!(
            c.progress
                .as_ref()
                .unwrap()
                .workers
                .iter()
                .any(|w| w.name.starts_with("opencl:")),
            "expected an actual GPU worker"
        );
        let cpu_present = c
            .progress
            .as_ref()
            .unwrap()
            .workers
            .iter()
            .any(|w| w.name.starts_with("cpu:"));
        assert!(!cpu_present, "GPU mode also started CPU workers");
    }
    let excluded = vanity_pro::backend::opencl::discover()
        .unwrap()
        .into_iter()
        .map(|d| d.index)
        .collect();
    let fallback = vanity_pro::coordinator::select(&vanity_pro::coordinator::Config {
        mode: Mode::Auto,
        threads: 2,
        exclude_devices: excluded,
        quiet: true,
        ..Default::default()
    })
    .unwrap();
    assert_eq!(fallback.len(), 2);
    assert!(fallback.iter().all(|w| w.name().starts_with("cpu:")));
}

#[test]
fn cashaddr_session_uses_a_portable_directory_name() {
    use vanity_pro::{
        chains::{Chain, Profile},
        crypto::Pattern,
    };
    let temp = tempfile::tempdir().unwrap();
    let pattern = Pattern::for_profile(
        Profile::new(Chain::BitcoinCash, None).unwrap(),
        "bitcoincash:q",
        "",
    )
    .unwrap();
    let session = desktop::create_session(temp.path(), pattern, SEED_PASSWORD, Mode::Cpu).unwrap();
    assert!(
        !session
            .directory
            .file_name()
            .unwrap()
            .to_str()
            .unwrap()
            .contains(':')
    );
    assert_eq!(session.job.pattern.prefix, "bitcoincash:q");
}
