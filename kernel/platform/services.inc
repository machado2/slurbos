; Common bounded platform services for the kernel (never the compiler).
section .bss
alignb 16
ram_disk: resb 32767 * 512
ticks: resd 1
disk_mode: resb 1
; Only one primary-master PIO command may own the data register.
; 0 idle, 1 issued, 2 buffered, 3 failed.
pending_state: resb 1
alignb 4
pending_tick: resd 1
pending_block: resb 512

; RAM volumes and v4 IDE media share the same variable geometry.
; Physical sector zero is reserved for the opt-in disk marker.
section .data
align 4
directory_blocks: dd 1024
data_sectors: dd 32768-1-1024
volume_version: dd 4
api DiskField,1
    mov ecx,[ARG1]
    cmp ecx,2
    ja invalid
    lea rax,[directory_blocks]
    mov eax,[rax+rcx*4]
    ret

api ClearPage,1
    mov eax,[ARG1]
    cmp eax,16
    jb invalid
    cmp eax,[extent]
    jae invalid
    call frame_address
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
toolkit:
    incbin "kit.bin"
toolkit_end:
userkit:
    incbin "userkit.bin"
userkit_end:
compiler_source:
    incbin "compiler.slurb"
compiler_source_end:

; The native linker's startup object and the source used for self-hosting.
api ToolByte,11
    mov ecx,[ARG1]
    mov eax,[ARG2]
    test eax,eax
    jnz .source
    cmp ecx,toolkit_end-toolkit
    jae invalid
    lea rdx,[toolkit]
    jmp .byte
.source:
    cmp eax,2
    jne .compiler
    cmp ecx,userkit_end-userkit
    jae invalid
    lea rdx,[userkit]
    jmp .byte
.compiler:
    cmp eax,1
    jne invalid
    cmp ecx,compiler_source_end-compiler_source
    jae invalid
    lea rdx,[compiler_source]
.byte:
    movzx eax,byte [rdx+rcx]
    ret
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
    call drain_part
    cmp byte [disk_mode],1
    je ata_flush
%endif
    xor eax,eax
    ret

; Up to 4096 directory sectors. Preserve the original first 16 cache addresses.
; Scrubbing and continuation transfers have separate fixed staging areas.
api BlockRead,1
    xor r8d,r8d
    jmp transfer

api BlockWrite,1
    mov r8d,1
transfer:
    mov r9d,[ARG1]
    cmp r9d,[directory_blocks]
    jae invalid
    mov eax,r9d
    shl eax,9
    lea rdi,[work+0xe00000]
    add rdi,rax
    cmp r9d,16
    jae disk_io
    mov rdi,[arena]
    lea rdi,[rdi+rax+16384]
    jmp disk_io

api Inspect,1
    mov r9d,[ARG1]
    cmp r9d,[directory_blocks]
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
    cmp r9d,[data_sectors]
    jae invalid
    add r9d,[directory_blocks]
    mov rdi,[arena]
    add rdi,36352
disk_io:
    mov eax,r9d
    shl eax,9
%if TARGET_ID = 3
    call drain_part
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

; BeginPart submits a continuation read without waiting for DRQ.
; A synchronous caller may drain a pending command, but its result
; remains in the private buffer until the scheduler calls EndPart.
api BeginPart,1
    cmp byte [pending_state],0
    jne invalid
    mov r9d,[ARG1]
    cmp r9d,[data_sectors]
    jae invalid
    add r9d,[directory_blocks]
%if TARGET_ID = 3
    cmp byte [disk_mode],1
    jne .ram
    mov r8d,2
    call ata_transfer
    test eax,eax
    jnz invalid
    mov eax,[ticks]
    mov [pending_tick],eax
    mov byte [pending_state],1
    xor eax,eax
    ret
.ram:
%endif
    shl r9d,9
    lea rsi,[ram_disk]
    add rsi,r9
    lea rdi,[pending_block]
    mov ecx,64
    rep movsq
    mov byte [pending_state],2
    xor eax,eax
    ret

api EndPart,0
%if TARGET_ID = 3
    cmp byte [pending_state],1
    jne .ready
    call poll_part
    cmp byte [pending_state],1
    jne .ready
    mov eax,1
    ret
.ready:
%endif
    movzx eax,byte [pending_state]
    mov byte [pending_state],0
    cmp eax,2
    jne invalid
    lea rsi,[pending_block]
    mov rdi,[arena]
    add rdi,36352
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

%include "swap.inc"
