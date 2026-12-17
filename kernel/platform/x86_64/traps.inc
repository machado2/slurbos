; Each processor has a trap stack distinct from its suspended kernel stack.
; Each process slot keeps a saved context: 0 rax, rbx, rcx, rdx, rsi, rdi,
; rbp and r8-r15 in that order, 120 rip, 128 rflags, 136 rsp, 144 the
; address of its last page fault, 152 its runs on the second processor and
; at 192 the 512-byte x87 and SSE state. Each slot has a directory.
; Leaf tables are initialized and linked only for populated 2 MiB spans.
%define CONTEXT 704
%define STACK_TOP 0x40000
section .bss
alignb 16
tss: resb 104
alignb 16
trap_stack: resb 32768
trap_top:
resume_sp: resq 1
saved_bp: resq 1
current: resq 1                         ; context of the running process
quantum: resd 1                         ; timer ticks left before preemption
alignb 64
contexts: resb SLOTS * CONTEXT
alignb 4096
slot_pt: resb SLOTS * MAP_STRIDE

section .text
; Enable x87 and SSE state explicitly instead of inheriting the firmware's
; choice: no emulation, native x87 errors, FXSAVE and SIMD exceptions.
fpu_init:
    mov rax,cr0
    and rax,~4
    or rax,0x22
    mov cr0,rax
    mov rax,cr4
    or rax,0x600
    mov cr4,rax
    fninit
    ret

; Fill the descriptor at rdi for the task state at rax.
task_descriptor:
    mov word [rdi],103
    mov [rdi+2],ax
    shr rax,16
    mov [rdi+4],al
    mov byte [rdi+5],0x89
    mov [rdi+7],ah
    shr rax,16
    mov [rdi+8],eax
    ret

; Fill the 256 gates at rdi from the eleven handlers at rsi: exceptions
; without and with an error code, the page fault, the timer, the two
; interprocessor vectors, the system call, spurious interrupt, IRQ14, IRQ1
; and IRQ12.
install_gates:
    xor ecx,ecx
.gate:
    mov rax,[rsi]
    cmp ecx,32
    jae .irq
    mov edx,0x60227d00                ; exceptions with an error code
    bt edx,ecx
    jnc .install
    mov rax,[rsi+8]
    cmp ecx,14
    jne .install
    mov rax,[rsi+16]
    jmp .install
.irq:
    jne .wake
    mov rax,[rsi+24]
.wake:
    cmp ecx,33
    jne .disk
    mov rax,[rsi+72]
.disk:
    cmp ecx,46
    jne .mouse
    mov rax,[rsi+64]
.mouse:
    cmp ecx,44
    jne .ipi
    mov rax,[rsi+80]
.ipi:
    cmp ecx,64
    jne .tick
    mov rax,[rsi+32]
.tick:
    cmp ecx,65
    jne .system
    mov rax,[rsi+40]
.system:
    cmp ecx,128
    jne .spurious
    mov rax,[rsi+48]
.spurious:
    cmp ecx,255
    jne .install
    mov rax,[rsi+56]
.install:
    mov [rdi],ax
    mov word [rdi+2],8
    mov word [rdi+4],0x8e00
    shr rax,16
    mov [rdi+6],ax
    shr rax,16
    mov [rdi+8],eax
    mov dword [rdi+12],0
    add rdi,16
    inc ecx
    cmp ecx,256
    jb .gate
    mov byte [rdi-4096+128*16+5],0xee
    ret

section .rdata
align 8
handlers: dq fault,fault_code,page_fault,timer_irq,ap_irq,ap_spurious,system_call,ap_spurious,ata_irq,keyboard_irq,mouse_irq
section .text
traps_init:
    call fpu_init
    lea rax,[trap_top]
    mov [tss+4],rax
    mov word [tss+102],104
    lea rax,[tss]
    lea rdi,[tss_descriptor]
    call task_descriptor
    mov ax,40
    ltr ax
    lea rdi,[idt]
    lea rsi,[handlers]
    call install_gates
    lidt [idtr]
    ret

timer_init:
    ; Remap the 8259 pair. PIT channel 0 at ~100 Hz. The secondary PIC
    ; brings the mouse's IRQ12 and, with a mounted scratch volume, IRQ14
    ; through the cascade.
    mov al,0x11
    out 0x20,al
    out 0xa0,al
    mov al,32
    out 0x21,al
    mov al,40
    out 0xa1,al
    mov al,4
    out 0x21,al
    mov al,2
    out 0xa1,al
    mov al,1
    out 0x21,al
    out 0xa1,al
    mov al,0xef
    cmp byte [disk_mode],1
    jne .mask
    mov al,0xaf
