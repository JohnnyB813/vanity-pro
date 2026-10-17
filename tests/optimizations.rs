use std::sync::atomic::AtomicBool;
use vanity_pro::{
    backend::{
        Compute,
        cpu::{BatchedCpu, Cpu},
    },
    chains::{Chain, Profile},
    crypto::{ORDER, Offset, Pattern, generator, public_at},
    model::{Candidate, Checkpoint, Interval, Job, SearchStrategy},
    transforms::Transform,
    work::WorkIndex,
};
fn job(profile: Profile, strategy: SearchStrategy, offset: u64, branch: u8) -> Job {
    let t = Transform::from_branch(branch).unwrap();
    let p = t
        .public(
            &public_at(&generator(), Offset::from_u64(offset))
                .unwrap()
                .unwrap(),
        )
        .unwrap();
    Job {
        schema: 3,
        strategy,
        session_id: uuid::Uuid::nil(),
        public_key: hex::encode(generator().serialize()),
        pattern: Pattern::for_profile(profile, &profile.address(&p).unwrap(), "").unwrap(),
    }
}
#[test]
fn logical_cursors_cover_partial_families_and_wide_bounds() {
    let j = job(Profile::default(), SearchStrategy::EndomorphismV1, 0, 0);
    let limit = WorkIndex::from(ORDER).times(6).unwrap();
    assert!(limit > ORDER);
    for branch in 0..6 {
        let index = WorkIndex::from(ORDER).checked_add(branch).unwrap();
        let (offset, t) = j.position(index).unwrap();
        let c = Candidate {
            offset,
            transform: t,
            address: String::new(),
        };
        assert_eq!(c.work_index(&j).unwrap(), index);
    }
    assert!(j.position(limit).is_err());
    for index in [WorkIndex::ZERO, WorkIndex::from(ORDER), limit] {
        let encoded = serde_json::to_string(&index).unwrap();
        assert_eq!(index, serde_json::from_str::<WorkIndex>(&encoded).unwrap());
    }
    assert!(serde_json::from_str::<WorkIndex>(&format!("\"00{}\"", "0".repeat(64))).is_err());
}
#[test]
fn cpu_engines_agree_on_all_eligible_profiles_and_transformations() {
    for info in vanity_pro::chains::registry() {
        let p = info.profile;
        if p.key_family() != vanity_pro::chains::KeyFamily::Secp256k1 {
            continue;
        }
        let width = if p.address_type == vanity_pro::chains::AddressType::P2tr {
            3
        } else {
            6
        };
        for branch in 0..width {
            let j = job(p, SearchStrategy::EndomorphismV1, 3, branch);
            let start = WorkIndex::from_u64(7);
            let range = Interval::new(start, 37).unwrap();
            let cancel = AtomicBool::new(false);
            let a = Cpu { index: 0 }.run(&j, &range, &cancel).unwrap();
            let b = BatchedCpu::new(0, true).run(&j, &range, &cancel).unwrap();
            assert_eq!(a.candidate, b.candidate, "{} branch {branch}", info.name);
            let c = b.candidate.unwrap();
            assert_eq!(c.offset, Offset::from_u64(3));
            assert_eq!(c.transform.branch(), branch);
            c.verify(&j).unwrap();
            let mut tampered = c.clone();
            tampered.transform = Transform::from_branch((branch + 1) % width).unwrap();
            assert!(tampered.verify(&j).is_err());
        }
    }
}
#[test]
fn legacy_job_fingerprint_serialization_and_recovery_are_unchanged() {
    let raw = format!(
        "{{\"schema\":1,\"session_id\":\"00000000-0000-0000-0000-000000000000\",\"public_key\":\"{}\",\"pattern\":{{\"prefix\":\"0\",\"suffix\":\"\"}}}}",
        hex::encode(generator().serialize())
    );
    let j: Job = serde_json::from_str(&raw).unwrap();
    assert_eq!(j.strategy, SearchStrategy::Linear);
    assert_eq!(serde_json::to_string(&j).unwrap(), raw);
    let mut cp = Checkpoint::new(&j).unwrap();
    let range = cp.allocate(11).unwrap();
    cp.complete(&range, 11).unwrap();
    cp.validate(&j).unwrap();
    let encoded = serde_json::to_string(&cp).unwrap();
    assert!(!encoded.contains("evaluated"));
    assert!(!encoded.contains("limit"));
    assert!(!encoded.contains("strategy"));
    let decoded: Checkpoint = serde_json::from_str(&encoded).unwrap();
    decoded.validate(&j).unwrap();
}
#[test]
fn candidate_budgets_exclude_infinity_and_preserve_partial_family_cursors() {
    let mut j = job(
        Profile::new(Chain::Warthog, None).unwrap(),
        SearchStrategy::EndomorphismV1,
        2,
        1,
    );
    j.public_key = hex::encode(
        generator()
            .negate(&secp256k1::Secp256k1::verification_only())
            .serialize(),
    );
    let range = Interval::new(Offset::ZERO, 17).unwrap();
    let r = BatchedCpu::new(0, true)
        .run(&j, &range, &AtomicBool::new(false))
        .unwrap();
    assert_eq!(r.completed, 17);
    assert_eq!(r.evaluated, 11);
    let mut cp = Checkpoint::new(&j).unwrap();
    let allocated = cp.allocate(17).unwrap();
    cp.complete_evaluated(&allocated, r.completed, r.evaluated)
        .unwrap();
    cp.validate(&j).unwrap();
    assert_eq!(cp.evaluated_count().unwrap().decimal(), "11");
    assert_eq!(cp.completed_count().unwrap().decimal(), "17");
}

