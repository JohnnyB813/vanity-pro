//! Split file exchange must preserve the owner's immutable private-share binding.
use std::sync::{Arc, atomic::AtomicBool};
use vanity_pro::{
    chains::{self, AddressType, Chain, KeyFamily, Profile},
    coordinator::{self, Config, Mode},
    crypto::{Offset, Pattern},
    model::{Candidate, Job, SearchStrategy},
    split::{self, SessionKind, SplitRequest, SplitResult},
    storage,
    transforms::Transform,
};

const SHARE_PASSWORD: &str = "synthetic-owner-share-password";
const WALLET_PASSWORD: &str = "synthetic-wallet-password";

fn ethereum() -> Pattern {
    Pattern::for_profile(Profile::default(), "a", "").unwrap()
}
fn candidate(job: &Job, transform: Transform, start: u64) -> Candidate {
    for i in start..start + 10_000 {
        let mut value = Candidate {
            offset: Offset::from_u64(i),
            transform,
            address: String::new(),
        };
        if let Ok(point) = value.point(job) {
            value.address = job.profile().candidate(&point).unwrap();
            if value.verify(job).is_ok() {
                return value;
            }
        }
    }
    panic!("broad fixture pattern must have a candidate");
}
fn public_result(request: &SplitRequest, worker: &Job, candidate: Candidate) -> SplitResult {
    SplitResult {
        schema: 1,
        request_fingerprint: request.fingerprint().unwrap(),
        worker_job: worker.clone(),
        candidate,
    }
}

#[test]
fn all_eighteen_secp_profiles_search_combine_verify_and_export() {
    all_secp_profiles_roundtrip(Mode::Cpu);
}

#[test]
#[ignore = "requires physical OpenCL GPU; all 18 split-key profiles, private combination and encrypted wallet readback"]
fn hardware_all_eighteen_split_profiles_search_combine_and_verify() {
    all_secp_profiles_roundtrip(Mode::Opencl);
}

