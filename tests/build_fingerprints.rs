//! Cache identities bind implementation bytes without shipping those bytes.
#[path = "../build_fingerprints.rs"]
mod fingerprints;
include!(concat!(
    env!("OUT_DIR"),
    "/implementation-fingerprint-inputs.rs"
));

#[test]
fn generated_identities_cover_all_declared_sources_and_build_context() {
    for (domain, inputs, declared, generated) in [
        (
            fingerprints::CALIBRATION_DOMAIN,
            CALIBRATION_INPUTS,
            fingerprints::CALIBRATION_SOURCES,
            env!("VANITY_CALIBRATION_IMPLEMENTATION"),
        ),
        (
            fingerprints::OPENCL_DOMAIN,
            OPENCL_INPUTS,
            fingerprints::OPENCL_SOURCES,
            env!("VANITY_OPENCL_IMPLEMENTATION"),
        ),
    ] {
        assert_eq!(
            inputs.iter().map(|(name, _)| *name).collect::<Vec<_>>(),
            declared
        );
        assert_eq!(
            fingerprints::digest(domain, inputs, BUILD_CONTEXT),
            generated
        );
        assert_eq!(generated.len(), 64);
        assert!(generated.bytes().all(|byte| byte.is_ascii_hexdigit()));
    }
    let context = |name| {
        BUILD_CONTEXT
            .iter()
            .find(|(key, _)| *key == name)
            .unwrap()
            .1
    };
    assert_eq!(context("compiler"), env!("VANITY_COMPILER"));
    assert_eq!(context("CARGO_CFG_TARGET_OS"), std::env::consts::OS);
    assert_eq!(context("CARGO_CFG_TARGET_ARCH"), std::env::consts::ARCH);
    assert_eq!(
        BUILD_CONTEXT
            .iter()
            .any(|(name, _)| *name == "CARGO_FEATURE_GUI"),
        cfg!(feature = "gui")
    );
}

#[test]
fn source_names_bytes_domains_and_context_cannot_share_an_identity() {
    let sources: &[(&str, &[u8])] = &[("a.rs", b"alpha"), ("b.rs", b"beta")];
    let context = [("target", "x86_64-linux"), ("features", "gui")];
    let base = fingerprints::digest("domain-a", sources, &context);
    assert_ne!(base, fingerprints::digest("domain-b", sources, &context));
    assert_ne!(
        base,
        fingerprints::digest(
            "domain-a",
            &[("other.rs", b"alpha"), ("b.rs", b"beta")],
            &context
        )
    );
    assert_ne!(
        base,
        fingerprints::digest(
            "domain-a",
            &[("a.rs", b"Alpha"), ("b.rs", b"beta")],
            &context
        )
    );
    for changed in [
        [("target", "x86_64-windows"), ("features", "gui")],
        [("target", "x86_64-linux"), ("features", "cli")],
        [("compiler", "x86_64-linux"), ("features", "gui")],
    ] {
        assert_ne!(base, fingerprints::digest("domain-a", sources, &changed));
    }
    // Length framing prevents boundary changes from preserving the same bytes.
    assert_ne!(
        fingerprints::digest("domain-a", &[("ab", b"c")], &[]),
        fingerprints::digest("domain-a", &[("a", b"bc")], &[])
    );
}
