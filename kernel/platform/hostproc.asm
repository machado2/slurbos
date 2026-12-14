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
%define SLOTS 8
%define STACK (64 * 1024)
%define SPACE 0x200000
%define BUFFER 0x20000
META
    db "SLM1 ", TARGET, " stack16 i32 b32 str64 sync Platform", 10
    db "+Platform.Prepare 1", 10, "+Platform.Map 1111", 10, "+Platform.Start 111", 10
    db "+Platform.Enter 11", 10, "+Platform.Reg 11", 10, "+Platform.Reply 11", 10
    db "+Platform.Fault 1", 10
    db "-Hello.Main 0", 10, "-Digest.Compute 0", 10, "-Ping.Main 0", 10
    db "-Adder.Main 0", 10, "-Wave.Main 0", 10, "-Reader.Main 0", 10
    db "-Grower.Main 0", 10, "-Deep.Main 0", 10, "-Counter.Main 0", 10, "-Caller.Main 0", 10
    db "SLM1 ", TARGET, " stack16 i32 b32 str64 sync User", 10
    db "+User.Send 11", 10, "+User.Receive 1", 10, "+User.Yield 0", 10
    db "+User.Ticks 0", 10, "+User.ReadFile 1", 10, "+User.Get 1", 10
    db "+User.Set 11", 10, "+User.Grow 1", 10, "+User.Channel 0", 10
    db "+User.Share 11", 10, "+User.Close 1", 10, "+User.Pass 111", 10
    db "+User.Peek 1", 10, "+User.Poke 11", 10
extern arena, extension, extent, current_slot, trap_entry
extern sl_Hello.Main, sl_Digest.Compute, sl_Ping.Main, sl_Adder.Main, sl_Wave.Main, sl_Reader.Main
extern sl_Grower.Main, sl_Deep.Main, sl_Counter.Main, sl_Caller.Main
global sl_Platform.Prepare, sl_Platform.Map, sl_Platform.Start, sl_Platform.Enter
global sl_Platform.Reg, sl_Platform.Reply, sl_Platform.Fault
global sl_User.Send, sl_User.Receive, sl_User.Yield, sl_User.Ticks, sl_User.ReadFile
global sl_User.Get, sl_User.Set, sl_User.Grow, sl_User.Channel, sl_User.Share
global sl_User.Close, sl_User.Pass, sl_User.Peek, sl_User.Poke

section .data
align 8
; The twin of each program of the boot volume, in its order. The fault
; probes and the spinner need a real processor boundary and have none.
programs: dq sl_Hello.Main,0,0,0,sl_Digest.Compute,sl_Ping.Main,sl_Adder.Main,0
          dq sl_Wave.Main,sl_Reader.Main,0,sl_Grower.Main,sl_Deep.Main
          dq sl_Counter.Main,sl_Caller.Main
PROGRAMS equ ($-programs)/8
section .bss
alignb 16
stacks: resb SLOTS * STACK
saved: resq SLOTS                       ; stack of each suspended process
entries: resq SLOTS
regs: resd SLOTS * 8                    ; eax, ebx, offset, esi, edx
maps: resw SLOTS * (SPACE / 4096)       ; pool page behind each process page
kernel_sp: resq 1
kernel_bp: resq 1

section .text
invalid:
    mov eax,-1
    ret

; The map of the slot in ecx in rax, or the invalid result.
slot_map:
    cmp ecx,SLOTS
    jae .invalid
    shl ecx,10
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
    mov ecx,SPACE / 4096 / 4
    rep stosq
    mov ecx,[rsp+8]
    lea rdx,[saved]
    mov qword [rdx+rcx*8],0
    ret

; Map(slot, page of the process, page of the pool, mode): record the page.
; A host cannot protect it, so the mode only says whether it is mapped.
sl_Platform.Map:
    mov ecx,[rsp+56]
    call slot_map
    mov edx,[rsp+40]
    cmp edx,SPACE / 4096
    jae invalid
    lea r8,[rax+rdx*2]
    xor eax,eax
    mov ecx,[rsp+8]
    test ecx,ecx
    jz .store
    cmp ecx,2
    ja invalid
    mov eax,[rsp+24]
    cmp eax,16
    jb invalid
    cmp eax,[extent]
    jae invalid
.store:
    mov [r8],ax
    xor eax,eax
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
address:
    cmp eax,SPACE
    jae host_fault
    mov edx,[current_slot]
    dec edx
    shl edx,10
    lea r8,[maps]
    add r8,rdx
    mov edx,eax
    shr edx,12
    movzx edx,word [r8+rdx*2]
    test edx,edx
    jz host_fault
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

; A host process takes no page faults: its stack is the host's.
sl_Platform.Fault:
    jmp invalid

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
sl_User.Yield:
    mov eax,4
    jmp host_call
sl_User.Ticks:
    mov eax,5
    jmp host_call
sl_User.ReadFile:                       ; ReadFile(handle)
    mov ebx,[rsp+8]
    mov esi,127
    mov edi,BUFFER
    mov eax,6
    jmp host_call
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
    cmp eax,516
    jae host_fault
    add eax,BUFFER
    jmp peek
sl_User.Set:                            ; Set(index, value)
    mov eax,[rsp+24]
    cmp eax,516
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
    call address
    mov ecx,[rsp+8]
    mov [rdx],cl
    xor eax,eax
    ret