#[test]
fn transformed_checkpoint_keeps_exact_counts_above_u64() {
    let j = job(Profile::default(), SearchStrategy::EndomorphismV1, 0, 0);
    let high = WorkIndex::from(
        Offset::parse("0000000000000000000000000000000000000000000000010000000000000011").unwrap(),
    );
    let mut cp = Checkpoint::new(&j).unwrap();
    cp.next = high;
    cp.completed = vec![Interval {
        start: WorkIndex::ZERO,
        end: high,
    }];
    cp.evaluated = Some(high);
    cp.validate(&j).unwrap();
    assert_eq!(
        cp.evaluated_count().unwrap().decimal(),
        "18446744073709551633"
    );
    let encoded = serde_json::to_vec(&cp).unwrap();
    let decoded: Checkpoint = serde_json::from_slice(&encoded).unwrap();
    decoded.validate(&j).unwrap();
    assert_eq!(decoded.evaluated_count().unwrap(), high);
}

#[test]
#[ignore = "requires physical OpenCL hardware; all profiles, dense families, wide logical tails"]
fn optimized_gpu_profiles_dense_families_and_boundaries() {
    use vanity_pro::backend::opencl::{Curve, Opencl, Tuning};
    for info in vanity_pro::chains::registry() {
        if !info.opencl {
            continue;
        }
        println!("Optimized GPU profile: {}", info.name);
        let tuning = Tuning {
            curve: Curve::Recurrence,
            fast_field: true,
            fixed_hash: true,
            tuned_keccak: true,
            interleaved_inverse: true,
            inversion_width: 64,
            max_lanes: 256,
            ..Tuning::default()
        };
        let mut gpu = Opencl::with_profile(0, true, None, tuning, info.profile).unwrap();
        gpu.self_test().unwrap();
        let address = info.profile.address(&generator()).unwrap();
        let prefix = if info.profile.is_evm() {
            &address[2..3]
        } else if info.fixed_prefix.is_empty() {
            &address[..1]
        } else {
            info.fixed_prefix
        };
        for suffix in ["", &address[address.len() - 1..]] {
            let mut j = job(info.profile, SearchStrategy::EndomorphismV1, 0, 0);
            j.pattern = Pattern::for_profile(info.profile, prefix, suffix).unwrap();
            let limit = j.work_limit();
            let near_end = WorkIndex::from_u64(29).difference(limit).unwrap();
            for start in [WorkIndex::from_u64(1), WorkIndex::from_u64(4097), near_end] {
                let range = Interval::new(start, 29).unwrap();
                let cancel = AtomicBool::new(false);
                let expected = Cpu { index: 0 }.run(&j, &range, &cancel).unwrap();
                let actual = gpu.run(&j, &range, &cancel).unwrap();
                assert_eq!(
                    actual.candidate, expected.candidate,
                    "{} start {:?}",
                    info.name, start
                );
                assert_eq!(actual.completed, expected.completed);
                assert_eq!(actual.evaluated, expected.evaluated);
            }
        }
    }
}
#[test]
#[ignore = "requires physical OpenCL hardware; fixed Hash160 across every inversion width and curve"]
fn optimized_gpu_fixed_hash_widths_and_curves() {
    use vanity_pro::backend::opencl::{Curve, Opencl, Tuning};
    let p = Profile::new(Chain::Warthog, None).unwrap();
    for curve in [Curve::Jacobian, Curve::Affine, Curve::Recurrence] {
        for width in [16, 32, 64, 128, 255, 256, 512, 1024] {
            println!("Fixed Hash160 {:?} width {}", curve, width);
            let tuning = Tuning {
                curve,
                inversion_width: width,
                fast_field: true,
                fixed_hash: true,
                interleaved_inverse: true,
                max_lanes: 128,
                ..Tuning::default()
            };
            let mut gpu = Opencl::with_profile(0, true, None, tuning, p).unwrap();
            gpu.self_test().unwrap();
            let j = job(p, SearchStrategy::EndomorphismV1, 2, 4);
            let range = Interval::new(Offset::from_u64(1), 65).unwrap();
            let cancel = AtomicBool::new(false);
            let expected = Cpu { index: 0 }.run(&j, &range, &cancel).unwrap();
            let actual = gpu.run(&j, &range, &cancel).unwrap();
            assert_eq!(actual.candidate, expected.candidate);
            assert_eq!(actual.evaluated, expected.evaluated);
        }
    }
}

