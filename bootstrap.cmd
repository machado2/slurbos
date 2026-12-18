@rem From the assembly seed to the first Slurb driver on x86-64 Windows,
@rem with NASM and GNU binutils on the path. Run it once in a fresh
@rem checkout, from this folder. Slurb programs do everything else: the last
@rem command starts the build program, which checks the compiler stages
@rem against one another and installs the compiler and the driver in
@rem build\windows. After that,
@rem
@rem     build\windows\slurb run . --test
@rem
@rem builds and checks the system. Nothing here decides anything: these are
@rem the commands a person would type, in order.
@echo off
setlocal
mkdir build\windows\first 2>nul

rem The system functions the seed and the first driver import.
dlltool -m i386:x86-64 -d compiler\bootstrap\src\kernel32.def -l build\windows\first\kernel32.a || exit /b 1
dlltool -m i386:x86-64 -d compiler\bootstrap\src\shell32.def -l build\windows\first\shell32.a || exit /b 1
dlltool -m i386:x86-64 -d compiler\first\kernel32.def -l build\windows\first\app-kernel32.a || exit /b 1
dlltool -m i386:x86-64 -d compiler\first\kernelbase.def -l build\windows\first\app-kernelbase.a || exit /b 1
dlltool -m i386:x86-64 -d compiler\first\msvcrt.def -l build\windows\first\app-msvcrt.a || exit /b 1

rem The seed is assembly. As a bridge it translates the compiler's source.
nasm -Werror -f win64 -DBRIDGE -I compiler/bootstrap/src/ -o build\windows\first\bridge.obj compiler\bootstrap\src\seed.asm || exit /b 1
ld -e _start --subsystem console -o build\windows\first\stage0.exe build\windows\first\bridge.obj build\windows\first\kernel32.a build\windows\first\shell32.a || exit /b 1
build\windows\first\stage0 emit compiler\mvp\compiler.slurb build\windows\first\compiler.asm || exit /b 1

rem Stage 1: the compiler written in Slurb, on the adapter that gives it a
rem byte to read and a byte to write.
nasm -Werror -f win64 -I compiler/bootstrap/src/ -I compiler/mvp/ -I kernel/platform/ -DTARGET='windows-x64' -o build\windows\first\compiler.obj build\windows\first\compiler.asm || exit /b 1
nasm -Werror -f win64 -I compiler/bootstrap/src/ -I compiler/mvp/ -I kernel/platform/ -I kernel/platform/windows/ -DTARGET='windows-x64' -DCOMPILER -o build\windows\first\platform.obj kernel\platform\windows\entry.asm || exit /b 1
ld -e _start --subsystem console -o build\windows\first\stage1.exe build\windows\first\platform.obj build\windows\first\compiler.obj build\windows\first\kernel32.a || exit /b 1

rem A filter that adds the entry of a program to the compiler's output.
build\windows\first\stage1 < compiler\first\image.slurb > build\windows\first\image.asm || exit /b 1
nasm -Werror -f win64 -I compiler/bootstrap/src/ -I compiler/mvp/ -I kernel/platform/ -DTARGET='windows-x64' -o build\windows\first\image.obj build\windows\first\image.asm || exit /b 1
ld -e _start --subsystem console -o build\windows\first\image.exe build\windows\first\platform.obj build\windows\first\image.obj build\windows\first\kernel32.a || exit /b 1

rem The driver: its files are one module, so the compiler takes them as one.
copy /b compiler\host\*.slurb + compiler\host\windows\*.slurb + compiler\driver\*.slurb build\windows\first\slurb.slurb >nul || exit /b 1
build\windows\first\stage1 < build\windows\first\slurb.slurb | build\windows\first\image > build\windows\first\slurb.asm || exit /b 1
nasm -Werror -f win64 -I compiler/mvp/ -I compiler/bootstrap/src/ -I compiler/runtime/ -DTARGET='windows-app-x64' -DAPPLICATION -o build\windows\first\slurb.obj build\windows\first\slurb.asm || exit /b 1
nasm -Werror -f win64 -I compiler/mvp/ -I compiler/bootstrap/src/ -I compiler/runtime/ -DTARGET='windows-app-x64' -o build\windows\first\runtime.obj compiler\runtime\windows.asm || exit /b 1
ld -e _start --subsystem console --stack 8388608 -o build\windows\first\slurb.exe build\windows\first\slurb.obj build\windows\first\runtime.obj build\windows\first\app-kernel32.a build\windows\first\app-kernelbase.a build\windows\first\app-msvcrt.a || exit /b 1

rem Slurb from here on.
set SLURB_COMPILER=%CD%\build\windows\first\stage1.exe
build\windows\first\slurb run . --compiler-only
