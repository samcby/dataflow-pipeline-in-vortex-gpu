"""Use the pilot's verified host, queue protocol and numerical reference verbatim.
Add ping-pong DXA prefetch to the four shared GEMM warps on both mappings.
"""
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
base = here.parent.parent / 'dual_gemm_chain'
dst = Path(sys.argv[1])
dst.mkdir(exist_ok=True, parents=True)
for name in ('common.h','Makefile'):
    (dst/name).write_bytes((base/name).read_bytes())
host=(base/'main.cpp').read_text()
old='li.lmem_size = (cta_m + cfg::xtileN)'
assert host.count(old)==1
(dst/'main.cpp').write_text(host.replace(old,'li.lmem_size = 2 * (cta_m + cfg::xtileN)'))
source=(base/'kernel.cpp').read_text()
source=source.replace('(__local_mem()) + kInputElements);','(__local_mem()) + 2 * kInputElements);')
start=source.index('static void layer(')
end=source.index('    if (second) {',start)
suffix=source[end:]
pre=r'''
static inline void prefetch(uint32_t tile, bool second, uint32_t k, uint32_t bar, ctx::input_t* buf) {
  vx_barrier_expect_tx(bar, second ? 1 : 2);
  if (!second)
    vx_dxa_issue_2d_wg(0, bar, buf, k, tile * kRows);
  vx_dxa_issue_2d_wg(1, bar, buf + kAElements, 0, k + (second ? input_width : 0));
}

static void layer(uint32_t tile, bool second, const hidden_word* hidden, void* dst) {
  auto* slots = reinterpret_cast<ctx::input_t*>(__local_mem());
  const uint32_t rank = get_sub_group_id();
  const uint32_t group = get_local_group_id();
  const uint32_t width = second ? tile_cols : input_width;
  ctx::fragment_acc frag;
  ctx::fill_fragment(frag, 0);
  if (rank == 0) prefetch(tile, second, 0, group, slots);
  for (uint32_t k = 0; k < width; k += ctx::tileK) {
    const unsigned slot = (k / ctx::tileK) & 1;
    const uint32_t bar = (slot << 8) | group;
    auto* buf = slots + slot * kInputElements;
    if (rank == 0 && k + ctx::tileK < width) {
      unsigned next = slot ^ 1;
      prefetch(tile, second, k + ctx::tileK, (next << 8) | group, slots + next * kInputElements);
    }
'''
(dst/'kernel.cpp').write_text(source[:start]+pre+suffix)

