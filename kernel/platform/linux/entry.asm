%define TARGET_ID 1
%include "host.inc"

section .data
ignore_pipe: dq 1,0,0,0
section .bss
original: resb 36
raw: resb 36
changed: resb 1

section .text
native_init:
    mov eax,13                  ; rt_sigaction(SIGPIPE, SIG_IGN)
    mov edi,13
    lea rsi,[ignore_pipe]
    xor edx,edx
    mov r10d,8
    syscall
    test eax,eax
    jnz .done
    xor edi,edi
    mov esi,0x5401              ; TCGETS, leave pipes alone
    lea rdx,[original]
    mov eax,16
    syscall
    test eax,eax
    js .pipe
    lea rsi,[original]
    lea rdi,[raw]
    mov ecx,36
    rep movsb
    and dword [raw],~0x5e0      ; CR, LF, IXON, ISTRIP
    and dword [raw+12],~0x804b  ; ICANON, ECHO, ECHONL, ISIG, IEXTEN
    mov word [raw+22],0x0100    ; VTIME = 0, VMIN = 1
    lea rdx,[raw]
    call set_term
    test eax,eax
    jnz .done
    mov byte [changed],1
.pipe:
    xor eax,eax
.done:
    ret

native_restore:
    cmp byte [changed],0
    je .done
    lea rdx,[original]
    call set_term
    test eax,eax
    jz .done
    mov ebx,1
.done:
    ret

set_term:
    xor edi,edi
    mov esi,0x5402
    mov eax,16
    syscall
    cmp eax,-4
    je set_term
    ret

native_read:
    xor eax,eax
    xor edi,edi
    lea rsi,[rx]
    mov edx,BUFFER
    syscall
    cmp eax,-4
    je native_read
    ret

native_stderr:
    mov edi,2
    jmp write_bytes
native_stdout:
    mov edi,1
write_bytes:
    mov rsi,rcx
.retry:
    mov eax,1
    syscall
    cmp eax,-4
    je .retry
    test eax,eax
    jle .failed
    add rsi,rax
    sub edx,eax
    jnz .retry
    xor eax,eax
    ret
.failed:
    mov eax,-1
    ret

native_exit:
    mov edi,ecx
    mov eax,60
    syscall
