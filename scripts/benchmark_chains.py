"""Sequential public workload qualification; never reads or creates wallet keys.

Run after builds/tests finish, with other GPU searches paused. Raw CLI JSON reports
and commands retain exact profile, candidate counts, wall durations and diagnostics.
"""
import argparse, datetime, hashlib, json, os, statistics, subprocess, time
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def telemetry():
    try:
        return subprocess.check_output(['nvidia-smi', '--query-gpu=name,driver_version,temperature.gpu,power.draw,clocks.sm,clocks.mem,pstate,utilization.gpu', '--format=csv,noheader'], text=True, timeout=10).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def rates(report):
    measurements = report['measurements']
    if measurements and 'per_second' in measurements[0]:
        return [x['per_second'] for x in measurements]
    return [sum(worker['runs'][i]['per_second'] for worker in measurements)
            for i in range(report['runs'])]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--out', type=Path, default=Path('docs/reports/v0.4-performance'))
    parser.add_argument('--phase', choices=['all','benchmarks','comparison','soaks'], default='all')
    args = parser.parse_args()
    binary = args.binary.resolve()
    baseline = args.baseline.resolve()
    root = args.out
    root.mkdir(parents=True, exist_ok=True)
    hardware = telemetry()
    version = subprocess.check_output([binary, '--version'], text=True).strip()
    assert version.endswith('0.4.0'), version
    profiles = json.loads(subprocess.check_output([binary, 'chains'], text=True))
    index_path = root / 'index.json'
    index = json.loads(index_path.read_text()) if index_path.exists() else {
        'date_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'binary_sha256': sha(binary), 'baseline_sha256': sha(baseline),
        'method': 'Sequential CPU/GPU processes; no hybrid; startup and self-test excluded from reported measured rates. CPU aggregate sums aligned worker rates. No universal-chain throughput assumption.',
        'initial_telemetry': hardware, 'logical_processors': os.cpu_count(), 'jobs': []}
    assert index['binary_sha256'] == sha(binary), 'Existing reports belong to a different binary'
    gpu = ['--devices','0','--batch-size','4194304','--gpu-manual',
        '--gpu-curve','recurrence','--fast-field','--gpu-tuned-keccak','--gpu-lanes','4194304',
        '--inversion-width','255','--work-group-size','64','--gpu-poll-microseconds','0',
        '--gpu-interleaved-inverse']

    def run(label, exe, profile, backend, seconds=3, warmup=1, runs=3, legacy=False):
        if any(x['label']==label for x in index['jobs']):
            print('Retained '+label, flush=True)
            return
        output = root / (label+'.json')
        command = [str(exe),'benchmark','--backend',backend,'--seconds',str(seconds),
                   '--warmup',str(warmup),'--runs',str(runs),'--out',str(output)]
        if not legacy:
            command += ['--chain',profile['chain'],'--type',profile['address_type']]
        command += gpu if backend=='opencl' else ['--threads',str(os.cpu_count()),'--batch-size','32768']
        before = telemetry()
        started = time.monotonic()
        print('Starting '+label, flush=True)
        with (root/(label+'.log')).open('w', encoding='utf-8') as log:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=1800)
        if result.returncode:
            raise SystemExit(f'{label} failed; inspect its log')
        report = json.loads(output.read_text())
        actual = rates(report)
        row = {'label':label,'command':command,'profile':profile,'backend':backend,
            'binary_sha256':sha(exe),'report_sha256':sha(output),'wall_seconds':time.monotonic()-started,
            'measured_rates':actual,'median_per_second':statistics.median(actual),
            'telemetry_before':before,'telemetry_after':telemetry()}
        index['jobs'].append(row)
        index_path.write_text(json.dumps(index,indent=2)+'\n',encoding='utf-8')
        print(f"Completed {label}: {row['median_per_second']:.3f} candidates/s",flush=True)

    eth = {'chain':'ethereum','network':'mainnet','address_type':'eoa'}
    if args.phase in ['all','comparison']:
        run('comparison-v03',baseline,eth,'opencl',20,8,3,legacy=True)
        run('comparison-v04',binary,eth,'opencl',20,8,3)
    if args.phase in ['all','benchmarks']:
        for info in profiles:
            profile = info['profile']
            label = profile['chain']+'-'+profile['address_type']
            run(label+'-cpu',binary,profile,'cpu')
            if info['opencl']:
                run(label+'-opencl',binary,profile,'opencl')
    if args.phase in ['all','soaks']:
        for chain,typ,backend,seconds in [('ethereum','eoa','opencl',300),
            ('tron','eoa','opencl',60),('bitcoin','p2wpkh','opencl',60),
            ('bitcoin','p2tr','opencl',60),('solana','ed25519','cpu',60),
            ('stellar','ed25519','cpu',60),('algorand','ed25519','cpu',60)]:
            run('soak-'+chain+'-'+typ,binary,{'chain':chain,'network':'mainnet','address_type':typ},backend,seconds,3,1)
    print('Qualification phase complete',flush=True)

if __name__=='__main__':
    main()
