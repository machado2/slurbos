; VMware xAPIC profile, BSP 0 and a bounded array of application processors.
; Each worker owns its own mailbox, address space root, TSS, gates and
; stacks. One cache line per worker also holds its digest batch.
META
    db "-Digest.Compute 0",10
extern sl_Digest.Compute
section .bss
alignb 16
ap_page: resq 1
lapic: resq 1
online: resd 1
wanted: resd 1
last_ticks: resd 1
alignb 64
run_state: resb 64 * WORKERS          ; idle, dispatched, running, stopped
run_slot equ run_state+4
run_quantum equ run_state+8
run_event equ run_state+12
run_began equ run_state+16
run_ticks equ run_state+20
run_forwarded equ run_state+24        ; quantum interrupts issued by BSP
work_state equ run_state+32           ; 0 idle, 1 submitted, 2 complete, 3 stop
work_result equ run_state+36
work_cpu equ run_state+40             ; APIC ID of the worker
work_count equ run_state+44
section .text

section .text

; Probe before the last firmware memory map. Restrict startup to a VM
; with a zero-based package of up to WORKERS+1 logical CPUs and an enabled legacy APIC.
reserve_ap:
    sub rsp,40
    mov eax,1
    cpuid
    bt ecx,31
    jnc .done
    shr ebx,16
    cmp bx,2
    jb .done
    cmp bx,WORKERS+1
    ja .done
    dec ebx
    mov [wanted],ebx
    bt edx,9
    jnc .done
    mov ecx,0x1b
    rdmsr
    mov edx,eax
    and edx,0xd00
    cmp edx,0x900
    jne .done
    and eax,0xfffff000
    mov [lapic],rax
    mov qword [ap_page],0x9ffff
    mov ecx,1
    mov edx,2
    mov r8d,1
    lea r9,[ap_page]
    mov rax,[services]
    call [rax+40]
    test rax,rax
    jz .done
    mov qword [ap_page],0
.done:
    add rsp,40
    ret

map_ap:
    cmp qword [ap_page],0
    je .done
    mov rax,[root]
    shr rax,32
    jnz .disable
    lea rax,[ap_entry]
    shr rax,32
    jnz .disable
    mov rdi,[ap_page]
    lea rsi,[trampoline]
    mov ecx,trampoline_end-trampoline
    rep movsb
    mov r8,[ap_page]
    mov eax,[root]
    mov [r8+tr_root-trampoline],eax
    lea rax,[ap_entry]
    mov [r8+tr_pc-trampoline],eax
    lea rax,[gdt]
    mov [r8+tr_gdt-trampoline],eax
    lea r9,[r8+4096]
    mov r10d,1
    call map_range
    mov r8,[lapic]
    lea r9,[r8+4096]
    mov r10d,0x1b
    bts r10,63
    jmp map_range
.disable:
    mov qword [ap_page],0
.done:
    ret

bits 16
trampoline:
    cli
    cld
    mov ax,cs
    mov ds,ax
    o32 lgdt [tr_gdtr-trampoline]
    mov eax,cr4
    or eax,0x620                        ; PAE, FXSAVE and SIMD exceptions
    mov cr4,eax
    mov eax,[tr_root-trampoline]
    mov cr3,eax
    mov ecx,0xc0000080
    rdmsr
    or eax,0x900
    wrmsr
    mov eax,cr0
    and eax,0xfffffffb                  ; no x87 emulation
    or eax,0x80010023
    mov cr0,eax
    db 0x66,0xea
tr_pc: dd 0
    dw 8
tr_root: dd 0
tr_gdtr: dw 23
tr_gdt: dd 0
trampoline_end:
bits 64

ap_entry:
    mov rax,[lapic]
    mov eax,[rax+0x20]
    shr eax,24
%assign apid 0
%rep WORKERS
    cmp eax,apid+1
    je worker_%[apid]
%assign apid apid+1
%endrep
    jmp halt

