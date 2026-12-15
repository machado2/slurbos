%define TARGET_ID 1
%include "host.inc"

section .data
ignore_pipe: dq 1,0,0,0
%ifndef COMPILER
; SA_SIGINFO, SA_ONSTACK, SA_RESTART and SA_RESTORER, blocking SIGINT
; and SIGALRM while either handler runs.
on_break: dq on_signal,0x1c000004,restore_signal,0x2002
retry: dq 0,0,0,10000                   ; one SIGALRM 10 ms later
%endif
section .bss
original: resb 36
raw: resb 36
listen: resb 36
changed: resb 1
%ifndef COMPILER
extern current_slot, preempt_entry, twin_begin, twin_end
alignb 16
signal_stack: resb 65536
alt: resq 3
%endif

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
%ifndef COMPILER
    ; While the kernel works, Ctrl+C raises SIGINT. Nothing else does,
    ; and the queue of typed keys stays until the kernel flushes it.
    lea rsi,[raw]
    lea rdi,[listen]
    mov ecx,36
    rep movsb
    or dword [listen+12],0x81   ; ISIG, NOFLSH
    mov byte [listen+17],3      ; VINTR
    mov byte [listen+18],0      ; no VQUIT
    mov byte [listen+27],0      ; no VSUSP
    lea rax,[signal_stack]
    mov [alt],rax
    mov qword [alt+16],65536
    mov eax,131                 ; sigaltstack
    lea rdi,[alt]
    xor esi,esi
    syscall
    test eax,eax
    jnz .done
    mov edi,2                   ; SIGINT
    call catch
    jnz .done
    mov edi,14                  ; SIGALRM
    call catch
    jnz .done
%endif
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

%ifndef COMPILER
catch:
    mov eax,13
    lea rsi,[on_break]
    xor edx,edx
    mov r10d,8
    syscall
    test eax,eax
    ret

; Ctrl+C, or the retry it armed. If a process is running its own code,
; send it to yield so that the kernel sees the key. Otherwise, or while
; the kernel has not taken the key, look again in 10 ms: a process may
; be about to start, or be inside a call that must finish first.
on_signal:
    cmp edi,2
    jne .pending
    mov dword [break_flag],1
.pending:
    cmp dword [break_flag],0
    je .done
    cmp dword [current_slot],0
    je .later
    mov rax,[rdx+168]           ; uc_mcontext RIP
    cmp rax,[twin_begin]
    jb .later
    cmp rax,[twin_end]
    jae .later
    mov rcx,[rdx+160]           ; RSP
    sub rcx,136
    mov [rcx],rax
    mov [rdx+160],rcx
    mov rax,[preempt_entry]
    mov [rdx+168],rax
.later:
    mov eax,38                  ; setitimer(ITIMER_REAL)
    xor edi,edi
    lea rsi,[retry]
    xor edx,edx
    syscall
.done:
    ret
restore_signal:
    mov eax,15                  ; rt_sigreturn
    syscall
%endif

; The console reads keys with Ctrl+C as a character, and otherwise lets
; Ctrl+C interrupt. Discard what was typed before an interrupt.
native_typing:
    lea rdx,[raw]
    jmp switch_term
native_listen:
    lea rdx,[listen]
switch_term:
    cmp byte [changed],0
    je .done
    call set_term
.done:
    ret
native_flush:
    cmp byte [changed],0
    je .done
    xor edi,edi
    mov esi,0x540b              ; TCFLSH
    xor edx,edx                 ; TCIFLUSH
    mov eax,16
    syscall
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
