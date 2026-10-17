"""Offline recovery/signing gates for synthetic wallets emitted by KeyManager tests.
Never point this at real user sessions: inputs must be explicit synthetic fixtures.
Only public addresses, transaction hashes, SDK versions and pass/fail are reported.
"""
import sys,json,hashlib,base64,time,importlib.metadata,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.tools/python-v4-validation'))
from nacl.bindings import crypto_aead_xchacha20poly1305_ietf_decrypt
from nacl.signing import SigningKey,VerifyKey
from eth_keyfile import decode_keyfile_json
from eth_keys import keys
from coincurve import PrivateKey
from bip_utils import EthAddrEncoder,TrxAddrEncoder,P2PKHAddrEncoder,P2WPKHAddrEncoder,P2TRAddrEncoder,BchP2PKHAddrEncoder,AtomAddrEncoder,XrpAddrEncoder
from embit import ec,script,transaction
from embit.descriptor.checksum import checksum
import base58

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--fixtures',type=Path,required=True)
parser.add_argument('--out',type=Path,required=True)
args=parser.parse_args()
PASSWORD=b'PUBLIC-SYNTHETIC-TEST-PASSWORD'
manifest=json.loads((args.fixtures/'manifest.json').read_text())
reports=[]
def digest(b):return hashlib.sha256(b).digest()
def derive_address(p,pub):
 c,t=p['chain'],p['address_type']
 if c in ['ethereum','bnb','polygon','arbitrum','optimism','base','avalanche']:return EthAddrEncoder.EncodeKey(pub)
 if c=='tron':return TrxAddrEncoder.EncodeKey(pub)
 if c=='bitcoin':return {'p2pkh':lambda:P2PKHAddrEncoder.EncodeKey(pub,net_ver=b'\0'),'p2wpkh':lambda:P2WPKHAddrEncoder.EncodeKey(pub,hrp='bc'),'p2tr':lambda:P2TRAddrEncoder.EncodeKey(pub,hrp='bc')}[t]()
 if c=='litecoin':return P2PKHAddrEncoder.EncodeKey(pub,net_ver=b'\x30')if t=='p2pkh'else P2WPKHAddrEncoder.EncodeKey(pub,hrp='ltc')
 if c=='dogecoin':return P2PKHAddrEncoder.EncodeKey(pub,net_ver=b'\x1e')
 if c=='bitcoin-cash':return BchP2PKHAddrEncoder.EncodeKey(pub,hrp='bitcoincash',net_ver=b'\0')
 if c=='cosmos':return AtomAddrEncoder.EncodeKey(pub,hrp='cosmos')
 if c=='xrp':return XrpAddrEncoder.EncodeKey(pub)
 raise AssertionError('unsupported secp fixture')
