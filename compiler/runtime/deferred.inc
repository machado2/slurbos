; Linked into the executable only when it has deferred imports.
; Each guard preserves the caller's flags and rax. Here rax points to
; the ready flag and the loading routine for a single direct provider.
; Keep argument registers, reference entries, the current task's capture
; state and the floating environment intact, even for a data reference.
extern sl_mutex_lock, sl_mutex_unlock, sl_yield, sl_Platform.Abort
section .bss
alignb 8
load_lock: resq 1
load_executor: resq 1
load_task: resq 1
section .text
demand:
    push rbp
    push rbx
    push rcx
    push rdx
    push rsi
    push rdi
    push r8
    push r9
    push r10
    push r11
    push r12
    push r14
    push r15
    mov rdx,rsp
    sub rsp,528
    and rsp,-16
    fxsave64 [rsp]
    mov [rsp+512],rdx
    mov [rsp+520],rax
    ; Distinct providers can share dependencies. Serialize verification,
    ; trace registration and initialization for the whole graph. If an
    ; initializer suspended, a sibling on its executor must let it resume.
.acquire:
    mov rax,[r13+32]
    cmp rax,[load_executor]
    jne .lock
    cmp r13,[load_task]
    je .cycle
    call sl_yield
    jmp .acquire
.lock:
    lea rax,[load_lock]
    call sl_mutex_lock
    mov rax,[rsp+520]
    cmp byte [rax],0
    jne .unlock
    mov rdx,[r13+32]
    mov [load_executor],rdx
    mov [load_task],r13
    ; As at startup, a failing initializer terminates the program. It
    ; must never unwind to an arbitrary capture inside the first caller.
    xor ebp,ebp
    xor r14d,r14d
    xor r15d,r15d
    call [rax+8]
    mov rax,[rsp+520]
    mov byte [rax],1
    mov qword [load_task],0
    mov qword [load_executor],0
.unlock:
    lea rax,[load_lock]
    call sl_mutex_unlock
    fxrstor64 [rsp]
    mov rsp,[rsp+512]
    pop r15
    pop r14
    pop r12
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdi
    pop rsi
    pop rdx
    pop rcx
    pop rbx
    pop rbp
    ret
.cycle:
    call sl_Platform.Abort

%ifidn __?OUTPUT_FORMAT?__,win64
    extern sl_attach_provider
%else
section .note.GNU-stack noalloc noexec nowrite progbits
section .text
extern dlopen,dlsym,sl_check_provider,sl_provider_missing
; Same entry contract as the PE adapter. RTLD_NOW resolves runtime calls
; eagerly. Keep the image local and retain the handle until process exit.
sl_attach_provider:
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov r12,rsi
    mov r13,rdi
    mov r14,rdx
    mov r15,rcx
    mov rdi,r12
    mov esi,2
    call dlopen wrt ..plt
    test rax,rax
    jz .absent
    mov rbx,rax
    mov rdi,rax
    mov rsi,r15
    call dlsym wrt ..plt
    test rax,rax
    jz .missing
    call rax
    mov rdi,r13
    mov rsi,r12
    call sl_check_provider
.bind:
    mov r15,[r14]
    test r15,r15
    jz .bound
    mov rdi,rbx
    mov rsi,r15
    call dlsym wrt ..plt
    test rax,rax
    jz .missing
    mov rcx,[r14+8]
    mov [rcx],rax
    add r14,16
    jmp .bind
.bound:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.absent:
    xor r15d,r15d
.missing:
    mov rsi,r12
    mov rdi,r15
    call sl_provider_missing
%endif