ap_irq:
    push rax
    mov rax,[lapic]
    mov dword [rax+0xb0],0
    pop rax
ap_spurious:
    iretq

; Distinct trap targets avoid relying on any user-controlled segment
; register or shared current-process pointer to recover the saved context.
%macro WORKER 1
section .bss
alignb 16
%%ap_stack: resb 32768
%%ap_top:
%%quantum_ap: resd 1
alignb 16
%%current_ap: resq 1
%%resume_sp_ap: resq 1
%%tss_ap: resb 104
alignb 16
%%ap_trap_stack: resb 32768
%%ap_trap_top:
%%idt_ap: resb 4096
section .data
align 8
%%idtr_ap: dw 4095
         dq %%idt_ap
section .rdata
align 8
%%ap_handlers: dq %%ap_fault,%%ap_fault_code,%%ap_page_fault,ap_spurious,ap_irq,%%ap_tick,%%ap_system_call,ap_spurious,ap_spurious,ap_spurious,ap_spurious
section .text
worker_%1:
    mov ax,16
    mov ds,ax
    mov es,ax
    mov ss,ax
    lea rsp,[%%ap_top]
    ; The whole descriptor table, a task state and gates of its own: this
    ; processor takes traps from processes on its own trap stack.
    lgdt [gdtr]
    lea rax,[%%ap_trap_top]
    mov [%%tss_ap+4],rax
    mov word [%%tss_ap+102],104
    lea rax,[%%tss_ap]
    lea rdi,[tss_ap_descriptor+16*%1]
    call task_descriptor
    mov ax,56+16*%1
    ltr ax
    lea rdi,[%%idt_ap]
    lea rsi,[%%ap_handlers]
    call install_gates
    lidt [%%idtr_ap]
    fninit
    mov rax,[lapic]
    mov dword [rax+0xf0],0x1ff
    mov dword [rax+0x80],0
    mov dword [online],%1+1
.loop:
    cli
    cmp dword [work_state + %1*64],3
    je halt
    cmp dword [work_state + %1*64],1
    je .work
    cmp dword [run_state + %1*64],1
    je .run
    sti
    hlt
    jmp .loop
.run:
    mov dword [run_state + %1*64],2
    call %%ap_run
    mov [run_event + %1*64],eax
    mov eax,[ticks]
    sub eax,[run_began + %1*64]
    mov [run_ticks + %1*64],eax
    mov dword [run_state + %1*64],3
    jmp .loop
.work:
    mov rax,[lapic]
    mov eax,[rax+0x20]
    shr eax,24
    mov [work_cpu + %1*64],eax
    call sl_Digest.Compute
    mov [work_result + %1*64],eax
    ; Every digest of a batch reads the same request. Report -1 if any
    ; repetition disagrees with the first.
.repeat:
    dec dword [work_count + %1*64]
    jz .finish
    call sl_Digest.Compute
    cmp eax,[work_result + %1*64]
    je .repeat
    mov dword [work_result + %1*64],-1
    jmp .repeat
.finish:
    mov dword [work_state + %1*64],2
    jmp .loop
; Enter the dispatched slot on this processor. Returns the event in eax
; when the process traps: 0 a system call, 1 the end of its quantum, 2 a
; page fault, -1 another fault or an unusable slot.
%%ap_run:
    mov ecx,[run_slot + %1*64]
    call slot_table
    mov r9,rax
    mov ecx,[run_slot + %1*64]
    call context
    or r9,7
    mov rsi,[user_pd_ap + %1*8]
    mov [rsi],r9
    add r9,4096
    mov [rsi+8],r9
    mov ecx,[run_quantum + %1*64]
    mov [%%quantum_ap],ecx
    inc dword [rax+152]
    mov [%%current_ap],rax
    mov [%%resume_sp_ap],rsp
    mov rcx,[user_root_ap + %1*8]
    mov cr3,rcx
    RESUME_USER