#[test]
fn evm_aliases_share_the_exact_search_kernel_and_constraints() {
    use vanity_pro::backend::opencl::{Curve, Tuning, chain_gpu};
    let base = Profile::default();
    for suffix in ["", "beef"] {
        let expected = Pattern::for_profile(base, "0000000000000000", suffix).unwrap();
        let compiled = expected.compiled().unwrap();
        for info in vanity_pro::chains::registry()
            .into_iter()
            .filter(|i| i.profile.is_evm())
        {
            let pattern = Pattern::for_profile(info.profile, "0000000000000000", suffix).unwrap();
            let other = pattern.compiled().unwrap();
            assert_eq!(compiled.mask, other.mask);
            assert_eq!(compiled.value, other.value);
            assert_eq!(compiled.ranges, other.ranges);
            assert_eq!(
                chain_gpu::wire(&expected).unwrap(),
                chain_gpu::wire(&pattern).unwrap()
            );
            for curve in [Curve::Jacobian, Curve::Affine, Curve::Recurrence] {
                let tuning = Tuning {
                    curve,
                    fast_field: true,
                    tuned_keccak: true,
                    address_keccak: true,
                    fixed_hash: true,
                    ..Tuning::default()
                };
                assert_eq!(
                    chain_gpu::source(&tuning, base).unwrap(),
                    chain_gpu::source(&tuning, info.profile).unwrap()
                );
            }
        }
    }
}

