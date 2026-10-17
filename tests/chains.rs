use serde::Deserialize;
use vanity_pro::{
    backend::{
        Compute,
        opencl::{Curve, Opencl, Tuning},
    },
    chains::{self, AddressType, Chain, KeyFamily, Profile},
    crypto::{self, Offset, Pattern},
    model::{JOB_SCHEMA, Job},
};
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
fn independent_sdk_address_vectors_and_matching() {
    let rows: Vectors = serde_json::from_str(include_str!("fixtures/chains-v4.json")).unwrap();
    for v in rows.vectors {
        let public = hex::decode(&v.public_key).unwrap();
        let payload = if v.profile.key_family() == KeyFamily::Secp256k1 {
            let p = secp256k1::PublicKey::from_slice(&public).unwrap();
            assert_eq!(v.profile.address(&p).unwrap(), v.address);
            v.profile.payload(&p).unwrap()
        } else {
            assert_eq!(v.profile.encode(&public).unwrap(), v.address);
            assert_eq!(
                chains::ed_public(v.profile, &v.address).unwrap().as_slice(),
                public
            );
            public
        };
        // Every legal prefix length, including checksum and final padding boundaries.
        for n in 1..=v.address.len() {
            let prefix = if v.profile.is_evm() {
                if n <= 2 {
                    continue;
                }
                v.address[..n].to_ascii_lowercase()
            } else {
                v.address[..n].to_string()
            };
            // Short incomplete network HRPs are UI labels, not user vanity text.
            if matches!(
                v.profile.encoding(),
                chains::Encoding::Bech32 { .. } | chains::Encoding::Cashaddr
            ) && n < v.profile.fixed_prefix().len()
            {
                continue;
            }
            let p = Pattern::for_profile(v.profile, &prefix, "")
                .unwrap_or_else(|e| panic!("{} {prefix}: {e:#}", v.profile.info().name));
            assert!(
                p.compiled().unwrap().accepts_payload(&payload),
                "lost legal prefix {prefix}"
            );
        }
        let p = Pattern::for_profile(v.profile, "", &v.address[v.address.len() - 4..]).unwrap();
        assert!(p.compiled().unwrap().accepts_payload(&payload));
    }
}
#[test]
fn official_bip341_output_keys() {
    let data: serde_json::Value =
        serde_json::from_str(include_str!("fixtures/bip341-wallet.json")).unwrap();
    let p = Profile::new(Chain::Bitcoin, Some(AddressType::P2tr)).unwrap();
    for row in data["scriptPubKey"].as_array().unwrap() {
        if !row["given"]["scriptTree"].is_null() {
            continue;
        }
        let x = hex::decode(row["given"]["internalPubkey"].as_str().unwrap()).unwrap();
        let mut bytes = vec![2];
        bytes.extend(x);
        let point = secp256k1::PublicKey::from_slice(&bytes).unwrap();
        let (out, tweak) = chains::taproot_output(&point).unwrap();
        assert_eq!(hex::encode(out), row["intermediary"]["tweakedPubkey"]);
        assert_eq!(
            hex::encode(tweak.to_be_bytes()),
            row["intermediary"]["tweak"]
        );
        assert_eq!(p.address(&point).unwrap(), row["expected"]["bip350Address"]);
    }
}
#[test]
fn rejects_bad_network_alphabet_case_padding_checksum() {
    for (chain, typ, prefix) in [
        (Chain::Solana, None, "Sol"),
        (
            Chain::Solana,
            None,
            "zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz",
        ),
        (Chain::Tron, None, "0abc"),
        (Chain::Bitcoin, Some(AddressType::P2wpkh), "tb1qabc"),
        (Chain::Bitcoin, Some(AddressType::P2wpkh), "bc1qABC"),
        (Chain::Stellar, None, "GZ"),
        (Chain::Algorand, None, "a"),
    ] {
        assert!(
            Pattern::for_profile(Profile::new(chain, typ).unwrap(), prefix, "").is_err(),
            "{prefix}"
        );
    }
    assert!(Pattern::for_profile(Profile::new(Chain::Algorand, None).unwrap(), "", "B").is_err());
    assert!(Profile::new(Chain::Dogecoin, Some(AddressType::P2tr)).is_err());
    let mut legacy = Job {
        strategy: vanity_pro::model::SearchStrategy::Linear,
        schema: 1,
        session_id: uuid::Uuid::nil(),
        public_key: crypto::GENERATOR.into(),
        pattern: Pattern::new("a", "").unwrap(),
    };
    let old = legacy.fingerprint().unwrap();
    assert!(!serde_json::to_string(&legacy).unwrap().contains("profile"));
    legacy.pattern =
        Pattern::for_profile(Profile::new(Chain::Tron, None).unwrap(), "T", "").unwrap();
    assert!(legacy.validate().is_err());
    assert!(!old.is_empty());
}
#[test]
fn base58_intervals_include_exact_boundaries() {
    for chain in [
        Chain::Bitcoin,
        Chain::Tron,
        Chain::Litecoin,
        Chain::Dogecoin,
        Chain::Xrp,
    ] {
        let p = Profile::new(chain, None).unwrap();
        for payload in [
            [0; 20],
            [255; 20],
            chains::hash160(&crypto::generator().serialize()),
        ] {
            let a = p.encode(&payload).unwrap();
            for n in 1..=a.len() {
                let c = Pattern::for_profile(p, &a[..n], "")
                    .unwrap()
                    .compiled()
                    .unwrap();
                assert!(c.accepts_payload(&payload));
                for (lo, hi) in &c.ranges {
                    for edge in [lo, hi] {
                        let mut bytes: [u8; 20] = edge.as_slice().try_into().unwrap();
                        for delta in [-1i16, 0, 1] {
                            let mut carry = delta;
                            for b in bytes.iter_mut().rev() {
                                let value = i16::from(*b) + carry;
                                *b = value as u8;
                                carry = if value < 0 {
                                    -1
                                } else if value > 255 {
                                    1
                                } else {
                                    0
                                };
                            }
                            if carry == 0 {
                                assert_eq!(
                                    c.accepts_payload(&bytes),
                                    p.encode(&bytes).unwrap().starts_with(&a[..n]),
                                    "{chain:?} {}",
                                    hex::encode(bytes)
                                );
                            }
                            bytes.copy_from_slice(edge);
                        }
                    }
                }
            }
        }
    }
}
#[test]
#[ignore = "requires physical OpenCL GPU; exercises production kernels and full payload probes"]
fn chain_gpu_matrix() {
    for info in chains::registry() {
        if !info.opencl || info.profile.is_evm() {
            continue;
        }
        println!("GPU qualification: {}", info.name);
        for curve in [Curve::Recurrence, Curve::Jacobian] {
            let tuning = Tuning {
                curve,
                fast_field: true,
                tuned_keccak: true,
                inversion_width: 32,
                max_lanes: 256,
                ..Tuning::default()
            };
            let mut gpu = Opencl::with_profile(0, true, None, tuning, info.profile).unwrap();
            gpu.self_test().unwrap();
            let address = info.profile.address(&crypto::generator()).unwrap();
            let job = Job {
                strategy: vanity_pro::model::SearchStrategy::Linear,
                schema: JOB_SCHEMA,
                session_id: uuid::Uuid::nil(),
                public_key: crypto::GENERATOR.into(),
                pattern: Pattern::for_profile(info.profile, &address, "").unwrap(),
            };
            let result = gpu
                .run(
                    &job,
                    &vanity_pro::model::Interval::new(Offset::ZERO, 33).unwrap(),
                    &std::sync::atomic::AtomicBool::new(false),
                )
                .unwrap();
            assert_eq!(result.candidate.unwrap().address, address);
        }
    }
}

