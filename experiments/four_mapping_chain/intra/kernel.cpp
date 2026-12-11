#include "common.h"
#include <vx_spawn2.h>
#include <vx_tensor.h>
#include <vx_dxa.h>
#include <vx_barrier.h>

namespace vt = vortex::tensor;
using ctx = vt::wgmma_context<VX_CFG_NUM_THREADS, vt::ITYPE, vt::OTYPE, false, WGMMA_NRC>;
constexpr unsigned g = VX_CFG_ISSUE_WIDTH;
constexpr unsigned rows = g * ctx::xtileM, cols = ctx::xtileN;
constexpr unsigned a_words = rows * ctx::tileK;
constexpr unsigned slice_words = a_words + cols * ctx::tileK;
constexpr unsigned output_words = rows * cols;
static_assert(rows == tile_rows && cols == tile_cols && g == 4);

inline __attribute__((always_inline)) void multiply(ctx::fragment_acc& out, ctx::input_t* a,
                                                      ctx::input_t* b, unsigned rank) {
  auto desc_b = vt::vx_make_smem_desc(b, 0);
  auto a_warp = a + rank * ctx::xtileM * ctx::tileK;
#if defined(WGMMA_RS) && (WGMMA_NRC <= 16)
  ctx::fragment_a frag_a;
  ctx::load_matrix_sync(frag_a, a_warp, ctx::tileK);
  ctx::wgmma_sync(out, frag_a, desc_b, out);
#else
  auto desc_a = vt::vx_make_smem_desc(a_warp, ctx::tileK * sizeof(ctx::input_t));
  ctx::wgmma_sync(out, desc_a, desc_b, out);
#endif
}

inline unsigned bar(unsigned index, unsigned cta) { return (index << 8) | cta; }

static void loader(ctx::input_t* smem, unsigned cta, unsigned tiles) {
  unsigned step = 0;
  for (unsigned t = blockIdx.x; t < tiles; t += 2) {
    for (unsigned k = 0; k < input_width + cols; k += ctx::tileK, ++step) {
      const unsigned slot = step & 1;
      const unsigned ready = bar(slot, cta);
      if (step >= 2) vx_barrier(bar(slot + 2, cta), g + 1);
      auto* target = smem + slot * slice_words;
      vx_barrier_expect_tx(ready, k < input_width ? 2 : 1);
      if (k < input_width) vx_dxa_issue_2d_wg(0, ready, target, k, t * rows);
      vx_dxa_issue_2d_wg(1, ready, target + a_words, 0, k);
      vx_barrier_arrive(ready, g + 1);
    }
  }
  for (unsigned i = step - 2; i < step; ++i)
    vx_barrier(bar(2 + (i & 1), cta), g + 1);
}

static void relu(kernel_arg_t* arg, float* slot, ctx::input_t* panels, unsigned cta, unsigned tiles) {
  const unsigned lane = vx_thread_id();
  auto* out = reinterpret_cast<float*>(arg->Y_addr);
  for (unsigned t = blockIdx.x; t < tiles; t += 2) {
    vx_barrier(bar(4, cta), g + 1);
    for (unsigned i = lane; i < output_words; i += VX_CFG_NUM_THREADS) {
      unsigned row = i / cols, col = i % cols;
      unsigned off = (col / ctx::tileK) * a_words + row * ctx::tileK + col % ctx::tileK;
      _Float16 h = static_cast<_Float16>(__builtin_fmaxf(0.0f, slot[i]));
      __builtin_memcpy(panels + off, &h, sizeof(h));
    }
    vx_barrier_arrive(bar(5, cta), g + 1);
    vx_barrier(bar(4, cta), g + 1);
    for (unsigned i = lane; i < output_words; i += VX_CFG_NUM_THREADS)
      out[t * output_words + i] = __builtin_fmaxf(0.0f, slot[i]);
    vx_barrier_arrive(bar(5, cta), g + 1);
  }
}

static void gemm(kernel_arg_t* arg, ctx::input_t* smem, float* slot, ctx::input_t* panels,
                 unsigned rank, unsigned cta, unsigned tiles) {
  unsigned step = 0;
  for (unsigned t = blockIdx.x; t < tiles; t += 2) {
    for (unsigned phase = 0; phase < 2; ++phase) {
      ctx::fragment_acc accum;
      ctx::fill_fragment(accum, 0);
      if (phase == 1) vx_barrier(bar(5, cta), g + 1);
      const unsigned depth = phase ? cols : input_width;
      for (unsigned k = 0; k < depth; k += ctx::tileK, ++step) {
        const unsigned s = step & 1;
        auto* operand = smem + s * slice_words;
        vx_barrier(bar(s, cta), g + 1);
        multiply(accum, phase ? panels + (k / ctx::tileK) * a_words : operand,
                 operand + a_words, rank);
        vx_barrier_arrive(bar(s + 2, cta), g + 1);
      }
      if (phase == 0 && t != blockIdx.x) vx_barrier(bar(5, cta), g + 1);
      ctx::store_matrix_sync(slot + rank * ctx::xtileM * cols, accum, cols);
      vx_barrier_arrive(bar(4, cta), g + 1);
    }
  }
  vx_barrier(bar(5, cta), g + 1);
  if (threadIdx.x == 0)
    reinterpret_cast<TileQueue*>(arg->queue_addr)->stage[blockIdx.x] =
        {uint32_t(vx_core_id()), tiles / 2, 0};
}

__kernel void intra(kernel_arg_t* __UNIFORM__ arg) {
  const unsigned rank = get_sub_group_id(), cta = get_local_group_id();
  const unsigned tiles = arg->M / rows;
  auto* smem = reinterpret_cast<ctx::input_t*>(__local_mem());
  auto* slot = reinterpret_cast<float*>(smem + 2 * slice_words);
  auto* panels = reinterpret_cast<ctx::input_t*>(slot + output_words);
  if (rank == g) loader(smem, cta, tiles);
  else if (rank == g + 1) relu(arg, slot, panels, cta, tiles);
  else gemm(arg, smem, slot, panels, rank, cta, tiles);
}
