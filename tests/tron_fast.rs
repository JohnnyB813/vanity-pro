//! TRON reuses Ethereum's public Keccak payload, with its own Base58Check matcher.
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::sync::{Arc, atomic::AtomicBool};
use tiny_keccak::{Hasher, Keccak};
use vanity_pro::{
    backend::{
        Compute,
        cpu::Cpu,
        opencl::{self, Curve, Opencl, Tuning, chain_gpu},
    },
    chains::{Chain, Profile},
    coordinator::{self, Config, Mode},
    crypto::{Offset, Pattern, generator, public_at},
    model::{Candidate, Interval, Job, SearchStrategy},
    transforms::Transform,
    work::WorkIndex,
};

fn profile() -> Profile {
    Profile::new(Chain::Tron, None).unwrap()
}

fn tuning(curve: Curve, width: usize, ternary: bool) -> Tuning {
    Tuning {
        curve,
        fast_field: true,
        tuned_keccak: true,
        address_keccak: true,
        bounded_multiply: true,
        canonical_field: true,
        // TRON's Base58 ranges and encoded suffixes do not use the EVM word wire.
        word_match: false,
        ternary_keccak: ternary,
        inversion_width: width,
        work_group_size: 64,
        max_lanes: if width == 255 { 512 } else { 128 },
        interleaved_inverse: true,
        ..Default::default()
    }
}

fn nvidia_device() -> usize {
    opencl::discover()
        .unwrap()
        .into_iter()
        .find(|device| device.suitable && device.vendor.to_ascii_lowercase().contains("nvidia"))
        .expect("this explicitly ignored test requires a physical NVIDIA OpenCL device")
        .index
}

#[derive(Deserialize)]
struct Vector {
    profile: Profile,
    public_key: String,
    address: String,
}
#[derive(Deserialize)]
struct Vectors {
    vectors: Vec<Vector>,
}

#[test]
fn tron_public_payload_and_base58check_match_pinned_vectors() {
    // Pinned bip-utils/coincurve vectors; independently hash uncompressed x||y
    // and encode the 0x41 network byte plus the double-SHA256 checksum here.
    let vectors: Vectors = serde_json::from_str(include_str!("fixtures/chains-v4.json")).unwrap();
    let p = profile();
    let mut count = 0;
    for v in vectors.vectors.into_iter().filter(|v| v.profile == p) {
        let public = secp256k1::PublicKey::from_slice(&hex::decode(v.public_key).unwrap()).unwrap();
        let mut state = Keccak::v256();
        state.update(&public.serialize_uncompressed()[1..]);
        let mut hash = [0; 32];
        state.finalize(&mut hash);
        assert_eq!(p.payload(&public).unwrap(), hash[12..]);
        assert_eq!(Profile::default().payload(&public).unwrap(), hash[12..]);
        let mut checked = vec![0x41];
        checked.extend_from_slice(&hash[12..]);
        let checksum = Sha256::digest(Sha256::digest(&checked));
        checked.extend_from_slice(&checksum[..4]);
        assert_eq!(bs58::encode(checked).into_string(), v.address);
        assert_eq!(p.address(&public).unwrap(), v.address);
        for len in 1..=v.address.len() {
            for (prefix, suffix) in [
                (&v.address[..len], ""),
                ("", &v.address[v.address.len() - len..]),
            ] {
                assert!(
                    Pattern::for_profile(p, prefix, suffix)
                        .unwrap()
                        .compiled()
                        .unwrap()
                        .accepts_payload(&hash[12..])
                );
            }
        }
        count += 1;
    }
    assert_eq!(count, 7);
    assert_eq!(
        p.address(&generator()).unwrap(),
        "TMVQGm1qAQYVdetCeGRRkTWYYrLXuHK2HC"
    );
}

