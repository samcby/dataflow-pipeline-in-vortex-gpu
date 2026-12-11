include $(ROOT_DIR)/config.mk
PROJECT := dual_gemm_chain
SRCS := $(SRC_DIR)/main.cpp $(SW_COMMON_DIR)/rvfloats.cpp $(SW_COMMON_DIR)/softfloat_ext.cpp
VX_SRCS := $(SRC_DIR)/kernel.cpp
CXXFLAGS += $(PACK_FLAGS) -I$(THIRD_PARTY_DIR)/softfloat/source/include
LDFLAGS += $(THIRD_PARTY_DIR)/softfloat/build/Linux-x86_64-GCC/softfloat.a
VX_CFLAGS += $(PACK_FLAGS)
KERNEL_LIB := vortex2
include $(ROOT_DIR)/tests/regression/common.mk
