; Power(mode): 1 turns the machine off, 2 restarts it. Returns only if the
; firmware cannot. Runtime services expect the identity mapping they had
; at boot, so build one over the arena, which no process needs any more.
; The console's own cells are in the arena's first 64 KiB and stay.
%define POWER_TABLES 0x100000
META
    db "+Platform.Power 1",10
section .text
global sl_Platform.Power
sl_Platform.Power:
    mov ebx,[ARG1]
    lea eax,[rbx-1]
    cmp eax,1
    ja invalid
    push rbp
    mov rbp,rsp
    and rsp,-16
    sub rsp,32
    call stop_ap
    mov dword [online],0
    cli
    ; Let the last serial byte leave the UART.
    mov dx,0x3fd
    mov ecx,65536
.drain:
    in al,dx
    test al,0x40
    jnz .sent
    pause
    loop .drain
.sent:
    ; 512 GiB of 2 MiB supervisor pages. The memory types still follow
    ; the MTRRs which the firmware configured.
    mov rsi,[arena]
    add rsi,POWER_TABLES
    mov rdi,rsi
    xor eax,eax
    mov ecx,512*2
    rep stosq
    lea rax,[rsi+0x1003]
    mov [rsi],rax
    lea rdi,[rsi+0x1000]
    lea rax,[rsi+0x2003]
    mov ecx,512
.directory:
    mov [rdi],rax
    add rdi,8
    add rax,4096
    dec ecx
    jnz .directory
    lea rdi,[rsi+0x2000]
    mov eax,0x83
    mov ecx,512*512
.leaf:
    mov [rdi],rax
    add rdi,8
    add rax,0x200000
    dec ecx
    jnz .leaf
    mov cr3,rsi
    mov rsi,[runtime]
    call .reachable
    jc .failed
    mov rsi,[rsi+104]                   ; ResetSystem
    call .reachable
    jc .failed
    xor ecx,ecx                         ; EfiResetCold
    cmp ebx,1
    jne .reset
    mov ecx,2                           ; EfiResetShutdown
.reset:
    xor edx,edx
    xor r8d,r8d
    xor r9d,r9d
    call rsi
.failed:
    cli
    cld
    mov rax,[root]
    mov cr3,rax
    mov rsp,rbp
    pop rbp
    mov eax,-1
    ret
; CF = rsi is zero or outside the mapping.
.reachable:
    cmp rsi,4096
    jb .out
    mov rax,rsi
    shr rax,39
    cmp rax,1
    cmc
.out:
    ret
