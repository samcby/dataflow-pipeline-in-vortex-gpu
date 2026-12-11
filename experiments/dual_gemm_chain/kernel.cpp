#include "common.h"

#include <vx_spawn2.h>
#include <vx_tensor.h>
#include <vx_dxa.h>
#include <vx_barrier.h>

namespace vt = vortex::tensor;
using ctx = vt::wgmma_context<VX_CFG_NUM_THREADS, vt::ITYPE, vt::OTYPE, false, WGMMA_NRC>;
constexpr uint32_t kComputeWarps = VX_CFG_ISSUE_WIDTH;
constexpr uint32_t kRows = kComputeWarps * ctx::xtileM;
constexpr uint32_t kCols = ctx::xtileN;
constexpr uint32_t kAElements = kRows * ctx::tileK;
constexpr uint32_t kInputElements = kAElements + ctx::tileK * kCols;
constexpr uint32_t kOutputElements = kRows * kCols;

inline __attribute__((always_inline)) void compute_tile(ctx::fragment_acc& frag, ctx::input_t* a, uint32_t rank) {
  auto desc_b = vt::vx_make_smem_desc(a + kAElements, 0);
  auto a_warp = a + rank * ctx::xtileM * ctx::tileK;
#if defined(WGMMA_RS) && (WGMMA_NRC <= 16)
  ctx::fragment_a frag_a;
  ctx::load_matrix_sync(frag_a, a_warp, ctx::tileK);
  ctx::wgmma_sync(frag, frag_a, desc_b, frag);
#else
  auto desc_a = vt::vx_make_smem_desc(a_warp, ctx::tileK * sizeof(ctx::input_t));
  ctx::wgmma_sync(frag, desc_a, desc_b, frag);
#endif
}

static_assert(kRows == tile_rows && kCols == tile_cols);

static inline void publish(Flag& flag, uint32_t value) {
  asm volatile("amoswap.w.aqrl zero, %1, (%0)" :: "r"(&flag.value), "r"(value) : "memory");
}

static inline void wait_seq(Flag& flag, uint32_t target, uint32_t& ticks) {
  const uint32_t begin = vx_rdcycle_sync();
  for (;;) {
    uint32_t seen;
    asm volatile("amoadd.w.aqrl %0, zero, (%1)" : "=r"(seen) : "r"(&flag.value) : "memory");
    if (seen == target) break;
  }
  ticks += uint32_t(vx_rdcycle_sync()) - begin;
}


// Keep the lane-zero branch inside the helper so all warps reconverge before the next CTA barrier.
__attribute__((noinline)) static void leader_wait(Flag& flag, uint32_t seq, uint32_t& ticks) {
  if (threadIdx.x == 0) wait_seq(flag, seq, ticks);
}
__attribute__((noinline)) static void leader_publish(Flag& flag, uint32_t seq) {
  if (threadIdx.x == 0) publish(flag, seq);
}

