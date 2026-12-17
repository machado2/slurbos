; Hosted processes. A host has no privilege levels, so a process is a
; coroutine: the linked twin of a loaded program on a private stack. A
; system call switches back to the kernel stack, where the Slurb core
; handles it like a guest trap. Nothing preempts a hosted process. Its
; memory is the pool pages the core mapped for it, reached through the
; same map a guest keeps in page tables: the message buffer is one page,
; and its heap is read and written by address.
bits 64
default rel
%include "profile.inc"
%include "limits.inc"
%define STACK (64 * 1024)
%define BUFFER 0x20000
META
    db "SLM1 ", TARGET, " stack16 i32 b32 str64 sync Platform", 10
    db "+Platform.Prepare 1", 10, "+Platform.Start 111", 10
    db "+Platform.Enter 11", 10, "+Platform.Reg 11", 10, "+Platform.Reply 11", 10
    db "+Platform.Fault 1", 10
    db "-Hello.Main 0", 10, "-Digest.Compute 0", 10, "-Ping.Main 0", 10
    db "-Adder.Main 0", 10, "-Wave.Main 0", 10, "-Reader.Main 0", 10
    db "-Transfer.Main 0",10,"-MemCheck.Main 0",10,"-WaitCheck.Main 0",10,"-LedgerWorker.Main 0",10,"-Shell.Main 0",10,"-Upper.Main 0",10
    db "-Spin.Main 0", 10, "-Grower.Main 0", 10, "-Deep.Main 0", 10, "-Counter.Main 0", 10, "-Caller.Main 0", 10
    db "-IoCheck.Main 0",10,"-Picture.Main 0",10,"-Paint.Main 0",10,"-Ticker.Main 0",10,"-Form.Main 0",10,"-Compositor.Main 0",10,"-Form.Window 0",10,"-Tally.Window 0",10
    db "-Layers.Main 0",10,"-WinCheck.Main 0",10,"-Sketch.Main 0",10
    db "SLM1 ", TARGET, " stack16 i32 b32 str64 sync User", 10
    db "+User.ReadKey 0",10,"+User.PutChar 1",10,"+User.TextLength 3",10,"+User.TextByte 31",10
    db "+User.Exchange 0",10
    db "+User.ThreadId 0",10,"+User.CpuId 0",10
    db "+User.Sleep 1",10,"+User.SendFor 111",10,"+User.ReceiveFor 11",10
    db "+User.Send 11", 10, "+User.Receive 1", 10, "+User.Yield 0", 10
    db "+User.ReadAt 111",10,"+User.WriteAt 111",10,"+User.Truncate 11",10
    db "+User.BeginRead 111",10,"+User.BeginWrite 111",10,"+User.BeginTruncate 11",10
    db "+User.CopyFile 11",10,"+User.BeginCopy 11",10
    db "+User.PollFile 1",10,"+User.WaitFile 1",10,"+User.CancelFile 1",10
    db "+User.Ticks 0", 10, "+User.ReadFile 1", 10, "+User.Get 1", 10
    db "+User.Set 11", 10, "+User.Grow 1", 10, "+User.Channel 0", 10
    db "+User.Share 11", 10, "+User.Close 1", 10, "+User.Pass 111", 10
    db "+User.TryPass 111",10,"+User.OpenApp 1",10,"+User.DesktopRequest 1",10
    db "+User.ReadSettings 1",10,"+User.WriteSettings 11",10
    db "+User.ReadPrivate 11",10,"+User.WritePrivate 111",10
    db "+User.ReplaceFile 1111",10,"+User.FileVersion 1",10
    db "+User.Peek 1", 10, "+User.Poke 11", 10, "+User.CopyMemory 111", 10
    db "+User.Reserve 1", 10
    db "+User.Commit 11", 10
    db "+User.Decommit 11", 10
    db "+User.Unmap 11", 10
    db "+User.Protect 111", 10
    db "+User.Shrink 1", 10
    db "+User.Shared 1", 10
    db "+User.MapShared 1", 10
    db "+User.MemoryInfo 1", 10
    db "+User.Offer 11", 10
    db "+User.Recover 11", 10
    db "+User.Cold 11", 10
    db "+User.MapFile 111", 10
    db "+User.MapSharedFile 111",10,"+User.SyncFile 11",10,"+User.FileSize 1",10
    db "+User.Snapshot 11", 10
    db "+User.Screen 0", 10, "+User.Present 11111", 10, "+User.Wait 1", 10
    db "+User.PresentRows 111111",10