fn all_secp_profiles_roundtrip(mode: Mode) {
    let temp = tempfile::tempdir().unwrap();
    let mut count = 0;
    for (index, info) in chains::registry().into_iter().enumerate() {
        let profile = info.profile;
        if profile.key_family() != KeyFamily::Secp256k1 {
            continue;
        }
        count += 1;
        let prefix = if profile.is_evm() || profile.fixed_prefix().is_empty() {
            "a"
        } else {
            profile.fixed_prefix()
        };
        let pattern = Pattern::for_profile(profile, prefix, "").unwrap();
        let owner = temp.path().join(format!("owner-{index}"));
        let request = split::create_request(&owner, pattern.clone(), SHARE_PASSWORD).unwrap();
        assert_eq!(request.job.strategy, SearchStrategy::Linear);
        assert_eq!(split::session_kind(&owner).unwrap(), SessionKind::Owner);
        let original_job = storage::read_bytes(&owner.join("job.json")).unwrap();
        let original_checkpoint = storage::read_bytes(&owner.join("checkpoint.json")).unwrap();
        let public_file = temp.path().join(format!("request-{index}.json"));
        split::export_request(&owner, &public_file).unwrap();
        assert!(split::export_request(&owner, &public_file).is_err());
        let worker = temp.path().join(format!("worker-{index}"));
        let strategy = if profile.address_type == AddressType::P2tr {
            SearchStrategy::Linear
        } else {
            SearchStrategy::EndomorphismV1
        };
        let job = split::create_worker(
            &worker,
            &split::read_request(&public_file).unwrap(),
            strategy,
        )
        .unwrap();
        assert_ne!(job.session_id, request.job.session_id);
        assert_eq!(job.public_key, request.job.public_key);
        assert_eq!(split::session_kind(&worker).unwrap(), SessionKind::Worker);
        assert!(!worker.join("seed.keystore.json").exists());
        assert!(vanity_pro::check_finalization(&worker).is_err());
        coordinator::recover(&worker).unwrap();
        assert!(coordinator::recover(&owner).is_err());
        let mut config = Config {
            mode,
            threads: 2,
            max_candidates: Some(100_000),
            profile: Some(profile),
            quiet: true,
            ..Config::default()
        };
        if mode == Mode::Opencl {
            config.batch_size = 4096;
            config.automatic_gpu = false;
            config.tuning_cache = None;
            config.cache = None;
        }
        let progress = coordinator::search(
            &worker.join("job.json"),
            &config,
            Arc::new(AtomicBool::new(false)),
        )
        .unwrap();
        assert!(progress.candidate.is_some());
        if mode == Mode::Opencl {
            assert!(!progress.workers.is_empty());
            assert!(
                progress
                    .workers
                    .iter()
                    .all(|worker| worker.name.starts_with("opencl:"))
            );
            assert!(progress.workers.iter().any(|worker| worker.candidates > 0));
            assert!(progress.errors.is_empty());
            println!(
                "split-key GPU roundtrip: {} / {}, {strategy:?}, {:?}",
                profile.chain.label(),
                profile.address_type.label(),
                progress
                    .workers
                    .iter()
                    .map(|worker| &worker.name)
                    .collect::<Vec<_>>()
            );
        }
        let result_file = temp.path().join(format!("result-{index}.json"));
        split::export_result(&worker, &result_file).unwrap();
        let result = split::read_result(&result_file).unwrap();
        let address = split::import_result(&owner, &result).unwrap();
        assert_eq!(vanity_pro::check_finalization(&owner).unwrap(), address);
        let wallet = temp.path().join(format!("wallet-{index}.json"));
        assert_eq!(
            vanity_pro::finalize(&owner, &wallet, SHARE_PASSWORD, WALLET_PASSWORD).unwrap(),
            address
        );
        assert_eq!(
            vanity_pro::verify_wallet(&wallet, WALLET_PASSWORD, Some(&pattern)).unwrap(),
            address
        );
        let native = temp.path().join(format!("native-{index}.json"));
        assert_eq!(
            vanity_pro::export_native(&wallet, WALLET_PASSWORD, &native).unwrap(),
            address
        );
        assert_eq!(
            storage::read_bytes(&owner.join("job.json")).unwrap(),
            original_job
        );
        assert_eq!(
            storage::read_bytes(&owner.join("checkpoint.json")).unwrap(),
            original_checkpoint
        );
        assert!(!owner.join("results.json").exists());
    }
    assert_eq!(count, 18);
}

#[test]
fn every_transform_uses_original_authenticated_owner_job_and_reserves_one_wallet() {
    let temp = tempfile::tempdir().unwrap();
    let owner = temp.path().join("owner");
    let request = split::create_request(&owner, ethereum(), SHARE_PASSWORD).unwrap();
    let worker = split::create_worker(
        &temp.path().join("worker"),
        &request,
        SearchStrategy::EndomorphismV1,
    )
    .unwrap();
    let mut results = vec![];
    for branch in 0..6 {
        let value = candidate(&worker, Transform::from_branch(branch).unwrap(), 0);
        let result = public_result(&request, &worker, value);
        let address = split::import_result(&owner, &result).unwrap();
        assert_eq!(
            vanity_pro::validate_finalization_password(&owner, SHARE_PASSWORD).unwrap(),
            address
        );
        results.push(result);
    }
    assert!(vanity_pro::validate_finalization_password(&owner, "incorrect-password").is_err());
    let wallet = temp.path().join("wallet.json");
    let expected = vanity_pro::finalize(&owner, &wallet, SHARE_PASSWORD, WALLET_PASSWORD).unwrap();
    assert!(split::import_result(&owner, &results[0]).is_err());
    // Reimport and retry for the same final key are safe after an interrupted save.
    assert_eq!(split::import_result(&owner, &results[5]).unwrap(), expected);
    assert_eq!(
        vanity_pro::finalize(
            &owner,
            &temp.path().join("wallet-retry.json"),
            SHARE_PASSWORD,
            WALLET_PASSWORD
        )
        .unwrap(),
        expected
    );
    assert_eq!(split::session_request(&owner).unwrap(), request);
}

