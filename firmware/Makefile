CC ?= gcc
CFLAGS ?= -Wall -Wextra -Werror -pedantic -std=c99 -O2 -Iinclude -fPIC
LDFLAGS ?= -lm

SRC = src/ad5676r.c src/dac8562.c src/ads8866.c src/pvtracer_gpio.c src/acquisition_sequencer.c src/safety_supervisor.c
OBJ = $(SRC:.c=.o)
MAIN_SRC = src/bench_controller.c
MAIN_OBJ = $(MAIN_SRC:.c=.o)
TEST_SRC = src/test_firmware.c
TEST_OBJ = $(TEST_SRC:.c=.o)

BIN_DIR = bin
LIB_DIR = lib

TARGET_BIN = $(BIN_DIR)/pvtracer_bench
TARGET_TEST = $(BIN_DIR)/test_firmware
TARGET_STATIC = $(LIB_DIR)/libpvtracer_fw.a

UNAME_S := $(shell uname -s)
ifeq ($(UNAME_S),Darwin)
    TARGET_SHARED = $(LIB_DIR)/libpvtracer_fw.dylib
    SHARED_FLAG = -dynamiclib
else
    TARGET_SHARED = $(LIB_DIR)/libpvtracer_fw.so
    SHARED_FLAG = -shared
endif

.PHONY: all clean test

all: directories $(TARGET_STATIC) $(TARGET_SHARED) $(TARGET_BIN) $(TARGET_TEST)

directories:
	@mkdir -p $(BIN_DIR) $(LIB_DIR)

$(TARGET_STATIC): $(OBJ)
	ar rcs $@ $^

$(TARGET_SHARED): $(OBJ)
	$(CC) $(SHARED_FLAG) -o $@ $^ $(LDFLAGS)

$(TARGET_BIN): $(MAIN_OBJ) $(TARGET_STATIC)
	$(CC) $(CFLAGS) -o $@ $(MAIN_OBJ) $(TARGET_STATIC) $(LDFLAGS)

$(TARGET_TEST): $(TEST_OBJ) $(TARGET_STATIC)
	$(CC) $(CFLAGS) -o $@ $(TEST_OBJ) $(TARGET_STATIC) $(LDFLAGS)

src/%.o: src/%.c
	$(CC) $(CFLAGS) -c $< -o $@

test: all
	@echo "Running C firmware unit tests..."
	./$(TARGET_TEST)
	@echo "Running firmware sanity check..."
	./$(TARGET_BIN)

clean:
	rm -rf src/*.o $(BIN_DIR) $(LIB_DIR)
