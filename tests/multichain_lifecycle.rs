//! All advertised profiles must traverse real CPU search, custody and finalization.
use std::sync::{Arc, atomic::AtomicBool};
use vanity_pro::{
    chains::{self, KeyFamily},
    coordinator::{self, Config, Mode},
    crypto::Pattern,
};

#[test]
fn all_registry_profiles_generate_recover_verify_and_export() {
    let temp = tempfile::tempdir().unwrap();
    for (index, info) in chains::registry().into_iter().enumerate() {
        let p = info.profile;
        let prefix = if p.is_evm() {
            "a"
        } else if p.fixed_prefix().is_empty() {
            "A"
        } else {
            p.fixed_prefix()
        };
        let pattern = Pattern::for_profile(p, prefix, "").unwrap();
        let session = temp.path().join(format!("session-{index}"));
        vanity_pro::initialize(&session, pattern.clone(), "synthetic-session-password").unwrap();
        let config = Config {
            mode: Mode::Cpu,
            threads: 2,
            max_candidates: Some(100_000),
            profile: Some(p),
            quiet: true,
            ..Config::default()
        };
        let cancel = Arc::new(AtomicBool::new(false));
        let progress = if p.key_family() == KeyFamily::Ed25519 {
            vanity_pro::search_ed25519(
                &session.join("job.json"),
                &config,
                cancel,
                "synthetic-session-password",
            )
            .unwrap()
        } else {
            coordinator::search(&session.join("job.json"), &config, cancel).unwrap()
        };
        let candidate = progress
            .candidate
            .expect("broad legal pattern must find a candidate");
        let wallet = temp.path().join(format!("wallet-{index}.json"));
        let address = vanity_pro::finalize(
            &session,
            &wallet,
            "synthetic-session-password",
            "synthetic-wallet-password",
        )
        .unwrap();
        assert_eq!(address, p.display_candidate(&candidate.address).unwrap());
        assert_eq!(
            vanity_pro::verify_wallet(&wallet, "synthetic-wallet-password", Some(&pattern))
                .unwrap(),
            address
        );
        let native = temp.path().join(format!("native-{index}.json"));
        assert_eq!(
            vanity_pro::export_native(&wallet, "synthetic-wallet-password", &native).unwrap(),
            address
        );
        assert!(vanity_pro::export_native(&wallet, "synthetic-wallet-password", &native).is_err());
    }
}
