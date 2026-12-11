#pragma once
#include <stdint.h>

#ifndef CHAIN_INPUT
#define CHAIN_INPUT 32
#endif
constexpr uint32_t input_width = CHAIN_INPUT;
static_assert(input_width == 32 || input_width == 64 || input_width == 128 || input_width == 192 || input_width == 256);
struct kernel_arg_t {
  uint32_t M, N, K;
  uint64_t A_addr, B_addr, Y_addr, queue_addr;
};
constexpr uint32_t tile_rows = 64, tile_cols = 32;
constexpr uint32_t slot_words = tile_rows * tile_cols;
struct alignas(128) Flag { uint32_t value; };
struct alignas(128) Stage { uint32_t core, tiles, wait_cycles; };
#ifdef CHAIN_PACKED
using hidden_word = uint16_t;
#else
using hidden_word = float;
#endif
struct TileQueue {
  Flag ready[2], ack[2];
  Stage stage[2];
  alignas(128) hidden_word data[2][slot_words];
};
