; Entry for dynamically bound x64 applications. SlurbOS writes one
; bounded, read-only table at the start of the verified large image.
bits 64
default rel
%define IMAGE 0x807fc00000
%define USER  0x8000000000
%define TABLE 32
%define ROW   32
section .entry progbits alloc exec nowrite align=16
global guest_entry
extern _start
guest_entry:
    cld
    mov rbx,IMAGE
    mov esi,[rbx+20]                ; Grow once for all static state
    mov eax,7
    int 0x80
    cmp eax,0x40000
    jne .failed
    mov rbx,IMAGE
    mov rdx,USER
    mov r8d,[rbx+16]
    lea r9,[rbx+TABLE]
.next:
    mov esi,[r9+4]                  ; initialized data in the image
    add rsi,rbx
    mov ecx,[r9+8]
    mov edi,[r9+12]                 ; process-private .data and .bss
    add rdi,rdx
    rep movsb
    add r9,ROW
    dec r8d
    jnz .next
    mov eax,[rbx+28]
    test eax,eax
    jz .start
    mov rax,[rdx+rax]
    mov [sl_unhandled_handler],rax
.start:
    and rsp,-16
    push 0
    push 0
    lea rax,[.name]
    push rax
    push 1
    jmp _start
.name: db "slurb",0
.failed:
    mov edi,125
    xor eax,eax
    int 0x80
    ud2

section .bss
alignb 8
global sl_unhandled_handler
sl_unhandled_handler: resq 1

section .rodata
global __start_sltrace, __stop_sltrace
__start_sltrace:
__stop_sltrace:
empty: db 0

section .text
global sl_startup, sl_loaded_main
extern sl_check_provider
sl_loaded_main:
    mov rax,IMAGE
    mov ecx,[rax+24]
    add rax,rcx
    jmp rax

; The kernel checks every contract before creating the process.
; Register all trace tables before the first initializer can fail.
sl_startup:
    sub rsp,24
    mov rax,IMAGE
    mov ecx,[rax+16]
    shl ecx,5
    lea rdx,[rax+TABLE]
    add rcx,rdx
    mov [rsp],rdx
    mov [rsp+8],rcx
.trace:
    mov r8,[rsp]
    mov rax,IMAGE
    mov edx,[r8+20]
    mov ecx,[r8+24]
    add rdx,rax
    add rcx,rax
    lea rdi,[empty]
    call sl_check_provider
    add qword [rsp],ROW
    mov rax,[rsp]
    cmp rax,[rsp+8]
    jb .trace
    mov rax,IMAGE+TABLE
    mov [rsp],rax
.init:
    mov r8,[rsp]
    mov ecx,[r8+16]
    test ecx,ecx
    jz .skip
    mov rax,IMAGE
    add rax,rcx
    call rax
.skip:
    add qword [rsp],ROW
    mov rax,[rsp]
    cmp rax,[rsp+8]
    jb .init
    add rsp,24
    ret
section .note.GNU-stack noalloc noexec nowrite progbits
