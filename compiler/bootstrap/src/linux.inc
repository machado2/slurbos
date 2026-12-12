; Linux kernel syscall ABI. No dynamic loader is needed.
section .bss
destination: resq 1
temp_path:   resb MAX_PATH_BYTES + 32

section .text
host_start:
    cmp qword [rsp], 3
    jb usage
    mov rsi, [rsp+16]
    cmp qword [rsp], 3
    jne .emit
    cmp dword [rsi], 'chec'
    jne usage
    cmp word [rsi+4], 'k'
    jne usage
    jmp .input
.emit:
    cmp qword [rsp], 4
    jne usage
    cmp dword [rsi], 'emit'
    jne usage
    cmp byte [rsi+4], 0
    jne usage
    mov byte [want_object], 1
    mov rsi, [rsp+32]
    mov [destination], rsi
    call output_format
.input:
    mov rdx, [rsp+24]
    lea rdi, [filename]
    call append_string
    call check_source_path
    mov rdi, [rsp+24]
    xor esi, esi
    mov eax, 2                              ; open
    syscall
    test eax, eax
    js read_error
    mov edi, eax
    xor ebp, ebp
.read:
    lea rsi, [source]
    add rsi, rbp
    mov edx, INPUT_LIMIT+1
    sub edx, ebp
    xor eax, eax                            ; read
    syscall
    cmp eax, -4
    je .read
    test eax, eax
    js read_error
    jz .end
    add ebp, eax
    cmp ebp, INPUT_LIMIT
    ja too_large
    jmp .read
.end:
    mov eax, 3                              ; close
    syscall
    mov eax, ebp
    jmp compile

host_publish:
    lea rax, [object]
    sub rdi, rax
    mov rbp, rdi
    lea rdi, [temp_path]
    mov rdx, [destination]
    call append_string
    put ".tmp."
    mov eax, 39                             ; getpid
    syscall
    call append_uint
    lea rdi, [temp_path]
    mov esi, 0xc1                           ; O_WRONLY | O_CREAT | O_EXCL
    mov edx, 0o666
    mov eax, 2
    syscall
    test eax, eax
    js write_error
    mov edi, eax
    lea rsi, [object]
.write:
    mov rdx, rbp
    mov eax, 1
    syscall
    cmp eax, -4
    je .write
    test eax, eax
    jle .cleanup
    add rsi, rax
    sub rbp, rax
    jnz .write
    mov eax, 3
    syscall
    test eax, eax
    js .cleanup
    lea rdi, [temp_path]
    mov rsi, [destination]
    mov eax, 82                             ; rename
    syscall
    test eax, eax
    jz success
.cleanup:
    lea rdi, [temp_path]
    mov eax, 87                             ; unlink
    syscall
    jmp write_error

host_report:
    mov rsi, rdx
    mov rdx, rdi
    mov edi, 2
    mov eax, 1
    syscall
    mov ecx, ebx
host_exit:
    mov edi, ecx
    mov eax, 60                             ; exit
    syscall
