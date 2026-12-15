%define TARGET_ID 2
%define WINDOWS
%include "host.inc"
extern GetStdHandle, GetConsoleMode, SetConsoleMode, ReadFile, WriteFile
extern GetLastError, ExitProcess
%ifndef COMPILER
extern SetConsoleCtrlHandler, FlushConsoleInputBuffer, GetCurrentProcess, GetCurrentThread
extern DuplicateHandle, SuspendThread, ResumeThread, GetThreadContext, SetThreadContext, Sleep
extern current_slot, preempt_entry, twin_begin, twin_end
%endif

section .bss
alignb 8
input: resq 1
output: resq 1
errors: resq 1
mode: resd 1
raw_mode: resd 1
count: resd 1
changed: resb 1
console_out: resb 1
%ifndef COMPILER
alignb 16
context: resb 1232                      ; CONTEXT of the main thread
main_thread: resq 1
watching: resd 1
%endif

section .text
native_init:
    sub rsp,40
    mov ecx,-10
    call GetStdHandle
    mov [input],rax
    mov ecx,-11
    call GetStdHandle
    mov [output],rax
    mov ecx,-12
    call GetStdHandle
    mov [errors],rax
    mov rcx,[output]
    lea rdx,[count]
    call GetConsoleMode
    test eax,eax
    setnz [console_out]
    mov rcx,[input]
    lea rdx,[mode]
    call GetConsoleMode
    test eax,eax
    jz .done
    mov rcx,[input]
    mov edx,[mode]
    and edx,~7                  ; no line editing, echo or processed Ctrl+C
    or edx,0x200                ; VT input turns arrows into escape sequences
    mov [raw_mode],edx
    call SetConsoleMode
    test eax,eax
    jnz .raw
    mov rcx,[input]             ; older hosts still support Ctrl+P/Ctrl+N
    mov edx,[mode]
    and edx,~7
    mov [raw_mode],edx
    call SetConsoleMode
    test eax,eax
    jz .fail
.raw:
    mov byte [changed],1
%ifndef COMPILER
    ; Processed input turns Ctrl+C into a call on a new thread, which
    ; needs a handle to this one.
    call GetCurrentProcess
    mov [rsp+32],rax            ; borrow the frame for the pseudo handle
    call GetCurrentThread
    mov rdx,rax
    mov rcx,[rsp+32]
    mov r8,rcx
    lea r9,[main_thread]
    sub rsp,32
    mov qword [rsp+32],0
    mov qword [rsp+40],0
    mov qword [rsp+48],2        ; DUPLICATE_SAME_ACCESS
    call DuplicateHandle
    add rsp,32
    test eax,eax
    jz .fail
    xor ecx,ecx                 ; a parent may have left Ctrl+C ignored
    xor edx,edx
    call SetConsoleCtrlHandler
    lea rcx,[on_control]
    mov edx,1
    call SetConsoleCtrlHandler
    test eax,eax
    jz .fail
%endif
    xor eax,eax
.done:
    add rsp,40
    ret
.fail:
    mov eax,-1
    jmp .done

native_restore:
    cmp byte [changed],0
    je .done
    sub rsp,40
    mov rcx,[input]
    mov edx,[mode]
    call SetConsoleMode
    add rsp,40
    test eax,eax
    jnz .done
    mov ebx,1
.done:
    ret

%ifndef COMPILER
; Ctrl+C or Ctrl+Break, on a thread of its own. While the kernel has not
; taken the key, send the main thread to yield whenever it runs a process's
; own code, and look again every 10 ms. One thread watches at a time.
on_control:
    cmp ecx,1
    ja .other
    push rbx
    push rsi
    sub rsp,40
    mov dword [break_flag],1
.claim:
    mov eax,1
    xchg eax,[watching]
    test eax,eax
    jnz .leave
.watch:
    cmp dword [break_flag],0
    je .release
    call redirect
    mov ecx,10
    call Sleep
    jmp .watch
.release:
    mov dword [watching],0
    cmp dword [break_flag],0    ; a key that came as this thread let go
    jne .claim
.leave:
    add rsp,40
    pop rsi
    pop rbx
    mov eax,1
    ret
.other:
    xor eax,eax
    ret

redirect:
    sub rsp,40
    cmp dword [current_slot],0
    je .done
    mov rcx,[main_thread]
    call SuspendThread
    cmp eax,-1
    je .done
    mov dword [context+0x30],0x100001   ; CONTEXT_CONTROL
    mov rcx,[main_thread]
    lea rdx,[context]
    call GetThreadContext
    test eax,eax
    jz .resume
    cmp dword [current_slot],0
    je .resume
    mov rax,[context+0xf8]      ; Rip
    cmp rax,[twin_begin]
    jb .resume
    cmp rax,[twin_end]
    jae .resume
    mov rcx,[context+0x98]      ; Rsp
    sub rcx,136
    mov [rcx],rax
    mov [context+0x98],rcx
    mov rax,[preempt_entry]
    mov [context+0xf8],rax
    mov rcx,[main_thread]
    lea rdx,[context]
    call SetThreadContext
.resume:
    mov rcx,[main_thread]
    call ResumeThread
.done:
    add rsp,40
    ret

; The console reads keys with Ctrl+C as a character, and otherwise lets
; Ctrl+C interrupt. Discard what was typed before an interrupt.
native_typing:
    mov edx,[raw_mode]
    jmp switch_mode
native_listen:
    mov edx,[raw_mode]
    or edx,1                    ; ENABLE_PROCESSED_INPUT
switch_mode:
    cmp byte [changed],0
    je .done
    sub rsp,40
    mov rcx,[input]
    call SetConsoleMode
    add rsp,40
.done:
    ret
native_flush:
    cmp byte [changed],0
    je .done
    sub rsp,40
    mov rcx,[input]
    call FlushConsoleInputBuffer
    add rsp,40
.done:
    ret
%endif

native_read:
    sub rsp,40
    mov rcx,[input]
    lea rdx,[rx]
    mov r8d,BUFFER
    lea r9,[count]
    mov qword [rsp+32],0
    call ReadFile
    test eax,eax
    jnz .received
    call GetLastError
    cmp eax,109                 ; closed pipe = EOF
    setne al
    movzx eax,al
    neg eax
    jmp .done
.received:
    mov eax,[count]
.done:
    add rsp,40
    ret

native_stderr:
    mov rax,[errors]
    jmp write_bytes
native_stdout:
    mov rax,[output]
write_bytes:
    sub rsp,72
    mov [rsp+40],rax
    mov [rsp+48],rcx
    mov [rsp+56],edx
.retry:
    mov rcx,[rsp+40]
    mov rdx,[rsp+48]
    mov r8d,[rsp+56]
    lea r9,[count]
    mov qword [rsp+32],0
    call WriteFile
    test eax,eax
    jz .failed
    mov eax,[count]
    test eax,eax
    jz .failed
    add [rsp+48],rax
    sub [rsp+56],eax
    jnz .retry
    xor eax,eax
    add rsp,72
    ret
.failed:
    mov eax,-1
    add rsp,72
    ret

native_exit:
    sub rsp,32
    call ExitProcess