.mask:
    out 0xa1,al
    mov al,0xf8
    out 0x21,al
    mov al,0x36
    out 0x43,al
    mov ax,11932
    out 0x40,al
    mov al,ah
    out 0x40,al
    sti
    ret

; Save the interrupted process from a trap stack, where rsp points to its
; interrupt frame. The argument is the processor's running context.
%macro SAVE_USER 1
    push rax
    mov rax,[%1]
    mov [rax+8],rbx
    mov [rax+16],rcx
    mov [rax+24],rdx
    mov [rax+32],rsi
    mov [rax+40],rdi
    mov [rax+48],rbp
    mov [rax+56],r8
    mov [rax+64],r9
    mov [rax+72],r10
    mov [rax+80],r11
    mov [rax+88],r12
    mov [rax+96],r13
    mov [rax+104],r14
    mov [rax+112],r15
    pop qword [rax]
    mov rcx,[rsp]
    mov [rax+120],rcx
    mov rcx,[rsp+16]
    mov [rax+128],rcx
    mov rcx,[rsp+24]
    mov [rax+136],rcx
    fxsave [rax+192]
%endmacro

; Resume the process whose context is in rax, with interrupts disabled and
; its mappings in place. Only arithmetic and direction flags are its own.
%macro RESUME_USER 0
    fxrstor [rax+192]
    push 0x1b
    push qword [rax+136]
    mov rcx,[rax+128]
    and ecx,0xcd5
    or ecx,0x202
    push rcx
    push 0x23
    push qword [rax+120]
    mov rbx,[rax+8]
    mov rcx,[rax+16]
    mov rdx,[rax+24]
    mov rsi,[rax+32]
    mov rdi,[rax+40]
    mov rbp,[rax+48]
    mov r8,[rax+56]
    mov r9,[rax+64]
    mov r10,[rax+72]
    mov r11,[rax+80]
    mov r12,[rax+88]
    mov r13,[rax+96]
    mov r14,[rax+104]
    mov r15,[rax+112]
    mov rax,[rax]
    iretq
%endmacro

; The timer preempts a process when its quantum ends, here and, through an
; interrupt of its own, on the second processor. Kernel code is not
; preempted.
timer_irq:
    push rax
    inc dword [ticks]
    ; Keep wall time independent of the wrapping scheduler counter.
    mov eax,[wall_ticks]
    test eax,eax
    js .no_time
    inc eax
    cmp eax,8640000
    jb .store_time
    xor eax,eax
.store_time:
    mov [wall_ticks],eax
.no_time:
    cmp dword [voice_left],0
    je .no_cue
    call speaker_tick
.no_cue:
    mov al,0x20
    out 0x20,al
    cmp dword [online],0
    je .local
    push rcx
    push rdx
    push r8
    xor r8d,r8d
.forward:
    mov ecx,r8d
    shl ecx,6
    lea rdx,[run_state]
    inc r8d
    cmp dword [rdx+rcx],2
    jne .next
    inc dword [rdx+rcx+24]            ; run_forwarded for this mailbox
    mov eax,0x41
    call send_to
.next:
    cmp r8d,[online]
    jb .forward
    pop r8
    pop rdx
    pop rcx
.local:
    pop rax
    test byte [rsp+8],3
    jz .done
    dec dword [quantum]
    jz .preempt
.done:
    iretq
.preempt:
    SAVE_USER current
    mov eax,1
    jmp leave_user

fault_code:
    add rsp,8
fault:
    test byte [rsp+8],3
    jnz user_fault
kernel_fault:
    cld
    lea rsp,[stack_end]
    lea rsi,[bad_cpu]
    jmp fatal

; A page fault of a process returns to the core with the address: a stack
; may grow where it faulted.
page_fault:
    ; The core handles missing pages and copy-on-write faults.
    ; Reserved-bit and instruction-fetch faults are always fatal.
    test byte [rsp],0x18
    jnz fault_code
    test byte [rsp+16],3
    jz kernel_fault
    test byte [rsp],2
    lea rsp,[rsp+8]
    SAVE_USER current
    mov rcx,cr2
    mov [rax+144],rcx
    mov eax,2
    jz leave_user
    mov eax,3
    jmp leave_user

