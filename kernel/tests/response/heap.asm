; Exercise the real large-block free list inside a SlurbOS process.
; This entry point exists only in the response test volume.
bits 64
default rel
section .note.GNU-stack noalloc noexec nowrite progbits
section .data
global sl_unhandled_handler
sl_unhandled_handler: dq 0
section .text
extern sl_allocate, sl_free
global sl_startup, reuse_probe
sl_startup:
    ret

%define BUFFER (1024*1024)
%macro memory_info 1
    mov esi,%1
    mov eax,23
    int 0x80
%endmacro

reuse_probe:
    push rbx
    push rbp
    push r12
    mov ecx,BUFFER
    call sl_allocate
    mov r12,rax
    ; Dirty every byte, including the last partial page and the
    ; first page shared with the freelist and allocator headers.
    mov rdi,r12
    mov ecx,BUFFER/8
    mov rax,0xd53aa53cad79ef11
    rep stosq
    memory_info 2                      ; resident before discard
    mov ebx,eax
    mov rax,r12
    call sl_free
    memory_info 2
    sub ebx,eax
    cmp ebx,BUFFER/4096
    jne .discard
    mov ebx,eax
    memory_info 1                      ; unmaterialized commitments
    mov ebp,eax
    mov ecx,BUFFER
    call sl_allocate
    cmp rax,r12
    jne .address
    memory_info 2
    cmp ebx,eax
    jne .eager
    memory_info 1
    sub eax,ebp
    cmp eax,BUFFER/4096
    jne .reserve
    mov rdi,r12
    mov ecx,BUFFER/8
    xor eax,eax
    repe scasq
    jne .stale
    memory_info 1
    cmp eax,ebp
    jne .fault
    memory_info 2
    sub eax,ebx
    cmp eax,BUFFER/4096
    jne .fault
    mov rax,r12
    call sl_free
    xor eax,eax
.finish:
    pop r12
    pop rbp
    pop rbx
    ret
.discard:
    mov eax,1
    jmp .finish
.address:
    mov eax,2
    jmp .finish
.eager:
    mov eax,3
    jmp .finish
.reserve:
    mov eax,4
    jmp .finish
.stale:
    mov eax,5
    jmp .finish
.fault:
    mov eax,6
    jmp .finish
