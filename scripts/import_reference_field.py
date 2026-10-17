"""Import only MIT-licensed public field helpers from the pinned 1miner source.

Creates new files and refuses to overwrite an existing implementation. Curve,
offset walk, initialization, RNG and result-handling code are intentionally not
imported. Local correctness fixes are applied separately as reviewable patches.
"""
import hashlib
from pathlib import Path

root = Path(__file__).resolve().parents[1]
reference = root/".tools/1miner"
source_path = reference/"kernels/opencl/profanity.cl"
raw = source_path.read_bytes()
assert hashlib.sha256(raw).hexdigest() == "0ff430cd86b6f482352e028971c121b5ad99827dbd6f286418546e95f6a82a28"
source = raw.decode().replace("\r\n", "\n")
start = source.index("#define MP_WORDS 8")
end = source.index("/* ------------------------------------------------------------------------ */\n/* Elliptic point", start)
field = source[start:end]
assert "point_add" not in field and "profanity_init" not in field
output = root/"kernels/fast_field.cl"
assert not output.exists(), "Review/edit an existing implementation normally"
output.write_text("/* MIT-derived public field helpers. See licenses/1miner-MIT.txt and\n"
                  " * docs/KERNEL-PROVENANCE.md. Imported from 1miner d698053e85a152c1749e7cb55c859d0d5fa9eac7.\n"
                  " * Original authors include 1inch, Johan Gustafsson and Rodrigo Madera.\n"
                  " * Local normalization/carry fixes are documented separately.\n */\n"+field)
licenses = root/"licenses"
licenses.mkdir(exist_ok=True)
destination = licenses/"1miner-MIT.txt"
assert not destination.exists()
destination.write_bytes((reference/"LICENSE").read_bytes())
print("Created field-only import and its MIT notice; upstream repository unchanged")
