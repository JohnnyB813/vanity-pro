//! Synthetic Warthog mainnet address, custody and device qualification.
use serde::Deserialize;
use std::sync::{Arc, atomic::AtomicBool};
use vanity_pro::{
    backend::{
        Compute,
        opencl::{Curve, Opencl, Tuning},
    },
    chains::{self, AddressType, Chain, Profile},
    coordinator::{self, Config, Mode},
    crypto::{self, Offset, Pattern},
    model::{Interval, JOB_SCHEMA, Job},
    storage,
};

#[derive(Deserialize)]
struct Vector {
    public_key: String,
    address: String,
}
fn profile() -> Profile {
    Profile::new(Chain::Warthog, None).unwrap()
}
fn vectors() -> Vec<Vector> {
    #[derive(Deserialize)]
    struct Fixture {
        vectors: Vec<Vector>,
    }
    serde_json::from_str::<Fixture>(include_str!("fixtures/warthog.json"))
        .unwrap()
        .vectors
}

#[test]
fn warthog_reference_vectors_and_all_pattern_boundaries() {
    let p = profile();
    assert_eq!(p.address_type, AddressType::Account);
    assert!(!p.is_evm());
    assert!(!p.info().case_sensitive);
    assert!(p.info().cpu && p.info().opencl);
    assert_eq!(chains::registry().len(), 21);
    assert_eq!(Chain::ALL.len(), 18);
    assert!(Profile::new(Chain::Warthog, Some(AddressType::Eoa)).is_err());
    for v in vectors() {
        let point = secp256k1::PublicKey::from_slice(&hex::decode(&v.public_key).unwrap()).unwrap();
        let payload = p.payload(&point).unwrap();
        assert_eq!(payload.len(), 20);
        assert_eq!(p.address(&point).unwrap(), v.address);
        assert_eq!(v.address.len(), 48);
        for n in 1..=48 {
            let prefix = Pattern::for_profile(p, &v.address[..n].to_ascii_uppercase(), "").unwrap();
            let c = prefix.compiled().unwrap();
            assert!(c.accepts_payload(&payload));
            assert!(c.prefix_exact);
            assert_eq!(c.probability, Some(16f64.powi(-(n.min(40) as i32))));
            let suffix =
                Pattern::for_profile(p, "", &v.address[48 - n..].to_ascii_uppercase()).unwrap();
            assert!(suffix.compiled().unwrap().accepts_payload(&payload));
        }
        for split in 0..=48 {
            let c = Pattern::for_profile(p, &v.address[..split], &v.address[split..])
                .unwrap()
                .compiled()
                .unwrap();
            assert_eq!(c.probability, Some(2f64.powi(-160)));
            assert!(c.accepts_payload(&payload));
        }
        for index in 0..48 {
            let mut bad = v.address.as_bytes().to_vec();
            bad[index] = if bad[index] == b'0' { b'1' } else { b'0' };
            let bad = String::from_utf8(bad).unwrap();
            assert!(Pattern::for_profile(p, &bad, "").is_err());
            assert!(Pattern::for_profile(p, "", &bad).is_err());
        }
    }
    assert_eq!(
        p.encode(&[0; 20]).unwrap(),
        "0000000000000000000000000000000000000000de47c9b2"
    );
    for bad in ["", "0x123", "WART", "g", "Ã©", &"a".repeat(49)] {
        assert!(Pattern::for_profile(p, bad, "").is_err());
    }
    assert!(Pattern::for_profile(p, &"a".repeat(40), &"b".repeat(9)).is_err());
    let suffix = Pattern::for_profile(p, "", "0")
        .unwrap()
        .estimate()
        .unwrap();
    assert!(!suffix.exact_model && suffix.samples > 0 && suffix.probability.is_some());
    let rare = Pattern::for_profile(p, "", "00000000")
        .unwrap()
        .estimate()
        .unwrap();
    assert!(!rare.exact_model && rare.probability.is_none());
}

