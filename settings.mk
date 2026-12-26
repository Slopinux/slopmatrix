# What sdk/component.mk has to know about slopmatrix.

# The program's own version: VERSION in slopmatrix/main.c.
RELEASE_VERSION   = $(lastword $(shell $(SLOPMATRIX) --version))
RELEASE_PROGRAMS := slopmatrix
RELEASE_SOURCES  := LICENSE $(wildcard slopmatrix/*.[ch])
UBSAN_PROGRAMS   := slopmatrix-ubsan

$(eval $(call BOOT_TEST,slopmatrix,tests/slopmatrix/boot.sl,slopmatrix))
