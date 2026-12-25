CC         ?= gcc
PKG_CONFIG ?= pkg-config
NATIVE_SRC := native/rtl.c
PKG_LIBS   := cairo pango pangocairo

ifeq ($(OS),Windows_NT)
  NATIVE_OUT ?= rtl.dll
  CFLAGS_BASE := -O3 -shared -Wall -Wextra -Wno-unused-parameter
  CPPFLAGS   := $(shell $(PKG_CONFIG) --cflags $(PKG_LIBS) fontconfig 2>/dev/null)
  LDLIBS     := $(shell $(PKG_CONFIG) --libs $(PKG_LIBS) fontconfig 2>/dev/null) -lm
  RM_CMD      = del /Q /F
else
  NATIVE_OUT ?= rtl.so
  CFLAGS_BASE := -O3 -fPIC -shared -Wall -Wextra -Wno-unused-parameter
  CPPFLAGS   := $(shell $(PKG_CONFIG) --cflags $(PKG_LIBS) fontconfig 2>/dev/null)
  LDLIBS     := $(shell $(PKG_CONFIG) --libs $(PKG_LIBS) fontconfig 2>/dev/null) -lm
  RM_CMD      = rm -f
endif

.PHONY: all native check-deps clean distclean

all: native

check-deps:
ifeq ($(OS),Windows_NT)
	@where $(CC) >nul 2>&1 || (echo Error: $(CC) not found & exit /b 1)
else
	@command -v $(CC) >/dev/null 2>&1 || { echo "Error: $(CC) not found"; exit 1; }
	@command -v $(PKG_CONFIG) >/dev/null 2>&1 || { echo "Error: pkg-config not found"; exit 1; }
	@$(PKG_CONFIG) --exists $(PKG_LIBS) fontconfig || { echo "Error: missing dev libs ($(PKG_LIBS) fontconfig)"; exit 1; }
endif

native: check-deps $(NATIVE_OUT)

$(NATIVE_OUT): $(NATIVE_SRC)
	$(CC) $(CFLAGS_BASE) $(CPPFLAGS) $< -o $@ $(LDLIBS)

clean:
ifeq ($(OS),Windows_NT)
	@if exist rtl.dll del /Q /F rtl.dll
	@if exist rtl.so del /Q /F rtl.so
	@if exist *.o del /Q /F *.o
else
	rm -f rtl.so rtl.dll $(NATIVE_OUT) *.o
endif

distclean: clean
	rm -rf __pycache__ */__pycache__ .pytest_cache