extern arena, extension, extent, current_slot, trap_entry
extern preempt_entry, twin_begin, twin_end, twin_text_end
extern sl_Transfer.Main, sl_MemCheck.Main, sl_WaitCheck.Main, sl_LedgerWorker.Main, sl_Shell.Main, sl_Upper.Main
extern sl_Hello.Main, sl_Digest.Compute, sl_Ping.Main, sl_Adder.Main, sl_Wave.Main, sl_Reader.Main
extern sl_Grower.Main, sl_Deep.Main, sl_Counter.Main, sl_Caller.Main, sl_Spin.Main, sl_Picture.Main, sl_Paint.Main, sl_Ticker.Main, sl_Form.Main
extern sl_Compositor.Main, sl_Form.Window, sl_Tally.Window, sl_Layers.Main, sl_WinCheck.Main, sl_Sketch.Main
global sl_Platform.Prepare, sl_Platform.Start, sl_Platform.Enter
global sl_Platform.Reg, sl_Platform.Reply, sl_Platform.Fault
global sl_User.ThreadId, sl_User.CpuId
global sl_User.Sleep, sl_User.SendFor, sl_User.ReceiveFor
global sl_User.ReadSettings, sl_User.WriteSettings
global sl_User.ReadPrivate, sl_User.WritePrivate, sl_User.DesktopRequest
global sl_User.TryPass, sl_User.ReplaceFile, sl_User.FileVersion, sl_User.OpenApp
global sl_User.Send, sl_User.Receive, sl_User.Yield, sl_User.Ticks, sl_User.ReadFile
global sl_User.ReadAt, sl_User.WriteAt, sl_User.Truncate
global sl_User.BeginRead, sl_User.BeginWrite, sl_User.BeginTruncate
global sl_User.CopyFile, sl_User.BeginCopy
global sl_User.PollFile, sl_User.WaitFile, sl_User.CancelFile
extern sl_IoCheck.Main
global sl_User.ReadKey, sl_User.PutChar, sl_User.TextByte, sl_User.TextLength
global sl_User.Exchange
global sl_User.Get, sl_User.Set, sl_User.Grow, sl_User.Channel, sl_User.Share
global sl_User.Close, sl_User.Pass, sl_User.Peek, sl_User.Poke, sl_User.CopyMemory
global sl_User.Screen, sl_User.Present, sl_User.PresentRows, sl_User.Wait

section .data
align 8
; The twin of each program of the boot volume, in its order. The fault
; probes need a real processor boundary and have none.
programs: dq sl_Hello.Main,0,0,0,sl_Digest.Compute,sl_Ping.Main,sl_Adder.Main,sl_Spin.Main
          dq sl_Wave.Main,sl_Reader.Main,0,sl_Grower.Main,sl_Deep.Main
          dq sl_Counter.Main,sl_Caller.Main,sl_Transfer.Main,sl_MemCheck.Main,sl_WaitCheck.Main,sl_LedgerWorker.Main,sl_Shell.Main,sl_Upper.Main,sl_IoCheck.Main,sl_Picture.Main,sl_Paint.Main,sl_Ticker.Main,sl_Form.Main
          dq sl_Compositor.Main,sl_Form.Window,sl_Tally.Window,sl_Layers.Main,sl_WinCheck.Main,sl_Sketch.Main,host_compiler
PROGRAMS equ ($-programs)/8
section .bss
alignb 16
stacks: resb SLOTS * STACK
saved: resq SLOTS                       ; stack of each suspended process
entries: resq SLOTS
regs: resd SLOTS * 8                    ; eax, ebx, offset, esi, edx
extern maps
kernel_sp: resq 1
kernel_bp: resq 1
alignb 16
compiler_space: resb 70*1024*1024

section .text
invalid:
    mov eax,-1
    ret