#[test]
fn tron_allows_explicit_address_ternary_but_keeps_word_matching_evm_only() {
    let p = profile();
    for ternary in [false, true] {
        let mut fast = tuning(Curve::Recurrence, 64, ternary);
        fast.validate().unwrap();
        let source = chain_gpu::source(&fast, p).unwrap();
        assert!(source.contains("#define CH_HASH 0"));
        assert!(source.contains("#define CH_VERSION 65"));
        assert!(source.contains("void legacy_eth_address("));
        assert!(source.contains("legacy_eth_address(x,y,out)"));
        assert!(source.contains("#define ADDRESS_KECCAK"));
        assert_eq!(source.contains("#define TERNARY_KECCAK"), ternary);
        fast.word_match = true;
        assert!(chain_gpu::source(&fast, p).is_err());
    }
    assert!(chain_gpu::source(&Tuning::default(), p).is_ok());
    assert!(
        chain_gpu::source(
            &tuning(Curve::Recurrence, 64, true),
            Profile::new(Chain::Warthog, None).unwrap()
        )
        .is_err()
    );
}

#[test]
fn tron_transformed_candidate_proof_checks_the_complete_address() {
    let p = profile();
    let base = public_at(&generator(), Offset::from_u64(3))
        .unwrap()
        .unwrap();
    for branch in 0..6 {
        let transform = Transform::from_branch(branch).unwrap();
        let point = transform.public(&base).unwrap();
        let address = p.address(&point).unwrap();
        let job = Job {
            schema: 3,
            strategy: SearchStrategy::EndomorphismV1,
            session_id: uuid::Uuid::nil(),
            public_key: hex::encode(generator().serialize()),
            pattern: Pattern::for_profile(p, &address, "").unwrap(),
        };
        let mut candidate = Candidate {
            offset: Offset::from_u64(3),
            transform,
            address,
        };
        candidate.verify(&job).unwrap();
        assert_eq!(
            candidate.work_index(&job).unwrap(),
            WorkIndex::from_u64(18 + u64::from(branch))
        );
        let last = candidate.address.pop().unwrap();
        candidate.address.push(if last == '1' { '2' } else { '1' });
        assert!(candidate.verify(&job).is_err());
    }
}

fn compare_larger_ranges(gpu: &mut Opencl, context: &str) {
    let p = profile();
    for strategy in [SearchStrategy::Linear, SearchStrategy::EndomorphismV1] {
        let family = if strategy == SearchStrategy::Linear {
            1u8
        } else {
            6
        };
        let transform = Transform::from_branch(if family == 1 { 0 } else { 4 }).unwrap();
        let target = transform
            .public(
                &public_at(&generator(), Offset::from_u64(256))
                    .unwrap()
                    .unwrap(),
            )
            .unwrap();
        let job = Job {
            schema: if strategy == SearchStrategy::Linear {
                2
            } else {
                3
            },
            strategy,
            session_id: uuid::Uuid::nil(),
            public_key: hex::encode(generator().serialize()),
            pattern: Pattern::for_profile(p, &p.address(&target).unwrap(), "").unwrap(),
        };
        let full = u32::from(family) * 256;
        let tail = u32::from(family) * 257 - if family == 1 { 0 } else { 2 };
        for (start, count) in [(WorkIndex::ZERO, full), (WorkIndex::from_u64(1), tail)] {
            let range = Interval::new(start, count).unwrap();
            let cancel = AtomicBool::new(false);
            let expected = Cpu { index: 0 }.run(&job, &range, &cancel).unwrap();
            let actual = gpu.run(&job, &range, &cancel).unwrap();
            if start == WorkIndex::ZERO {
                assert!(expected.candidate.is_none());
            } else {
                let hit = expected.candidate.as_ref().unwrap();
                assert_eq!(hit.offset, Offset::from_u64(256));
                assert_eq!(hit.transform, transform);
            }
            assert_eq!(
                (actual.completed, actual.evaluated, actual.candidate),
                (expected.completed, expected.evaluated, expected.candidate),
                "{context}, {strategy:?}, start {start:?}"
            );
        }
    }
}

