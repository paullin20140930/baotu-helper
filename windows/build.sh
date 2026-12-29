#!/bin/sh
set -eu
cd "$(dirname "$0")"
build=../dist/suite-build
export ZIG_GLOBAL_CACHE_DIR="$PWD/$build/zig-cache"
"$build/compiler/ziglang/zig" cc -target x86_64-windows-gnu -Os -fno-stack-protector -fno-sanitize=undefined -isystem "$build/compiler/ziglang/lib/libc/include/any-windows-any" -municode -Wl,--subsystem,windows launcher.c launcher.rc -lkernel32 -luser32 -o "$build/Assistant.exe"
