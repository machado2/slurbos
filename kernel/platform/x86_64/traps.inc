; A single-CPU trap stack is distinct from the suspended kernel stack.
section .bss
alignb 16
tss: resb 104
alignb 16
trap_stack: resb 32768
trap_top:
resume_sp: resq 1
rights: resd 1
budget: resd 1

section .text
traps_init:
    lea rax,[trap_top]
    mov [tss+4],rax
    mov word [tss+102],104
    lea rax,[tss]
    mov word [tss_descriptor],103
    mov [tss_descriptor+2],ax
    shr rax,16
    mov [tss_descriptor+4],al
    mov byte [tss_descriptor+5],0x89
    mov [tss_descriptor+7],ah
    shr rax,16
    mov [tss_descriptor+8],eax
    mov ax,40
    ltr ax
    lea rdi,[idt]
    xor ecx,ecx
.gate:
    lea rax,[fault]
    cmp ecx,32
    jae .irq
    mov edx,0x60227d00                ; exceptions with an error code
    bt edx,ecx
    jnc .install
    lea rax,[fault_code]
    jmp .install
.irq:
    cmp ecx,32
    jne .system
    lea rax,[timer_irq]
.system:
    cmp ecx,64
    jne .spurious
    lea rax,[ap_irq]
.spurious:
    cmp ecx,255
    jne .check
    lea rax,[ap_spurious]
.check:
    cmp ecx,128
    jne .install
    lea rax,[system_call]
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
    mov byte [idt+128*16+5],0xee
    lidt [idtr]
    ret

timer_init:
    ; Remap the 8259 pair, unmask only IRQ0. PIT channel 0 at ~100 Hz.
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
    mov al,0xff
    out 0xa1,al
    mov al,0xfe
    out 0x21,al
    mov al,0x36
    out 0x43,al
    mov ax,11932
    out 0x40,al
    mov al,ah
    out 0x40,al
    sti
    ret

timer_irq:
    push rax
    inc dword [ticks]
    mov al,0x20
    out 0x20,al
    pop rax
    test byte [rsp+8],3
    jz .done
    dec dword [budget]
    jz user_fault
.done:
    iretq

fault_code:
    add rsp,8
fault:
    test byte [rsp+8],3
    jnz user_fault
    cld
    lea rsp,[stack_end]
    lea rsi,[bad_cpu]
    jmp fatal

; User(program, rights, code page, stack page). No host pointer crosses
; this boundary. Both backing pages have already been zeroed by Memory.
api User,1111
    mov ecx,[rsp+56]
    cmp ecx,4
    ja invalid
    mov eax,[ARG2]
    mov edx,[ARG1]
    cmp eax,edx
    je invalid
    cmp eax,16
    jb invalid
    cmp edx,16
    jb invalid
    cmp eax,PAGE_COUNT
    jae invalid
    cmp edx,PAGE_COUNT
    jae invalid
    shl eax,12
    shl edx,12
    add rax,[arena]
    add rdx,[arena]
    mov rdi,rax
    or rax,5                           ; executable, user, read only
    or rdx,7
    bts rdx,63                         ; writable stack, no execute
    mov rsi,[user_pt]
    mov [rsi],rax
    mov [rsi+16],rdx                   ; unmapped guard page
    lea rsi,[images]
    mov edx,[rsi+rcx*8]
    mov ecx,[rsi+rcx*8+4]
    add rsi,rdx
    rep movsb
    mov eax,[ARG3]
    mov [rights],eax
    mov dword [budget],100
    cli
    mov [resume_sp],rsp
    mov [saved_bp],rbp
    mov rax,[user_root]
    mov cr3,rax
    push 0x1b
    mov rax,USER_BASE+12288
    push rax
    push 0x202
    push 0x23
    mov rax,USER_BASE
    push rax
    xor eax,eax
    xor ebx,ebx
    xor ecx,ecx
    xor edx,edx
    xor esi,esi
    xor edi,edi
    xor ebp,ebp
    xor r8d,r8d
    xor r9d,r9d
    xor r10d,r10d
    xor r11d,r11d
    xor r12d,r12d
    xor r13d,r13d
    xor r14d,r14d
    xor r15d,r15d
    iretq

system_call:
    cld
    cmp eax,0
    je .exit
    cmp eax,1
    jne .denied
    cmp dword [rights],1
    jne .denied
    cmp ebx,1
    jne .denied
    ; Accept only complete length-prefixed strings in the read-only page.
    mov rcx,USER_BASE
    sub rdi,rcx
    cmp rdi,4092
    ja .denied
    mov rsi,[user_pt]
    mov rsi,[rsi]
    and rsi,-4096
    add rsi,rdi
    mov edx,[rsi]
    add rdi,rdx
    cmp rdi,4092
    ja .denied
    push rbp
    add rsi,4
.next:
    test edx,edx
    jz .sent
    movzx eax,byte [rsi]
    inc rsi
    dec edx
    push rsi
    push rdx
    push rax
    push rax
    call sl_Platform.Write
    add rsp,16
    pop rdx
    pop rsi
    jmp .next
.sent:
    pop rbp
    xor eax,eax
    ; Clear scratch registers before returning from the kernel.
    xor ebx,ebx
    xor ecx,ecx
    xor edx,edx
    xor esi,esi
    xor edi,edi
    xor r8d,r8d
    xor r9d,r9d
    xor r10d,r10d
    xor r11d,r11d
    xor r12d,r12d
    xor r13d,r13d
    xor r14d,r14d
    xor r15d,r15d
    iretq
.denied:
    mov eax,-2
    jmp retire
.exit:
    mov eax,edi
    jmp retire
user_fault:
    mov eax,-1
retire:
    cld
    mov rcx,[root]
    mov cr3,rcx
    mov rcx,[user_pt]
    mov qword [rcx],0
    mov qword [rcx+16],0
    mov rsp,[resume_sp]
    mov rbp,[saved_bp]
    sti
    ret

section .bss
saved_bp: resq 1
section .rdata
images:
    dd greeting-images,greeting_end-greeting
    dd crash-images,crash_end-crash
    dd malformed-images,malformed_end-malformed
    dd guard_probe-images,guard_end-guard_probe
    dd digest-images,digest_end-digest
digest:
    incbin "digest.bin"
digest_end:
greeting:
    incbin "hello.bin"
greeting_end:
crash:
    ; Attempt a privileged register read. A successful read would return 42.
    mov rax,cr3
    mov edi,42
    xor eax,eax
    int 0x80
crash_end:
malformed:
    mov rdi,-1
    mov ebx,1
    mov eax,1
    int 0x80
    ud2
malformed_end:
guard_probe:
    mov rax,[rsp-4104]
    mov edi,42
    xor eax,eax
    int 0x80
guard_end:
