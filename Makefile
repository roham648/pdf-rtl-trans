CC ?= gcc
PKG_CONFIG ?= pkg-config
NATIVE_SRC := native/rtl.c
NATIVE_OUT := rtl.so
CFLAGS_BASE := -O3 -fPIC -shared -Wall -Wextra -Wno-unused-parameter
PKG_LIBS   := cairo pango pangocairo fontconfig
CPPFLAGS := $(shell $(PKG_CONFIG) --cflags $(PKG_LIBS) 2>/dev/null)
LDLIBS   := $(shell $(PKG_CONFIG) --libs $(PKG_LIBS) 2>/dev/null) -lm
.PHONY: all native check-deps clean distclean

all: native

check-deps:
	@command -v $(CC) >/dev/null 2>&1 || { echo "Error: $(CC) not found"; exit 1; }
	@command -v $(PKG_CONFIG) >/dev/null 2>&1 || { echo "Error: pkg-config not found"; exit 1; }
	@$(PKG_CONFIG) --exists $(PKG_LIBS) || { echo "Error: missing dev libs ($(PKG_LIBS))"; exit 1; }
native: check-deps $(NATIVE_OUT)

$(NATIVE_OUT): $(NATIVE_SRC)
	$(CC) $(CFLAGS_BASE) $(CPPFLAGS) $< -o $@ $(LDLIBS)

clean:
	rm -f $(NATIVE_OUT) *.o

distclean: clean
	rm -rf __pycache__ */__pycache__ .pytest_cache