; The map of the slot in ecx in rax, or the invalid result.
slot_map:
    cmp ecx,SLOTS
    jae .invalid
    imul ecx,MAP_STRIDE
    lea rax,[maps]
    add rax,rcx
    ret
.invalid:
    add rsp,8
    jmp invalid

; Prepare(slot): an empty address space and nothing to resume.
sl_Platform.Prepare:
    mov ecx,[rsp+8]
    call slot_map
    mov rdi,rax
    xor eax,eax
    mov ecx,MAP_STRIDE / 8
    rep stosq
    mov ecx,[rsp+8]
    lea rdx,[saved]
    mov qword [rdx+rcx*8],0
    ret

; Start(slot, program, entry): a fresh stack whose first switch returns
; into begin, which calls the program's twin. A program without a twin
; cannot run on a host.
sl_Platform.Start:
    mov ecx,[rsp+40]
    cmp ecx,SLOTS
    jae invalid
    mov eax,[rsp+24]
    cmp eax,PROGRAMS
    jae .none
    lea rdx,[programs]
    mov rax,[rdx+rax*8]
    test rax,rax
    jz .none
    lea rdx,[entries]
    mov [rdx+rcx*8],rax
    lea eax,[rcx+1]
    imul rax,rax,STACK
    lea rdx,[stacks]
    add rax,rdx
    lea rdx,[begin]
    mov [rax-8],rdx
    mov qword [rax-16],0
    sub rax,16
    lea rdx,[saved]
    mov [rdx+rcx*8],rax
    shl ecx,5
    lea rdx,[regs]
    mov dword [rdx+rcx],0
    lea rdx,[host_print]
    mov [trap_entry],rdx
    lea rdx,[host_preempt]
    mov [preempt_entry],rdx
    lea rdx,[twin_text_begin]
    mov [twin_begin],rdx
    lea rdx,[twin_text_end]
    mov [twin_end],rdx
    xor eax,eax
    ret
.none:
    mov eax,-3
    ret

begin:
    mov eax,[current_slot]
    dec eax
    lea rdx,[entries]
    call [rdx+rax*8]
    mov edi,eax
    xor eax,eax
    jmp host_call                       ; exit: the slot is never resumed

; Enter(slot, quantum): resume the process until its next system call (0)
; or fault (-1).
sl_Platform.Enter:
    mov ecx,[rsp+24]
    cmp ecx,SLOTS
    jae invalid
    lea rdx,[saved]
    cmp qword [rdx+rcx*8],0
    je invalid
    mov [kernel_sp],rsp
    mov [kernel_bp],rbp
    lea eax,[rcx+1]
    mov [current_slot],eax
    mov eax,ecx
    shl eax,5
    lea r8,[regs]
    mov eax,[r8+rax]                    ; the reply to the pending call
    mov rsp,[rdx+rcx*8]
    mov qword [rdx+rcx*8],0
    pop rbp
    ret

; A fault of the running process: it never resumes.
host_fault:
    mov rsp,[kernel_sp]
    mov rbp,[kernel_bp]
    mov dword [current_slot],0
    mov eax,-1
    ret

; A system call of the running process: eax number, ebx handle, edi
; address or first argument, esi length, edx.
host_call:
    mov ecx,[current_slot]
    dec ecx
    mov r8d,ecx
    shl r8d,5
    lea r9,[regs]
    add r9,r8
    mov [r9],eax
    mov [r9+4],ebx
    mov [r9+8],edi
    mov [r9+12],esi
    mov [r9+16],edx
    push rbp
    lea rdx,[saved]
    mov [rdx+rcx*8],rsp
    mov rsp,[kernel_sp]
    mov rbp,[kernel_bp]
    mov dword [current_slot],0
    xor eax,eax
    ret

