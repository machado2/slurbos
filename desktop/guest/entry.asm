; Application entry and the small synchronous subset of the
; runtime's private system interface used by the desktop. The kernel
; only ever sees ordinary process calls and granted handles.
bits 64
default rel
%define USER_BASE 0x8000000000
%ifndef LOADED_MODULES
section .entry progbits alloc exec nowrite align=16
global guest_entry
extern _start, payload, data_low, data_end, state_end
guest_entry:
%ifdef DESKTOP_ENTRY
    ; Request a display endpoint when opened from Installed. The menu
    ; checks this hint again after loading. It conveys no system role.
    jmp short .begin
    db "SLUI",1,0
.begin:
%endif
    cld
    lea rdi,[data_low]
    lea rsi,[state_end]
    sub rsi,rdi
    add rsi,4095
    shr rsi,12
    mov eax,7                       ; Grow, including zero-initialized BSS
    int 0x80
    cmp eax,0x40000
    jne .failed
    lea rdi,[data_low]
    lea rcx,[data_end]
    sub rcx,rdi
    lea rsi,[payload]
    rep movsb
    and rsp,-16
    push 0                           ; empty environment
    push 0                           ; argv terminator
    lea rax,[.name]
    push rax
    push 1                           ; program name, no application arguments
    jmp _start
.name: db "slurb",0
.failed:
    mov edi,125
    xor eax,eax
    int 0x80
    ud2
%endif

; Preserve every register except rax, rcx and r11. This application
; uses one thread, private anonymous allocations and console output.
section .text
global guest_system
guest_system:
    cmp eax,9
    je .map
    cmp eax,28
    je .hint
    cmp eax,186
    je .thread
    cmp eax,24
    je .yield
    cmp eax,1
    je .write
    cmp eax,231
    je .exit
    cmp eax,60
    je .exit
    mov rax,-38                      ; unsupported service
    ret
.exit:
    xor eax,eax
    int 0x80
    ud2
.thread:
    mov eax,37
    int 0x80
    ret
.yield:
    mov eax,4
    int 0x80
    ret
.hint:
    ; Large runtime buffers keep only the first page on their free
    ; list. Decommit their other pages and recommit before the next use.
    push rbx
    push rsi
    mov ebx,edi                       ; USER_BASE is a multiple of 4 GiB
    shr rsi,12
    mov eax,16
    test edx,edx
    jz .change
    inc eax
.change:
    int 0x80
    cdqe
    pop rsi
    pop rbx
    ret
.map:
    test rdi,rdi
    jnz .bad
    cmp edx,3
    jne .bad
    cmp r10d,0x22
    jne .bad
    test rsi,rsi
    jle .bad
    cmp rsi,0x7fffffff
    ja .bad
    push rbx
    push rsi
    add rsi,4095
    shr rsi,12
    mov eax,15                        ; Reserve
    int 0x80
    test eax,eax
    js .failed
    mov ebx,eax
    mov eax,16                        ; Commit
    int 0x80
    test eax,eax
    jnz .release
    mov rax,USER_BASE
    add rax,rbx
    pop rsi
    pop rbx
    ret
.release:
    mov eax,18
    int 0x80
.failed:
    pop rsi
    pop rbx
.bad:
    mov rax,-12
    ret
.write:
    cmp edi,1
    je .console
    cmp edi,2
    je .console
    mov rax,-9
    ret
.console:
    push rbx
    push rsi
    push rdi
    mov rdi,rsi
    push rdx
    mov ebx,1
.next:
    test rdx,rdx
    jz .done
    movzx esi,byte [rdi]
    mov eax,33
    int 0x80
    test eax,eax
    js .done
    inc rdi
    dec rdx
    jmp .next
.done:
    pop rax
    sub rax,rdx
    add rdx,rax
    pop rdi
    pop rsi
    pop rbx
    ret
section .note.GNU-stack noalloc noexec nowrite progbits