#[test]
#[ignore = "requires physical GPU; records live cancellation latency to an explicit evidence path"]
fn live_engine_cancellation_latency() {
    use std::{
        sync::{Arc, atomic::Ordering},
        time::{Duration, Instant},
    };
    use vanity_pro::backend::opencl::{Opencl, Tuning};
    let output = std::env::var_os("VANITY_CANCELLATION_REPORT")
        .expect("set an isolated public evidence path");
    let mut reports = vec![];
    for (name, p, gpu, reference) in [
        (
            "warthog-cpu-batched",
            Profile::new(Chain::Warthog, None).unwrap(),
            false,
            false,
        ),
        (
            "warthog-cpu-reference",
            Profile::new(Chain::Warthog, None).unwrap(),
            false,
            true,
        ),
        (
            "taproot-cpu-batched",
            Profile::new(Chain::Bitcoin, Some(vanity_pro::chains::AddressType::P2tr)).unwrap(),
            false,
            false,
        ),
        (
            "warthog-opencl",
            Profile::new(Chain::Warthog, None).unwrap(),
            true,
            false,
        ),
        (
            "taproot-opencl",
            Profile::new(Chain::Bitcoin, Some(vanity_pro::chains::AddressType::P2tr)).unwrap(),
            true,
            false,
        ),
    ] {
        let mut worker: Box<dyn Compute> = if gpu {
            let info = vanity_pro::backend::opencl::discover().unwrap().remove(0);
            Box::new(
                Opencl::with_profile(
                    0,
                    true,
                    None,
                    Tuning {
                        fixed_hash: true,
                        ..vanity_pro::backend::autotune::preset(&info)
                    },
                    p,
                )
                .unwrap(),
            )
        } else if reference {
            Box::new(Cpu { index: 0 })
        } else {
            Box::new(BatchedCpu::new(0, true))
        };
        worker.self_test().unwrap();
        let mut job = job(p, SearchStrategy::EndomorphismV1, 0, 0);
        job.public_key = hex::encode(
            public_at(&generator(), Offset::from_u64(12345))
                .unwrap()
                .unwrap()
                .serialize(),
        );
        let requested = if p.address_type == vanity_pro::chains::AddressType::P2tr {
            4096
        } else if gpu {
            4_194_304
        } else {
            65536
        };
        let batch = vanity_pro::backend::aligned_batch(&job, requested, gpu);
        let (ready, started) = std::sync::mpsc::channel();
        let cancel = Arc::new(AtomicBool::new(false));
        let c = cancel.clone();
        let thread = std::thread::spawn(move || {
            let mut offset = WorkIndex::ZERO;
            let mut count = 0u64;
            // Warm the real dispatch before starting the cancellation interval.
            let warm = worker
                .run(&job, &Interval::new(offset, batch).unwrap(), &c)
                .unwrap();
            offset = offset.checked_add(u64::from(warm.completed)).unwrap();
            ready.send(()).unwrap();
            while !c.load(Ordering::Relaxed) {
                let result = worker
                    .run(&job, &Interval::new(offset, batch).unwrap(), &c)
                    .unwrap();
                offset = offset.checked_add(u64::from(result.completed)).unwrap();
                count += u64::from(result.evaluated);
            }
            (count, worker.diagnostics())
        });
        started
            .recv_timeout(Duration::from_secs(30))
            .expect("dispatch warmup failed");
        std::thread::sleep(Duration::from_millis(200));
        let stopped = Instant::now();
        cancel.store(true, Ordering::Relaxed);
        let (count, diagnostics) = thread.join().unwrap();
        let latency = stopped.elapsed().as_secs_f64();
        assert!(latency < 2.0, "{name}: cancellation exceeded 2 seconds");
        reports.push(serde_json::json!({"engine":name,"latency_seconds":latency,"evaluated_candidates":count,"diagnostics":diagnostics}));
    }
    let cancel = Arc::new(AtomicBool::new(false));
    let c = cancel.clone();
    let thread = std::thread::spawn(move || {
        vanity_pro::coordinator::benchmark(
            &vanity_pro::coordinator::Config {
                mode: vanity_pro::coordinator::Mode::Cpu,
                threads: 16,
                profile: Some(Profile::new(Chain::Solana, None).unwrap()),
                quiet: true,
                ..Default::default()
            },
            60.0,
            0.0,
            1,
            c,
        )
        .unwrap()
    });
    std::thread::sleep(Duration::from_millis(200));
    let stopped = Instant::now();
    cancel.store(true, Ordering::Relaxed);
    thread.join().unwrap();
    let latency = stopped.elapsed().as_secs_f64();
    assert!(latency < 2.0);
    reports.push(serde_json::json!({"engine":"ed25519-cpu-16-workers","latency_seconds":latency}));
    std::fs::write(output, serde_json::to_vec_pretty(&reports).unwrap()).unwrap();
}

