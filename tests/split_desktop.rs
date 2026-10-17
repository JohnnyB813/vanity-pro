use std::{
    path::Path,
    time::{Duration, Instant},
};
use vanity_pro::{
    backend::calibration::TuningMode,
    coordinator::Mode,
    desktop::{self, Controller, State},
    split::{self, SessionKind},
};
use zeroize::Zeroizing;

const SHARE_PASSWORD: &str = "synthetic private share password";
const WALLET_PASSWORD: &str = "synthetic final wallet password";
fn secret(value: &str) -> Zeroizing<String> {
    Zeroizing::new(value.to_owned())
}
fn cpu(path: &Path) -> Controller {
    let mut controller = Controller::new(path.to_owned());
    controller.settings.mode = Mode::Cpu;
    controller.settings.threads = 2;
    controller.settings.tuning = TuningMode::Off;
    controller
}
fn wait(controller: &mut Controller) {
    let deadline = Instant::now() + Duration::from_secs(120);
    loop {
        controller.poll();
        if !controller.busy() {
            break;
        }
        assert!(
            Instant::now() < deadline,
            "controller timed out: {:?}",
            controller.error
        );
        std::thread::sleep(Duration::from_millis(10));
    }
}

#[test]
fn desktop_split_exchange_restores_roles_and_verifies_owner_wallet() {
    let temp = tempfile::tempdir().unwrap();
    let mut owner = cpu(&temp.path().join("owner-data"));
    owner
        .create_split_request("0xf", secret(SHARE_PASSWORD), SHARE_PASSWORD)
        .unwrap();
    assert!(!owner.calibrating());
    wait(&mut owner);
    assert!(owner.error.is_none(), "{:?}", owner.error);
    let owner_dir = owner.session.as_ref().unwrap().directory.clone();
    assert_eq!(owner.session.as_ref().unwrap().kind, SessionKind::Owner);
    assert!(!owner.data.join("Calibration").exists());
    assert!(owner.search().is_err());
    let request_file = temp.path().join("request.json");
    owner.save_split_request(request_file.clone()).unwrap();
    wait(&mut owner);
    assert!(owner.error.is_none(), "{:?}", owner.error);
    let request = split::read_request(&request_file).unwrap();

    let mut helper = cpu(&temp.path().join("helper-data"));
    helper.settings.profile =
        vanity_pro::chains::Profile::new(vanity_pro::chains::Chain::Solana, None).unwrap();
    helper.start_split_worker(request).unwrap();
    wait(&mut helper);
    assert!(helper.error.is_none(), "{:?}", helper.error);
    assert_eq!(helper.state, State::MatchFound);
    let worker_dir = helper.session.as_ref().unwrap().directory.clone();
    assert_eq!(helper.session.as_ref().unwrap().kind, SessionKind::Worker);
    assert!(!worker_dir.join("seed.keystore.json").exists());
    assert!(!helper.verified_this_run);
    assert!(helper.unlock(secret(SHARE_PASSWORD)).is_err());
    assert!(!helper.verified_this_run);
    helper.error = None;
    let result_file = temp.path().join("result.json");
    helper.save_split_result(result_file.clone()).unwrap();
    wait(&mut helper);
    assert!(helper.error.is_none(), "{:?}", helper.error);
    owner.import_split_result(result_file).unwrap();
    wait(&mut owner);
    assert!(owner.error.is_none(), "{:?}", owner.error);
    assert_eq!(owner.state, State::MatchFound);
    assert!(!owner.verified_this_run);
    let address = owner.session.as_ref().unwrap().address.clone().unwrap();
    std::fs::write(
        owner_dir.join("checkpoint.json"),
        b"not a search checkpoint",
    )
    .unwrap();
    assert_eq!(
        desktop::load_session(&owner_dir).unwrap().address,
        Some(address.clone())
    );
    owner.unlock(secret(SHARE_PASSWORD)).unwrap();
    wait(&mut owner);
    assert!(owner.error.is_none(), "{:?}", owner.error);
    let wallet = temp.path().join("wallet.json");
    owner
        .export(wallet.clone(), secret(WALLET_PASSWORD), WALLET_PASSWORD)
        .unwrap();
    wait(&mut owner);
    assert!(owner.error.is_none(), "{:?}", owner.error);
    assert_eq!(owner.state, State::Completed);
    assert!(owner.verified_this_run);
    assert_eq!(
        vanity_pro::verify_wallet(&wallet, WALLET_PASSWORD, None).unwrap(),
        address
    );
    let reopened = desktop::load_session(&owner_dir).unwrap();
    assert_eq!(reopened.kind, SessionKind::Owner);
    assert_eq!(reopened.state, State::Completed);
    owner.select_session(reopened).unwrap();
    assert!(!owner.verified_this_run);

    // Worker recovery operates on public files and preserves the request/strategy.
    let before = std::fs::read(worker_dir.join("job.json")).unwrap();
    vanity_pro::coordinator::recover(&worker_dir).unwrap();
    assert_eq!(std::fs::read(worker_dir.join("job.json")).unwrap(), before);
    assert_eq!(
        desktop::load_session(&worker_dir).unwrap().kind,
        SessionKind::Worker
    );
    assert!(vanity_pro::coordinator::recover(&owner_dir).is_err());
}

