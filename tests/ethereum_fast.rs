use num_bigint::BigUint;
use serde::Deserialize;
use std::sync::atomic::AtomicBool;
#[cfg(feature = "developer-tools")]
use tiny_keccak::{Hasher, Keccak};
#[cfg(feature = "developer-tools")]
use vanity_pro::backend::opencl::profiling;
use vanity_pro::{
    backend::{
        Compute,
        cpu::Cpu,
        opencl::{self, Curve, Opencl, Tuning},
    },
    chains::Profile,
    crypto::{Offset, Pattern, generator, public_at},
    model::{Candidate, Interval, Job, SearchStrategy},
    transforms::Transform,
    work::WorkIndex,
};

fn job(profile: Profile, strategy: SearchStrategy, offset: u64, branch: u8) -> Job {
    let point = Transform::from_branch(branch)
        .unwrap()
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
        pattern: Pattern::for_profile(profile, &profile.address(&point).unwrap(), "").unwrap(),
    }
}
#[cfg(feature = "developer-tools")]
fn fast_tuning(curve: Curve, width: usize) -> Tuning {
    Tuning {
        curve,
        fast_field: true,
        tuned_keccak: true,
        address_keccak: true,
        bounded_multiply: true,
        canonical_field: true,
        word_match: true,
        ternary_keccak: true,
        inversion_width: width,
        work_group_size: 64,
        max_lanes: 128,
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
#[cfg(feature = "developer-tools")]
fn words<const N: usize>(text: &str) -> [u32; N] {
    let bytes = hex::decode(text).unwrap();
    assert_eq!(bytes.len(), N * 4);
    std::array::from_fn(|i| {
        u32::from_be_bytes(bytes[(N - i - 1) * 4..(N - i) * 4].try_into().unwrap())
    })
}
fn bigint(text: &str) -> BigUint {
    BigUint::from_bytes_be(&hex::decode(text).unwrap())
}
#[derive(Deserialize)]
struct Expected {
    add: String,
    sub: String,
    mul: String,
    inverse: String,
}
#[derive(Deserialize)]
struct Product {
    a: String,
    b: String,
    expected: Expected,
}
#[derive(Deserialize)]
struct Reduction {
    input: String,
    expected: String,
}
#[derive(Deserialize)]
struct FieldFixture {
    prime: String,
    products: Vec<Product>,
    reductions: Vec<Reduction>,
}
fn fixture() -> FieldFixture {
    serde_json::from_str(include_str!("fixtures/bounded-field.json")).unwrap()
}

#[test]
fn legacy_tuning_keeps_new_ethereum_optimizations_disabled() {
    let old = r#"{"inversion_width":64,"work_group_size":64,"fast_field":true,"curve":"recurrence","tuned_keccak":true,"address_keccak":true}"#;
    let tuning: Tuning = serde_json::from_str(old).unwrap();
    assert!(!tuning.bounded_multiply);
    assert!(!tuning.canonical_field);
    assert!(!tuning.word_match);
    assert!(!tuning.ternary_keccak);
    tuning.validate().unwrap();
    for invalid in [
        Tuning {
            bounded_multiply: true,
            wide_multiply: true,
            ..Default::default()
        },
        Tuning {
            word_match: true,
            ..Default::default()
        },
        Tuning {
            ternary_keccak: true,
            ..Default::default()
        },
    ] {
        assert!(invalid.validate().is_err());
    }
}

#[test]
fn bounded_field_fixture_agrees_with_independent_integer_arithmetic() {
    let fixture = fixture();
    assert_eq!(fixture.products.len(), 3585);
    assert_eq!(fixture.reductions.len(), 1812);
    let prime = bigint(&fixture.prime);
    let exponent = &prime - BigUint::from(2u8);
    for case in fixture.products {
        let a = bigint(&case.a);
        let b = bigint(&case.b);
        assert!(a < prime && b < prime);
        assert_eq!(bigint(&case.expected.add), (&a + &b) % &prime);
        assert_eq!(bigint(&case.expected.sub), (&a + &prime - &b) % &prime);
        assert_eq!(bigint(&case.expected.mul), (&a * &b) % &prime);
        let inverse = if a == BigUint::from(0u8) {
            BigUint::from(0u8)
        } else {
            a.modpow(&exponent, &prime)
        };
        assert_eq!(bigint(&case.expected.inverse), inverse);
    }
    for case in fixture.reductions {
        assert_eq!(case.input.len(), 128);
        assert_eq!(case.expected.len(), 64);
        assert_eq!(bigint(&case.expected), bigint(&case.input) % &prime);
    }
}

#[test]
#[cfg(feature = "developer-tools")]
#[ignore = "requires physical NVIDIA OpenCL hardware; new arithmetic/hash paths over three curves and two widths"]
fn ethereum_fast_field_hashes_and_production_ranges() {
    let profile = Profile::default();
    let device = nvidia_device();
    let fixture = fixture();
    let product_inputs: Vec<[u32; 16]> = fixture
        .products
        .iter()
        .map(|case| {
            let mut pair = [0; 16];
            pair[..8].copy_from_slice(&words::<8>(&case.a));
            pair[8..].copy_from_slice(&words::<8>(&case.b));
            pair
        })
        .collect();
    let reductions: Vec<[u32; 16]> = fixture
        .reductions
        .iter()
        .map(|case| words::<16>(&case.input))
        .collect();
    let messages: Vec<[u8; 64]> = (0..513)
        .map(|i| {
            if i == 0 {
                [0; 64]
            } else if i == 1 {
                [255; 64]
            } else {
                std::array::from_fn(|j| ((i * 137 + j * 113 + (i ^ j) * 19) & 255) as u8)
            }
        })
        .collect();
    let expected_hashes: Vec<[u8; 20]> = messages
        .iter()
        .map(|input| {
            let mut state = Keccak::v256();
            state.update(input);
            let mut digest = [0; 32];
            state.finalize(&mut digest);
            digest[12..].try_into().unwrap()
        })
        .collect();
    for curve in [Curve::Jacobian, Curve::Affine, Curve::Recurrence] {
        for width in [64, 255] {
            let mut gpu =
                Opencl::with_profile(device, true, None, fast_tuning(curve, width), profile)
                    .unwrap();
            gpu.self_test().unwrap();
            for (case, actual) in fixture
                .products
                .iter()
                .zip(profiling::field_vectors(&gpu, &product_inputs).unwrap())
            {
                for (op, expected) in [
                    &case.expected.add,
                    &case.expected.sub,
                    &case.expected.mul,
                    &case.expected.inverse,
                ]
                .iter()
                .enumerate()
                {
                    assert_eq!(&actual[op * 8..(op + 1) * 8], &words::<8>(expected));
                }
            }
            for (case, actual) in fixture
                .reductions
                .iter()
                .zip(profiling::bounded_reduction_vectors(&gpu, &reductions).unwrap())
            {
                assert_eq!(actual, words::<8>(&case.expected));
            }
            assert_eq!(
                profiling::ethereum_hash_vectors(&gpu, &messages).unwrap(),
                expected_hashes
            );
            assert_eq!(
                profiling::ethereum_word_hash_vectors(&gpu, &messages).unwrap(),
                expected_hashes
            );
            assert!(profiling::bounded_reduction_vectors(&gpu, &[]).is_err());
            assert!(profiling::bounded_reduction_vectors(&gpu, &vec![[0; 16]; 4097]).is_err());
            assert!(profiling::ethereum_word_hash_vectors(&gpu, &[]).is_err());
            let mut bad = [0; 16];
            bad[..8].copy_from_slice(&words::<8>(&fixture.prime));
            assert!(profiling::field_vectors(&gpu, &[bad]).is_err());
            for initial in [
                generator(),
                generator().negate(&secp256k1::Secp256k1::verification_only()),
            ] {
                for strategy in [SearchStrategy::Linear, SearchStrategy::EndomorphismV1] {
                    let mut j = job(profile, strategy, 3, 0);
                    if strategy == SearchStrategy::Linear {
                        j.schema = 1;
                    }
                    j.public_key = hex::encode(initial.serialize());
                    let target = public_at(&initial, Offset::from_u64(3)).unwrap().unwrap();
                    let target = hex::encode(profile.payload(&target).unwrap());
                    for (prefix, suffix) in [
                        (&target[..1], ""),
                        ("", &target[39..]),
                        (&target[..17], &target[17..]),
                        (&target[..], ""),
                    ] {
                        j.pattern = Pattern::for_profile(profile, prefix, suffix).unwrap();
                        let aligned = u32::from(j.width()) * 64;
                        let near_order =
                            WorkIndex::from_u64(29).difference(j.work_limit()).unwrap();
                        let ranges = [
                            (WorkIndex::ZERO, aligned),
                            (WorkIndex::from_u64(aligned.into()), aligned),
                            (WorkIndex::from_u64(u64::from(aligned) * 2), aligned),
                            (WorkIndex::from_u64(7), 37),
                            (WorkIndex::from_u64(44), 37),
                            (WorkIndex::from_u64(4097), 65),
                            (near_order, 29),
                            (WorkIndex::ZERO, 1),
                        ];
                        for (start, count) in ranges {
                            let range = Interval::new(start, count).unwrap();
                            let cancel = AtomicBool::new(false);
                            let expected = Cpu { index: 0 }.run(&j, &range, &cancel).unwrap();
                            let actual = gpu.run(&j, &range, &cancel).unwrap();
                            assert_eq!(
                                (actual.completed, actual.evaluated, actual.candidate),
                                (expected.completed, expected.evaluated, expected.candidate),
                                "{curve:?} width {width}, {strategy:?}, start {start:?}"
                            );
                        }
                        let canceled = gpu
                            .run(
                                &j,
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
            println!(
                "fast Ethereum {curve:?} width {width}: {}",
                gpu.diagnostics()
            );
        }
    }
}

// Append these imports/helpers/tests to tests/optimizations.rs after installing
// qualification-probes.cl and qualification-profiling.rs. Uses existing job().

#[test]
fn ethereum_word_wire_uses_exact_canonical_masks_without_touching_orbit_bytes() {
    use vanity_pro::backend::opencl::chain_gpu;
    let payload: [u8; 20] = std::array::from_fn(|i| (i * 113 + 29) as u8);
    let text = hex::encode(payload);
    for info in vanity_pro::chains::registry()
        .into_iter()
        .filter(|i| i.profile.is_evm())
    {
        let mut count = 0;
        for prefix_len in 0..=40 {
            for suffix_len in 0..=40 - prefix_len {
                if prefix_len + suffix_len == 0 {
                    continue;
                }
                let pattern = Pattern::for_profile(
                    info.profile,
                    &text[..prefix_len],
                    &text[40 - suffix_len..],
                )
                .unwrap();
                let compiled = pattern.compiled().unwrap();
                let wire = chain_gpu::wire(&pattern).unwrap();
                let nibbles: Vec<_> = pattern
                    .prefix
                    .bytes()
                    .chain(pattern.suffix.bytes())
                    .map(|b| if b <= b'9' { b - b'0' } else { b - b'a' + 10 })
                    .collect();
                assert_eq!(wire.len(), chain_gpu::WIRE_SIZE);
                assert_eq!(&wire[..nibbles.len()], nibbles);
                assert_eq!(&wire[64..84], compiled.mask);
                assert_eq!(&wire[84..104], compiled.value);
                assert!(wire[40..64].iter().all(|b| *b == 0));
                assert!(wire[104..484].iter().all(|b| *b == 0));
                assert_eq!(&wire[484..492], &[0; 8]);
                assert!(compiled.accepts_payload(&payload));
                let upper = Pattern::for_profile(
                    info.profile,
                    &format!("0X{}", pattern.prefix.to_uppercase()),
                    &pattern.suffix.to_uppercase(),
                )
                .unwrap();
                assert_eq!(chain_gpu::wire(&upper).unwrap(), wire);
                count += 1;
            }
        }
        assert_eq!(count, 860);
    }
}

#[test]
fn public_ethereum_word_wire_rejects_unvalidated_or_noncanonical_patterns() {
    use vanity_pro::backend::opencl::chain_gpu;
    for (prefix, suffix) in [
        (String::new(), String::new()),
        ("g".to_owned(), String::new()),
        ("A".to_owned(), String::new()),
        ("0x00".to_owned(), String::new()),
        ("é".to_owned(), String::new()),
        ("0".repeat(41), String::new()),
        ("0".repeat(20), "f".repeat(21)),
    ] {
        // Public fields and serde bypass the smart constructor: wire must
        // validate independently before any index, subtraction or nibble map.
        let pattern = Pattern {
            prefix,
            suffix,
            profile: Profile::default(),
        };
        assert!(chain_gpu::wire(&pattern).is_err(), "{pattern:?}");
    }
}

#[test]
fn independent_candidate_verification_rejects_a_mask_false_positive() {
    let profile = Profile::default();
    for branch in 0..6 {
        let mut j = job(profile, SearchStrategy::EndomorphismV1, 3, branch);
        let candidate = Candidate {
            offset: Offset::from_u64(3),
            transform: Transform::from_branch(branch).unwrap(),
            address: j.pattern.prefix.clone(),
        };
        candidate.verify(&j).unwrap();
        let mut wrong = j.pattern.prefix.as_bytes().to_vec();
        wrong[0] = if wrong[0] == b'0' { b'1' } else { b'0' };
        j.pattern =
            Pattern::for_profile(profile, std::str::from_utf8(&wrong).unwrap(), "").unwrap();
        assert!(candidate.verify(&j).is_err());
    }
}

#[test]
#[cfg(feature = "developer-tools")]
#[ignore = "requires physical OpenCL hardware; one program, all860 pattern length pairs, all6 transforms"]
fn ethereum_word_matcher_exhaustive_public_vectors_and_mask_mutations() {
    use vanity_pro::backend::opencl::{Curve, Opencl, chain_gpu, profiling};
    const CAPACITY: usize = 4096;
    fn record(payload: &[u8; 20], wire: &[u8], prefix: usize, suffix: usize) -> [u8; 520] {
        let mut out = [0; 520];
        out[..20].copy_from_slice(payload);
        out[20..512].copy_from_slice(wire);
        out[512..516].copy_from_slice(&(prefix as u32).to_le_bytes());
        out[516..520].copy_from_slice(&(suffix as u32).to_le_bytes());
        out
    }
    fn flush(gpu: &Opencl, records: &mut Vec<[u8; 520]>, expected: &mut Vec<[u32; 3]>) {
        if records.is_empty() {
            return;
        }
        assert_eq!(
            profiling::ethereum_word_match_vectors(gpu, records).unwrap(),
            *expected
        );
        records.clear();
        expected.clear();
    }
    fn add(
        gpu: &Opencl,
        records: &mut Vec<[u8; 520]>,
        expected: &mut Vec<[u32; 3]>,
        value: [u8; 520],
        decision: [u32; 3],
    ) {
        records.push(value);
        expected.push(decision);
        if records.len() == CAPACITY {
            flush(gpu, records, expected);
        }
    }
    let profile = Profile::default();
    let tuning = fast_tuning(Curve::Recurrence, 64);
    let mut gpu = Opencl::with_profile(nvidia_device(), true, None, tuning, profile).unwrap();
    gpu.self_test().unwrap();
    let mut records = Vec::with_capacity(CAPACITY);
    let mut expected = Vec::with_capacity(CAPACITY);
    let base = public_at(&generator(), Offset::from_u64(31))
        .unwrap()
        .unwrap();
    let mut canonical = 0usize;
    let mut mutations = 0usize;
    let mut tampered = 0usize;
    for branch in 0..6 {
        let point = Transform::from_branch(branch)
            .unwrap()
            .public(&base)
            .unwrap();
        let payload: [u8; 20] = profile.payload(&point).unwrap().try_into().unwrap();
        let text = hex::encode(payload);
        for prefix_len in 0..=40 {
            for suffix_len in 0..=40 - prefix_len {
                if prefix_len + suffix_len == 0 {
                    continue;
                }
                let pattern =
                    Pattern::for_profile(profile, &text[..prefix_len], &text[40 - suffix_len..])
                        .unwrap();
                let mut wire = chain_gpu::wire(&pattern).unwrap();
                // Matching must ignore every valid family metadata layout.
                // Width3 is only metadata in this direct matcher probe, not an
                // Ethereum persisted strategy or a changed candidate stream.
                wire[484] = [1, 3, 6][branch as usize % 3];
                wire[485] = branch % wire[484];
                wire[488..492].copy_from_slice(&(257u32 + u32::from(branch)).to_le_bytes());
                add(
                    &gpu,
                    &mut records,
                    &mut expected,
                    record(&payload, &wire, prefix_len, suffix_len),
                    [1, 1, 1],
                );
                canonical += 1;
                // Every nibble position, including all odd boundaries, is
                // independently changed; constrained/unconstrained expectations
                // come from the existing canonical CPU matcher.
                for pos in 0..40 {
                    let mut changed = payload;
                    changed[pos / 2] ^= if pos % 2 == 0 { 0x10 } else { 0x01 };
                    let accepted = u32::from(pattern.matches(&changed));
                    add(
                        &gpu,
                        &mut records,
                        &mut expected,
                        record(&changed, &wire, prefix_len, suffix_len),
                        [accepted, accepted, 1],
                    );
                    mutations += 1;
                }
                let pos = if prefix_len > 0 { 0 } else { 39 };
                let bit = if pos % 2 == 0 { 0x10 } else { 0x01 };
                // Value mutation: old nibble matcher accepts, raw word matcher
                // rejects, proving the new mask/value layout is actually used.
                let mut wrong_value = wire.clone();
                wrong_value[84 + pos / 2] ^= bit;
                add(
                    &gpu,
                    &mut records,
                    &mut expected,
                    record(&payload, &wrong_value, prefix_len, suffix_len),
                    [1, 0, 1],
                );
                // Cleared nibble mask: raw probe may report a false positive;
                // independent_candidate_verification above must still reject it.
                let mut cleared = wire.clone();
                cleared[64 + pos / 2] &= if pos % 2 == 0 { 0x0f } else { 0xf0 };
                let mut changed = payload;
                changed[pos / 2] ^= bit;
                add(
                    &gpu,
                    &mut records,
                    &mut expected,
                    record(&changed, &cleared, prefix_len, suffix_len),
                    [0, 1, 1],
                );
                tampered += 2;
            }
        }
    }
    for payload in [
        [0; 20],
        [255; 20],
        [0x10; 20],
        std::array::from_fn(|i| i as u8),
    ] {
        let text = hex::encode(payload);
        let pattern = Pattern::new(&text[..17], &text[17..]).unwrap();
        let wire = chain_gpu::wire(&pattern).unwrap();
        add(
            &gpu,
            &mut records,
            &mut expected,
            record(&payload, &wire, 17, 23),
            [1, 1, 1],
        );
    }
    flush(&gpu, &mut records, &mut expected);
    assert_eq!(canonical, 6 * 860);
    assert_eq!(mutations, 6 * 860 * 40);
    assert_eq!(tampered, 6 * 860 * 2);
    assert!(profiling::ethereum_word_match_vectors(&gpu, &[]).is_err());
    let mut bad = [0; 520];
    bad[512..516].copy_from_slice(&u32::MAX.to_le_bytes());
    assert!(profiling::ethereum_word_match_vectors(&gpu, &[bad]).is_err());
    println!(
        "word matcher: {canonical} positive, {mutations} nibble-mutation, {tampered} raw-mask-mutation vectors passed"
    );

    // Existing host-verified counters/selection remain authoritative. Exercise
    // each winning transform, odd prefix/suffix splits, partial-family tails,
    // and the independently verified canonical minimum hit on real public points.
    for branch in 0..6 {
        let mut j = job(profile, SearchStrategy::EndomorphismV1, 3, branch);
        let full = j.pattern.prefix.clone();
        j.pattern = Pattern::for_profile(profile, &full[..17], &full[17..]).unwrap();
        for start in [1, 7, 11] {
            let range = Interval::new(WorkIndex::from_u64(start), 37).unwrap();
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

#[test]
fn ethereum_specific_hash_flags_reject_non_evm_source_profiles() {
    use vanity_pro::backend::opencl::chain_gpu;
    use vanity_pro::chains::Chain;
    let profile = Profile::new(Chain::Warthog, None).unwrap();
    for tuning in [
        Tuning {
            word_match: true,
            address_keccak: true,
            tuned_keccak: true,
            ..Default::default()
        },
        Tuning {
            ternary_keccak: true,
            address_keccak: true,
            tuned_keccak: true,
            ..Default::default()
        },
    ] {
        assert!(
            chain_gpu::source(&tuning, profile)
                .unwrap_err()
                .to_string()
                .contains("EVM")
        );
    }
}

#[test]
#[ignore = "requires physical OpenCL hardware; bounded/canonical arithmetic in the three-variant Taproot family"]
fn fast_field_three_variant_taproot_parity() {
    use vanity_pro::chains::{AddressType, Chain};
    let profile = Profile::new(Chain::Bitcoin, Some(AddressType::P2tr)).unwrap();
    let tuning = Tuning {
        bounded_multiply: true,
        canonical_field: true,
        fast_field: true,
        curve: Curve::Recurrence,
        inversion_width: 64,
        work_group_size: 64,
        max_lanes: 32,
        interleaved_inverse: true,
        ..Default::default()
    };
    let mut gpu = Opencl::with_profile(nvidia_device(), true, None, tuning, profile).unwrap();
    gpu.self_test().unwrap();
    for initial in [
        generator(),
        generator().negate(&secp256k1::Secp256k1::verification_only()),
    ] {
        for branch in 0..3 {
            let mut j = job(profile, SearchStrategy::EndomorphismV1, 3, branch);
            j.public_key = hex::encode(initial.serialize());
            assert_eq!(j.width(), 3);
            let near_order = WorkIndex::from_u64(17).difference(j.work_limit()).unwrap();
            for start in [
                WorkIndex::from_u64(1),
                WorkIndex::from_u64(18),
                WorkIndex::from_u64(35),
                WorkIndex::ZERO,
                near_order,
            ] {
                let range = Interval::new(start, 17).unwrap();
                let cancel = AtomicBool::new(false);
                let expected = Cpu { index: 0 }.run(&j, &range, &cancel).unwrap();
                let actual = gpu.run(&j, &range, &cancel).unwrap();
                assert_eq!(
                    (actual.completed, actual.evaluated, actual.candidate),
                    (expected.completed, expected.evaluated, expected.candidate)
                );
            }
        }
    }
}