#[test]
fn warthog_cpu_recovery_verified_wallet_and_native_json() {
    let temp = tempfile::tempdir().unwrap();
    let session = temp.path().join("session");
    let p = profile();
    let pattern = Pattern::for_profile(p, "ABC", "").unwrap();
    let seed_password = "synthetic-warthog-session";
    let wallet_password = "synthetic-warthog-wallet";
    vanity_pro::initialize(&session, pattern.clone(), seed_password).unwrap();
    let cancel = Arc::new(AtomicBool::new(false));
    let mut config = Config {
        mode: Mode::Cpu,
        threads: 2,
        batch_size: 256,
        max_candidates: Some(1),
        quiet: true,
        profile: Some(p),
        ..Config::default()
    };
    coordinator::search(&session.join("job.json"), &config, cancel.clone()).unwrap();
    coordinator::recover(&session).unwrap();
    config.max_candidates = Some(200_000);
    let progress = coordinator::search(
        &session.join("job.json"),
        &config,
        Arc::new(AtomicBool::new(false)),
    )
    .unwrap();
    let candidate = progress.candidate.unwrap();
    assert!(candidate.address.starts_with("abc"));
    let wallet = temp.path().join("encrypted.json");
    assert!(vanity_pro::finalize(&session, &wallet, "incorrect", wallet_password).is_err());
    assert!(!wallet.exists());
    let address = vanity_pro::finalize(&session, &wallet, seed_password, wallet_password).unwrap();
    assert_eq!(address, candidate.address);
    assert_eq!(
        vanity_pro::verify_wallet(&wallet, wallet_password, Some(&pattern)).unwrap(),
        address
    );
    assert!(vanity_pro::verify_wallet(&wallet, "incorrect", None).is_err());
    let native = temp.path().join("wallet.json");
    assert!(vanity_pro::export_native(&wallet, "incorrect", &native).is_err());
    assert!(!native.exists());
    assert_eq!(
        vanity_pro::export_native(&wallet, wallet_password, &native).unwrap(),
        address
    );
    let data: serde_json::Value = storage::read_json(&native).unwrap();
    assert_eq!(data.as_object().unwrap().len(), 3);
    assert_eq!(data["address"], address);
    let private = data["privateKey"].as_str().unwrap();
    assert_eq!(private.len(), 64);
    assert_eq!(data["publicKey"].as_str().unwrap().len(), 66);
    let secret =
        secp256k1::SecretKey::from_byte_array(hex::decode(private).unwrap().try_into().unwrap())
            .unwrap();
    let public = secp256k1::PublicKey::from_secret_key(&secp256k1::Secp256k1::new(), &secret);
    assert_eq!(hex::encode(public.serialize()), data["publicKey"]);
    assert_eq!(p.address(&public).unwrap(), address);
    let dapp = temp.path().join("wart-dapp.db");
    assert!(vanity_pro::export_native(&wallet, "incorrect", &dapp).is_err());
    assert!(!dapp.exists());
    assert_eq!(
        vanity_pro::export_native(&wallet, wallet_password, &dapp).unwrap(),
        address
    );
    let database = std::fs::read(&dapp).unwrap();
    assert_eq!(&database[..16], b"SQLite format 3\0");
    assert!(
        database
            .windows(address.len())
            .any(|window| window == address.as_bytes())
    );
    assert!(
        !database
            .windows(private.len())
            .any(|window| window == private.as_bytes())
    );
    assert!(vanity_pro::export_native(&wallet, wallet_password, &dapp).is_err());
    assert!(vanity_pro::export_native(&wallet, wallet_password, &native).is_err());
    let mut changed: serde_json::Value = storage::read_json(&wallet).unwrap();
    changed["metadata"]["profile"]["chain"] = serde_json::json!("cosmos");
    let tampered = temp.path().join("tampered.json");
    storage::write_json(&tampered, &changed, false).unwrap();
    assert!(vanity_pro::verify_wallet(&tampered, wallet_password, None).is_err());
}

