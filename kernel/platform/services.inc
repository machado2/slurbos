; Common bounded platform services for the kernel (never the compiler).
section .bss
alignb 16
ram_disk: resb 8192
ticks: resd 1
disk_mode: resb 1

api ClearPage,1
    mov eax,[ARG1]
    cmp eax,16
    jb invalid
    cmp eax,ARENA_SIZE/4096
    jae invalid
    shl eax,12
    mov rdi,[arena]
    add rdi,rax
    xor eax,eax
    mov ecx,512
    rep stosq
    ret

api Clock,0
    mov eax,[ticks]
    ret

api WaitTick,0
%if TARGET_ID = 3
    mov eax,[ticks]
.wait:
    sti
    hlt
    cmp eax,[ticks]
    je .wait
%else
    inc dword [ticks]
%endif
    jmp sl_Platform.Clock

api DiskMode,0
    movzx eax,byte [disk_mode]
    ret

api FlushDisk,0
%if TARGET_ID = 3
    cmp byte [disk_mode],1
    je ata_flush
%endif
    xor eax,eax
    ret

; Each sector has exactly one staging buffer. No caller-supplied pointers.
api BlockRead,1
    xor r8d,r8d
    jmp transfer

api BlockWrite,1
    mov r8d,1
transfer:
    mov eax,[ARG1]
    cmp eax,16
    jae invalid
    mov r9d,eax
    shl eax,9
    mov rdi,[arena]
    lea rdi,[rdi+rax+16384]
%if TARGET_ID = 3
    cmp byte [disk_mode],1
    je ata_transfer
%endif
    lea rsi,[ram_disk]
    add rsi,rax
    test r8d,r8d
    jz .copy
    xchg rdi,rsi
.copy:
    mov ecx,64
    rep movsq
    xor eax,eax
    ret

%if TARGET_ID != 3
; The host model has no privilege levels. Never emulate privileged
; instructions here or interpret a SlurbOS page as a host address.
api Cores,0
    mov eax,1
    ret
api Submit,1
    jmp invalid
api Collect,0
    jmp invalid
api CpuId,0
    xor eax,eax
    ret
api WorkCpu,0
    jmp invalid
api User,1111
    mov eax,-3
    ret
%endif
