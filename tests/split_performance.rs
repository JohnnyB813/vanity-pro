//! Ignored public fixtures for the ordinary-search versus split-worker comparison.
use std::path::PathBuf;
use uuid::Uuid;
use vanity_pro::{
    crypto::{Pattern, generator},
    model::{JOB_SCHEMA, Job, SearchStrategy},
    split::{self, SplitRequest},
    storage,
};

#[test]
#[ignore = "writes public-only performance fixtures to an explicitly selected new folder"]
fn write_public_split_performance_fixtures() {
    let output = std::env::var_os("VANITY_SPLIT_PERFORMANCE_FIXTURES")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(".tools/split-key/performance-fixtures")
        });
    assert!(
        !storage::exists(&output).unwrap(),
        "fixture output must be a new folder"
    );
    let request = SplitRequest {
        schema: 1,
        job: Job {
            schema: JOB_SCHEMA,
            session_id: Uuid::new_v4(),
            public_key: hex::encode(generator().serialize()),
            pattern: Pattern::new(&"0".repeat(40), "").unwrap(),
            strategy: SearchStrategy::Linear,
        },
    };
    request.validate().unwrap();
    storage::create_directory(&output, false).unwrap();
    storage::private(&output).unwrap();
    let worker = output.join("worker");
    let job = split::create_worker(&worker, &request, SearchStrategy::EndomorphismV1).unwrap();
    let ordinary = output.join("ordinary");
    storage::create_directory(&ordinary, false).unwrap();
    storage::private(&ordinary).unwrap();
    for name in ["job.json", "checkpoint.json"] {
        let bytes = storage::read_bytes(&worker.join(name)).unwrap();
        storage::write_bytes(&ordinary.join(name), &bytes, false).unwrap();
        assert_eq!(bytes, storage::read_bytes(&ordinary.join(name)).unwrap());
    }
    assert!(!worker.join("seed.keystore.json").exists());
    assert!(!ordinary.join("seed.keystore.json").exists());
    storage::write_json(
        &output.join("fixture.json"),
        &serde_json::json!({
            "schema": 1,
            "purpose": "public-only ordinary-search versus split-worker throughput comparison",
            "point": "secp256k1 generator; synthetic public input",
            "strategy": "endomorphism-v1",
            "profile": job.profile(),
            "pattern": job.pattern,
            "job_fingerprint": job.fingerprint().unwrap(),
            "request_fingerprint": request.fingerprint().unwrap(),
            "ordinary_template": "ordinary",
            "worker_template": "worker",
            "contains_private_material": false
        }),
        false,
    )
    .unwrap();
    println!("Public performance fixtures: {}", output.display());
}