#[test]
fn malformed_requests_and_substituted_results_are_rejected() {
    let temp = tempfile::tempdir().unwrap();
    let owner = temp.path().join("owner");
    let request = split::create_request(&owner, ethereum(), SHARE_PASSWORD).unwrap();
    let worker = split::create_worker(
        &temp.path().join("worker"),
        &request,
        SearchStrategy::EndomorphismV1,
    )
    .unwrap();
    let good = public_result(
        &request,
        &worker,
        candidate(&worker, Transform::Identity, 0),
    );
    let mut invalid = good.clone();
    invalid.request_fingerprint = "0".repeat(64);
    assert!(split::import_result(&owner, &invalid).is_err());
    invalid = good.clone();
    invalid.worker_job.pattern = Pattern::for_profile(Profile::default(), "b", "").unwrap();
    assert!(split::import_result(&owner, &invalid).is_err());
    invalid = good.clone();
    invalid.worker_job.pattern.profile = Profile::new(Chain::Bnb, None).unwrap();
    assert!(split::import_result(&owner, &invalid).is_err());
    invalid = good.clone();
    invalid.worker_job.public_key = format!("02{}", "0".repeat(64));
    assert!(split::import_result(&owner, &invalid).is_err());
    invalid = good.clone();
    invalid.candidate.offset = vanity_pro::crypto::ORDER;
    assert!(split::import_result(&owner, &invalid).is_err());
    invalid = good.clone();
    invalid.candidate.address = "0".repeat(40);
    assert!(split::import_result(&owner, &invalid).is_err());
    invalid = good.clone();
    invalid.worker_job.strategy = SearchStrategy::Linear;
    invalid.candidate.transform = Transform::from_branch(1).unwrap();
    assert!(split::import_result(&owner, &invalid).is_err());
    let mut request_bad = request.clone();
    request_bad.schema = 2;
    assert!(request_bad.validate().is_err());
    request_bad = request.clone();
    request_bad.job.strategy = SearchStrategy::EndomorphismV1;
    assert!(request_bad.validate().is_err());
    assert!(split::imported_result(&owner).unwrap().is_none());
    assert!(!owner.join("finalization.json").exists());
    let unknown_field = temp.path().join("malformed.json");
    let mut value = serde_json::to_value(&request).unwrap();
    value["seed"] = serde_json::json!("must never be part of a request");
    storage::write_json(&unknown_field, &value, false).unwrap();
    assert!(split::read_request(&unknown_field).is_err());
}

#[test]
fn substituted_share_and_changed_owner_job_do_not_unlock() {
    let temp = tempfile::tempdir().unwrap();
    let owner = temp.path().join("owner");
    let other = temp.path().join("other");
    let request = split::create_request(&owner, ethereum(), SHARE_PASSWORD).unwrap();
    split::create_request(&other, ethereum(), SHARE_PASSWORD).unwrap();
    let worker = split::create_worker(
        &temp.path().join("worker"),
        &request,
        SearchStrategy::Linear,
    )
    .unwrap();
    let result = public_result(
        &request,
        &worker,
        candidate(&worker, Transform::Identity, 0),
    );
    split::import_result(&owner, &result).unwrap();
    storage::write_bytes(
        &owner.join("seed.keystore.json"),
        &storage::read_bytes(&other.join("seed.keystore.json")).unwrap(),
        true,
    )
    .unwrap();
    assert!(vanity_pro::validate_finalization_password(&owner, SHARE_PASSWORD).is_err());
    assert!(
        vanity_pro::finalize(
            &owner,
            &temp.path().join("wallet.json"),
            SHARE_PASSWORD,
            WALLET_PASSWORD
        )
        .is_err()
    );
    assert!(!owner.join("finalization.json").exists());
    let mut changed = request.job.clone();
    changed.strategy = SearchStrategy::EndomorphismV1;
    storage::write_json(&owner.join("job.json"), &changed, true).unwrap();
    assert!(split::session_kind(&owner).is_err());
    assert!(vanity_pro::check_finalization(&owner).is_err());
}