#[test]
#[ignore = "requires physical NVIDIA OpenCL hardware; explicit TRON hash stages, all curves, families and tails"]
fn tron_fast_startup_and_ranges_match_the_reference_cpu() {
    let p = profile();
    let device = nvidia_device();
    for curve in [Curve::Jacobian, Curve::Affine, Curve::Recurrence] {
        for width in [64, 255] {
            // Address-only and ternary paths remain independently testable.
            for ternary in [false, true] {
                let mut gpu =
                    Opencl::with_profile(device, true, None, tuning(curve, width, ternary), p)
                        .unwrap();
                // Includes complete public-payload known answers, Base58 suffixes,
                // generator/negative-generator, near-order and all orbit branches.
                gpu.self_test().unwrap();
                // Keep these larger ranges outside the branch/pattern matrix.
                compare_larger_ranges(
                    &mut gpu,
                    &format!("{curve:?} width {width}, ternary {ternary}, interleaved"),
                );
                for initial in [
                    generator(),
                    generator().negate(&secp256k1::Secp256k1::verification_only()),
                ] {
                    for strategy in [SearchStrategy::Linear, SearchStrategy::EndomorphismV1] {
                        for branch in 0..if strategy == SearchStrategy::Linear {
                            1
                        } else {
                            6
                        } {
                            let point = Transform::from_branch(branch)
                                .unwrap()
                                .public(&public_at(&initial, Offset::from_u64(3)).unwrap().unwrap())
                                .unwrap();
                            let address = p.address(&point).unwrap();
                            for (prefix, suffix) in [
                                ("T", ""),
                                (&address[..5], ""),
                                ("", &address[address.len() - 1..]),
                                ("", &address[address.len() - 8..]),
                                (&address[..4], &address[address.len() - 9..]),
                                (&address[..], ""),
                            ] {
                                let job = Job {
                                    schema: if strategy == SearchStrategy::Linear {
                                        2
                                    } else {
                                        3
                                    },
                                    strategy,
                                    session_id: uuid::Uuid::nil(),
                                    public_key: hex::encode(initial.serialize()),
                                    pattern: Pattern::for_profile(p, prefix, suffix).unwrap(),
                                };
                                let aligned = u32::from(job.width()) * 64;
                                let target_index = WorkIndex::from_u64(3)
                                    .times(job.width())
                                    .unwrap()
                                    .checked_add(u64::from(branch))
                                    .unwrap();
                                let near_order = WorkIndex::from_u64(29)
                                    .difference(job.work_limit())
                                    .unwrap();
                                for (start, count) in [
                                    (WorkIndex::ZERO, aligned),
                                    (WorkIndex::from_u64(aligned.into()), aligned),
                                    (WorkIndex::from_u64(u64::from(aligned) * 2), aligned),
                                    (WorkIndex::from_u64(7), 37),
                                    (WorkIndex::from_u64(44), 37),
                                    (WorkIndex::from_u64(4097), 65),
                                    (near_order, 29),
                                    (WorkIndex::ZERO, 1),
                                ] {
                                    let range = Interval::new(start, count).unwrap();
                                    let cancel = AtomicBool::new(false);
                                    let expected =
                                        Cpu { index: 0 }.run(&job, &range, &cancel).unwrap();
                                    let actual = gpu.run(&job, &range, &cancel).unwrap();
                                    if range.contains(target_index) {
                                        assert!(
                                            expected.candidate.is_some(),
                                            "lost intended TRON target"
                                        );
                                    }
                                    assert_eq!(
                                        (actual.completed, actual.evaluated, actual.candidate),
                                        (
                                            expected.completed,
                                            expected.evaluated,
                                            expected.candidate
                                        ),
                                        "{curve:?} width {width}, ternary {ternary}, {strategy:?}, branch {branch}, start {start:?}"
                                    );
                                }
                                let canceled = gpu
                                    .run(
                                        &job,
                                        &Interval::new(WorkIndex::ZERO, 1).unwrap(),
                                        &AtomicBool::new(true),
                                    )
                                    .unwrap();
                                assert_eq!(
                                    (canceled.completed, canceled.evaluated, canceled.candidate),
                                    (0, 0, None)
                                );
                            }
                        }
                    }
                }
            }
        }
    }
    // With interleaving, 256 lanes are split into two 128-lane groups for a
    // requested width of 255. Noninterleaved layout actually fills 255 lanes
    // and then a one-lane group, without allocating 32,768 interleaved lanes.
    let mut full_group = tuning(Curve::Recurrence, 255, true);
    full_group.interleaved_inverse = false;
    let mut gpu = Opencl::with_profile(device, true, None, full_group, p).unwrap();
    gpu.self_test().unwrap();
    compare_larger_ranges(
        &mut gpu,
        "Recurrence width255 ternary, noninterleaved full255+tail",
    );
}

