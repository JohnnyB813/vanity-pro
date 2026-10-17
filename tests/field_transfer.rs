use std::{collections::HashSet, sync::atomic::AtomicBool};
use vanity_pro::{
    backend::{
        Compute,
        cpu::Cpu,
        opencl::{self, Curve, Opencl, Tuning, chain_gpu},
    },
    chains::{AddressType, KeyFamily, Profile},
    crypto::{Offset, Pattern, generator, public_at},
    model::{Interval, Job, SearchStrategy},
    transforms::Transform,
    work::WorkIndex,
};

fn tuning(curve: Curve) -> Tuning {
    Tuning {
        bounded_multiply: true,
        canonical_field: true,
        fast_field: true,
        fixed_hash: true,
        curve,
        inversion_width: 64,
        work_group_size: 64,
        max_lanes: 128,
        interleaved_inverse: true,
        ..Default::default()
    }
}

#[test]
fn public_field_stages_cover_every_secp_profile_without_hash_assumptions() {
    let mut count = 0;
    for info in vanity_pro::chains::registry() {
        if info.profile.key_family() != KeyFamily::Secp256k1 {
            continue;
        }
        let source = chain_gpu::source(&tuning(Curve::Recurrence), info.profile).unwrap();
        assert!(source.contains("#define BOUNDED_MULTIPLY 1"));
        assert!(source.contains("#define CANONICAL_FIELD 1"));
        assert!(!source.contains("#define WORD_MATCH 1"));
        assert!(!source.contains("#define TERNARY_KECCAK 1"));
        count += 1;
    }
    assert_eq!(count, 18);
}

fn targeted_job(profile: Profile, strategy: SearchStrategy, branch: u8) -> Job {
    let point = Transform::from_branch(branch)
        .unwrap()
        .public(
            &public_at(&generator(), Offset::from_u64(3))
                .unwrap()
                .unwrap(),
        )
        .unwrap();
    let text = profile.address(&point).unwrap();
    let split = text.len() / 2;
    Job {
        schema: 3,
        strategy,
        session_id: uuid::Uuid::nil(),
        public_key: hex::encode(generator().serialize()),
        pattern: Pattern::for_profile(profile, &text[..split], &text[split..]).unwrap(),
    }
}

#[test]
#[ignore = "requires physical OpenCL GPU; transferred public field stages on every distinct secp profile"]
fn transferred_field_stages_preserve_profiles_streams_and_verified_hits() {
    let device = opencl::discover()
        .unwrap()
        .into_iter()
        .find(|info| info.suitable)
        .expect("this explicit hardware test requires a physical OpenCL GPU")
        .index;
    let mut sources = HashSet::new();
    let mut profiles = Vec::new();
    for info in vanity_pro::chains::registry() {
        if info.profile.key_family() == KeyFamily::Secp256k1
            && sources.insert(chain_gpu::source(&tuning(Curve::Recurrence), info.profile).unwrap())
        {
            profiles.push(info.profile);
        }
    }
    assert_eq!(profiles.len(), 12);
    for profile in profiles {
        for curve in [Curve::Jacobian, Curve::Affine, Curve::Recurrence] {
            let mut gpu = Opencl::with_profile(device, true, None, tuning(curve), profile).unwrap();
            gpu.self_test().unwrap();
            for strategy in [SearchStrategy::Linear, SearchStrategy::EndomorphismV1] {
                let width = if strategy == SearchStrategy::Linear {
                    1
                } else if profile.address_type == AddressType::P2tr {
                    3
                } else {
                    6
                };
                for branch in 0..width {
                    let job = targeted_job(profile, strategy, branch);
                    // Odd logical starts/tails cross transformation boundaries.
                    for start in [WorkIndex::from_u64(1), WorkIndex::from_u64(7)] {
                        let range = Interval::new(start, 37).unwrap();
                        let cancel = AtomicBool::new(false);
                        let expected = Cpu { index: 0 }.run(&job, &range, &cancel).unwrap();
                        if start == WorkIndex::from_u64(1) {
                            let target = expected.candidate.as_ref().expect("target is in range");
                            assert_eq!(target.offset, Offset::from_u64(3));
                            assert_eq!(target.transform.branch(), branch);
                            target.verify(&job).unwrap();
                        }
                        let actual = gpu.run(&job, &range, &cancel).unwrap();
                        assert_eq!(
                            (actual.completed, actual.evaluated, actual.candidate),
                            (expected.completed, expected.evaluated, expected.candidate),
                            "{profile:?} {curve:?} {strategy:?} branch {branch}"
                        );
                    }
                }
                let full_group_job = targeted_job(profile, strategy, 0);
                let full_group =
                    Interval::new(WorkIndex::from_u64(1), 65 * u32::from(width) + 1).unwrap();
                let cancel = AtomicBool::new(false);
                let expected = Cpu { index: 0 }
                    .run(&full_group_job, &full_group, &cancel)
                    .unwrap();
                let actual = gpu.run(&full_group_job, &full_group, &cancel).unwrap();
                assert_eq!(
                    (actual.completed, actual.evaluated, actual.candidate),
                    (expected.completed, expected.evaluated, expected.candidate),
                    "{profile:?} {curve:?} {strategy:?} full inversion group and tail"
                );
                let mut job = targeted_job(profile, strategy, 0);
                job.public_key = hex::encode(
                    generator()
                        .negate(&secp256k1::Secp256k1::verification_only())
                        .serialize(),
                );
                let near_order = WorkIndex::from_u64(17)
                    .difference(job.work_limit())
                    .unwrap();
                for start in [WorkIndex::ZERO, near_order] {
                    let range = Interval::new(start, 17).unwrap();
                    let cancel = AtomicBool::new(false);
                    let expected = Cpu { index: 0 }.run(&job, &range, &cancel).unwrap();
                    let actual = gpu.run(&job, &range, &cancel).unwrap();
                    assert_eq!(
                        (actual.completed, actual.evaluated, actual.candidate),
                        (expected.completed, expected.evaluated, expected.candidate),
                        "{profile:?} {curve:?} {strategy:?} infinity/order"
                    );
                }
                let range = Interval::new(WorkIndex::ZERO, 17).unwrap();
                let result = gpu.run(&job, &range, &AtomicBool::new(true)).unwrap();
                assert_eq!((result.completed, result.evaluated), (0, 0));
                assert!(result.candidate.is_none());
            }
            println!("transferred public field parity: {profile:?} {curve:?}");
        }
    }
}