#[test]
#[ignore = "requires physical GPU; all supported inversion widths on three hash/tweak families"]
fn chain_gpu_widths() {
    for profile in [
        Profile::new(Chain::Tron, None).unwrap(),
        Profile::new(Chain::Bitcoin, Some(AddressType::P2wpkh)).unwrap(),
        Profile::new(Chain::Bitcoin, Some(AddressType::P2tr)).unwrap(),
    ] {
        for width in [16, 32, 64, 128, 255, 256, 512, 1024] {
            println!(
                "GPU width qualification: {} / {}",
                profile.info().name,
                width
            );
            let tuning = Tuning {
                curve: Curve::Recurrence,
                fast_field: true,
                tuned_keccak: true,
                interleaved_inverse: true,
                inversion_width: width,
                max_lanes: 256,
                ..Tuning::default()
            };
            let mut gpu = Opencl::with_profile(0, true, None, tuning, profile).unwrap();
            gpu.self_test().unwrap();
        }
    }
}

#[test]
fn official_bip86_internal_output_and_address_vectors() {
    let source = include_str!("fixtures/bip86.mediawiki");
    let values = |name: &str| -> Vec<String> {
        source
            .lines()
            .filter_map(|line| line.trim().strip_prefix(name))
            .filter_map(|line| line.trim().strip_prefix('='))
            .map(|line| line.trim().to_owned())
            .collect()
    };
    let internal = values("internal_key");
    let outputs = values("output_key");
    let addresses = values("address");
    assert_eq!(internal.len(), 3);
    let profile = Profile::new(Chain::Bitcoin, Some(AddressType::P2tr)).unwrap();
    for ((x, output), address) in internal.iter().zip(outputs).zip(addresses) {
        let public =
            secp256k1::PublicKey::from_slice(&hex::decode(format!("02{x}")).unwrap()).unwrap();
        assert_eq!(
            hex::encode(chains::taproot_output(&public).unwrap().0),
            output
        );
        assert_eq!(profile.address(&public).unwrap(), address);
    }
}