#[test]
fn warthog_automatic_cpu_fallback() {
    let config = Config {
        profile: Some(profile()),
        exclude_devices: (0..vanity_pro::backend::opencl::discover()
            .unwrap_or_default()
            .len())
            .collect(),
        threads: 2,
        quiet: true,
        ..Config::default()
    };
    let workers = coordinator::select(&config).unwrap();
    assert_eq!(workers.len(), 2);
    assert!(workers.iter().all(|w| w.name().starts_with("cpu:")));
    assert!(
        coordinator::select(&Config {
            mode: Mode::Opencl,
            ..config
        })
        .is_err()
    );
}

#[test]
#[ignore = "requires physical OpenCL GPU; Warthog curves, widths, matching and cancellation"]
fn warthog_gpu_curves_widths_matching_and_cancel() {
    let p = profile();
    let address = p.address(&crypto::generator()).unwrap();
    let mut configs = vec![(Curve::Jacobian, 16), (Curve::Affine, 16)];
    configs.extend([16, 32, 64, 128, 255, 256, 512, 1024].map(|w| (Curve::Recurrence, w)));
    for (curve, width) in configs {
        println!("Warthog GPU: {curve:?}, width {width}");
        let tuning = Tuning {
            curve,
            inversion_width: width,
            fast_field: true,
            interleaved_inverse: curve == Curve::Recurrence,
            max_lanes: 256,
            ..Tuning::default()
        };
        let mut gpu = Opencl::with_profile(0, true, None, tuning, p).unwrap();
        gpu.self_test().unwrap();
        for (prefix, suffix) in [
            (&address[..1], ""),
            (&address, ""),
            ("", &address[40..]),
            ("", &address[39..]),
            ("", &address),
            (&address[..39], &address[39..]),
        ] {
            let job = Job {
                strategy: vanity_pro::model::SearchStrategy::Linear,
                schema: JOB_SCHEMA,
                session_id: uuid::Uuid::nil(),
                public_key: crypto::GENERATOR.into(),
                pattern: Pattern::for_profile(p, prefix, suffix).unwrap(),
            };
            let cancelled = gpu
                .run(
                    &job,
                    &Interval::new(Offset::ZERO, 65).unwrap(),
                    &AtomicBool::new(true),
                )
                .unwrap();
            assert_eq!(cancelled.completed, 0);
            let found = gpu
                .run(
                    &job,
                    &Interval::new(Offset::ZERO, 65).unwrap(),
                    &AtomicBool::new(false),
                )
                .unwrap();
            assert_eq!(found.candidate.unwrap().address, address);
        }
    }
}

#[test]
#[ignore = "requires physical OpenCL GPU; portable arithmetic and actual wallet finalization"]
fn warthog_gpu_portable_and_verified_finalization() {
    let p = profile();
    for curve in [Curve::Jacobian, Curve::Recurrence] {
        let tuning = Tuning {
            curve,
            max_lanes: 256,
            ..Tuning::default()
        };
        let mut gpu = Opencl::with_profile(0, true, None, tuning, p).unwrap();
        gpu.self_test().unwrap();
    }
    let temp = tempfile::tempdir().unwrap();
    let session = temp.path().join("session");
    let pattern = Pattern::for_profile(p, "A", "").unwrap();
    vanity_pro::initialize(&session, pattern.clone(), "synthetic-gpu-seed").unwrap();
    let config = Config {
        mode: Mode::Opencl,
        profile: Some(p),
        devices: vec![0],
        batch_size: 4096,
        max_candidates: Some(65536),
        automatic_gpu: false,
        gpu_tuning: Tuning {
            curve: Curve::Recurrence,
            fast_field: true,
            inversion_width: 255,
            interleaved_inverse: true,
            max_lanes: 4096,
            ..Tuning::default()
        },
        quiet: true,
        ..Config::default()
    };
    let progress = coordinator::search(
        &session.join("job.json"),
        &config,
        Arc::new(AtomicBool::new(false)),
    )
    .unwrap();
    let candidate = progress.candidate.unwrap();
    let wallet = temp.path().join("encrypted.json");
    let address = vanity_pro::finalize(
        &session,
        &wallet,
        "synthetic-gpu-seed",
        "synthetic-gpu-wallet",
    )
    .unwrap();
    assert_eq!(candidate.address, address);
    assert!(address.starts_with('a'));
    assert_eq!(
        vanity_pro::verify_wallet(&wallet, "synthetic-gpu-wallet", Some(&pattern)).unwrap(),
        address
    );
    let native = temp.path().join("native.json");
    assert_eq!(
        vanity_pro::export_native(&wallet, "synthetic-gpu-wallet", &native).unwrap(),
        address
    );
}

