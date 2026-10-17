"""Reproduce public v0.4 vectors using separately implemented SDKs. No live keys."""
import sys,json,hashlib,urllib.request,importlib.metadata
from pathlib import Path
sys.path.insert(0,str(Path('.tools/python-v4-validation').resolve()))
from bip_utils import P2PKHAddrEncoder,P2WPKHAddrEncoder,P2TRAddrEncoder,BchP2PKHAddrEncoder,XrpAddrEncoder,AtomAddrEncoder,EthAddrEncoder,TrxAddrEncoder,SolAddrEncoder
from coincurve import PrivateKey
from nacl.signing import SigningKey
from stellar_sdk import Keypair
from algosdk import account
import base64
rows=[]
for n in [1,2,3,7,42,255,65537]:
 pub=PrivateKey(n.to_bytes(32,'big')).public_key.format(compressed=True)
 for chain,typ,address in [
  ('ethereum','eoa',EthAddrEncoder.EncodeKey(pub)),
  ('tron','eoa',TrxAddrEncoder.EncodeKey(pub)),
  ('bitcoin','p2pkh',P2PKHAddrEncoder.EncodeKey(pub,net_ver=b'\0')),
  ('bitcoin','p2wpkh',P2WPKHAddrEncoder.EncodeKey(pub,hrp='bc')),
  ('bitcoin','p2tr',P2TRAddrEncoder.EncodeKey(pub,hrp='bc')),
  ('litecoin','p2pkh',P2PKHAddrEncoder.EncodeKey(pub,net_ver=b'\x30')),
  ('litecoin','p2wpkh',P2WPKHAddrEncoder.EncodeKey(pub,hrp='ltc')),
  ('dogecoin','p2pkh',P2PKHAddrEncoder.EncodeKey(pub,net_ver=b'\x1e')),
  ('bitcoin-cash','cashaddr',BchP2PKHAddrEncoder.EncodeKey(pub,hrp='bitcoincash',net_ver=b'\0')),
  ('cosmos','account',AtomAddrEncoder.EncodeKey(pub,hrp='cosmos')),
  ('xrp','classic',XrpAddrEncoder.EncodeKey(pub)),
 ]:rows.append(dict(profile=dict(chain=chain,network='mainnet',address_type=typ),public_key=pub.hex(),address=address))
for seed in [bytes(32),bytes(range(32)),bytes.fromhex('9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60')]:
 pub=bytes(SigningKey(seed).verify_key)
 for chain,address in [('solana',SolAddrEncoder.EncodeKey(pub)),('stellar',Keypair.from_raw_ed25519_seed(seed).public_key),('algorand',account.address_from_private_key(base64.b64encode(seed+pub).decode()))]:
  rows.append(dict(profile=dict(chain=chain,network='mainnet',address_type='ed25519'),public_key=pub.hex(),address=address))
versions={n:importlib.metadata.version(n)for n in ['bip-utils','coincurve','pynacl','stellar-sdk','py-algorand-sdk']}
Path('tests/fixtures/chains-v4.json').write_text(json.dumps(dict(provenance='scripts/chain_vectors.py; public test keys only',sdk_versions=versions,vectors=rows),indent=2)+'\n',encoding='utf-8')
# Pin official BIP341 vectors by the repository's immutable commit ID.
headers={'User-Agent':'Vanity-Pro-vector-validation'}
req=urllib.request.Request('https://api.github.com/repos/bitcoin/bips/commits?path=bip-0341/wallet-test-vectors.json&per_page=1',headers=headers)
commit=json.load(urllib.request.urlopen(req))[0]['sha']
url=f'https://raw.githubusercontent.com/bitcoin/bips/{commit}/bip-0341/wallet-test-vectors.json'
raw=urllib.request.urlopen(url).read();Path('tests/fixtures/bip341-wallet.json').write_bytes(raw)
Path('tests/fixtures/bip341-source.json').write_text(json.dumps({'url':url,'sha256':hashlib.sha256(raw).hexdigest(),'license':'BSD-3-Clause (BIP341 at pinned revision)'},indent=2)+'\n',encoding='utf-8')
print(json.dumps({'public_vectors':len(rows),'official_BIP341_commit':commit,'sdk_versions':versions}))
