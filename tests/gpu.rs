//! Explicit hardware qualification; never silently skips an absent GPU.
#![cfg(feature = "developer-tools")]
use serde::Deserialize;
use vanity_pro::backend::{
    Compute,
    opencl::{Opencl, Tuning, profiling},
};

#[derive(Deserialize)]
struct FieldCases {
    cases: Vec<FieldCase>,
}
#[derive(Deserialize)]
struct FieldCase {
    a: String,
    b: String,
    expected: [String; 4],
}
fn limbs(value: &str) -> Vec<u32> {
    hex::decode(value)
        .unwrap()
        .rchunks_exact(4)
        .map(|b| u32::from_be_bytes(b.try_into().unwrap()))
        .collect()
}
#[test]
#[ignore = "requires real OpenCL hardware; includes field boundaries and randomized Python references"]
fn hardware_field_arithmetic_boundaries_and_randomized_vectors() {
    let cases: FieldCases = serde_json::from_str(include_str!("data/field-vectors.json")).unwrap();
    let inputs: Vec<[u32; 16]> = cases
        .cases
        .iter()
        .map(|c| {
            limbs(&c.a)
                .into_iter()
                .chain(limbs(&c.b))
                .collect::<Vec<_>>()
                .try_into()
                .unwrap()
        })
        .collect();
    for (fast_field, wide_multiply) in [(false, false), (true, false), (true, true)] {
        let mut worker = Opencl::with_tuning(
            0,
            true,
            None,
            Tuning {
                fast_field,
                wide_multiply,
                ..Tuning::default()
            },
        )
        .unwrap();
        worker.self_test().unwrap();
        let actual = profiling::field_vectors(&worker, &inputs).unwrap();
        for (i, (case, words)) in cases.cases.iter().zip(actual).enumerate() {
            for op in 0..4 {
                assert_eq!(
                    words[op * 8..(op + 1) * 8],
                    limbs(&case.expected[op]),
                    "field case {i}, operation {op}, fast_field={fast_field}"
                );
            }
        }
    }
}

#[test]
#[ignore = "requires real OpenCL hardware; complete points/addresses across geometries and exceptional boundaries"]
fn hardware_kernel_geometry_and_dense_matching_matrix() {
    use vanity_pro::{
        backend::opencl::Curve,
        crypto::{self, Offset, Pattern},
        model::{Interval, Job, SCHEMA},
    };
    for (i, width) in [16, 32, 64, 128, 255, 256, 512, 1024]
        .into_iter()
        .enumerate()
    {
        for curve in [Curve::Affine, Curve::Recurrence] {
            let mut worker = Opencl::with_tuning(
                0,
                true,
                None,
                Tuning {
                    inversion_width: width,
                    work_group_size: [0, 32, 64, 128][i % 4],
                    curve,
                    fast_field: true,
                    max_lanes: 2048,
                    global_prefix: i % 3 == 1,
                    interleaved_inverse: (i % 2 == 0) == (curve == Curve::Recurrence),
                    tuned_keccak: curve == Curve::Recurrence,
                    wide_multiply: i == 4,
                    synchronous_dispatch: i == 0,
                    ..Tuning::default()
                },
            )
            .unwrap();
            worker.self_test().unwrap();
            let mut job = Job {
                strategy: vanity_pro::model::SearchStrategy::Linear,
                schema: SCHEMA,
                session_id: uuid::Uuid::nil(),
                public_key: hex::encode(crypto::generator().serialize()),
                pattern: Pattern::new("0", "").unwrap(),
            };
            // A one-nibble pattern produces many matches, exceeding any old
            // append-style hit budget. The bounded lane slots must select the
            // exact CPU minimum while every point and address agrees.
            for start in [
                Offset::ZERO,
                Offset::from_u64(4096),
                Offset::parse(&format!("{:0>64}", "123456789abcdef0123456789abcdef0")).unwrap(),
                Offset::from_u64(4096).difference(crypto::ORDER).unwrap(),
            ] {
                profiling::verify_interval(&mut worker, &job, &Interval::new(start, 4096).unwrap())
                    .unwrap();
            }
            job.public_key = hex::encode(
                crypto::public_at(&crypto::generator(), Offset::from_u64(1234567))
                    .unwrap()
                    .unwrap()
                    .serialize(),
            );
            job.pattern = Pattern::new("7", "f").unwrap();
            profiling::verify_interval(
                &mut worker,
                &job,
                &Interval::new(Offset::from_u64(17), 1025).unwrap(),
            )
            .unwrap();
            println!(
                "qualified curve={curve:?} width={width} interleaved={}",
                worker.diagnostics()["tuning"]["interleaved_inverse"]
            );
        }
    }
}