; The first processor's timer forwards each tick while a process runs here.
%%ap_tick:
    push rax
    mov rax,[lapic]
    mov dword [rax+0xb0],0
    pop rax
    test byte [rsp+8],3
    jz .done
    dec dword [%%quantum_ap]
    jle .preempt
.done:
    iretq
.preempt:
    SAVE_USER %%current_ap
    mov eax,1
    jmp %%ap_leave
%%ap_fault_code:
    add rsp,8
%%ap_fault:
    test byte [rsp+8],3
    jz %%ap_kernel_fault
    SAVE_USER %%current_ap
    mov eax,-1
    jmp %%ap_leave
%%ap_kernel_fault:
    cld
    lea rsi,[bad_cpu]
    jmp fatal
%%ap_page_fault:
    ; The core handles missing pages and copy-on-write faults.
    ; Reserved-bit and instruction-fetch faults are always fatal.
    test byte [rsp],0x18
    jnz %%ap_fault_code
    test byte [rsp+16],3
    jz %%ap_kernel_fault
    test byte [rsp],2
    lea rsp,[rsp+8]
    SAVE_USER %%current_ap
    mov rcx,cr2
    mov [rax+144],rcx
    mov eax,2
    jz %%ap_leave
    mov eax,3
    jmp %%ap_leave
%%ap_system_call:
    SAVE_USER %%current_ap
    xor eax,eax
%%ap_leave:
    cld
    mov rcx,[root]
    mov cr3,rcx
    mov qword [%%current_ap],0
    mov rsp,[%%resume_sp_ap]
    ret

%endmacro
%assign apid 0
%rep WORKERS
    WORKER %[apid]
%assign apid apid+1
%endrep

; The caller sends at most one IPI per completion. Wait for the previous
; local delivery to finish before publishing another destination.
send_to:
    ; Serialize the two ICR writes against timer forwarding on this CPU.
    pushfq
    cli
    mov rdx,[lapic]
    mov ecx,100000
.wait:
    test dword [rdx+0x300],0x1000
    jz .send
    pause
    loop .wait
    popfq
    ret
.send:
    mov ecx,r8d
    shl ecx,24
    mov [rdx+0x310],ecx
    mov [rdx+0x300],eax
    popfq
    ret

start_ap:
    cmp qword [ap_page],0
    je .done
    mov r12d,1
.start:
    mov r8d,r12d
    mov eax,0xc500
    call send_to
    call sl_Platform.WaitTick
    call sl_Platform.WaitTick
    mov ebx,2
.sipi:
    mov r8d,r12d
    mov eax,[ap_page]
    shr eax,12
    or eax,0x600
    call send_to
    mov esi,10
.await:
    call sl_Platform.WaitTick
    cmp [online],r12d
    je .ready
    dec esi
    jnz .await
    dec ebx
    jnz .sipi
    ret
.ready:
    inc r12d
    cmp r12d,[wanted]
    jbe .start
.done:
    ret

stop_ap:
    mov r8d,[online]
.loop:
    test r8d,r8d
    jz .done
    lea eax,[r8-1]
    shl eax,6
    lea rdx,[work_state]
    mov dword [rdx+rax],3
    mov eax,0x40
    call send_to
    dec r8d
    jmp .loop
.done:
    ret

api Cores,0
    mov eax,[online]
    inc eax
    ret

; Given a one-based CPU in r8d, return its mailbox in rdx. The BSP
; is the only producer. It reuses the slot only after reading the result.
%macro MAILBOX 0
    test r8d,r8d
    jz invalid
    cmp r8d,[online]
    ja invalid
    lea eax,[r8-1]
    shl eax,6
    lea rdx,[run_state]
    add rdx,rax
%endmacro

api Submit,11
    mov r8d,[ARG2]
    MAILBOX
    cmp dword [rdx],0
    jne invalid
    cmp dword [rdx+32],0
    jne invalid
    mov eax,[ARG1]
    cmp eax,1
    jl invalid
    cmp eax,1000
    jg invalid
    mov [rdx+44],eax
    mov dword [rdx+40],0
    mov dword [rdx+32],1
    mov eax,0x40
    call send_to
    xor eax,eax
    ret

