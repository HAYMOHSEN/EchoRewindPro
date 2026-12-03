#!/bin/sh
# Cross-compiles the launcher with MinGW-w64 (Linux) - the prebuilt EchoRewindPro.exe in bin/ is
# what the Windows build uses, so Windows users do not need a compiler.
set -e
cd "$(dirname "$0")"
mkdir -p bin
x86_64-w64-mingw32-windres launcher.rc -O coff -o launcher.res.o
x86_64-w64-mingw32-gcc -O2 -Wall -Wextra -Werror -municode -mwindows -s \
    -o bin/EchoRewindPro.exe launcher.c launcher.res.o -lshell32 -luser32 -lkernel32 \
    -Wl,--nxcompat -Wl,--dynamicbase -Wl,--high-entropy-va
rm -f launcher.res.o
echo "built bin/EchoRewindPro.exe"