#[test]
fn interrupted_legacy_jobs_resume_through_both_cpu_engines() {
    use std::sync::Arc;
    use vanity_pro::{
        backend::CpuEngine,
        coordinator::{self, Config, Mode},
        storage,
    };
    for (schema, profile) in [
        (1, Profile::default()),
        (2, Profile::new(Chain::Warthog, None).unwrap()),
    ] {
        for engine in [CpuEngine::Reference, CpuEngine::Batched] {
            let root = tempfile::tempdir().unwrap();
            let session = root.path().join("legacy");
            storage::create_directory(&session, false).unwrap();
            storage::private(&session).unwrap();
            let target = public_at(&generator(), Offset::from_u64(17))
                .unwrap()
                .unwrap();
            let job = Job {
                schema,
                strategy: SearchStrategy::Linear,
                session_id: uuid::Uuid::nil(),
                public_key: hex::encode(generator().serialize()),
                pattern: Pattern::for_profile(profile, &profile.address(&target).unwrap(), "")
                    .unwrap(),
            };
            let mut checkpoint = Checkpoint::new(&job).unwrap();
            let interrupted = checkpoint.allocate(16).unwrap();
            checkpoint.complete(&interrupted, 3).unwrap();
            storage::write_json(&session.join("job.json"), &job, false).unwrap();
            let original = storage::read_bytes(&session.join("job.json")).unwrap();
            storage::save_checkpoint(&session.join("checkpoint.json"), &checkpoint).unwrap();
            let result = coordinator::search(
                &session.join("job.json"),
                &Config {
                    mode: Mode::Cpu,
                    threads: 3,
                    batch_size: 7,
                    max_candidates: Some(128),
                    cpu_engine: engine,
                    quiet: true,
                    ..Default::default()
                },
                Arc::new(AtomicBool::new(false)),
            )
            .unwrap();
            let candidate = result.candidate.unwrap();
            assert_eq!(candidate.offset, Offset::from_u64(17));
            assert_eq!(candidate.transform, Transform::Identity);
            assert_eq!(
                storage::read_bytes(&session.join("job.json")).unwrap(),
                original
            );
            let saved = storage::load_checkpoint(&session.join("checkpoint.json"), &job).unwrap();
            assert_eq!(saved.schema, 1);
            assert!(saved.evaluated.is_none() && saved.limit.is_none());
            let result: vanity_pro::model::Results =
                storage::read_json(&session.join("results.json")).unwrap();
            assert_eq!(result.schema, 1);
            assert!(
                result.logical_cursor.is_none()
                    && result.logical_index.is_none()
                    && result.evaluated.is_none()
            );
        }
    }
}

#[test]
fn schema_two_fingerprints_match_the_previous_job_layout_for_all_profiles() {
    use sha2::{Digest, Sha256};
    // The pre-optimization writer's exact field order, taken from the archived
    // approved v0.4.0 source. Linear strategy is absent from that representation.
    #[derive(serde::Serialize)]
    struct LegacyJob<'a> {
        schema: u32,
        session_id: uuid::Uuid,
        public_key: &'a str,
        pattern: &'a Pattern,
    }
    for info in vanity_pro::chains::registry() {
        let public = if info.key_family == vanity_pro::chains::KeyFamily::Secp256k1 {
            generator().serialize().to_vec()
        } else {
            ed25519_dalek::SigningKey::from_bytes(&[0; 32])
                .verifying_key()
                .to_bytes()
                .to_vec()
        };
        let address = if info.key_family == vanity_pro::chains::KeyFamily::Secp256k1 {
            info.profile.address(&generator()).unwrap()
        } else {
            info.profile.encode(&public).unwrap()
        };
        let job = Job {
            schema: 2,
            strategy: SearchStrategy::Linear,
            session_id: uuid::Uuid::nil(),
            public_key: hex::encode(public),
            pattern: Pattern::for_profile(info.profile, &address, "").unwrap(),
        };
        let previous = LegacyJob {
            schema: 2,
            session_id: job.session_id,
            public_key: &job.public_key,
            pattern: &job.pattern,
        };
        let old_bytes = serde_json::to_vec(&previous).unwrap();
        assert_eq!(
            old_bytes,
            serde_json::to_vec(&job).unwrap(),
            "{}",
            info.name
        );
        assert_eq!(
            job.fingerprint().unwrap(),
            hex::encode(Sha256::digest(old_bytes))
        );
    }
}

