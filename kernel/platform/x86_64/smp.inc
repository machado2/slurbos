; Optional two-vCPU xAPIC guest profile. The second processor owns a
; single-entry queue for side-effect-free Slurb digest work. One entry runs
; the digest a given number of times, so one IPI covers a batch. It also
; runs one process at a time for the core: it enters the process, and when
; the process traps it saves the context, records why and waits. The core
; runs only on the first processor, which handles every system call, the
; timer and storage. No shared scheduler stack.
META
    db "-Digest.Compute 0",10
extern sl_Digest.Compute
section .bss
alignb 16
ap_stack: resb 32768
ap_top:
ap_page: resq 1
lapic: resq 1
online: resd 1
alignb 64
work_state: resd 1                     ; 0 idle, 1 submitted, 2 complete, 3 stop
work_result: resd 1
work_cpu: resd 1                       ; APIC ID of the CPU that ran the work
work_count: resd 1                     ; digests left in the submitted batch
run_state: resd 1                      ; 0 idle, 1 dispatched, 2 running, 3 stopped
run_slot: resd 1
run_quantum: resd 1
run_event: resd 1
run_began: resd 1
run_ticks: resd 1
quantum_ap: resd 1
alignb 16
current_ap: resq 1
resume_sp_ap: resq 1
tss_ap: resb 104
alignb 16
ap_trap_stack: resb 32768
ap_trap_top:
idt_ap: resb 4096
section .data
align 8
idtr_ap: dw 4095
         dq idt_ap
section .rdata
align 8
ap_handlers: dq ap_fault,ap_fault_code,ap_page_fault,ap_spurious,ap_irq,ap_tick,ap_system_call,ap_spurious
section .text

; Probe before the last firmware memory map. Restrict startup to a VM
; with a zero-based two-logical-CPU package and an enabled legacy APIC.
reserve_ap:
    sub rsp,40
    mov eax,1
    cpuid
    bt ecx,31
    jnc .done
    shr ebx,16
    cmp bx,2
    jne .done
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
    mov ax,16
    mov ds,ax
    mov es,ax
    mov ss,ax
    lea rsp,[ap_top]
    ; The whole descriptor table, a task state and gates of its own: this
    ; processor takes traps from processes on its own trap stack.
    lgdt [gdtr]
    lea rax,[ap_trap_top]
    mov [tss_ap+4],rax
    mov word [tss_ap+102],104
    lea rax,[tss_ap]
    lea rdi,[tss_ap_descriptor]
    call task_descriptor
    mov ax,56
    ltr ax
    lea rdi,[idt_ap]
    lea rsi,[ap_handlers]
    call install_gates
    lidt [idtr_ap]
    fninit
    mov rax,[lapic]
    mov dword [rax+0xf0],0x1ff
    mov dword [rax+0x80],0
    mov dword [online],1
.loop:
    cli
    cmp dword [work_state],3
    je halt
    cmp dword [work_state],1
    je .work
    cmp dword [run_state],1
    je .run
    sti
    hlt
    jmp .loop
.run:
    mov dword [run_state],2
    mov eax,[ticks]
    mov [run_began],eax
    call ap_run
    mov [run_event],eax
    mov eax,[ticks]
    sub eax,[run_began]
    mov [run_ticks],eax
    mov dword [run_state],3
    jmp .loop
.work:
    mov rax,[lapic]
    mov eax,[rax+0x20]
    shr eax,24
    mov [work_cpu],eax
    call sl_Digest.Compute
    mov [work_result],eax
    ; Every digest of a batch reads the same request. Report -1 if any
    ; repetition disagrees with the first.
.repeat:
    dec dword [work_count]
    jz .finish
    call sl_Digest.Compute
    cmp eax,[work_result]
    je .repeat
    mov dword [work_result],-1
    jmp .repeat
.finish:
    mov dword [work_state],2
    jmp .loop
ap_irq:
    push rax
    mov rax,[lapic]
    mov dword [rax+0xb0],0
    pop rax
ap_spurious:
    iretq

; Enter the dispatched slot on this processor. Returns the event in eax
; when the process traps: 0 a system call, 1 the end of its quantum, 2 a
; page fault, -1 another fault or an unusable slot.
ap_run:
    mov ecx,[run_slot]
    call slot_table
    mov r9,rax
    mov ecx,[run_slot]
    call context
    or r9,7
    mov rsi,[user_pd_ap]
    mov [rsi],r9
    mov ecx,[run_quantum]
    mov [quantum_ap],ecx
    inc dword [rax+152]
    mov [current_ap],rax
    mov [resume_sp_ap],rsp
    mov rcx,[user_root_ap]
    mov cr3,rcx
    RESUME_USER

