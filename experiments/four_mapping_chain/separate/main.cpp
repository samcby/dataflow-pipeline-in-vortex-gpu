#include "common.h"
#include <vortex2.h>
#include <VX_types.h>
#include <dxa.h>
#include <rvfloats.h>
#include <tensor_cfg.h>
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>
#include <unistd.h>

namespace vt = vortex::tensor;
using cfg = vt::wgmma_config_t<VX_CFG_NUM_THREADS, vt::fp16, vt::fp32, WGMMA_NRC>;

vx_device_h device = nullptr;
vx_queue_h queue = nullptr;
vx_module_h module_ = nullptr;
vx_kernel_h gemm = nullptr;

vx_buffer_h buffers[9] = {};

void cleanup() {
  for (auto buffer : buffers) {
    if (buffer) { vx_buffer_release(buffer); }
  }
  if (gemm) { vx_kernel_release(gemm); }
  if (module_) { vx_module_release(module_); }
  if (queue) { vx_queue_release(queue); }
  if (device) { vx_device_release(device); }
}

#define CHECK(expr) do { \
  int status = (expr); \
  if (status) { \
    std::cerr << #expr << " failed: " << status << std::endl; \
    cleanup(); \
    std::exit(1); \
  } \
} while (false)

uint16_t encode_half(int value) {
  const float input = value / 16.0f;
  uint32_t bits;
  std::memcpy(&bits, &input, sizeof(bits));
  return rv_ftoh_s(bits, 0, nullptr);
}


bool rtl = false;

uint64_t counter(uint32_t csr, unsigned core) {
  if (rtl) return 0;  // The RTL observer measures launch through device idle.
  uint64_t value;
  CHECK(vx_device_mpm_query(device, VX_DCR_MPM_CLASS_CORE, csr, core, &value));
  return value;
}