; Every system call returns to the Slurb core, which reads the arguments
; from the saved context, checks handles and rights and stores the reply.
system_call:
    SAVE_USER current
    xor eax,eax
    jmp leave_user
user_fault:
    SAVE_USER current
    mov eax,-1
; Return from Enter with the event in eax: leave the process's mappings and
; resume the kernel where it entered the process.
leave_user:
    cld
    mov rcx,[root]
    mov cr3,rcx
    mov qword [current],0
    mov rsp,[resume_sp]
    mov rbp,[saved_bp]
    sti
    ret

; The context of the slot in ecx, or the invalid result.
context:
    cmp ecx,SLOTS
    jae .invalid
    imul rcx,rcx,CONTEXT
    lea rax,[contexts]
    add rax,rcx
    ret
.invalid:
    add rsp,8
    jmp invalid

; The page table of the slot in ecx, or the invalid result.
slot_table:
    cmp ecx,SLOTS
    jae context.invalid
    imul ecx,MAP_STRIDE
    lea rax,[slot_pt]
    add rax,rcx
    ret

; Prepare(slot): an empty address space and a cleared context.
api Prepare,1
    mov ecx,[ARG1]
    call context
    mov rdi,rax
    xor eax,eax
    mov ecx,CONTEXT/8
    rep stosq
    mov ecx,[ARG1]
    call slot_table
    mov rdi,rax
    xor eax,eax
    mov ecx,MAP_STRIDE/8
    rep stosq
    mov ecx,[ARG1]
    imul ecx,MAP_STRIDE
    lea rdi,[maps]
    add rdi,rcx
    mov ecx,MAP_STRIDE/8
    rep stosq
    ret

; Start(slot, program, entry): begin at an offset into the image with a
; clean floating-point state and the stack at its top. A guest runs what
; was loaded, whatever program it is.
api Start,111
    mov ecx,[ARG3]
    call context
    mov ecx,[ARG1]
    cmp ecx,SPACE
    jae invalid
    mov rdx,USER_BASE
    add rcx,rdx
    mov [rax+120],rcx
    add rdx,STACK_TOP
    mov [rax+136],rdx
    mov qword [rax+128],0x202
    mov word [rax+192],0x37f            ; x87 control word
    mov dword [rax+192+24],0x1f80       ; MXCSR
    xor eax,eax
    ret

; Enter(slot, quantum): run the slot on this processor until a system call
; (0), the end of its quantum (1), a page fault (2) or another fault (-1).
api Enter,11
    mov r8d,[ARG1]
    cmp r8d,1
    jl invalid
    mov ecx,[ARG2]
    call slot_table
    mov r9,rax
    mov ecx,[ARG2]
    call context
    mov rcx,[rax+120]
    shr rcx,47
    jnz invalid                        ; never return to a non-canonical address
    or r9,7
    mov rsi,[user_pd]
    mov [rsi],r9
    add r9,4096
    mov [rsi+8],r9
    cli
    mov [quantum],r8d
    mov [current],rax
    mov [resume_sp],rsp
    mov [saved_bp],rbp
    mov rcx,[user_root]
    mov cr3,rcx
    RESUME_USER

; Reg(slot, index): an argument of the pending system call. 0 eax, 1 ebx,
; 2 rdi as an offset into the process's address space or -1, 3 esi, 4 edx,
; 5 edi.
api Reg,11
    mov ecx,[ARG2]
    call context
    mov edx,[ARG1]
    cmp edx,5
    ja invalid
    lea rcx,[.field]
    movzx edx,byte [rcx+rdx]
    cmp edx,255
    je .offset
    mov eax,[rax+rdx]
    ret
.offset:
    mov rax,[rax+40]
    jmp within
section .rdata
.field: db 0,8,255,32,24,40
section .text
; The address in rax as an offset into a process's address space, or the
; invalid result.
within:
    mov rcx,USER_BASE
    sub rax,rcx
    mov edx,SPACE
    cmp rax,rdx
    jae invalid
    ret

; Reply(slot, value): the result the pending system call returns.
api Reply,11
    mov ecx,[ARG2]
    call context
    movsxd rdx,dword [ARG1]
    mov [rax],rdx
    xor eax,eax
    ret

; Fault(slot): where the slot's last page fault was, as an offset into its
; address space, or -1 outside it.
api Fault,1
    mov ecx,[ARG1]
    call context
    mov rax,[rax+144]
    jmp within

; Guest processes reach the kernel only through traps.
api InProcess,0
    xor eax,eax
    ret
api Trap,3
    jmp invalid
