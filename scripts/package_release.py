"""Package built binaries, documentation and actual dependency license texts.

Build tool only. Does not include wallets/seeds or perform network operations.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from package_inventory import (selected_files, manifest, validate_payload, write_archive, dependency_notices, safe_read,
                               require, release_variant, package_record, package_binaries)

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def metadata(platform, variant=None):
    variant = release_variant(platform, variant)
    target = "x86_64-pc-windows-msvc" if platform == "windows" else "x86_64-unknown-linux-gnu"
    command = ["cargo", "metadata", "--locked", "--offline", "--format-version", "1",
               "--filter-platform", target]
    if variant == "cli":
        command.append("--no-default-features")
    data = json.loads(subprocess.check_output(command, cwd=ROOT))
    # Cargo lists all lockfile packages even after filtering the target graph.
    # Distribute notices for this build's normal/build dependencies, not tests
    # or dependencies belonging exclusively to other operating systems.
    nodes = {node["id"]:node for node in data["resolve"]["nodes"]}
    selected, pending = set(), [data["resolve"]["root"]]
    while pending:
        current = pending.pop()
        if current in selected:
            continue
        selected.add(current)
        pending += [dep["pkg"] for dep in nodes[current]["deps"]
                    if any(kind["kind"] != "dev" for kind in dep["dep_kinds"])]
    data["packages"] = [package for package in data["packages"] if package["id"] in selected]
    return data


def licenses(packages, destination):
    rows = ["package\tversion\tSPDX license expression\trepository\tlicense files"]
    for package in sorted(packages, key=lambda p: (p["name"], p["version"])):
        if package["name"] == "vanity-pro":
            continue
        directory = Path(package["manifest_path"]).parent
        texts = [p for p in directory.rglob("*") if p.is_file() and not p.is_symlink()
                 and (p.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "UNLICENSE", "OFL", "UFL"))
                      or "LICENSE" in p.name.upper())]
        if package.get("license_file"):
            declared = directory / package["license_file"]
            if declared.is_file() and not declared.is_symlink() and declared not in texts:
                declared.relative_to(directory)
                texts.append(declared)
        if not texts:
            directory = ROOT / "licenses" / "crates" / f'{package["name"]}-{package["version"]}'
            texts = sorted(p for p in directory.glob("*") if p.is_file() and not p.is_symlink()
                           and p.name != 'SOURCE.json')
        if not texts:
            raise SystemExit(f'Missing license text: {package["name"]} {package["version"]}')
        copied = []
        for path in texts:
            if path.stat().st_size > 1024 * 1024:
                continue
            relative = Path(f'{package["name"]}-{package["version"]}') / path.relative_to(directory)
            out = destination / relative
            out.parent.mkdir(parents=True, exist_ok=True)
            payload = safe_read(directory, path.relative_to(directory).as_posix())
            validate_payload(str(relative), payload)
            out.write_bytes(payload)
            copied.append(relative.as_posix())
        rows.append("\t".join([package["name"], package["version"], package.get("license") or "see license file", package.get("repository") or "", ",".join(copied)]))
    (destination.parent / "DEPENDENCIES.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")


def build(platform, variant=None, binary=None, destination=None):
    variant = release_variant(platform, variant)
    data = metadata(platform, variant)
    version = next(p["version"] for p in data["packages"] if p["name"] == "vanity-pro")
    target_name = "windows-cli" if (platform, variant) == ("windows", "cli") else platform
    name = f"vanity-pro-{version}-{target_name}-x64"
    base = Path(destination) if destination else ROOT / "artifacts/releases"
    base.mkdir(parents=True, exist_ok=True)
    executable_names = package_binaries(platform, variant)
    executable = next(iter(executable_names))
    binary = Path(binary) if binary else ROOT / "target/release" / executable
    require(binary.is_file(), f"Missing built binary: {binary}")
    require(binary.name == executable, f"Expected {executable} for the {platform} {variant} package")
    approved = selected_files('release', ROOT)
    generated = executable_names | {'PACKAGE.json', 'DEPENDENCIES.tsv', 'SHA256SUMS'}
    require(not set(approved) & generated, 'Release policy overlaps generated package files')
    policy = {entry['path']: entry for entry in manifest('release', ROOT)}
    with tempfile.TemporaryDirectory(prefix='package-', dir=base) as staging:
        folder = Path(staging)
        payload = safe_read(binary.parent, binary.name)
        if platform == 'windows':
            from verify_release import pe
            require(pe(payload)['subsystem'] == (2 if variant == 'desktop' else 3),
                    'Executable subsystem differs from package variant')
        else:
            import struct
            require(len(payload) >= 20 and payload[:4] == b'\x7fELF' and payload[4] == 2
                    and struct.unpack_from('<H', payload, 18)[0] == 62, 'Expected ELF x64')
        (folder / executable).write_bytes(payload)
        os.chmod(folder / executable, 0o755)
        for relative, payload in approved.items():
            out = folder / relative
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(payload)
        (folder / 'PACKAGE.json').write_text(json.dumps(package_record(platform, variant), indent=2) + '\n', encoding='utf-8')
        licenses(data["packages"], folder / "licenses")
        files = {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}
        notices = dependency_notices(files['DEPENDENCIES.tsv'], ROOT, platform, variant)
        expected = set(approved) | executable_names | set(notices) | {'DEPENDENCIES.tsv', 'PACKAGE.json'}
        require(set(files) == expected, 'Staged release differs from the approved variant inventory')
        for relative, payload in files.items():
            if relative not in executable_names:
                validate_payload(relative, payload, policy.get(relative))
            if relative in notices:
                require(hashlib.sha256(payload).hexdigest() == notices[relative],
                        f'Dependency notice differs from trusted policy: {relative}')
        checksum = '\n'.join(f'{hashlib.sha256(payload).hexdigest()}  {relative}' for relative, payload in sorted(files.items()))
        files['SHA256SUMS'] = (checksum + '\n').encode('ascii')
        archive = base / f"{name}.zip"
        write_archive(archive, name, files, executable_names)
        archive_sha = digest(archive)
        (base / f"{name}.zip.sha256").write_text(f"{archive_sha}  {archive.name}\n", encoding='ascii')
        return {"archive": str(archive), "sha256": archive_sha, "platform": platform, "variant": variant,
                "binary_sha256": digest(folder / executable),
                "executables": {name: digest(folder / name) for name in sorted(executable_names)},
                "dependency_count": len(data["packages"]) - 1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=["windows", "linux"], required=True)
    parser.add_argument("--variant", choices=["desktop", "cli"], help="Windows defaults to desktop; Linux supports CLI only")
    parser.add_argument("--binary", type=Path, help="built executable for the selected variant")
    parser.add_argument("--output-dir", type=Path, help="destination for new artifacts (never overwrites an existing ZIP)")
    args = parser.parse_args()
    print(json.dumps(build(args.platform, args.variant, args.binary, args.output_dir)))


if __name__ == "__main__":
    main()