#[test]
#[ignore = "requires physical NVIDIA OpenCL hardware and synthetic encrypted-wallet lifecycle"]
fn tron_fast_search_recovers_finalizes_and_exports_a_decryptable_wallet() {
    let p = profile();
    let temp = tempfile::tempdir().unwrap();
    let session = temp.path().join("synthetic-tron-session");
    let pattern = Pattern::for_profile(p, "T", "").unwrap();
    let password = "PUBLIC-SYNTHETIC-TRON-TEST-PASSWORD";
    vanity_pro::initialize(&session, pattern.clone(), password).unwrap();
    coordinator::recover(&session).unwrap();
    let config = Config {
        mode: Mode::Opencl,
        devices: vec![nvidia_device()],
        profile: Some(p),
        batch_size: 384,
        max_candidates: Some(384),
        gpu_tuning: tuning(Curve::Recurrence, 64, true),
        automatic_gpu: false,
        tuning_cache: None,
        quiet: true,
        ..Default::default()
    };
    let found = coordinator::search(
        &session.join("job.json"),
        &config,
        Arc::new(AtomicBool::new(false)),
    )
    .unwrap();
    let candidate = found.candidate.unwrap();
    let job: Job = vanity_pro::storage::read_json(&session.join("job.json")).unwrap();
    candidate.verify(&job).unwrap();
    let wallet = temp.path().join("synthetic-tron-wallet.json");
    assert!(vanity_pro::finalize(&session, &wallet, "incorrect-password", password).is_err());
    assert_eq!(
        vanity_pro::finalize(&session, &wallet, password, password).unwrap(),
        candidate.address
    );
    assert!(vanity_pro::finalize(&session, &wallet, password, password).is_err());
    assert_eq!(
        vanity_pro::verify_wallet(&wallet, password, Some(&pattern)).unwrap(),
        candidate.address
    );
    assert!(vanity_pro::verify_wallet(&wallet, "incorrect-password", Some(&pattern)).is_err());
    let native = temp.path().join("synthetic-tron-native.txt");
    assert_eq!(
        vanity_pro::export_native(&wallet, password, &native).unwrap(),
        candidate.address
    );
    assert!(vanity_pro::export_native(&wallet, password, &native).is_err());
    let text = zeroize::Zeroizing::new(std::fs::read_to_string(native).unwrap());
    let bytes = zeroize::Zeroizing::new(hex::decode(text.as_str()).unwrap());
    assert_eq!(bytes.len(), 32);
    let mut secret =
        secp256k1::SecretKey::from_byte_array(bytes.as_slice().try_into().unwrap()).unwrap();
    let public = secp256k1::PublicKey::from_secret_key(&secp256k1::Secp256k1::new(), &secret);
    secret.non_secure_erase();
    assert_eq!(p.address(&public).unwrap(), candidate.address);
}