#[test]
fn version_one_candidate_stream_matches_pinned_public_vectors() {
    let fixture: serde_json::Value =
        serde_json::from_str(include_str!("fixtures/optimization-v1.json")).unwrap();
    let original: Job = serde_json::from_value(fixture["job"].clone()).unwrap();
    assert_eq!(
        original.fingerprint().unwrap(),
        fixture["job_fingerprint"].as_str().unwrap()
    );
    for row in fixture["vectors"].as_array().unwrap() {
        let transform: Transform = serde_json::from_value(row["transform"].clone()).unwrap();
        let candidate = Candidate {
            offset: Offset::parse(row["offset"].as_str().unwrap()).unwrap(),
            transform,
            address: row["address"].as_str().unwrap().to_owned(),
        };
        let mut target = original.clone();
        target.pattern = Pattern::for_profile(target.profile(), &candidate.address, "").unwrap();
        candidate.verify(&target).unwrap();
        assert_eq!(
            hex::encode(candidate.point(&target).unwrap().serialize()),
            row["public_key"].as_str().unwrap()
        );
        let (offset, tag) = target
            .position(candidate.work_index(&target).unwrap())
            .unwrap();
        assert_eq!((offset, tag), (candidate.offset, candidate.transform));
    }
}

#[test]
fn transformed_limits_and_replay_count_evaluations_across_multiple_workers() {
    use std::sync::Arc;
    use vanity_pro::{
        backend::CpuEngine,
        coordinator::{self, Config, Mode},
        storage,
    };
    let profile = Profile::new(Chain::Warthog, None).unwrap();
    for threads in [1, 3, 7] {
        for maximum in [1u64, 2, 3, 5, 6, 7, 11, 13, 31, 33] {
            for engine in [CpuEngine::Reference, CpuEngine::Batched] {
                let root = tempfile::tempdir().unwrap();
                let session = root.path().join("synthetic-transformed");
                storage::create_directory(&session, false).unwrap();
                storage::private(&session).unwrap();
                let mut job = job(profile, SearchStrategy::EndomorphismV1, 10_000, 0);
                job.public_key = hex::encode(
                    generator()
                        .negate(&secp256k1::Secp256k1::verification_only())
                        .serialize(),
                );
                let mut checkpoint = Checkpoint::new(&job).unwrap();
                let interrupted = checkpoint.allocate(13).unwrap();
                checkpoint.complete_evaluated(&interrupted, 4, 4).unwrap();
                storage::write_json(&session.join("job.json"), &job, false).unwrap();
                storage::save_checkpoint(&session.join("checkpoint.json"), &checkpoint).unwrap();
                let job_bytes = storage::read_bytes(&session.join("job.json")).unwrap();
                let config = Config {
                    mode: Mode::Cpu,
                    threads,
                    batch_size: 5,
                    max_candidates: Some(maximum),
                    cpu_engine: engine,
                    quiet: true,
                    ..Default::default()
                };
                let cancelled = coordinator::search(
                    &session.join("job.json"),
                    &config,
                    Arc::new(AtomicBool::new(true)),
                )
                .unwrap();
                assert_eq!(cancelled.candidates_exact, "4");
                let progress = coordinator::search(
                    &session.join("job.json"),
                    &config,
                    Arc::new(AtomicBool::new(false)),
                )
                .unwrap();
                assert!(progress.candidate.is_none());
                assert_eq!(progress.candidates_exact, (4 + maximum).to_string());
                assert_eq!(
                    progress.workers.iter().map(|w| w.candidates).sum::<u64>(),
                    maximum
                );
                let checkpoint =
                    storage::load_checkpoint(&session.join("checkpoint.json"), &job).unwrap();
                checkpoint.validate(&job).unwrap();
                let omitted = if maximum >= 3 { 6 } else { 0 };
                assert_eq!(
                    checkpoint.completed_count().unwrap().decimal(),
                    (4 + maximum + omitted).to_string()
                );
                let resumed = Config {
                    max_candidates: Some(1),
                    cpu_engine: if engine == CpuEngine::Reference {
                        CpuEngine::Batched
                    } else {
                        CpuEngine::Reference
                    },
                    ..config
                };
                let progress = coordinator::search(
                    &session.join("job.json"),
                    &resumed,
                    Arc::new(AtomicBool::new(false)),
                )
                .unwrap();
                assert_eq!(progress.candidates_exact, (5 + maximum).to_string());
                assert_eq!(
                    storage::read_bytes(&session.join("job.json")).unwrap(),
                    job_bytes
                );
            }
        }
    }
}

