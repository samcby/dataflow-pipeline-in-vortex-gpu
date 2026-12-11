"""Reuse the chain pilot's numerical reference, launch checks and ABI."""
import sys
from pathlib import Path

out = Path(sys.argv[1])
base = Path(__file__).resolve().parents[2] / "dual_gemm_chain"
text = (base / "main.cpp").read_text()
for before, after in [
    ('const bool split = mode == "split";','const bool split = false;'),
    ('(!split && mode != "local")','(mode != "intra")'),
    ('split ? "split" : "local_chain"','"intra"'),
    ('li.block_dim[0] = width * threads;','li.block_dim[0] = (width + 2) * threads;'),
    ('li.lmem_size = (cta_m + cfg::xtileN) * cfg::tileK * sizeof(uint16_t) + slot_words * sizeof(hidden_word);',
     'li.lmem_size = 2 * (cta_m + cfg::xtileN) * cfg::tileK * sizeof(uint16_t) + slot_words * (sizeof(float) + sizeof(uint16_t));'),
]:
    assert text.count(before) == 1, before
    text = text.replace(before, after)
(out / "main.cpp").write_text(text)
for name in ("common.h", "Makefile"):
    (out / name).write_bytes((base / name).read_bytes())