#[test]
#[ignore = "sequential public performance qualification; run after all builds and tests finish"]
fn warthog_benchmark_prefix_and_checksum() {
    use std::time::Instant;
    for mode in [Mode::Cpu, Mode::Opencl] {
        for (prefix, suffix) in [
            ("0".repeat(40), String::new()),
            (String::new(), "0".repeat(8)),
        ] {
            let config = Config {
                mode,
                profile: Some(profile()),
                threads: vanity_pro::backend::cpu_info().logical_processors,
                devices: if mode == Mode::Opencl {
                    vec![0]
                } else {
                    vec![]
                },
                automatic_gpu: false,
                gpu_tuning: Tuning {
                    curve: Curve::Recurrence,
                    inversion_width: 255,
                    fast_field: true,
                    interleaved_inverse: true,
                    max_lanes: 4_194_304,
                    work_group_size: 64,
                    poll_microseconds: 0,
                    ..Tuning::default()
                },
                quiet: true,
                ..Config::default()
            };
            let workers = coordinator::select(&config).unwrap();
            let barrier = Arc::new(std::sync::Barrier::new(workers.len()));
            let job = Job {
                strategy: vanity_pro::model::SearchStrategy::Linear,
                schema: JOB_SCHEMA,
                session_id: uuid::Uuid::nil(),
                public_key: crypto::GENERATOR.into(),
                pattern: Pattern::for_profile(profile(), &prefix, &suffix).unwrap(),
            };
            let mut handles = vec![];
            for (index, mut worker) in workers.into_iter().enumerate() {
                let barrier = barrier.clone();
                let job = job.clone();
                handles.push(std::thread::spawn(move || {
                    let mut offset = Offset::from_u64(1 + index as u64 * 1_000_000_000_000);
                    let cancel = AtomicBool::new(false);
                    let batch = if mode == Mode::Cpu { 32768 } else { 4_194_304 };
                    let mut rows = vec![];
                    for phase in 0..4 {
                        if phase == 1 { barrier.wait(); }
                        let started = Instant::now(); let mut candidates = 0u64;
                        while started.elapsed().as_secs_f64() < if phase == 0 { 1.0 } else { 3.0 } {
                            let result = worker.run(&job, &Interval::new(offset, batch).unwrap(), &cancel).unwrap();
                            assert_eq!(result.completed, batch);
                            candidates += result.completed as u64;
                            offset = offset.checked_add(result.completed as u64).unwrap();
                        }
                        let seconds = started.elapsed().as_secs_f64();
                        if phase > 0 { rows.push(serde_json::json!({"candidates": candidates, "seconds": seconds, "per_second": candidates as f64 / seconds})); }
                    }
                    serde_json::json!({"device":worker.name(),"runs": rows})
                }));
            }
            let measurements: Vec<_> = handles.into_iter().map(|h| h.join().unwrap()).collect();
            println!(
                "WARTHOG_BENCHMARK {}",
                serde_json::json!({"profile":profile(),"backend":mode,"pattern":job.pattern,"warmup_seconds":1,"measurement_seconds":3,"runs":3,"measurements":measurements})
            );
        }
    }
}