for row in manifest:
 p=row['profile'];chain=p['chain'];typ=p['address_type'];address=row['address'];store=json.loads(Path(row['wallet']).read_text());native=Path(row['native']).read_text();proofs=[];txhash=None
 if chain=='warthog':continue # Pinned Core/Wart interoperability uses validate_warthog_wallets.py.
 if 'format'in store:
  m=store['metadata'];assert m['profile']==p and m['address']==address and m['public_key']==row['public_key']
  derived=hashlib.pbkdf2_hmac('sha256',PASSWORD,bytes.fromhex(store['salt']),store['iterations'],32)
  aad=json.dumps(m,separators=(',',':'),ensure_ascii=False).encode()
  raw=crypto_aead_xchacha20poly1305_ietf_decrypt(bytes.fromhex(store['ciphertext']),aad,bytes.fromhex(store['nonce']),derived);assert len(raw)==32
  tampered=dict(m);tampered['role']='seed'
  try:crypto_aead_xchacha20poly1305_ietf_decrypt(bytes.fromhex(store['ciphertext']),json.dumps(tampered,separators=(',',':')).encode(),bytes.fromhex(store['nonce']),derived)
  except Exception:pass
  else:raise AssertionError('AEAD metadata tamper accepted')
  proofs+=['independent XChaCha20Poly1305 decrypt','metadata tamper rejected']
 else:
  raw=decode_keyfile_json(store,PASSWORD);assert raw.hex()==native
  binding=store['vanity_pro'];m=binding['metadata'];assert m['profile']==p and m['address']==address
  message=json.dumps([store['version'],store['id'],store['address'],store['crypto'],m],separators=(',',':')).encode()
  pub=keys.PrivateKey(raw).public_key;sig=keys.NonRecoverableSignature(bytes.fromhex(binding['signature']));assert pub.verify_msg_hash(digest(message),sig)
  proofs+=['eth-keyfile Web3 V3 import','independent metadata signature']
 if chain in ['solana','stellar','algorand']:
  public=bytes(SigningKey(raw).verify_key);assert public.hex()==row['public_key']
  if chain=='solana':
   from solders.keypair import Keypair
   from solders.hash import Hash
   from solders.system_program import transfer,TransferParams
   from solders.message import Message
   from solders.transaction import Transaction
   pair=Keypair.from_bytes(bytes(json.loads(native)));assert bytes(pair)==raw+public and str(pair.pubkey())==address
   instruction=transfer(TransferParams(from_pubkey=pair.pubkey(),to_pubkey=Keypair.from_seed(bytes(32)).pubkey(),lamports=1))
   msg=Message([instruction],pair.pubkey());tx=Transaction([pair],msg,Hash.default());tx.verify();txhash=str(tx.signatures[0]);proofs+=['solders 64-byte keypair import','signed Solana transfer verified']
  elif chain=='stellar':
   from stellar_sdk import Keypair,Account,TransactionBuilder,Network,Asset
   pair=Keypair.from_secret(native);assert pair.raw_secret_key()==raw and pair.public_key==address
   receiver=Keypair.from_raw_ed25519_seed(bytes(32)).public_key
   tx=TransactionBuilder(Account(address,1),Network.PUBLIC_NETWORK_PASSPHRASE,100).append_payment_op(receiver,Asset.native(),'1').set_timeout(300).build();tx.sign(pair);pair.verify(tx.hash(),tx.signatures[0].signature);txhash=tx.hash_hex();proofs+=['Stellar secret StrKey import','signed Stellar payment verified']
  else:
   from algosdk import account,transaction,encoding
   assert base64.b64decode(native)==raw+public and account.address_from_private_key(native)==address
   sp=transaction.SuggestedParams(fee=1000,first=1,last=1000,gh=base64.b64encode(bytes(32)).decode(),gen='mainnet-v1.0',flat_fee=True)
   tx=transaction.PaymentTxn(address,sp,address,1);signed=tx.sign(native)
   VerifyKey(public).verify(b'TX'+base64.b64decode(encoding.msgpack_encode(tx)),base64.b64decode(signed.signature));txhash=tx.get_txid();proofs+=['Algorand SDK base64 private-key import','signed Algorand payment verified']
 else:
  pub=PrivateKey(raw).public_key.format(compressed=True);assert pub.hex()==row['public_key'];assert derive_address(p,pub)==address
  if chain in ['bitcoin','litecoin','dogecoin','bitcoin-cash']:
   n=json.loads(native);assert n['address']==address and n['profile']==p
   decoded=base58.b58decode_check(n['wif']);assert decoded[0]=={'litecoin':176,'dogecoin':158}.get(chain,128)and decoded[-1]==1 and decoded[1:-1]==raw
   body,check=n['descriptor'].rsplit('#',1);assert checksum(body)==check
   k=ec.PrivateKey(raw);pk=k.get_public_key();recipient=script.p2wpkh(ec.PrivateKey(bytes.fromhex('00'*31+'01')).get_public_key())
   tx=transaction.Transaction(vin=[transaction.TransactionInput(bytes.fromhex('11'*32),0)],vout=[transaction.TransactionOutput(9000,recipient)])
   if typ=='p2tr':
    prev=script.p2tr(pk);assert prev.address()==address;h=tx.sighash_taproot(0,[prev],[10000]);sig=k.taproot_tweak().schnorr_sign(h);assert pk.taproot_tweak().schnorr_verify(sig,h)
    tx.vin[0].witness=script.Witness([sig.serialize()]);assert transaction.Transaction.parse(tx.serialize()).vin[0].witness.items[0]==sig.serialize();proofs+=['Taproot tr(WIF) recovery','BIP341 key-path spend Schnorr signature verified']
   else:
    prev=script.p2pkh(pk);h=tx.sighash_segwit(0,prev,10000)if typ=='p2wpkh'else tx.sighash_legacy(0,prev);sig=k.sign(h);assert pk.verify(sig,h);proofs+=['compressed network WIF import','BIP380 descriptor checksum',('independent ECDSA key ownership; BCH VM spend in v0.4-bch-spend.json' if chain=='bitcoin-cash' else 'independent ECDSA spend signature verified')]
   txhash=tx.txid().hex()
  elif chain=='tron':
   from tronpy.keys import PrivateKey as TronKey,Signature
   from tronpy.tron import Transaction
   from tronpy.proto.transaction import calculate_txid_from_raw_data
   k=TronKey(bytes.fromhex(native));assert k.to_bytes()==raw and k.public_key.to_base58check_address()==address
   raw_data={'timestamp':int(time.time()*1000),'expiration':int(time.time()*1000)+60000,'ref_block_bytes':'0001','ref_block_hash':'11'*8,'contract':[{'type':'TransferContract','parameter':{'type_url':'type.googleapis.com/protocol.TransferContract','value':{'owner_address':k.public_key.to_hex_address(),'to_address':k.public_key.to_hex_address(),'amount':1}}}]}
   txid=calculate_txid_from_raw_data(raw_data);tx=Transaction(raw_data,txid=txid,permission=None).sign(k);assert Signature(bytes.fromhex(tx.to_json()['signature'][0])).verify_msg_hash(bytes.fromhex(txid),k.public_key);txhash=txid;proofs+=['tronpy raw-key import','signed TRON transfer verified']
  elif chain=='xrp':
   from xrpl.wallet import Wallet
   from xrpl.constants import CryptoAlgorithm
   from xrpl.models.transactions import Payment
   from xrpl.transaction import sign
   from xrpl.core.binarycodec import encode_for_signing
   from xrpl.core.keypairs import is_valid_message
   wallet=Wallet(public_key=pub.hex().upper(),private_key=native.upper(),algorithm=CryptoAlgorithm.SECP256K1);assert wallet.classic_address==address and wallet.seed is None
   tx=sign(Payment(account=address,destination=XrpAddrEncoder.EncodeKey(PrivateKey((1).to_bytes(32,'big')).public_key.format()),amount='1',fee='12',sequence=1,last_ledger_sequence=100),wallet);data=tx.to_xrpl();signature=bytes.fromhex(data.pop('TxnSignature'));assert is_valid_message(bytes.fromhex(encode_for_signing(data)),signature,pub.hex().upper());txhash=digest(bytes.fromhex(encode_for_signing(data))).hex();proofs+=['xrpl-py raw Wallet import (no family seed)','signed XRPL Payment verified']
  elif chain=='cosmos':
   from cosmpy.crypto.keypairs import PrivateKey as CosmosKey
   from cosmpy.aerial.wallet import LocalWallet
   from cosmpy.aerial.tx import Transaction,SigningCfg,TxFee
   from cosmpy.protos.cosmos.bank.v1beta1.tx_pb2 import MsgSend
   from cosmpy.protos.cosmos.base.v1beta1.coin_pb2 import Coin
   from cosmpy.protos.cosmos.tx.v1beta1.tx_pb2 import SignDoc
   k=CosmosKey(bytes.fromhex(native));wallet=LocalWallet(k,prefix='cosmos');assert str(wallet.address())==address
   tx=Transaction().add_message(MsgSend(from_address=address,to_address=address,amount=[Coin(denom='uatom',amount='1')])).seal(SigningCfg.direct(k.public_key,1),TxFee('1uatom',200000)).sign(wallet.signer(),'cosmoshub-4',1,deterministic=True).complete();doc=SignDoc(body_bytes=tx.tx.body.SerializeToString(),auth_info_bytes=tx.tx.auth_info.SerializeToString(),chain_id='cosmoshub-4',account_number=1);assert k.public_key.verify(doc.SerializeToString(),tx.tx.signatures[0]);txhash=digest(tx.tx.SerializeToString()).hex();proofs+=['CosmPy raw-key wallet import','Cosmos SIGN_MODE_DIRECT transaction verified']
  else:
   key=keys.PrivateKey(raw);h=digest(b'Vanity Pro v4 independent EVM signing');sig=key.sign_msg_hash(h);assert sig.recover_public_key_from_msg_hash(h)==key.public_key;proofs+=['eth-keys signing and public-key recovery']
 reports.append(dict(profile=p,address=address,checks=proofs,offline_transaction_hash=txhash))
versions={name:importlib.metadata.version(name)for name in ['bip-utils','embit','tronpy','xrpl-py','cosmpy','solders','stellar-sdk','py-algorand-sdk','eth-keyfile','eth-keys','PyNaCl']}
report=dict(scope='Synthetic offline import, recovery and signing; no transactions broadcast',profiles_passed=len(reports),sdk_versions=versions,profiles=reports)
out=args.out;out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'profiles_passed':len(reports),'report':str(out)}))