#[test]
fn cancelled_worker_creation_does_not_create_a_session() {
    let temp = tempfile::tempdir().unwrap();
    let owner_dir = temp.path().join("owner");
    let request = split::create_request(
        &owner_dir,
        desktop::validate_prefix("a").unwrap(),
        SHARE_PASSWORD,
    )
    .unwrap();
    let mut helper = cpu(&temp.path().join("helper"));
    helper.start_split_worker(request).unwrap();
    helper.stop_calibration();
    wait(&mut helper);
    assert!(helper.session.is_none());
    assert!(
        desktop::discover_sessions(&helper.settings.sessions_root)
            .unwrap()
            .0
            .is_empty()
    );
    assert!(owner_dir.join("seed.keystore.json").exists());
}

#[test]
#[ignore = "writes synthetic native GUI review fixtures only to an explicit new directory"]
fn write_split_ui_fixtures() {
    let root = std::path::PathBuf::from(
        std::env::var_os("VANITY_SPLIT_UI_FIXTURES").expect("set explicit fixture folder"),
    );
    assert!(root.is_absolute() && !root.exists());
    desktop::create_root(&root).unwrap();
    let sessions = root.join("Sessions");
    desktop::create_root(&sessions).unwrap();
    let owner = sessions.join("Owner");
    let worker = sessions.join("Helper");
    let request = split::create_request(
        &owner,
        desktop::validate_prefix("a").unwrap(),
        SHARE_PASSWORD,
    )
    .unwrap();
    split::create_worker(&worker, &request, vanity_pro::model::SearchStrategy::Linear).unwrap();
    vanity_pro::coordinator::search(
        &worker.join("job.json"),
        &vanity_pro::coordinator::Config {
            mode: Mode::Cpu,
            threads: 2,
            batch_size: 64,
            quiet: true,
            ..Default::default()
        },
        std::sync::Arc::new(std::sync::atomic::AtomicBool::new(false)),
    )
    .unwrap();
    let result = split::result(&worker).unwrap();
    split::import_result(&owner, &result).unwrap();
    split::export_request(&owner, &root.join("public-request.json")).unwrap();
    split::export_result(&worker, &root.join("public-result.json")).unwrap();
    let mut settings = desktop::Settings::defaults(&root);
    settings.mode = Mode::Cpu;
    settings.threads = 2;
    settings.tuning = TuningMode::Off;
    settings.detect_hardware = false;
    desktop::save_settings(&root, &settings).unwrap();
}
