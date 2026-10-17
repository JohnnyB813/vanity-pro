"""Offline Warthog qualification using pinned upstream source and synthetic keys.

Requires the upstream Core CLI, the tests/reference payment adapter linked with
Core, and the unmodified Wart Dapp utils.py. Run in a network-disabled environment.
Private exports and generated reports must remain outside distributable archives.
"""
import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import tempfile
from unittest.mock import patch

CORE_REVISION = '54403b863c2cbd47da2e1414a0362a4c8bf01a03'
DAPP_REVISION = '9ecf315d5faffd18bd4b974e777be6205f68f29a'
DAPP_SHA256 = '4020475430e9c9e16440ea284bd63e194ca56b40eabcbfc5835777440427cba0'
PROFILE = {'chain':'warthog','network':'mainnet','address_type':'account'}
PASSWORD = b'PUBLIC-SYNTHETIC-WARTHOG-PASSWORD'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_dapp(path):
    require(hashlib.sha256(path.read_bytes()).hexdigest() == DAPP_SHA256,
            'Wart Dapp helper differs from the pinned source')
    spec = importlib.util.spec_from_file_location('warthog_reference_dapp', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def public_vectors(dapp):
    from ecdsa import SECP256k1
    scalars = [1,2,3,7,42,255,65537,SECP256k1.order-1]
    rows = []
    for scalar in scalars:
        address, key = dapp.wallet_from_pkhex(scalar.to_bytes(32, 'big').hex())
        rows.append({'public_key':key.get_verifying_key().to_string('compressed').hex(),
                     'address':address})
    return {'profile':PROFILE, 'provenance':{
        'core_revision':CORE_REVISION, 'wart_dapp_revision':DAPP_REVISION,
        'wart_dapp_utils_sha256':DAPP_SHA256,
        'method':'unmodified Wart Dapp wallet_from_pkhex; published synthetic scalar sequence in validation script'},
        'vectors':rows}


def qualify(args, dapp):
    from nacl.bindings import crypto_aead_xchacha20poly1305_ietf_decrypt
    manifest = json.loads((args.fixtures/'manifest.json').read_bytes())
    require(manifest.get('synthetic') is True and manifest.get('profile') == PROFILE,
            'Only explicit synthetic Warthog fixture manifests are accepted')
    require(len(manifest['wallets']) == 4, 'Expected three edge keys and one actual CPU-search export')
    rows = []
    for row in manifest['wallets']:
        require(re.fullmatch(r'case-[0-9]+', row['case']), 'Invalid synthetic fixture case')
        folder = args.fixtures/row['case']
        native_path = folder/'wallet.json'
        native = json.loads(native_path.read_bytes())
        encrypted = json.loads((folder/'encrypted.json').read_bytes())
        require(set(native) == {'address','privateKey','publicKey'}, 'Invalid Core wallet fields')
        require(re.fullmatch('[0-9a-f]{64}', native['privateKey'])
                and re.fullmatch('[0-9a-f]{66}', native['publicKey'])
                and re.fullmatch('[0-9a-f]{48}', native['address']), 'Noncanonical native field width or case')
        metadata = encrypted['metadata']
        require(metadata['profile'] == PROFILE and metadata['role'] == 'wallet'
                and metadata['address'] == native['address'] == row['address']
                and metadata['public_key'] == native['publicKey'] == row['public_key'], 'Wallet binding mismatch')
        derived = hashlib.pbkdf2_hmac('sha256',PASSWORD,bytes.fromhex(encrypted['salt']),encrypted['iterations'],32)
        aad = json.dumps(metadata,separators=(',',':'),ensure_ascii=False).encode()
        raw = crypto_aead_xchacha20poly1305_ietf_decrypt(bytes.fromhex(encrypted['ciphertext']),aad,
            bytes.fromhex(encrypted['nonce']),derived)
        require(raw == bytes.fromhex(native['privateKey']), 'Independent encrypted wallet recovery failed')
        address, key = dapp.wallet_from_pkhex(native['privateKey'])
        require(address == native['address'] and key.get_verifying_key().to_string('compressed').hex() == native['publicKey'],
                'Wart Dapp private-key import mismatch')
        sealed, salt = dapp.encrypt_pk(native['privateKey'],'synthetic-dapp-password')
        require(dapp.decrypt_pk(sealed,'synthetic-dapp-password',salt) == native['privateKey'],
                'Wart Dapp encrypted storage roundtrip failed')
        imported = subprocess.run([str(args.core_wallet),'-a','-f',str(native_path)],capture_output=True,text=True,check=True)
        require(imported.stdout.strip() == address, 'Core CLI wallet import mismatch')
        with tempfile.TemporaryDirectory(prefix='warthog-negative-') as directory:
            changed = dict(native)
            changed['publicKey'] = public_vectors(dapp)['vectors'][1]['public_key']
            bad = Path(directory)/'wallet.json'
            bad.write_text(json.dumps(changed),encoding='utf-8')
            failure = subprocess.run([str(args.core_wallet),'-a','-f',str(bad)],capture_output=True,text=True)
            require(failure.returncode != 0, 'Core CLI accepted an inconsistent native wallet')
        pin_hash = hashlib.sha256(b'Vanity Pro synthetic mainnet pin').hexdigest()
        recipient = public_vectors(dapp)['vectors'][1]['address']
        captured = {}
        class Response:
            def __init__(self, data):
                self.content = json.dumps(data).encode()
                self.data = data
            def json(self):
                return self.data
        def get(url):
            if url.endswith('/chain/head'):
                return Response({'data':{'pinHash':pin_hash,'pinHeight':32}})
            require(url.endswith('/tools/encode16bit/from_e8/1'),'Unexpected offline RPC')
            return Response({'data':{'roundedE8':1}})
        def post(url, json):
            require(url.endswith('/transaction/add'),'Unexpected offline RPC')
            captured.update(json)
            return Response({'synthetic':True})
        # These callbacks intercept every request; no node or transaction broadcast.
        with patch.object(dapp.requests,'get',get), patch.object(dapp.requests,'post',post), patch.object(dapp,'randint',return_value=7):
            dapp.send_tx(recipient,100000000,1,key,'http://offline.invalid')
        signature = bytes.fromhex(captured['signature65'])
        # Core CompactUInt::compact(1 E8) is zero; tx_hash expands it to u64 1.
        wire = (32).to_bytes(4,'big')+(7).to_bytes(4,'big')+bytes(3)+bytes(2)+bytes.fromhex(recipient)[:20]+(100000000).to_bytes(8,'big')+signature
        request = {'wire':wire.hex(),'pinHash':pin_hash,'sender':address}
        def core_verify(value):
            result = subprocess.run([str(args.core_payment_verifier)],input=json.dumps(value),capture_output=True,text=True,check=True)
            return json.loads(result.stdout)
        proof = core_verify(request)
        expected_digest = hashlib.sha256(bytes.fromhex(pin_hash)+wire[:11]+(1).to_bytes(8,'big')+wire[13:41]).hexdigest()
        require(proof.get('valid') is True and proof.get('digest') == expected_digest,
                'Core mainnet payment signature verification failed')
        damaged = bytearray(wire)
        damaged[40] ^= 1
        require(core_verify({**request,'wire':damaged.hex()}).get('valid') is False,
                'Core accepted a payment with a changed amount')
        rows.append({'address':address,'public_key':native['publicKey'],'offline_payment_digest':expected_digest,
                     'checks':['independent encrypted recovery','Core CLI JSON import','Core rejects inconsistent wallet',
                               'Wart Dapp private-key import and encrypted roundtrip','Core verifies Dapp mainnet payment',
                               'Core rejects altered payment']})
    require(json.loads((args.fixtures/'case-0/wallet.json').read_bytes())['privateKey'] == '0'*63+'1',
            'Leading-zero scalar fixture was lost')
    return {'scope':'synthetic offline mainnet import and signing; no broadcasts',
            'core_revision':CORE_REVISION,'wart_dapp_revision':DAPP_REVISION,'wart_dapp_utils_sha256':DAPP_SHA256,
            'core_wallet_sha256':hashlib.sha256(args.core_wallet.read_bytes()).hexdigest(),
            'core_payment_verifier_sha256':hashlib.sha256(args.core_payment_verifier.read_bytes()).hexdigest(),
            'versions':{name:importlib.metadata.version(name) for name in ['ecdsa','pycoin','cryptography','pycryptodomex','pynacl']},
            'wallets_passed':len(rows),'wallets':rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dapp-source',type=Path,required=True)
    commands = parser.add_subparsers(dest='command',required=True)
    vectors = commands.add_parser('vectors')
    vectors.add_argument('--out',type=Path,required=True)
    check = commands.add_parser('qualify')
    check.add_argument('--fixtures',type=Path,required=True)
    check.add_argument('--core-wallet',type=Path,required=True)
    check.add_argument('--core-payment-verifier',type=Path,required=True)
    check.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    dapp = load_dapp(args.dapp_source)
    report = public_vectors(dapp) if args.command == 'vectors' else qualify(args,dapp)
    args.out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({'report':str(args.out),'vectors':len(report['vectors'])} if args.command == 'vectors'
                     else {'report':str(args.out),'wallets_passed':report['wallets_passed']}))


if __name__ == '__main__':
    main()