static void layer(uint32_t tile, bool second, const hidden_word* hidden, void* dst) {
  auto* buf = reinterpret_cast<ctx::input_t*>(__local_mem());
  const uint32_t rank = get_sub_group_id();
  const uint32_t bar = get_local_group_id();
  ctx::fragment_acc frag;
  ctx::fill_fragment(frag, 0);
  for (uint32_t k = 0; k < (second ? tile_cols : input_width); k += ctx::tileK) {
    if (rank == 0) {
      vx_barrier_expect_tx(bar, second ? 1 : 2);
      if (!second)
        vx_dxa_issue_2d_wg(0, bar, buf, k, tile * kRows);
      vx_dxa_issue_2d_wg(1, bar, buf + kAElements, 0, k + (second ? input_width : 0));
    }
    if (second) {
      for (uint32_t i = threadIdx.x; i < kAElements; i += kComputeWarps * VX_CFG_NUM_THREADS) {
#ifdef CHAIN_PACKED
        __builtin_memcpy(buf + i, hidden + (k / ctx::tileK) * kAElements + i, sizeof(hidden_word));
#else
        const float x = __builtin_fmaxf(0.0f, hidden[(i / ctx::tileK) * kCols + k + i % ctx::tileK]);
        _Float16 h = static_cast<_Float16>(x);
        __builtin_memcpy(buf + i, &h, sizeof(h));
#endif
      }
    }
    vx_barrier(bar, kComputeWarps);
    compute_tile(frag, buf, rank);
    vx_barrier(bar, kComputeWarps);
  }
  if (second) {
#pragma unroll
    for (uint32_t i = 0; i < ctx::fragment_acc::NR; ++i)
      frag.data[i] = __builtin_fmaxf(frag.data[i], 0.0f);
  }
#ifdef CHAIN_PACKED
  if (!second) {
    // Same n-major fragment coordinates as wgmma_context::store_matrix_sync.
    // Write two consecutive K-slice panels in the layout the next GEMM loads.
    const unsigned lane = vx_thread_id();
    auto* panels = static_cast<hidden_word*>(dst);
#pragma unroll
    for (unsigned r = 0; r < ctx::fragment_acc::NR; ++r) {
      unsigned row = rank * ctx::xtileM + lane / ctx::tcN + (r % ctx::m_steps) * ctx::tcM;
      unsigned col = lane % ctx::tcN + (r / ctx::m_steps) * ctx::tcN;
      unsigned offset = (col / ctx::tileK) * kAElements + row * ctx::tileK + col % ctx::tileK;
      _Float16 value = static_cast<_Float16>(__builtin_fmaxf(0.0f, frag.data[r]));
      __builtin_memcpy(panels + offset, &value, sizeof(value));
    }
    return;
  }
#endif
  ctx::store_matrix_sync(static_cast<float*>(dst) + rank * ctx::xtileM * kCols, frag, kCols);
}

__kernel void local_chain(kernel_arg_t* __UNIFORM__ arg) {
  const unsigned cta = get_local_group_id();
  auto& queue = *reinterpret_cast<TileQueue*>(arg->queue_addr);
  auto* y = reinterpret_cast<float*>(arg->Y_addr);
  auto* hidden = reinterpret_cast<hidden_word*>(reinterpret_cast<ctx::input_t*>(__local_mem()) + kInputElements);
  const unsigned count = arg->M / kRows;
  for (unsigned t = blockIdx.x; t < count; t += 2) {
    layer(t, false, nullptr, hidden);
    vx_barrier((2 << 8) | cta, kComputeWarps);
    layer(t, true, hidden, y + t * kOutputElements);
    vx_barrier((2 << 8) | cta, kComputeWarps);
  }
  if (threadIdx.x == 0)
    queue.stage[blockIdx.x] = {uint32_t(vx_core_id()), count / 2, 0};
}

__kernel void split(kernel_arg_t* __UNIFORM__ arg) {
  const unsigned cta = get_local_group_id();
  const bool leader = threadIdx.x == 0;
  auto& queue = *reinterpret_cast<TileQueue*>(arg->queue_addr);
  auto* y = reinterpret_cast<float*>(arg->Y_addr);
  const unsigned count = arg->M / kRows;
  uint32_t waiting = 0;
  for (unsigned t = 0; t < count; ++t) {
    const unsigned slot = t % 2;
    if (blockIdx.x == 0) {
      if (t >= 2) leader_wait(queue.ack[slot], t-1, waiting);
      vx_barrier((2 << 8) | cta, kComputeWarps);
      layer(t, false, nullptr, queue.data[slot]);
      vx_fence();
      vx_barrier((2 << 8) | cta, kComputeWarps);
      leader_publish(queue.ready[slot], t+1);
    } else {
      leader_wait(queue.ready[slot], t+1, waiting);
      vx_barrier((2 << 8) | cta, kComputeWarps);
      vx_fence();
      layer(t, true, queue.data[slot], y + t * kOutputElements);
      vx_fence();
      vx_barrier((2 << 8) | cta, kComputeWarps);
      leader_publish(queue.ack[slot], t+1);
    }
  }
  if (leader) queue.stage[blockIdx.x] = {uint32_t(vx_core_id()), count, waiting};
}