; The scheduler chooses the specific idle worker. Arguments are the
; slot, quantum and one-based CPU number. Never overwrite a completion.
api Dispatch,111
    cmp dword [ARG2],1
    jl invalid
    mov ecx,[ARG3]
    call context
    mov rdx,[rax+120]
    shr rdx,47
    jnz invalid
    mov r8d,[ARG1]
    MAILBOX
    cmp dword [rdx+32],0
    jne invalid
    cmp dword [rdx],0
    jne invalid
    mov ecx,[ARG3]
    mov [rdx+4],ecx
    mov ecx,[ARG2]
    mov [rdx+8],ecx
    mov ecx,[ticks]
    mov [rdx+16],ecx
    mov dword [rdx+24],0
    mov dword [rdx],1
    mov eax,0x40
    call send_to
    xor eax,eax
    ret

; Return one completed slot and event, or -3 if an outstanding worker
; has stopped responding. Copy its accounting before reusing the mailbox.
api Remote,0
    ; The BSP may finish saving its own context before a worker has
    ; handled the same forwarded tick. Drain completed work first, then
    ; allow one bounded grace period across all due mailboxes. Otherwise
    ; an idle CPU can lose an entire quantum to a late completion.
    mov r9d,65536
    mov r10d,[ticks]
.retry:
    xor r8d,r8d
    mov ecx,[online]
    lea rdx,[run_state]
    test ecx,ecx
    jz .busy
.scan:
    mov eax,[rdx]
    cmp eax,3
    je .take
    test eax,eax
    jz .next
    mov eax,[ticks]
    sub eax,[rdx+16]
    cmp eax,500
    ja .timeout
    ; A dispatched CPU might not yet have entered user mode. Only
    ; wait after forwarding its entire quantum, never on elapsed time.
    mov eax,[rdx+24]
    cmp eax,[rdx+8]
    jb .next
    cmp dword [rdx],2
    jb .next
    mov r8d,1
.next:
    add rdx,64
    loop .scan
.busy:
    pause
    test r8d,r8d
    jz invalid
    cmp r10d,[ticks]
    jne invalid
    dec r9d
    jnz .retry
    jmp invalid
.timeout:
    mov eax,-3
    ret
.take:
    mov eax,[rdx+12]
    and eax,7
    ; Low three bits are the event, then three CPU bits and the slot.
    mov r8d,[online]
    sub r8d,ecx
    inc r8d
    lea eax,[rax+r8*8]
    mov ecx,[rdx+4]
    shl ecx,6
    add eax,ecx
    mov ecx,[rdx+20]
    mov [last_ticks],ecx
    mov dword [rdx],0
    ret

api RemoteTicks,0
    mov eax,[last_ticks]
    ret

; The local APIC ID of the calling CPU. The APIC is mapped only once the
; second CPU is online; a single CPU is the BSP, ID 0.
api CpuId,0
    cmp dword [online],0
    je .none
    mov rax,[lapic]
    mov eax,[rax+0x20]
    shr eax,24
    ret
.none:
    xor eax,eax
    ret

api WorkCpu,1
    mov r8d,[ARG1]
    MAILBOX
    mov eax,[rdx+40]
    ret

api Collect,1
    mov r8d,[ARG1]
    MAILBOX
    cmp dword [rdx+32],0
    je invalid
    mov ecx,[ticks]
.wait:
    cmp dword [rdx+32],2
    je .done
    mov eax,[ticks]
    sub eax,ecx
    cmp eax,100
    jae .timeout
    pause
    jmp .wait
.done:
    mov eax,[rdx+36]
    mov dword [rdx+32],0
    ret
.timeout:
    ; Do not reuse the shared request while the reader may still run.
    lea rsi,[bad_cpu]
    jmp fatal
