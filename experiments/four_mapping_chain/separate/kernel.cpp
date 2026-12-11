#include "unified_kernel.cpp"

// The first activation emits the half-precision input consumed by layer two.
__kernel void relu_half(kernel_arg_t* __UNIFORM__ arg) {
  const float* c = reinterpret_cast<const float*>(arg->C_addr);
  _Float16* h = reinterpret_cast<_Float16*>(arg->Y_addr);
  for (unsigned i = blockIdx.x * blockDim.x + threadIdx.x; i < arg->M * arg->N;
       i += blockDim.x * gridDim.x) {
    h[i] = static_cast<_Float16>(__builtin_fmaxf(0.0f, c[i]));
  }
}