; The first processor's timer forwards each tick while a process runs here.
ap_tick:
    push rax
    mov rax,[lapic]
    mov dword [rax+0xb0],0
    pop rax
    test byte [rsp+8],3
    jz .done
    dec dword [quantum_ap]
    jle .preempt
.done:
    iretq
.preempt:
    SAVE_USER current_ap
    mov eax,1
    jmp ap_leave
ap_fault_code:
    add rsp,8
ap_fault:
    test byte [rsp+8],3
    jz ap_kernel_fault
    SAVE_USER current_ap
    mov eax,-1
    jmp ap_leave
ap_kernel_fault:
    cld
    lea rsi,[bad_cpu]
    jmp fatal
ap_page_fault:
    add rsp,8
    test byte [rsp+8],3
    jz ap_kernel_fault
    SAVE_USER current_ap
    mov rcx,cr2
    mov [rax+144],rcx
    mov eax,2
    jmp ap_leave
ap_system_call:
    SAVE_USER current_ap
    xor eax,eax
ap_leave:
    cld
    mov rcx,[root]
    mov cr3,rcx
    mov qword [current_ap],0
    mov rsp,[resume_sp_ap]
    ret

; The caller sends at most one IPI per completion. Wait for the previous
; local delivery to finish before publishing another destination.
send_ipi:
    mov rdx,[lapic]
    mov ecx,100000
.wait:
    test dword [rdx+0x300],0x1000
    jz .send
    pause
    loop .wait
    ret
.send:
    mov dword [rdx+0x310],0x01000000
    mov [rdx+0x300],eax
    ret

start_ap:
    cmp qword [ap_page],0
    je .done
    mov eax,0xc500
    call send_ipi
    call sl_Platform.WaitTick
    call sl_Platform.WaitTick
    mov ebx,2
.sipi:
    mov eax,[ap_page]
    shr eax,12
    or eax,0x600
    call send_ipi
    mov esi,5
.await:
    call sl_Platform.WaitTick
    cmp dword [online],1
    je .done
    dec esi
    jnz .await
    dec ebx
    jnz .sipi
.done:
    ret

stop_ap:
    cmp dword [online],0
    je .done
    mov dword [work_state],3
    mov eax,0x40
    call send_ipi
.done:
    ret

api Cores,0
    mov eax,[online]
    inc eax
    ret

api Submit,1
    cmp dword [online],0
    je invalid
    cmp dword [work_state],0
    jne invalid
    mov eax,[ARG1]
    cmp eax,1
    jl invalid
    cmp eax,1000
    jg invalid
    mov [work_count],eax
    mov dword [work_state],1
    mov eax,0x40
    call send_ipi
    xor eax,eax
    ret

; Dispatch(slot, quantum): run the slot on the second processor. Fails
; without one, or while it still holds a process.
api Dispatch,11
    cmp dword [online],0
    je invalid
    cmp dword [run_state],0
    jne invalid
    mov eax,[ARG1]
    cmp eax,1
    jl invalid
    mov [run_quantum],eax
    mov ecx,[ARG2]
    call context
    mov rdx,[rax+120]
    shr rdx,47
    jnz invalid
    mov ecx,[ARG2]
    mov [run_slot],ecx
    mov dword [run_state],1
    mov eax,0x40
    call send_ipi
    xor eax,eax
    ret

; Remote(): -2 when nothing was dispatched, -1 while the process still
; runs, else its slot times eight plus why it stopped: 0 a system call,
; 1 the end of its quantum, 2 a page fault, 3 another fault. Reading the
; result frees the second processor for the next process.
api Remote,0
    mov eax,[run_state]
    test eax,eax
    jz .idle
    cmp eax,3
    jne .busy
    mov eax,[run_event]
    cmp eax,-1
    jne .code
    mov eax,3
.code:
    mov ecx,[run_slot]
    lea eax,[rax+rcx*8]
    mov dword [run_state],0
    ret
.idle:
    mov eax,-2
    ret
.busy:
    pause
    mov eax,-1
    ret

; Timer ticks the last collected process spent on the second processor.
api RemoteTicks,0
    mov eax,[run_ticks]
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

api WorkCpu,0
    cmp dword [online],0
    je invalid
    mov eax,[work_cpu]
    ret

api Collect,0
    cmp dword [work_state],0
    je invalid
    mov ecx,[ticks]
.wait:
    cmp dword [work_state],2
    je .done
    mov eax,[ticks]
    sub eax,ecx
    cmp eax,100
    jae .timeout
    pause
    jmp .wait
.done:
    mov eax,[work_result]
    mov dword [work_state],0
    ret
.timeout:
    ; Do not reuse the shared request while the reader may still run.
    lea rsi,[bad_cpu]
    jmp fatal
