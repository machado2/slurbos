extern GetCommandLineW, CommandLineToArgvW, WideCharToMultiByte
extern GetStdHandle, ReadFile, WriteFile, CloseHandle, ExitProcess
extern CreateFileW, MoveFileExW, DeleteFileW, GetCurrentProcessId

section .bss
argc:          resd 1
transferred:   resd 1
argv:          resq 1
temp_path:     resw 32768

section .text
; All system calls use the Windows x64 ABI. Keep room for eight arguments.
host_start:
    and rsp, -16
    sub rsp, 64
    call GetCommandLineW
    mov rcx, rax
    lea rdx, [argc]
    call CommandLineToArgvW
    mov [argv], rax
    test rax, rax
    jz usage
    cmp dword [argc], 3
    jb usage
    mov r8, [rax+8]
    call .to_utf8
    cmp dword [argc], 3
    jne .emit
    cmp dword [filename], 'chec'
    jne usage
    cmp word [filename+4], 'k'
    jne usage
    jmp .input
.emit:
    cmp dword [argc], 4
    jne usage
    cmp dword [filename], 'emit'
    jne usage
    cmp byte [filename+4], 0
    jne usage
    mov byte [want_object], 1
    mov rax, [argv]
    mov r8, [rax+24]
    call .to_utf8
    lea rsi, [filename]
    call output_format
.input:
    mov rax, [argv]
    mov r8, [rax+16]
    call .to_utf8
    call check_source_path
    mov rax, [argv]
    mov rcx, [rax+16]
    mov edx, 0x80000000
    mov r8d, 1
    xor r9d, r9d
    mov qword [rsp+32], 3
    mov qword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileW
    cmp rax, -1
    je read_error
    mov rbx, rax
    xor ebp, ebp
.read:
    mov rcx, rbx
    lea rdx, [source]
    add rdx, rbp
    mov r8d, INPUT_LIMIT+1
    sub r8d, ebp
    lea r9, [transferred]
    mov qword [rsp+32], 0
    call ReadFile
    test eax, eax
    jz read_error
    add ebp, [transferred]
    cmp ebp, INPUT_LIMIT
    ja too_large
    cmp dword [transferred], 0
    jne .read
    mov rcx, rbx
    call CloseHandle
    mov eax, ebp
    jmp compile
.to_utf8:
    sub rsp, 72
    mov ecx, 65001
    mov edx, 0x80
    mov r9d, -1
    lea rax, [filename]
    mov [rsp+32], rax
    mov qword [rsp+40], MAX_PATH_BYTES
    mov qword [rsp+48], 0
    mov qword [rsp+56], 0
    call WideCharToMultiByte
    add rsp, 72
    test eax, eax
    jz usage
    ret

host_publish:
    lea rbp, [object]
    sub rdi, rbp
    mov r12, rdi
    mov rax, [argv]
    mov rsi, [rax+24]
    lea rdi, [temp_path]
    mov ecx, 32750
.copy:
    lodsw
    test ax, ax
    jz .suffix
    stosw
    loop .copy
    jmp write_error
.suffix:
    mov ax, '.'
    stosw
    call GetCurrentProcessId
    mov ecx, 8
    mov edx, eax
.pid:
    rol edx, 4
    mov eax, edx
    and eax, 15
    add eax, 'a'
    stosw
    loop .pid
    mov rax, 0x0070006d0074002e
    stosq
    lea rcx, [temp_path]
    mov edx, 0x40000000
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 1
    mov qword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileW
    cmp rax, -1
    je write_error
    mov rbx, rax
    mov rcx, rax
    mov rdx, rbp
    mov r8, r12
    lea r9, [transferred]
    mov qword [rsp+32], 0
    call WriteFile
    mov esi, eax
    mov rcx, rbx
    call CloseHandle
    test eax, eax
    jz .cleanup
    test esi, esi
    jz .cleanup
    cmp [transferred], r12d
    jne .cleanup
    lea rcx, [temp_path]
    mov rdx, [argv]
    mov rdx, [rdx+24]
    mov r8d, 9
    call MoveFileExW
    test eax, eax
    jnz success
.cleanup:
    lea rcx, [temp_path]
    call DeleteFileW
    jmp write_error

host_report:
    and rsp, -16
    sub rsp, 48
    mov ecx, -12
    call GetStdHandle
    mov rcx, rax
    lea rdx, [message]
    mov r8, rdi
    lea r9, [transferred]
    mov qword [rsp+32], 0
    call WriteFile
    mov ecx, ebx
host_exit:
    and rsp, -16
    sub rsp, 32
    call ExitProcess
