; Machine-code test programs for the guest, one per assembly: PROBE picks
; which. Each is a flat image loaded at the bottom of a process's address
; space, like a compiled program. They exist to break the rules a compiled
; program cannot break.
bits 64
default rel
%define USER_BASE 0x0000008000000000
%define BUFFER (USER_BASE + 0x20000)
section .text
%ifidn PROBE,crash
    ; Attempt a privileged register read. A successful read would return 42.
    mov rax,cr3
    mov edi,42
    xor eax,eax
    int 0x80
%elifidn PROBE,malformed
    mov rdi,-1
    mov ebx,1
    mov eax,1
    int 0x80
    ud2
%elifidn PROBE,guard
    ; Read below the lowest page a stack may grow into.
    mov rax,[rsp-17*4096]
    mov edi,42
    xor eax,eax
    int 0x80
%elifidn PROBE,keep
    ; Hold a seed in two vector registers, on the x87 stack and in the
    ; MXCSR rounding mode, checking forever that none of it changes while
    ; another process does the same with another seed. It makes no system
    ; call, so only the timer switches between them, and it counts its
    ; rounds in the second byte of the message buffer.
    mov rdx,BUFFER
    movzx r12d,byte [rdx]
    movq xmm15,r12
    movq xmm0,r12
    fninit
    push r12
    fild qword [rsp]
    mov eax,0x1f80
    test r12b,1
    jz .mode
    or eax,0x2000                       ; odd seeds round down
.mode:
    mov r13d,eax
    push rax
    ldmxcsr [rsp]
.spin:
    mov ecx,65536
.check:
    movq rbx,xmm15
    cmp rbx,r12
    jne .bad
    movq rbx,xmm0
    cmp rbx,r12
    jne .bad
    dec ecx
    jnz .check
    stmxcsr [rsp]
    mov eax,[rsp]
    and eax,0xffc0                      ; ignore the sticky exception flags
    cmp eax,r13d
    jne .bad
    fld st0
    fistp qword [rsp+8]
    cmp [rsp+8],r12
    jne .bad
    cmp byte [rdx+1],255
    je .spin
    inc byte [rdx+1]
    jmp .spin
.bad:
    mov edi,1
    xor eax,eax
    int 0x80
%else
    %error "unknown probe"
%endif
