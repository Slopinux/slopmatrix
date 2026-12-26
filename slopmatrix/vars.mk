# Variables of slopmatrix. sdk/component.mk reads them before rules.mk.

SLOPMATRIX       := $(BIN)/slopmatrix
SLOPMATRIX_OBJS  := $(patsubst %,$(OBJ)/slopmatrix/%.o,main rain screen)
SLOPMATRIX_AUDIT := $(BUILD)/.audit-slopmatrix
# The same program with undefined-behaviour traps, only for the tests.
SLOPMATRIX_UBSAN      := $(BIN)/slopmatrix-ubsan
SLOPMATRIX_UBSAN_OBJS := $(patsubst %,$(OBJ)/ubsan/slopmatrix/%.o,main rain screen)
