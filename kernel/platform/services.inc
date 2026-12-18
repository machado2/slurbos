; Common bounded platform services for the kernel (never the compiler).
section .bss
alignb 16
ram_disk: resb 32767 * 512
ticks: resd 1
disk_mode: resb 1
; Only one primary-master PIO command may own the data register.
; 0 idle, 1 issued, 2 buffered, 3 failed.
pending_state: resb 1
pending_output: resb 1              ; 0 read, 1 write, 2 flush
pending_finish: resb 1              ; wait for BSY and DRQ to clear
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
disk_irqs: dd 0
disk_fallbacks: dd 0
disk_sleeps: dd 0
disk_timeouts: dd 0
; 0 whole disk or none, 1 partition of a system disk, 2 that is unusable.
volume_state: dd 0
; 1 if the disk was installed to open the desktop after a start.
start_mode: dd 0
api DiskField,1
    mov ecx,[ARG1]
    cmp ecx,8
    ja invalid
    lea rax,[directory_blocks]
    mov eax,[rax+rcx*4]
    ret

; While an interrupted command unwinds, its remaining output is dropped.
section .bss
quiet: resb 1
api Quiet,1
    mov eax,[ARG1]
    cmp eax,1
    ja invalid
    mov [quiet],al
    xor eax,eax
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

; Serialized timestamp samples for short diagnostics on the supervisor CPU.
; The scheduler and all deadlines continue to use the platform clock.
api Stamp,0
    lfence
    rdtsc
    lfence
    and eax,0x3fffffff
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
    cmp dword [screen_window],0
    je .now
    sub rsp,8
    call native_nap
    add rsp,8
.now:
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

; One outstanding transfer owns a private sector. Other kernel users
; may drain its command but cannot consume or overwrite its completion.
api BeginPart,1
    cmp byte [pending_state],0
    jne invalid
    mov r9d,[ARG1]
    cmp r9d,[data_sectors]
    jae invalid
    add r9d,[directory_blocks]
    mov byte [pending_output],0
    jmp begin_io

; BeginOutput(mode, index). Copy bytes before returning to the
; scheduler. Mode 1 writes data, 2 writes a header, 3 flushes.
api BeginOutput,11
    cmp byte [pending_state],0
    jne invalid
    mov r9d,[ARG1]
    mov eax,[ARG2]
    cmp eax,3
    je .flush
    cmp eax,2
    je .header
    cmp eax,1
    jne invalid
    cmp r9d,[data_sectors]
    jae invalid
    add r9d,[directory_blocks]
    mov rsi,[arena]
    add rsi,36352
    jmp .copy
.header:
    cmp r9d,[directory_blocks]
    jae invalid
    mov eax,r9d
    shl eax,9
    lea rsi,[work+0xe00000]
    add rsi,rax
    cmp r9d,16
    jae .copy
    mov rsi,[arena]
    lea rsi,[rsi+rax+16384]
.copy:
    lea rdi,[pending_block]
    mov ecx,64
    rep movsq
    mov byte [pending_output],1
    jmp begin_io
.flush:
    test r9d,r9d
    jnz invalid
    mov byte [pending_output],2
begin_io:
    mov byte [pending_finish],0
%if TARGET_ID = 3
    cmp byte [disk_mode],1
    jne .ram
    cmp byte [channel_failed],0
    jne invalid
    ; Publish the request before enabling interrupts on the device.
    ; The very first completion can arrive inside ata_transfer.
    mov eax,[ticks]
    mov [pending_tick],eax
    mov [ata_checked],eax
    mov byte [ata_event],0
    mov byte [pending_state],1
    mov dx,0x3f6
    xor eax,eax
    out dx,al
    movzx r8d,byte [pending_output]
    cmp r8d,2
    je .flush
    add r8d,2
    call ata_transfer
    test eax,eax
    jnz .error
    jmp .issued
.error:
    mov byte [pending_state],0
    call ata_quiet
    jmp invalid
.flush:
    mov byte [pending_finish],1
    mov dx,0x1f7
    mov al,0xe7
    out dx,al
    call ata_delay
.issued:
    xor eax,eax
    ret
.ram:
%endif
    cmp byte [pending_output],2
    je .done
    shl r9d,9
    lea rsi,[ram_disk]
    add rsi,r9
    lea rdi,[pending_block]
    cmp byte [pending_output],0
    je .copy
    xchg rdi,rsi
.copy:
    mov ecx,64
    rep movsq
.done:
    mov byte [pending_state],2
    xor eax,eax
    ret

; When no other work can run, sleep until a device or timer interrupt.
; The cli/check/sti/hlt sequence cannot miss an intervening completion.
api WaitPart,0
%if TARGET_ID = 3
    pushfq
    cli
    call ata_waiting
    jnc .done
    inc dword [disk_sleeps]
    sti
    hlt
.done:
    popfq
%endif
    xor eax,eax
    ret

api EndPart,0
%if TARGET_ID = 3
    cmp byte [pending_state],1
    jne .ready
    call ata_waiting
    jc .busy
    xor eax,eax
    xchg al,[ata_event]
    test al,al
    jnz .sample
    mov eax,[ticks]
    cmp [ata_checked],eax
    je .sample
    inc dword [disk_fallbacks]
.sample:
    mov eax,[ticks]
    mov [ata_checked],eax
    call poll_part
    cmp byte [pending_state],1
    jne .ready
.busy:
    mov eax,1
    ret
.ready:
%endif
    movzx eax,byte [pending_state]
    mov byte [pending_state],0
    cmp eax,2
    jne invalid
    cmp byte [pending_output],0
    jne .done
    lea rsi,[pending_block]
    mov rdi,[arena]
    add rdi,36352
    mov ecx,64
    rep movsq
.done:
    xor eax,eax
    ret

%if TARGET_ID != 3
; A hosted kernel ends with its process.
api Power,1
    jmp invalid
; The host model has no privilege levels. Never emulate privileged
; instructions here or interpret a SlurbOS page as a host address.
api Cores,0
    mov eax,1
    ret
api Submit,11
    jmp invalid
api Collect,1
    jmp invalid
api CpuId,0
    xor eax,eax
    ret
api WorkCpu,1
    jmp invalid
; One processor: nothing runs a process elsewhere.
api Dispatch,111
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
; running slot and the entry a process's Print traps through. It also names
; the code only its processes run and where Ctrl+C sends one of them.
section .bss
alignb 8
trap_entry: resq 1
preempt_entry: resq 1
twin_begin: resq 1
twin_end: resq 1
current_slot: resd 1
global current_slot, trap_entry, preempt_entry, twin_begin, twin_end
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
%include "sha256.inc"
