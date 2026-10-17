use proptest::prelude::*;
use vanity_pro::{
    crypto::{self, ORDER, Offset, Pattern},
    model::{Checkpoint, Interval, Job, SCHEMA},
    storage,
};
fn job() -> Job {
    Job {
        strategy: vanity_pro::model::SearchStrategy::Linear,
        schema: SCHEMA,
        session_id: uuid::Uuid::nil(),
        public_key: hex::encode(crypto::generator().serialize()),
        pattern: Pattern::new("7", "").unwrap(),
    }
}
#[test]
fn eip55_and_reference_vectors() {
    for text in [
        "0x52908400098527886E0F7030069857D2E4169EE7",
        "0x8617E340B3D01FA5F11F306F4090FD50E238070D",
        "0xde709f2102306220921060314715629080e2fb77",
        "0x27b1fdb04752bbc536007a920d24acb045561c26",
        "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
        "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
    ] {
        let mut addr = [0; 20];
        hex::decode_to_slice(&text[2..], &mut addr).unwrap();
        assert_eq!(crypto::checksum(&addr), text);
    }
    assert_eq!(
        hex::encode(crypto::address(&crypto::generator())),
        "7e5f4552091a69125d5dfcb7b8c2659029395bdf"
    );
    assert_eq!(
        hex::encode(crypto::keccak(b"")),
        "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    );
    assert!(
        crypto::public_at(
            &crypto::generator(),
            Offset::parse("fffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364140")
                .unwrap()
        )
        .unwrap()
        .is_none()
    );
    assert!(crypto::public_at(&crypto::generator(), ORDER).is_err());
}
#[test]
fn pattern_validation_and_statistics() {
    assert_eq!(
        Pattern::new("0XAbC", "dE").unwrap(),
        Pattern {
            prefix: "abc".into(),
            suffix: "de".into(),
            profile: Default::default()
        }
    );
    for bad in [
        "",
        "0x",
        "gg",
        " a",
        "dead*",
        "ÃƒÆ’Ã‚Â°Ãƒâ€¦Ã‚Â¸ÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢Ãƒâ€šÃ‚Â»",
    ] {
        assert!(Pattern::new(bad, "").is_err());
    }
    assert!(Pattern::new(&"a".repeat(41), "").is_err());
    let pattern = Pattern::new("ab", "").unwrap();
    assert_eq!(pattern.probability(), 1.0 / 256.0);
    assert!((pattern.success_probability(256.0) - 0.63284).abs() < 0.001);
    assert_eq!(pattern.success_probability(0.0), 0.0);
}
#[test]
fn durable_intervals_replay_without_gaps() {
    let job = job();
    let mut cp = Checkpoint::new(&job).unwrap();
    let a = cp.allocate(100).unwrap();
    let b = cp.allocate(200).unwrap();
    let c = cp.allocate(50).unwrap();
    cp.complete(&b, 200).unwrap();
    cp.complete(&a, 70).unwrap();
    cp.validate(&job).unwrap();
    assert!(cp.pending.contains(&Interval {
        start: Offset::from_u64(70).into(),
        end: Offset::from_u64(100).into()
    }));
    assert!(cp.pending.contains(&c));
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("checkpoint.json");
    storage::save_checkpoint(&path, &cp).unwrap();
    let mut restored = storage::load_checkpoint(&path, &job).unwrap();
    for pending in restored.pending.clone() {
        restored
            .complete(&pending, pending.count().unwrap())
            .unwrap();
    }
    restored.validate(&job).unwrap();
    assert_eq!(restored.completed.len(), 1);
    assert_eq!(restored.trials(), 350.0);
    let mut corrupt = storage::read_bytes(&path).unwrap();
    corrupt[25] ^= 1;
    storage::write_bytes(&path, &corrupt, true).unwrap();
    assert!(storage::load_checkpoint(&path, &job).is_err());
    cp.pending.push(a);
    assert!(cp.validate(&job).is_err());
}
#[test]
fn maximum_durable_interval_replays_and_rejects_oversize() {
    let job = job();
    let mut checkpoint = Checkpoint::new(&job).unwrap();
    let maximum = vanity_pro::backend::MAX_BATCH;
    assert!(checkpoint.allocate(maximum + 1).is_err());
    assert_eq!(checkpoint.next, Offset::ZERO);
    let assigned = checkpoint.allocate(maximum).unwrap();
    checkpoint.validate(&job).unwrap();
    checkpoint.complete(&assigned, 2048).unwrap();
    let directory = tempfile::tempdir().unwrap();
    let path = directory.path().join("checkpoint.json");
    storage::save_checkpoint(&path, &checkpoint).unwrap();
    let mut restored = storage::load_checkpoint(&path, &job).unwrap();
    let unfinished = restored.pending[0].clone();
    assert_eq!(unfinished.start, Offset::from_u64(2048));
    restored
        .complete(&unfinished, unfinished.count().unwrap())
        .unwrap();
    restored.validate(&job).unwrap();
    assert_eq!(
        restored.completed_count().unwrap(),
        Offset::from_u64(maximum as u64)
    );
    let mut invalid = Checkpoint::new(&job).unwrap();
    invalid.next = Offset::from_u64(maximum as u64 + 1).into();
    invalid
        .pending
        .push(Interval::new(Offset::ZERO, maximum + 1).unwrap());
    assert!(invalid.validate(&job).is_err());
}

#[test]
fn scalar_frontier_never_wraps() {
    assert!(
        Interval {
            start: Offset::ZERO.into(),
            end: Offset::ZERO.into()
        }
        .count()
        .is_err()
    );
    assert!(
        Interval {
            start: ORDER.into(),
            end: Offset([0xff; 32]).into()
        }
        .count()
        .is_err()
    );
    assert!(ORDER.checked_add(1).is_err());
    assert!(Offset::parse(&"f".repeat(64)).is_err());
    assert!(Offset::parse("00").is_err());
    let mut cp = Checkpoint::new(&job()).unwrap();
    cp.next = Offset::parse("fffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364140")
        .unwrap()
        .into();
    assert_eq!(cp.allocate(4096).unwrap().count().unwrap(), 1);
    assert_eq!(cp.next, ORDER);
    assert!(cp.allocate(1).is_err());
}
#[test]
fn physical_gpu_selection_rejects_mixed_ambiguous_identities() {
    use vanity_pro::backend::opencl::{DeviceInfo, automatic, automatic_enabled};
    let info = DeviceInfo {
        index: 0,
        name: "same-model".into(),
        vendor: "vendor".into(),
        vendor_id: 0,
        compute_capability: None,
        warp_size: None,
        platform: "platform".into(),
        driver: "driver".into(),
        api: "OpenCL 1.2".into(),
        language: "OpenCL C 1.2".into(),
        memory_bytes: 1024,
        max_allocation_bytes: 1024,
        compute_units: 1,
        max_work_group: 1,
        integer_width: 1,
        extensions: "".into(),
        physical_id: Some("device-a".into()),
        suitable: true,
        self_test: "not run".into(),
    };
    let mut duplicate = info.clone();
    duplicate.index = 1;
    assert_eq!(
        automatic(&[info.clone(), duplicate.clone()]).unwrap(),
        vec![0]
    );
    duplicate.physical_id = Some("device-b".into());
    assert_eq!(
        automatic(&[info.clone(), duplicate.clone()]).unwrap(),
        vec![0, 1]
    );
    duplicate.physical_id = None;
    assert!(automatic(&[info.clone(), duplicate.clone()]).is_err());
    assert!(automatic(&[duplicate.clone(), info.clone()]).is_err());
    assert_eq!(
        automatic_enabled(&[duplicate.clone(), info.clone()], &[0]).unwrap(),
        vec![1]
    );
    assert_eq!(
        automatic_enabled(&[duplicate.clone(), info.clone()], &[1]).unwrap(),
        vec![0]
    );
    assert!(
        automatic_enabled(&[duplicate, info], &[0, 1])
            .unwrap()
            .is_empty()
    );
}
proptest! {
    #[test]
    fn offset_serialization_and_addition(a in any::<u64>(), b in any::<u32>()) {
        let start=Offset::from_u64(a);let end=start.checked_add(b as u64).unwrap();prop_assert_eq!(start.distance(end).unwrap(),b as u64);
        prop_assert_eq!(serde_json::from_str::<Offset>(&serde_json::to_string(&end).unwrap()).unwrap(),end);
    }
    #[test]
    fn checkpoint_float_roundtrip_preserves_integrity(seconds in 0.0f64..1.0e12) {
        let mut cp=Checkpoint::new(&job()).unwrap();cp.elapsed_seconds=seconds;
        let bytes=serde_json::to_vec(&cp).unwrap();let restored:Checkpoint=serde_json::from_slice(&bytes).unwrap();prop_assert_eq!(serde_json::to_vec(&restored).unwrap(),bytes);
    }
    #[test]
    fn parsers_never_panic(text in ".{0,200}") {
        let _=Pattern::new(&text,"");let _=Offset::parse(&text);let _=serde_json::from_str::<Job>(&text);let _=serde_json::from_str::<Checkpoint>(&text);let _=serde_json::from_str::<vanity_pro::model::Results>(&text);let _=serde_json::from_str::<vanity_pro::model::Candidate>(&text);let _=serde_json::from_str::<vanity_pro::backend::opencl::DeviceInfo>(&text);
    }
}
#[test]
fn secure_cpu_lifecycle_and_related_wallet_guard() {
    use std::sync::{Arc, atomic::AtomicBool};
    use vanity_pro::coordinator::{self, Config, Mode};
    let root = tempfile::tempdir().unwrap();
    let session = root.path().join("session");
    let seed_password = "correct seed password";
    let wallet_password = "independent wallet password";
    let job =
        vanity_pro::initialize(&session, Pattern::new("a", "").unwrap(), seed_password).unwrap();
    let config = Config {
        mode: Mode::Cpu,
        threads: 2,
        batch_size: 512,
        max_candidates: Some(8192),
        quiet: true,
        ..Config::default()
    };
    let progress = coordinator::search(
        &session.join("job.json"),
        &config,
        Arc::new(AtomicBool::new(false)),
    )
    .unwrap();
    assert!(progress.candidate.is_some());
    let output = root.path().join("wallet.json");
    let address = vanity_pro::finalize(&session, &output, seed_password, wallet_password).unwrap();
    assert!(address.to_lowercase().starts_with("0xa"));
    assert_eq!(
        vanity_pro::verify_wallet(&output, wallet_password, Some(&job.pattern)).unwrap(),
        address
    );
    assert!(vanity_pro::verify_wallet(&output, "wrong-password", None).is_err());
    assert!(vanity_pro::finalize(&session, &output, seed_password, wallet_password).is_err());
    assert!(coordinator::recover(&session).is_err());
    // A second valid match in completed coverage cannot finalize a related key.
    let mut cp = storage::load_checkpoint(&session.join("checkpoint.json"), &job).unwrap();
    let first = cp.candidate.clone().unwrap();
    let other = (0..512)
        .map(Offset::from_u64)
        .filter(|o| *o != first.offset && cp.completed.iter().any(|r| r.contains(*o)))
        .find_map(|offset| {
            let p = crypto::public_at(&job.point().unwrap(), offset).unwrap()?;
            let addr = crypto::address(&p);
            job.pattern
                .matches(&addr)
                .then(|| vanity_pro::model::Candidate {
                    transform: vanity_pro::transforms::Transform::Identity,
                    offset,
                    address: hex::encode(addr),
                })
        })
        .unwrap();
    cp.candidate = Some(other.clone());
    storage::save_checkpoint(&session.join("checkpoint.json"), &cp).unwrap();
    storage::write_json(
        &session.join("results.json"),
        &vanity_pro::model::Results::from_checkpoint(&job, &cp).unwrap(),
        true,
    )
    .unwrap();
    let second = root.path().join("related.json");
    assert!(vanity_pro::finalize(&session, &second, seed_password, wallet_password).is_err());
    assert!(!second.exists());
    let public = std::fs::read_to_string(session.join("checkpoint.json")).unwrap();
    assert!(!public.contains(seed_password));
    assert!(!public.contains("ciphertext"));
}
#[test]
fn cache_requires_protected_directory_and_same_owner_files() {
    let root = tempfile::tempdir().unwrap();
    let cache = root.path().join("private-cache");
    std::fs::create_dir(&cache).unwrap();
    assert!(storage::assert_private_directory(&cache).is_err());
    storage::private(&cache).unwrap();
    storage::assert_private_directory(&cache).unwrap();
    let path = cache.join("entry.json");
    storage::write_json(&path, &serde_json::json!({"value":1}), false).unwrap();
    let value: serde_json::Value = storage::read_private_json(&path).unwrap();
    assert_eq!(value["value"], 1);
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o666)).unwrap();
        assert!(storage::read_private_json::<serde_json::Value>(&path).is_err());
        std::fs::set_permissions(&cache, std::fs::Permissions::from_mode(0o777)).unwrap();
        assert!(storage::assert_private_directory(&cache).is_err());
    }
    #[cfg(windows)]
    {
        let result = std::process::Command::new("C:\\Windows\\System32\\icacls.exe")
            .arg(&path)
            .args(["/grant", "*S-1-1-0:F"])
            .output()
            .unwrap();
        assert!(result.status.success());
        assert!(storage::read_private_json::<serde_json::Value>(&path).is_err());
        storage::private(&path).unwrap();
        storage::read_private_json::<serde_json::Value>(&path).unwrap();
    }
}
#[test]
fn private_cache_cannot_follow_symlink_files() {
    #[cfg(unix)]
    {
        let root = tempfile::tempdir().unwrap();
        storage::private(root.path()).unwrap();
        let path = root.path().join("target.json");
        storage::write_json(&path, &serde_json::json!({}), false).unwrap();
        let link = root.path().join("link.json");
        std::os::unix::fs::symlink(&path, &link).unwrap();
        assert!(storage::read_private_json::<serde_json::Value>(&link).is_err());
    }
}
#[test]
fn exact_counts_at_high_offsets_and_exclusive_session_lock() {
    let high =
        Offset::parse("fffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364000").unwrap();
    let cp = Checkpoint {
        completed: vec![Interval {
            start: high.into(),
            end: high.checked_add(100).unwrap().into(),
        }],
        ..Checkpoint::new(&job()).unwrap()
    };
    assert_eq!(cp.trials(), 100.0);
    assert_eq!(
        ORDER.decimal(),
        "115792089237316195423570985008687907852837564279074904382605163141518161494337"
    );
    let root = tempfile::tempdir().unwrap();
    let guard = storage::lock_session(root.path()).unwrap();
    assert!(storage::lock_session(root.path()).is_err());
    drop(guard);
    storage::lock_session(root.path()).unwrap();
}
#[test]
#[ignore = "generates throwaway encrypted integration fixtures for independent external verification"]
fn generate_external_fixture() {
    use std::sync::{Arc, atomic::AtomicBool};
    use vanity_pro::coordinator::{self, Config, Mode};
    let root = std::path::PathBuf::from(
        std::env::var_os("VANITY_FIXTURE_DIR").expect("VANITY_FIXTURE_DIR required"),
    );
    std::fs::create_dir(&root).unwrap();
    let mode = match std::env::var("VANITY_FIXTURE_BACKEND").as_deref() {
        Ok("opencl") => Mode::Opencl,
        Ok("cpu") | Err(_) => Mode::Cpu,
        other => panic!("unsupported fixture backend: {other:?}"),
    };
    let session = root.join("session");
    let gpu = mode == Mode::Opencl;
    vanity_pro::initialize(
        &session,
        Pattern::new(if gpu { "0000" } else { "ab" }, "").unwrap(),
        "throwaway seed password",
    )
    .unwrap();
    let config = Config {
        mode,
        threads: 2,
        batch_size: if gpu { 1_048_576 } else { 4096 },
        max_candidates: Some(if gpu { 16_777_216 } else { 65536 }),
        quiet: true,
        ..Config::default()
    };
    let progress = coordinator::search(
        &session.join("job.json"),
        &config,
        Arc::new(AtomicBool::new(false)),
    )
    .unwrap();
    assert!(progress.candidate.is_some());
    if gpu {
        assert!(
            progress
                .workers
                .iter()
                .any(|w| w.name.starts_with("opencl:")
                    && w.candidates > 0
                    && w.diagnostics["tuning"]["curve"] == "recurrence")
        );
    }
    std::fs::write(
        root.join("search-progress.json"),
        serde_json::to_vec_pretty(&progress).unwrap(),
    )
    .unwrap();
    vanity_pro::finalize(
        &session,
        &root.join("wallet.json"),
        "throwaway seed password",
        "throwaway wallet password",
    )
    .unwrap();
}
#[test]
#[ignore = "requires a working OpenCL GPU; run explicitly on hardware"]
fn hardware_equivalence_baseline_and_optimized() {
    use vanity_pro::backend::{
        Compute,
        opencl::{self, Opencl},
    };
    let devices = opencl::discover().unwrap();
    assert!(!devices.is_empty());
    for device in devices.into_iter().filter(|d| d.suitable) {
        for batched in [false, true] {
            let mut worker = Opencl::new(device.index, batched, None).unwrap();
            assert!(
                worker
                    .run(
                        &job(),
                        &Interval::new(Offset::ZERO, 1).unwrap(),
                        &std::sync::atomic::AtomicBool::new(false)
                    )
                    .is_err()
            );
            worker.self_test().unwrap();
        }
    }
}
