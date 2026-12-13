; Optional two-vCPU xAPIC guest profile. The second processor owns a
; single-entry queue for side-effect-free Slurb digest work. One entry runs
; the digest a given number of times, so one IPI covers a batch. BSP handles
; interrupts, process transitions and storage. No shared scheduler stack.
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
    or eax,0x20
    mov cr4,eax
    mov eax,[tr_root-trampoline]
    mov cr3,eax
    mov ecx,0xc0000080
    rdmsr
    or eax,0x900
    wrmsr
    mov eax,cr0
    or eax,0x80010001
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
    lidt [idtr]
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
    sti
    hlt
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
