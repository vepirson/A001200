#!/usr/bin/env bash
# Build the engine: src/linsp_engine.cpp -> bin/linsp_engine (g++ with C++17; -march=x86-64-v2 needs GCC >= 11,
# drop it for an older compiler, the output does not depend on it). Prints the compiler and the SHA-256 of the
# source and the binary.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p bin
g++ -O2 -march=x86-64-v2 -std=c++17 -Wall -o bin/linsp_engine src/linsp_engine.cpp
echo "compiler: $(g++ --version | head -n 1)"
sha256sum src/linsp_engine.cpp bin/linsp_engine
echo "built bin/linsp_engine"