#[test]
#[ignore = "requires real OpenCL hardware; production dispatches, contiguous reuse, cancellation and worker reconstruction"]
fn hardware_long_ranges_restart_and_cancel() {
    use std::sync::atomic::AtomicBool;
    use vanity_pro::{
        backend::{autotune, opencl},
        crypto::{self, Offset, Pattern},
        model::{Candidate, Interval, Job, SCHEMA},
    };
    let info = opencl::discover()
        .unwrap()
        .into_iter()
        .find(|d| d.index == 0)
        .unwrap();
    let tuning = Tuning {
        max_lanes: 262144,
        tuned_keccak: true,
        ..autotune::preset(&info)
    };
    let mut worker = Opencl::with_tuning(0, true, None, tuning.clone()).unwrap();
    worker.self_test().unwrap();
    let job = Job {
        strategy: vanity_pro::model::SearchStrategy::Linear,
        schema: SCHEMA,
        session_id: uuid::Uuid::nil(),
        public_key: hex::encode(crypto::generator().serialize()),
        pattern: Pattern::new("0", "").unwrap(),
    };
    let cancel = AtomicBool::new(false);
    for start in [0, 1048576, 2097152, 123456789] {
        let range = Interval::new(Offset::from_u64(start), 1048576).unwrap();
        let result = worker.run(&job, &range, &cancel).unwrap();
        assert_eq!(result.completed, range.count().unwrap());
        let expected = (0..range.count().unwrap())
            .find_map(|i| {
                let offset = range.start.checked_add(i as u64).unwrap();
                crypto::public_at(&job.point().unwrap(), offset)
                    .unwrap()
                    .and_then(|p| {
                        let address = crypto::address(&p);
                        job.pattern.matches(&address).then(|| Candidate {
                            transform: vanity_pro::transforms::Transform::Identity,
                            offset: offset.try_into().unwrap(),
                            address: hex::encode(address),
                        })
                    })
            })
            .unwrap();
        let found = result.candidate.unwrap();
        assert_eq!(found.offset, expected.offset);
        assert_eq!(found.address, expected.address);
        let stopped = worker.run(&job, &range, &AtomicBool::new(true)).unwrap();
        assert_eq!(stopped.completed, 0);
        assert!(stopped.candidate.is_none());
    }
    assert!(
        worker.diagnostics()["parallel"]["profile"]["state_reuses"]
            .as_u64()
            .unwrap()
            >= 2
    );
    assert!(
        worker.diagnostics()["parallel"]["profile"]["state_jumps"]
            .as_u64()
            .unwrap()
            >= 1
    );
    let range = Interval::new(Offset::from_u64(123456789), 1048576).unwrap();
    let original = worker
        .run(&job, &range, &cancel)
        .unwrap()
        .candidate
        .unwrap();
    drop(worker);
    let mut restarted = Opencl::with_tuning(0, true, None, tuning).unwrap();
    restarted.self_test().unwrap();
    let replayed = restarted
        .run(&job, &range, &cancel)
        .unwrap()
        .candidate
        .unwrap();
    assert_eq!(replayed.offset, original.offset);
    assert_eq!(replayed.address, original.address);
}