#[test]
#[ignore = "requires physical OpenCL hardware; linear specialization across profiles/configurations"]
fn linear_gpu_specialization_preserves_reference_stream_and_rejects_transformed_jobs() {
    use vanity_pro::{
        backend::{
            CorrectnessError,
            opencl::{Curve, Tuning},
        },
        coordinator::{self, Config, Mode},
    };
    let mut reports = vec![];
    for info in vanity_pro::chains::registry() {
        let profile = info.profile;
        if !info.opencl || (profile.is_evm() && profile.chain != Chain::Ethereum) {
            continue;
        }
        let detailed = profile.is_evm()
            || profile.chain == Chain::Warthog
            || profile.address_type == vanity_pro::chains::AddressType::P2tr;
        let curves: &[Curve] = if detailed {
            &[Curve::Jacobian, Curve::Affine, Curve::Recurrence]
        } else {
            &[Curve::Recurrence]
        };
        for &curve in curves {
            for width in [64, 255] {
                let fixed_choices: &[bool] = if profile.chain == Chain::Warthog {
                    &[false, true]
                } else if detailed || width == 255 {
                    &[false]
                } else {
                    &[true]
                };
                for &fixed in fixed_choices {
                    let tuning = Tuning {
                        curve,
                        fast_field: true,
                        fixed_hash: fixed,
                        inversion_width: width,
                        work_group_size: 64,
                        max_lanes: 256,
                        tuned_keccak: true,
                        interleaved_inverse: true,
                        poll_microseconds: 0,
                        ..Default::default()
                    };
                    let config = Config {
                        mode: Mode::Opencl,
                        profile: Some(profile),
                        threads: 1,
                        devices: vec![0],
                        automatic_gpu: false,
                        benchmark_strategy: Some(SearchStrategy::Linear),
                        gpu_tuning: tuning.clone(),
                        quiet: true,
                        ..Default::default()
                    };
                    let mut worker = coordinator::select(&config).unwrap().pop().unwrap();
                    assert_eq!(worker.diagnostics()["linear_specialization"], true);
                    for initial in [
                        generator(),
                        generator().negate(&secp256k1::Secp256k1::verification_only()),
                    ] {
                        let mut target = job(profile, SearchStrategy::Linear, 3, 0);
                        target.public_key = hex::encode(initial.serialize());
                        for range in [
                            Interval::new(Offset::ZERO, 257).unwrap(),
                            Interval::new(Offset::from_u64(7).difference(ORDER).unwrap(), 7)
                                .unwrap(),
                        ] {
                            let cancel = AtomicBool::new(false);
                            let expected = Cpu { index: 0 }.run(&target, &range, &cancel).unwrap();
                            let actual = worker.run(&target, &range, &cancel).unwrap();
                            assert_eq!(
                                (actual.completed, actual.evaluated, actual.candidate),
                                (expected.completed, expected.evaluated, expected.candidate),
                                "{} {curve:?} width {width} fixed {fixed}",
                                info.name
                            );
                        }
                    }
                    let transformed = job(profile, SearchStrategy::EndomorphismV1, 3, 0);
                    let error = worker
                        .run(
                            &transformed,
                            &Interval::new(Offset::ZERO, 7).unwrap(),
                            &AtomicBool::new(false),
                        )
                        .unwrap_err();
                    assert!(error.downcast_ref::<CorrectnessError>().is_some());
                    reports.push(serde_json::json!({"profile":profile,"tuning":tuning,"diagnostics":worker.diagnostics(),"stream_and_strategy_guard_passed":true}));
                }
            }
        }
    }
    if let Some(path) = std::env::var_os("VANITY_GPU_LINEAR_REPORT") {
        std::fs::write(path, serde_json::to_vec_pretty(&reports).unwrap()).unwrap();
    }
}

