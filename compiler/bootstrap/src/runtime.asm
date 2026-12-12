bits 64
default rel
global _start
extern slurb_seed_Main
%ifidn __?OUTPUT_FORMAT?__, win64
    extern ExitProcess, GetStdHandle, WriteFile
%endif

section .bss
result: resd 1
line: resd 1
column: resd 1
written: resd 1
section .data
message: db 'Overflow',10,'  at Main ('
digits: times 32 db 0

section .text
_start:
    and rsp, -16
    sub rsp, 48
%ifidn __?OUTPUT_FORMAT?__, win64
    lea rcx, [result]
    lea rdx, [line]
%else
    lea rdi, [result]
    lea rsi, [line]
%endif
    call slurb_seed_Main
    test eax, eax
    mov ecx, [result]
    jz exit_process
    lea rdi, [digits]
    mov eax, [line]
    call append_uint
    mov al, ':'
    stosb
    mov eax, [column]
    call append_uint
    mov ax, 0x0a29
    stosw
%ifidn __?OUTPUT_FORMAT?__, win64
    mov ecx, -12
    call GetStdHandle
    mov rcx, rax
    lea rdx, [message]
    sub rdi, rdx
    mov r8, rdi
    lea r9, [written]
    mov qword [rsp+32], 0
    call WriteFile
%else
    lea rsi, [message]
    sub rdi, rsi
    mov rdx, rdi
    mov edi, 2
    mov eax, 1
    syscall
%endif
    mov ecx, 1
exit_process:
%ifidn __?OUTPUT_FORMAT?__, win64
    call ExitProcess
%else
    mov edi, ecx
    mov eax, 60
    syscall
    section .note.GNU-stack noalloc noexec nowrite progbits
    section .text
%endif
%include "decimal.inc"
