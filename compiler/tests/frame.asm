; An independent stack16 caller and callee for a recursive Slurb module.
; Every argument occupies 16 bytes, with the last argument nearest RIP.
%include "profile.inc"
META
    db "SLM1 ",TARGET," stack16 i32 b32 str64 sync Kernel",10
    db "+Kernel.KernelMain 0",10,"+Kernel.Aligned 11",10,"-Layout.Sum 1",10
section .bss
saved_stack: resq 1
visits: resd 1
section .text
extern sl_Layout.Sum
global sl_Kernel.KernelMain, sl_Kernel.Aligned
sl_Kernel.KernelMain:
    push rbp
    mov rbp,rsp
    mov [saved_stack],rsp
    push 0
    push 10
    call sl_Layout.Sum
    add rsp,16
    cmp rsp,[saved_stack]
    jne .bad
    cmp rbp,[saved_stack]
    jne .bad
    cmp eax,55
    jne .bad
    cmp dword [visits],11
    jne .bad
    xor eax,eax
    pop rbp
    ret
.bad:
    mov rsp,[saved_stack]
    mov eax,1
    pop rbp
    ret

sl_Kernel.Aligned:
    lea rax,[rsp+8]
    test eax,15
    jnz .bad
    cmp dword [rsp+8],9
    jne .bad
    cmp dword [rsp+24],8
    jne .bad
    inc dword [visits]
    xor eax,eax
    ret
.bad:
    mov eax,1
    ret