int main(int argc, char** argv) {
  if (argc != 4) return 2;
  rtl = std::getenv("VORTEX_DRIVER") && std::string(std::getenv("VORTEX_DRIVER")) == "rtlsim";
  const unsigned tiles = std::strtoul(argv[1], nullptr, 10);
  kernel_arg_t arg{};
  arg.M = tile_rows * tiles; arg.N = tile_cols;
  arg.K = std::strtoul(argv[2], nullptr, 10);
  const unsigned input_width = arg.K;
  const unsigned seed = std::strtoul(argv[3], nullptr, 10);
  if ((input_width < 32 || input_width % 16 || input_width > 256) || tiles < 2 || tiles > 128 || tiles % 2) return 2;
  CHECK(vx_device_open(0, &device));
  uint64_t isa, width, cores, threads, warps;
  CHECK(vx_device_query(device, VX_CAPS_ISA_FLAGS, &isa));
  CHECK(vx_device_query(device, VX_CAPS_ISSUE_WIDTH, &width));
  CHECK(vx_device_query(device, VX_CAPS_NUM_CORES, &cores));
  CHECK(vx_device_query(device, VX_CAPS_NUM_THREADS, &threads));
  CHECK(vx_device_query(device, VX_CAPS_NUM_WARPS, &warps));
  const uint64_t required = VX_ISA_EXT_TCU | VX_ISA_EXT_DXA | VX_ISA_STD_A | VX_ISA_EXT_L2CACHE;
  if ((isa & required) != required || (isa & (VX_ISA_EXT_DCACHE | VX_ISA_EXT_L3CACHE)) ||
      cores != 2 || width != 4 || warps != 8 || threads != 32) return 2;
  const unsigned cta_m = width * cfg::xtileM;
  if (cta_m != tile_rows || cfg::xtileN != tile_cols) return 2;
  vx_queue_info_t qi = {sizeof(qi), nullptr, VX_QUEUE_PRIORITY_NORMAL, 0};
  CHECK(vx_queue_create(device, &qi, &queue));
  const uint32_t size_a = arg.M * arg.K, size_b = (arg.K + arg.N) * arg.N, size_c = arg.M * arg.N;
  std::vector<int16_t> a(size_a), b(size_b);
  std::vector<uint16_t> a_half(size_a), b_half(size_b);
  std::vector<float> raw(size_c), expected(size_c), output(size_c);
  uint32_t rng = seed;
  for (uint32_t i = 0; i < size_a; ++i) {
    rng = rng * 1664525u + 1013904223u;
    a[i] = i < arg.K ? 0 : static_cast<int>((rng >> 16) % 7) - 3;
    a_half[i] = encode_half(a[i]);
  }
  for (uint32_t i = 0; i < size_b; ++i) {
    rng = rng * 1664525u + 1013904223u;
    b[i] = i % arg.N == 0 ? 0 : static_cast<int>((rng >> 16) % 7) - 3;
    b_half[i] = encode_half(b[i]);
  }
  uint32_t positive = 0, negative = 0, zero = 0;
  for (uint32_t r = 0; r < arg.M; ++r) {
    for (uint32_t c = 0; c < arg.N; ++c) {
      int32_t sum = 0;
      for (uint32_t k = 0; k < arg.K; ++k) {
        sum += a[r * arg.K + k] * b[k * arg.N + c];
      }
      const uint32_t i = r * arg.N + c;
      raw[i] = sum / 256.0f;
      expected[i] = std::fmax(raw[i], 0.0f);
      positive += sum > 0; negative += sum < 0; zero += sum == 0;
    }
  }
  if (!positive || !negative || !zero) {
    cleanup(); return 1;
  }

  // Independent software RNE conversion at the interface between the two GEMMs.
  std::vector<float> hidden(size_c);
  for (unsigned i = 0; i < size_c; ++i) {
    uint32_t bits;
    float relu = std::max(0.0f, raw[i]);
    std::memcpy(&bits, &relu, sizeof(bits));
    bits = rv_htof_s(rv_ftoh_s(bits, 0, nullptr), 0, nullptr);
    std::memcpy(&hidden[i], &bits, sizeof(bits));
  }
  std::vector<float> raw2(size_c);
  for (uint32_t r = 0; r < arg.M; ++r) {
    for (uint32_t c = 0; c < arg.N; ++c) {
      float sum = 0.0f;
      for (uint32_t k = 0; k < arg.N; ++k)
        sum += hidden[r * arg.N + k] * (b[(arg.K + k) * arg.N + c] / 16.0f);
      raw2[r * arg.N + c] = sum;
      expected[r * arg.N + c] = std::max(0.0f, sum);
    }
  }
  // X, both weights, two-CTA status, Y, reusable A/B panels, C1, H, C2.
  const unsigned bytes[] = {size_a*2, size_b*2, unsigned(sizeof(TileQueue)+127),
                            size_c*4, size_a*2, size_b*2, size_c*4, size_c*2, size_c*4};
  uint64_t addr[9];
  for (unsigned i=0; i<9; ++i) {
    CHECK(vx_buffer_create(device, bytes[i], VX_MEM_READ | VX_MEM_WRITE, &buffers[i]));
    CHECK(vx_buffer_address(buffers[i], &addr[i]));
  }
  const unsigned offset = (-addr[2]) & 127;
  arg.queue_addr = addr[2] + offset;
  TileQueue status{};
  for (auto& s : status.stage) s.core = UINT32_MAX;
  std::fill(output.begin(), output.end(), NAN);
  CHECK(vx_enqueue_write(queue, buffers[0], 0, a_half.data(), bytes[0], 0, nullptr, nullptr));
  CHECK(vx_enqueue_write(queue, buffers[1], 0, b_half.data(), bytes[1], 0, nullptr, nullptr));
  CHECK(vx_enqueue_write(queue, buffers[2], offset, &status, sizeof(status), 0, nullptr, nullptr));
  CHECK(vx_enqueue_write(queue, buffers[3], 0, output.data(), bytes[3], 0, nullptr, nullptr));
  for (unsigned idx : {6u,8u}) {
    CHECK(vx_enqueue_write(queue, buffers[idx], 0, output.data(), bytes[idx], 0, nullptr, nullptr));
  }
  std::vector<uint16_t> hbits(size_c, 0x7e00);
  CHECK(vx_enqueue_write(queue, buffers[7], 0, hbits.data(), bytes[7], 0, nullptr, nullptr));
  if (rtl) {
    setenv("P20_OBS_Y", std::to_string(addr[3]).c_str(), 1);
    setenv("P20_OBS_TILES", std::to_string(tiles).c_str(), 1);
  }
  CHECK(vx_module_load_file(device, "kernel.vxbin", &module_));
  uint64_t total=0;
  bool counters_ok=true;
  for (unsigned layer=1; layer<=2; ++layer) {
    arg.K = layer==1 ? input_width : arg.N;
    arg.A_addr = layer==1 ? addr[0] : addr[7];
    arg.B_addr = addr[1] + (layer==1 ? 0 : input_width * arg.N * sizeof(uint16_t));
    arg.Y_addr = layer==1 ? addr[7] : addr[3];
    arg.A_panel=addr[4]; arg.B_panel=addr[5]; arg.C_addr=layer==1 ? addr[6] : addr[8];
    unsigned ak=cfg::tileK;
    CHECK(vortex::dxa::program_2d(device, 0, arg.A_panel, ak, arg.M*arg.K/ak,
                                 ak*2, ak, cta_m, 2));
    CHECK(vortex::dxa::program_2d(device, 1, arg.B_panel, arg.N, arg.K,
                                 arg.N*2, tile_cols, ak, 2));
    CHECK(vortex::dxa::set_layout(device, 1, vortex::dxa::Layout::BlockMajor,2,2));
    CHECK(vortex::dxa::set_tile_geometry(device, 1, cfg::tcN, cfg::b_blk_k));
    for (const std::string stage : {"pack_inputs","gemm_raw",layer==1 ? "relu_half" : "relu_only"}) {
      CHECK(vx_module_get_kernel(module_, stage.c_str(), &gemm));
      const bool matrix = stage == "gemm_raw";
      vx_launch_info_t li{};
      li.struct_size=sizeof(li); li.kernel=gemm; li.ndim=1;
      li.args_host=&arg; li.args_size=sizeof(arg);
      li.grid_dim[0]=2; li.block_dim[0]=width*threads;
      li.lmem_size = matrix ? 2*(cta_m+cfg::xtileN)*ak*sizeof(uint16_t) : 0;
      CHECK(vx_check_occupancy(device, li.block_dim[0], li.lmem_size));
      const uint64_t start[] = {counter(VX_CSR_MCYCLE,0),counter(VX_CSR_MCYCLE,1)};
      const uint64_t tc[] = {counter(VX_CSR_MPM_INSTR_TCU,0),counter(VX_CSR_MPM_INSTR_TCU,1)};
      vx_event_h event{};
      vx_command_t cmd[2]{};
      cmd[0].type=VX_COMMAND_DCR_WRITE;
      cmd[0].data.dcr={VX_DCR_KMU_CTA_PAIR,0x00020001};
      cmd[1].type=VX_COMMAND_LAUNCH; cmd[1].data.launch=&li;
      CHECK(vx_enqueue_commands(queue,cmd,2,0,nullptr,&event));
      CHECK(vx_event_wait_value(event,1,VX_TIMEOUT_INFINITE));
      vx_event_release(event);
      const uint64_t cycles = counter(VX_CSR_MCYCLE,0)-start[0];
      const uint64_t other_cycles = counter(VX_CSR_MCYCLE,1)-start[1];
      const uint64_t tc0=counter(VX_CSR_MPM_INSTR_TCU,0)-tc[0];
      const uint64_t tc1=counter(VX_CSR_MPM_INSTR_TCU,1)-tc[1];
      if (!rtl) counters_ok &= cycles && cycles==other_cycles && tc0==tc1 && (matrix ? tc0>0 : tc0==0);
      total+=cycles;
      std::cout<<"STAGE layer="<<layer<<" name="<<stage<<" cycles="<<cycles<<" cycles1="<<other_cycles
               <<" tcu0="<<tc0<<" tcu1="<<tc1<<std::endl;
      vx_kernel_release(gemm); gemm=nullptr;
    }
  }
  auto readback=[&](unsigned i,unsigned off,void* ptr,unsigned n) {
    vx_event_h e{};
    CHECK(vx_enqueue_read(queue,ptr,buffers[i],off,n,0,nullptr,&e));
    CHECK(vx_event_wait_value(e,1,VX_TIMEOUT_INFINITE));
    vx_event_release(e);
  };
  readback(2,offset,&status,sizeof(status));
  std::vector<float> actual_raw1(size_c),actual_raw2(size_c);
  readback(6,0,actual_raw1.data(),bytes[6]);
  readback(7,0,hbits.data(),bytes[7]);
  readback(8,0,actual_raw2.data(),bytes[8]);
  readback(3,0,output.data(),bytes[3]);
  unsigned errors=0, intermediate_errors=0;
  uint64_t hash=14695981039346656037ull;
  for (unsigned i=0; i<size_c; ++i) {
    uint32_t bits;
    std::memcpy(&bits,&output[i],sizeof(bits));
    hash=(hash^bits)*1099511628211ull;
    errors+=output[i]!=expected[i];
    std::memcpy(&bits,&hidden[i],sizeof(bits));
    intermediate_errors+=(actual_raw1[i]!=raw[i] || actual_raw2[i]!=raw2[i]
                         || hbits[i]!=rv_ftoh_s(bits,0,nullptr));
  }
  const bool placed=status.stage[0].core==0 && status.stage[1].core==1 &&
                    status.stage[0].tiles==tiles/2 && status.stage[1].tiles==tiles/2;
  std::cout<<"RESULT mode=separate tiles="<<tiles<<" K="<<input_width<<" seed="<<seed
           <<" cycles="<<total<<" output_hash="<<hash<<" errors="<<errors
           <<" intermediate_errors="<<intermediate_errors<<" placed="<<placed
           <<" counters_ok="<<counters_ok<<std::endl;
  const bool pass=!errors && !intermediate_errors && placed && counters_ok;
  cleanup();
  std::cout<<(pass ? "PASSED!" : "FAILED!")<<std::endl;
  return pass ? 0 : 1;
}
