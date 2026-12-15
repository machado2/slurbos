%define TARGET_ID 2
%define WINDOWS
%include "host.inc"
extern GetStdHandle, GetConsoleMode, SetConsoleMode, ReadFile, WriteFile
extern GetLastError, ExitProcess

section .bss
alignb 8
input: resq 1
output: resq 1
errors: resq 1
mode: resd 1
count: resd 1
changed: resb 1
console_out: resb 1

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
    call SetConsoleMode
    test eax,eax
    jnz .raw
    mov rcx,[input]             ; older hosts still support Ctrl+P/Ctrl+N
    mov edx,[mode]
    and edx,~7
    call SetConsoleMode
    test eax,eax
    jz .fail
.raw:
    mov byte [changed],1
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
