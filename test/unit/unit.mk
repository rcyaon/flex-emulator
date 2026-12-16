# One cocotb run for one unit.  Called by the Makefile as:  make -f unit.mk UNIT=<name>

SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(CURDIR)/../../src

# unit            top level          sources
TOP_fifo_sync          = fe_fifo_sync
SRC_fifo_sync          = fe_fifo_sync.v
TEST_fifo_sync         = test_fifo_sync

TOP_fifo_async         = fe_fifo_async
SRC_fifo_async         = fe_fifo_async.v fe_sync.v
TEST_fifo_async        = test_fifo_async

# Smallest legal depth: the pointers are two bits wide, which is the corner
# case of the full comparison.
TOP_fifo_async_min     = fe_fifo_async
SRC_fifo_async_min     = fe_fifo_async.v fe_sync.v
TEST_fifo_async_min    = test_fifo_async
PARAMS_fifo_async_min  = LOG2_DEPTH=1 WIDTH=5

TOP_freq_counter       = fe_freq_counter
SRC_freq_counter       = fe_freq_counter.v fe_sync.v fe_reset_sync.v
TEST_freq_counter      = test_freq_counter

# Narrow counter, so that it wraps many times during the test.
TOP_freq_counter_small    = fe_freq_counter
SRC_freq_counter_small    = fe_freq_counter.v fe_sync.v fe_reset_sync.v
TEST_freq_counter_small   = test_freq_counter
PARAMS_freq_counter_small = CNT_W=8 GATE_W=6

TOPLEVEL            = $(TOP_$(UNIT))
VERILOG_SOURCES     = $(addprefix $(SRC_DIR)/,$(SRC_$(UNIT)))
COCOTB_TEST_MODULES = $(TEST_$(UNIT))
SIM_BUILD           = sim_build/$(UNIT)

# Parameter overrides go to the simulator and, as FE_<NAME>, to the test.
COMPILE_ARGS += $(foreach p,$(PARAMS_$(UNIT)),-P$(TOPLEVEL).$(p))
$(foreach p,$(PARAMS_$(UNIT)),$(eval export FE_$(p)))

export COCOTB_RESULTS_FILE = results_$(UNIT).xml

include $(shell cocotb-config --makefiles)/Makefile.sim
