; Common bounded platform services for the kernel (never the compiler).
section .bss
alignb 16
ram_disk: resb 32767 * 512
ticks: resd 1
disk_mode: resb 1

api ClearPage,1
    mov eax,[ARG1]
    cmp eax,16
    jb invalid
    cmp eax,[extent]
    jae invalid
    shl eax,12
    call locate
    mov rdi,rdx
    xor eax,eax
    mov ecx,512
    rep stosq
    ret

; The boot volume: the programs built with the kernel, each a checked
; executable the core's loader reads a byte at a time.
CONST
volume:
    incbin "programs.pak"
volume_end:
api Image,1
    mov eax,[ARG1]
    cmp eax,volume_end-volume
    jae invalid
    lea rdx,[volume]
    movzx eax,byte [rdx+rax]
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

; 256 directory sectors. Preserve the original first 16 cache addresses.
; Scrubbing and continuation transfers have separate fixed staging areas.
api BlockRead,1
    xor r8d,r8d
    jmp transfer

api BlockWrite,1
    mov r8d,1
transfer:
    mov r9d,[ARG1]
    cmp r9d,256
    jae invalid
    mov eax,r9d
    shl eax,9
    lea rdi,[work]
    add rdi,rax
    cmp r9d,32
    jae disk_io
    mov rdi,[arena]
    lea rdi,[rdi+rax+16384]
    cmp r9d,16
    jb disk_io
    sub rdi,20480                     ; sectors 16..31 at 4096..12287
    jmp disk_io

api Inspect,1
    mov r9d,[ARG1]
    cmp r9d,256
    jae invalid
    xor r8d,r8d
    mov rdi,[arena]
    add rdi,35840
    jmp disk_io

api ReadPart,1
    xor r8d,r8d
    jmp part_transfer
api WritePart,1
    mov r8d,1
part_transfer:
    mov r9d,[ARG1]
    cmp r9d,32511
    jae invalid
    add r9d,256
    mov rdi,[arena]
    add rdi,36352
disk_io:
    mov eax,r9d
    shl eax,9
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
; One processor: nothing runs a process elsewhere.
api Dispatch,11
    jmp invalid
api Remote,0
    mov eax,-2
    ret
api RemoteTicks,0
    xor eax,eax
    ret
; A host process has no physical memory map.
api Ram,1
    mov eax,-3
    ret
; Hosted processes are coroutines provided by hostproc.asm, which sets the
; running slot and the entry a process's Print traps through.
section .bss
alignb 8
trap_entry: resq 1
current_slot: resd 1
global current_slot, trap_entry
api InProcess,0
    xor eax,eax
    cmp dword [current_slot],0
    setne al
    ret
api Trap,3
    cmp qword [trap_entry],0
    je invalid
    jmp [trap_entry]
%endif