; Ctrl+C on a host. Nothing else preempts a process, so the host's signal
; or control thread sends one that is running its own code here instead,
; with its next instruction pushed below its stack's 128-byte red zone.
; Everything it had in registers is kept while it yields, in case it
; belongs to a job that goes on.
host_preempt:
    pushfq
    push rax
    push rcx
    push rdx
    push rbx
    push rbp
    push rsi
    push rdi
    push r8
    push r9
    push r10
    push r11
    push r12
    push r13
    push r14
    push r15
    mov rax,rsp
    and rsp,-16
    sub rsp,528
    mov [rsp+512],rax
    fxsave [rsp]
    call host_yield
    fxrstor [rsp]
    mov rsp,[rsp+512]
    pop r15
    pop r14
    pop r13
    pop r12
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdi
    pop rsi
    pop rbp
    pop rbx
    pop rdx
    pop rcx
    pop rax
    popfq
    ret 128

; The preempted process yields as the guest's timer would make it (1),
; with no system call pending.
host_yield:
    mov ecx,[current_slot]
    dec ecx
    push rbp
    lea rdx,[saved]
    mov [rdx+rcx*8],rsp
    mov rsp,[kernel_sp]
    mov rbp,[kernel_bp]
    mov dword [current_slot],0
    mov eax,1
    ret

; Print from a process, reached through Platform.Trap with the text at
; [rsp+8]: stage it in the process's buffer page and make the print call.
host_print:
    mov rsi,[rsp+8]
    mov ecx,[rsi]
    cmp ecx,1020
    ja host_fault
    add ecx,4
    mov eax,BUFFER + 1024
    call address
    mov rdi,rdx
    rep movsb
    mov ebx,1
    mov edi,BUFFER + 1024
    mov eax,1
    jmp host_call

; The host address of byte eax of the running process's address space in
; rdx. An address it has not mapped is a fault. Keeps rax, rcx, rsi.
write_address:
    mov r11d,3
    jmp lookup_address
address:
    mov r11d,2
lookup_address:
    cmp eax,SPACE
    jae host_fault
    mov edx,[current_slot]
    dec edx
    imul edx,MAP_STRIDE
    lea r8,[maps]
    add r8,rdx
    mov edx,eax
    shr edx,21
    mov r8,[r8+rdx*8]
    test r8,r8
    jz host_fault
    mov edx,eax
    shr edx,12
    and edx,511
    movzx r10d,byte [r8+rdx+2072]
    and r10d,3
    cmp dword [r8+rdx*4],0
    je .missing
    cmp r11d,3
    jne .present
    cmp r10d,2
    jne .missing
.present:
    bts dword [r8+2584],edx
    mov edx,[r8+rdx*4]
    cmp edx,1024
    jae .more
    shl rdx,12
    add rdx,[arena]
    jmp .byte
.more:
    sub edx,1024
    shl rdx,12
    add rdx,[extension]
.byte:
    mov r8d,eax
    and r8d,4095
    add rdx,r8
    ret

.missing:
    ; Resume the interrupted address lookup after a demand fault. Keep
    ; the offset and copy-loop registers on the suspended twin's stack.
    ; Let the same fault handler decide whether a write may proceed.
    ; Immutable images and guards have no software allocation state.
    test byte [r8+rdx+2072],0xfc
    jz host_fault
    mov edx,[current_slot]
    dec edx
    shl edx,5
    lea r8,[regs]
    mov [r8+rdx+24],eax
    push rsi
    push rcx
    push rax
    push r11
    lea rdx,[.retry]
    push rdx
    push rbp
    mov edx,[current_slot]
    dec edx
    lea r8,[saved]
    mov [r8+rdx*8],rsp
    mov rsp,[kernel_sp]
    mov rbp,[kernel_bp]
    mov dword [current_slot],0
    mov eax,r11d
    ret
.retry:
    pop r11
    pop rax
    pop rcx
    pop rsi
    jmp lookup_address

; Reg(slot, index): 0 eax, 1 ebx, 2 the address as an offset into the
; process's address space or -1, 3 esi, 4 edx, 5 edi.
sl_Platform.Reg:
    mov ecx,[rsp+24]
    cmp ecx,SLOTS
    jae invalid
    mov edx,[rsp+8]
    cmp edx,5
    ja invalid
    jne .field
    mov edx,2
.field:
    shl ecx,5
    lea rax,[regs]
    add rax,rcx
    mov eax,[rax+rdx*4]
    cmp dword [rsp+8],2
    jne .done
    cmp eax,SPACE
    jae invalid
