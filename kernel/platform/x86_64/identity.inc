; Read this machine's secret from firmware storage, creating it on the
; first boot. Without the runtime-access attribute the variable is out
; of reach once boot services end, so a disk moved elsewhere cannot
; bring it along. A test supplies a fake firmware table to this code.
; Anything other than a missing variable leaves the machine without a
; secret. An existing value with another shape is never overwritten.
%define SECRET_ATTRIBUTES 3              ; nonvolatile, boot services only
%define EFI_NOT_FOUND 0x800000000000000E
section .data
align 8
secret_vendor: dd 0x7d4c1a36
    dw 0x58e2,0x4b0f
    db 0x9a,0x61,0x2e,0xc7,0x13,0x84,0xf5,0x0b
secret_name: dw 'S','l','u','r','b','O','S','M','a','c','h','i','n','e',0
section .bss
alignb 16
secret_copy: resb 32
secret_size: resq 1
secret_flags: resd 1

section .text
; rcx = runtime services table, or zero.
machine_key:
    push rbx
    push rsi
    push rdi
    sub rsp,48                         ; shadow space, fifth argument, alignment
    mov dword [machine_ready],0
    mov rbx,rcx
    test rbx,rbx
    jz .done
    cmp qword [rbx+72],0
    je .done
    cmp qword [rbx+88],0
    je .done
    call .read
    test rax,rax
    jz .check
    mov rcx,EFI_NOT_FOUND
    cmp rax,rcx
    jne .done
    call fill_secret
    jnc .forget
    lea rcx,[secret_name]
    lea rdx,[secret_vendor]
    mov r8d,SECRET_ATTRIBUTES
    mov r9d,32
    lea rax,[machine_secret]
    mov [rsp+32],rax
    call [rbx+88]                       ; SetVariable
    test rax,rax
    jnz .forget
    ; Trust only what the firmware gives back.
    call .read
    test rax,rax
    jnz .forget
    cmp qword [secret_size],32
    jne .forget
    lea rsi,[secret_copy]
    lea rdi,[machine_secret]
    mov ecx,32
    cld
    repe cmpsb
    jne .forget
.check:
    cmp qword [secret_size],32
    jne .forget
    cmp dword [secret_flags],SECRET_ATTRIBUTES
    jne .forget
    lea rsi,[secret_copy]
    lea rdi,[machine_secret]
    mov ecx,4
    cld
    rep movsq
    mov dword [machine_ready],1
    jmp .wipe
.forget:
    lea rdi,[machine_secret]
    xor eax,eax
    mov ecx,4
    cld
    rep stosq
.wipe:
    lea rdi,[secret_copy]
    xor eax,eax
    mov ecx,4
    cld
    rep stosq
.done:
    add rsp,48
    pop rdi
    pop rsi
    pop rbx
    ret
; The caller's frame already has the shadow space. This call's return
; address shifts it by eight bytes, so use a frame of its own.
.read:
    sub rsp,56
    mov qword [secret_size],32
    mov dword [secret_flags],0
    lea rcx,[secret_name]
    lea rdx,[secret_vendor]
    lea r8,[secret_flags]
    lea r9,[secret_size]
    lea rax,[secret_copy]
    mov [rsp+32],rax
    call [rbx+72]                       ; GetVariable
    add rsp,56
    ret