#[test]
fn address_keccak_requires_tuned_permutation_and_legacy_settings_default_off() {
    use vanity_pro::backend::opencl::Tuning;
    let legacy: Tuning = serde_json::from_str("{}").unwrap();
    assert!(!legacy.address_keccak);
    assert!(
        Tuning {
            address_keccak: true,
            ..Default::default()
        }
        .validate()
        .is_err()
    );
    Tuning {
        address_keccak: true,
        tuned_keccak: true,
        ..Default::default()
    }
    .validate()
    .unwrap();
}

#[test]
#[ignore = "requires physical OpenCL hardware; Ethereum fixed-message and transformed parity"]
#[cfg(feature = "developer-tools")]
fn address_keccak_preserves_fixed_messages_and_transformed_search() {
    use vanity_pro::backend::{
        Compute,
        cpu::Cpu,
        opencl::{Curve, Opencl, Tuning, profiling},
    };
    let profile = Profile::default();
    let mut inputs = vec![[0; 64], [255; 64], std::array::from_fn(|i| i as u8)];
    inputs.extend(
        (0..125).map(|i| std::array::from_fn(|j| ((i * 37 + j * 113) ^ (i + j * 19)) as u8)),
    );
    let expected: Vec<[u8; 20]> = inputs
        .iter()
        .map(|x| vanity_pro::crypto::keccak(x)[12..].try_into().unwrap())
        .collect();
    let mut reports = vec![];
    for curve in [Curve::Jacobian, Curve::Affine, Curve::Recurrence] {
        for width in [64, 255] {
            let tuning = Tuning {
                curve,
                fast_field: true,
                tuned_keccak: true,
                address_keccak: true,
                inversion_width: width,
                work_group_size: 64,
                max_lanes: 256,
                interleaved_inverse: true,
                ..Default::default()
            };
            let mut gpu = Opencl::with_profile(0, true, None, tuning, profile).unwrap();
            gpu.self_test().unwrap();
            assert_eq!(
                profiling::ethereum_hash_vectors(&gpu, &inputs).unwrap(),
                expected
            );
            for strategy in [SearchStrategy::Linear, SearchStrategy::EndomorphismV1] {
                let mut j = job(profile, strategy, 3, 0);
                for initial in [
                    generator(),
                    generator().negate(&secp256k1::Secp256k1::verification_only()),
                ] {
                    j.public_key = hex::encode(initial.serialize());
                    for range in [
                        Interval::new(Offset::ZERO, 257).unwrap(),
                        Interval::new(
                            vanity_pro::work::WorkIndex::from_u64(7)
                                .difference(j.work_limit())
                                .unwrap(),
                            7,
                        )
                        .unwrap(),
                    ] {
                        let cancel = AtomicBool::new(false);
                        let reference = Cpu { index: 0 }.run(&j, &range, &cancel).unwrap();
                        let actual = gpu.run(&j, &range, &cancel).unwrap();
                        assert_eq!(
                            (actual.completed, actual.evaluated, actual.candidate),
                            (
                                reference.completed,
                                reference.evaluated,
                                reference.candidate
                            )
                        );
                    }
                }
            }
            reports.push(serde_json::json!({"curve":curve,"width":width,"fixed_message_vectors":inputs.len(),"passed":true,"diagnostics":gpu.diagnostics()}));
        }
    }
    if let Some(path) = std::env::var_os("VANITY_ETHEREUM_GPU_REPORT") {
        std::fs::write(path, serde_json::to_vec_pretty(&reports).unwrap()).unwrap();
    }
}