#[test]
fn all_profiles_have_valid_complete_diagnostic_patterns() {
    let profiles = chains::registry();
    assert_eq!(profiles.len(), 21);
    for info in profiles {
        let p = info.profile;
        let address = p.diagnostic_address().unwrap();
        let pattern = Pattern::for_profile(p, &address, "").unwrap();
        pattern.validate().unwrap();
        let payload = match p.key_family() {
            KeyFamily::Secp256k1 => p.payload(&crypto::generator()).unwrap(),
            KeyFamily::Ed25519 => {
                let public = chains::ed_public(p, &address).unwrap();
                assert_eq!(
                    hex::encode(public),
                    "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
                );
                public.to_vec()
            }
        };
        assert!(pattern.compiled().unwrap().accepts_payload(&payload));
    }
}

#[test]
fn weak_ed25519_keys_preserve_variable_length_solana_prefixes() {
    for chain in [Chain::Solana, Chain::Stellar, Chain::Algorand] {
        let p = Profile::new(chain, None).unwrap();
        let mut identity = [0; 32];
        identity[0] = 1;
        for public in [[0; 32], identity] {
            let weak = p.encode(&public).unwrap();
            assert!(chains::ed_public(p, &weak).is_err());
            if chain == Chain::Solana && public == identity {
                // This 43-character address can also prefix 44-character addresses.
                // A prefix therefore does not constrain the key to the weak identity.
                assert_eq!(weak.len(), 43);
                let prefix = Pattern::for_profile(p, &weak, "").unwrap();
                assert!(
                    prefix
                        .compiled()
                        .unwrap()
                        .ranges
                        .iter()
                        .any(|(lo, hi)| lo < hi)
                );
            } else {
                assert!(Pattern::for_profile(p, &weak, "").is_err());
            }
        }
    }
}