.done:
    ret

sl_Platform.Reply:
    mov ecx,[rsp+24]
    cmp ecx,SLOTS
    jae invalid
    shl ecx,5
    lea rax,[regs]
    mov edx,[rsp+8]
    mov [rax+rcx],edx
    xor eax,eax
    ret

sl_Platform.Fault:
    mov ecx,[rsp+8]
    cmp ecx,SLOTS
    jae invalid
    shl ecx,5
    lea rdx,[regs]
    mov eax,[rdx+rcx+24]
    ret

sl_User.Send:                           ; Send(handle, length)
    mov ebx,[rsp+24]
    mov esi,[rsp+8]
    mov edi,BUFFER
    mov eax,2
    jmp host_call
sl_User.Receive:                        ; Receive(handle)
    mov ebx,[rsp+8]
    mov esi,64
    mov edi,BUFFER
    mov eax,3
    jmp host_call
%define HOST_WAIT
%include "waitcalls.inc"
%include "userconsole.inc"
sl_User.Yield:
    mov eax,4
    jmp host_call
sl_User.ThreadId:
    mov eax,37
    jmp host_call
sl_User.CpuId:
    mov eax,38
    jmp host_call
sl_User.Ticks:
    mov eax,5
    jmp host_call
sl_User.ReadAt:
    mov ebx,[rsp+40]
    mov edx,[rsp+24]
    mov esi,[rsp+8]
    mov edi,BUFFER
    mov eax,12
    jmp host_call
sl_User.WriteAt:
    mov ebx,[rsp+40]
    mov edx,[rsp+24]
    mov esi,[rsp+8]
    mov edi,BUFFER
    mov eax,13
    jmp host_call
sl_User.Truncate:
    mov ebx,[rsp+24]
    mov edx,[rsp+8]
    mov eax,14
    jmp host_call
sl_User.ReadFile:                       ; ReadFile(handle)
    mov ebx,[rsp+8]
    mov esi,127
    mov edi,BUFFER
    mov eax,6
    jmp host_call
%define HOST_MEMORY
%define USE_Reserve
%define USE_Commit
%define USE_Decommit
%define USE_Unmap
%define USE_Protect
%define USE_Shrink
%define USE_Shared
%define USE_MapShared
%define USE_MemoryInfo
%define USE_Offer
%define USE_Recover
%define USE_Cold
%define USE_MapFile
%define USE_MapSharedFile
%define USE_SyncFile
%define USE_FileSize
%define USE_Snapshot
global sl_User.Reserve
global sl_User.Commit
global sl_User.Decommit
global sl_User.Unmap
global sl_User.Protect
global sl_User.Shrink
global sl_User.Shared
global sl_User.MapShared
global sl_User.MemoryInfo
global sl_User.Offer
global sl_User.Recover
global sl_User.Cold
global sl_User.MapFile
global sl_User.MapSharedFile
global sl_User.SyncFile
global sl_User.FileSize
global sl_User.Snapshot
%include "memory_calls.inc"
%define HOST_SCREEN
%define USE_Screen
%define USE_Present
%define USE_PresentRows
%define USE_Wait
%include "screencalls.inc"
sl_User.Grow:                           ; Grow(pages)
    mov esi,[rsp+8]
    mov eax,7
    jmp host_call
sl_User.Channel:
    mov eax,8
    jmp host_call
sl_User.Share:                          ; Share(handle, rights)
    mov ebx,[rsp+24]
    mov esi,[rsp+8]
    mov eax,9
    jmp host_call
sl_User.Close:                          ; Close(handle)
    mov ebx,[rsp+8]
    mov eax,10
    jmp host_call
sl_User.Pass:                           ; Pass(handle, length, moved handle)
    mov ebx,[rsp+40]
    mov esi,[rsp+24]
    mov edx,[rsp+8]
    mov edi,BUFFER
    mov eax,11
    jmp host_call
sl_User.Get:                            ; Get(index)
    mov eax,[rsp+8]
    cmp eax,4096
    jae host_fault
    add eax,BUFFER
    jmp peek