#[test]
fn ed25519_and_taproot_endomorphism_creation_are_rejected_without_sessions() {
    let temp = tempfile::tempdir().unwrap();
    for chain in [Chain::Solana, Chain::Stellar, Chain::Algorand] {
        let profile = Profile::new(chain, None).unwrap();
        let path = temp.path().join(format!("{chain:?}"));
        let prefix = if profile.fixed_prefix().is_empty() {
            "A"
        } else {
            profile.fixed_prefix()
        };
        assert!(
            split::create_request(
                &path,
                Pattern::for_profile(profile, prefix, "").unwrap(),
                SHARE_PASSWORD
            )
            .is_err()
        );
        assert!(!path.exists());
    }
    let taproot = Profile::new(Chain::Bitcoin, Some(AddressType::P2tr)).unwrap();
    let request = split::create_request(
        &temp.path().join("owner"),
        Pattern::for_profile(taproot, "bc1p", "").unwrap(),
        SHARE_PASSWORD,
    )
    .unwrap();
    let path = temp.path().join("worker");
    assert!(split::create_worker(&path, &request, SearchStrategy::EndomorphismV1).is_err());
    assert!(!path.exists());
}

#[test]
fn incomplete_or_changed_role_records_fail_closed() {
    let temp = tempfile::tempdir().unwrap();
    let owner = temp.path().join("owner");
    let request = split::create_request(&owner, ethereum(), SHARE_PASSWORD).unwrap();
    let worker = temp.path().join("worker");
    split::create_worker(&worker, &request, SearchStrategy::Linear).unwrap();
    let role = worker.join("split-session.json");
    let mut record: serde_json::Value = storage::read_json(&role).unwrap();
    record["job_hash"] = serde_json::json!("0".repeat(64));
    storage::write_json(&role, &record, true).unwrap();
    assert!(split::session_kind(&worker).is_err());
    assert!(coordinator::recover(&worker).is_err());
    std::fs::remove_file(&role).unwrap();
    assert!(split::session_kind(&worker).is_err());
    assert!(split::session_request(&worker).is_err());
    assert!(coordinator::recover(&worker).is_err());
    assert!(split::export_result(&worker, &temp.path().join("invalid.json")).is_err());
}

#[test]
fn owner_combination_requires_no_helper_coverage_or_owner_checkpoint() {
    let temp = tempfile::tempdir().unwrap();
    let owner = temp.path().join("owner");
    let request = split::create_request(&owner, ethereum(), SHARE_PASSWORD).unwrap();
    let worker = split::create_worker(
        &temp.path().join("worker"),
        &request,
        SearchStrategy::EndomorphismV1,
    )
    .unwrap();
    let result = public_result(
        &request,
        &worker,
        candidate(&worker, Transform::from_branch(3).unwrap(), 0),
    );
    split::import_result(&owner, &result).unwrap();
    let checkpoint = owner.join("checkpoint.json");
    std::fs::remove_file(&checkpoint).unwrap();
    let address = vanity_pro::validate_finalization_password(&owner, SHARE_PASSWORD).unwrap();
    storage::write_bytes(&checkpoint, b"invalid unused owner checkpoint", false).unwrap();
    assert_eq!(vanity_pro::check_finalization(&owner).unwrap(), address);
    assert_eq!(
        vanity_pro::finalize(
            &owner,
            &temp.path().join("wallet.json"),
            SHARE_PASSWORD,
            WALLET_PASSWORD
        )
        .unwrap(),
        address
    );
    assert_eq!(split::session_request(&owner).unwrap(), request);
}
