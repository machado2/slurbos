#!/bin/sh
# From the assembly seed to the first Slurb driver on x86-64 Linux, with
# NASM and GNU ld on the path. Run it once in a fresh checkout, from this
# folder. Slurb programs do everything else: the last command starts the
# build program, which checks the compiler stages against one another and
# installs the compiler and the driver in build/linux. After that,
#
#     build/linux/slurb run . --test
#
# builds and checks the system. Nothing here decides anything: these are
# the commands a person would type, in order.
set -e
mkdir -p build/linux/first

# The seed is assembly. As a bridge it translates the compiler's source.
nasm -Werror -f elf64 -DBRIDGE -I compiler/bootstrap/src/ -o build/linux/first/bridge.o compiler/bootstrap/src/seed.asm
ld -e _start -o build/linux/first/stage0 build/linux/first/bridge.o
build/linux/first/stage0 emit compiler/mvp/compiler.slurb build/linux/first/compiler.asm

# Stage 1: the compiler written in Slurb, on the adapter that gives it a
# byte to read and a byte to write.
nasm -Werror -f elf64 -I compiler/bootstrap/src/ -I compiler/mvp/ -I kernel/platform/ "-DTARGET='linux-x64'" -o build/linux/first/compiler.o build/linux/first/compiler.asm
nasm -Werror -f elf64 -I compiler/bootstrap/src/ -I compiler/mvp/ -I kernel/platform/ -I kernel/platform/linux/ "-DTARGET='linux-x64'" -DCOMPILER -o build/linux/first/platform.o kernel/platform/linux/entry.asm
ld -e _start -o build/linux/first/stage1 build/linux/first/platform.o build/linux/first/compiler.o

# A filter that adds the entry of a program to the compiler's output.
build/linux/first/stage1 < compiler/first/image.slurb > build/linux/first/image.asm
nasm -Werror -f elf64 -I compiler/bootstrap/src/ -I compiler/mvp/ -I kernel/platform/ "-DTARGET='linux-x64'" -o build/linux/first/image.o build/linux/first/image.asm
ld -e _start -o build/linux/first/image build/linux/first/platform.o build/linux/first/image.o

# The driver: its files are one module, so the compiler takes them as one.
cat compiler/host/*.slurb compiler/host/linux/*.slurb compiler/driver/*.slurb | build/linux/first/stage1 | build/linux/first/image > build/linux/first/slurb.asm
nasm -Werror -f elf64 -I compiler/mvp/ -I compiler/bootstrap/src/ -I compiler/runtime/ "-DTARGET='linux-app-x64'" -DAPPLICATION -o build/linux/first/slurb.o build/linux/first/slurb.asm
nasm -Werror -f elf64 -I compiler/mvp/ -I compiler/bootstrap/src/ -I compiler/runtime/ "-DTARGET='linux-app-x64'" -DENTRY=sl_Host.Main -DMAIN_ARGS -o build/linux/first/runtime.o compiler/runtime/linux.asm
ld -z noexecstack -e _start -dynamic-linker /lib64/ld-linux-x86-64.so.2 -o build/linux/first/slurb build/linux/first/slurb.o build/linux/first/runtime.o -lc

# Slurb from here on.
SLURB_COMPILER="$PWD/build/linux/first/stage1" build/linux/first/slurb run . --compiler-only