sl_User.Set:                            ; Set(index, value)
    mov eax,[rsp+24]
    cmp eax,4096
    jae host_fault
    add eax,BUFFER
    jmp poke
sl_User.Peek:                           ; Peek(address)
    mov eax,[rsp+8]
peek:
    call address
    movzx eax,byte [rdx]
    ret
sl_User.Poke:                           ; Poke(address, value)
    mov eax,[rsp+24]
poke:
    call write_address
    cmp r10d,2
    jne host_fault
    mov ecx,[rsp+8]
    mov [rdx],cl
    xor eax,eax
    ret
; CopyMemory(to, from, length) between ranges that do not overlap, a page
; piece at a time. A lookup can suspend the twin for a demand fault and
; keeps only a few registers, so the loop keeps its state on the stack and
; looks the source up again once the destination is resident.
sl_User.CopyMemory:
    mov eax,[rsp+40]
    mov edx,[rsp+24]
    mov ecx,[rsp+8]
    test ecx,ecx
    js host_fault
    mov r10d,SPACE
    lea r8,[rax+rcx]
    cmp r8,r10
    ja host_fault
    lea r9,[rdx+rcx]
    cmp r9,r10
    ja host_fault
    cmp rax,r9
    jae .apart
    cmp rdx,r8
    jb host_fault
.apart:
    sub rsp,32                          ; to, from, remaining, piece
    mov [rsp],rax
    mov [rsp+8],rdx
    mov [rsp+16],rcx
.next:
    mov rcx,[rsp+16]
    test ecx,ecx
    jz .done
    mov eax,[rsp]
    and eax,4095
    mov r9d,4096
    sub r9d,eax
    mov eax,[rsp+8]
    and eax,4095
    mov r8d,4096
    sub r8d,eax
    cmp r9d,r8d
    cmova r9d,r8d
    cmp r9d,ecx
    cmova r9d,ecx
    mov [rsp+24],r9
    mov eax,[rsp+8]
    call address
    mov eax,[rsp]
    call write_address
    cmp r10d,2
    jne host_fault
    push rdx
    mov eax,[rsp+16]
    call address
    mov rsi,rdx
    pop rdi
    mov rcx,[rsp+24]
    add [rsp],rcx
    add [rsp+8],rcx
    sub [rsp+16],rcx
    rep movsb
    jmp .next
.done:
    add rsp,32
    xor eax,eax
    ret

; Code that only processes run begins here and continues through the twins
; linked after this file, up to twin_text_end. Ctrl+C can redirect a process
; anywhere in it, never inside the calls above.
section .text
align 16
twin_text_begin:
; The trusted compiler twin expects a contiguous workspace. Marshal its
; I/O through this slot's simulated mappings, never through file pointers.
; The hosted scheduler is cooperative, so only one twin can run at a time.
align 16
compiler_image:
    incbin "compiler.bin"
host_compiler:
    lea r12,[compiler_space]
    mov rdi,r12
    xor eax,eax
    mov ecx,70*1024*1024/8
    rep stosq
    mov eax,0x4040000
    call address
    mov ecx,[rdx]
    cmp ecx,1000000
    ja host_fault
    mov [r12+0x4000000],ecx
    lea rdi,[r12+0x4001000]
    mov eax,0x4041000
.read:
    test ecx,ecx
    jz .compile
    call address
    mov rsi,rdx
    mov r9d,ecx
    cmp ecx,4096
    jbe .copy
    mov ecx,4096
.copy:
    add eax,ecx
    sub r9d,ecx
    rep movsb
    mov ecx,r9d
    jmp .read
.compile:
    call compiler_image+5
    push rax
    mov eax,0x4040000
    call address
    mov ecx,[r12+0x4000008]
    cmp ecx,0x400000
    ja host_fault
    mov [rdx+8],ecx
    lea rsi,[r12+0x4101000]
    mov eax,0x4141000
.write:
    test ecx,ecx
    jz .done
    call address
    mov rdi,rdx
    mov r9d,ecx
    cmp ecx,4096
    jbe .output
    mov ecx,4096
.output:
    add eax,ecx
    sub r9d,ecx
    rep movsb
    mov ecx,r9d
    jmp .write
.done:
    pop rax
    ret
