# Unit tests for the leaf modules in ../../src.
#
#   make               run every unit, stop at the first failure
#   make fifo_async    run one
#   make clean
#
# Each unit is its own cocotb run (see unit.mk); the module under test is the
# simulation top level, there is no Verilog wrapper.

UNITS := fifo_sync fifo_async fifo_async_min freq_counter freq_counter_small

.PHONY: all clean $(UNITS)

all: $(UNITS)

$(UNITS):
	$(MAKE) -f unit.mk UNIT=$@
	python3 -m cocotb_tools.check_results results_$@.xml

clean:
	rm -rf sim_build __pycache__ results_*.xml
