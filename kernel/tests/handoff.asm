; The real loader's last two calls against ordinary host functions.
%include "profile.inc"
META
    db "SLM1 ", TARGET, " stack16 i32 b32 str64 sync Kernel",10
    db "+Kernel.KernelMain 0",10
%define MAP_BYTES 1024
section .data
services: dq fake_table
image_handle: dq 12345
fake_table:
    times 56 db 0
    dq get_map
    times 232-64 db 0
    dq exit_boot
section .bss
memory_map: resb MAP_BYTES
map_length: resq 1
map_key: resq 1
desc_size: resq 1
desc_version: resd 1
attempts: resd 1
scenario: resd 1
maps_taken: resd 1
exits: resd 1
failed: resd 1

%include "x86_64/handoff.inc"
%include "x86_64/keyring.inc"

get_map:
    lea rax,[rsp+8]
    test eax,15
    jnz wrong
    cmp qword [rcx],MAP_BYTES
    jne wrong
    lea rax,[memory_map]
    cmp rdx,rax
    jne wrong
    lea rax,[desc_version]
    cmp [rsp+40],rax
    jne wrong
    mov dword [rax],1
    mov eax,[maps_taken]
    cmp eax,[exits]
    jne wrong
    inc eax
    mov [maps_taken],eax
    mov [r8],rax
    mov qword [rcx],96
    mov qword [r9],48
    cmp dword [scenario],4
    je .failure
    cmp dword [scenario],5
    jne .length
    mov qword [r9],32
.length:
    cmp dword [scenario],6
    jne .partial
    mov qword [rcx],1056
.partial:
    cmp dword [scenario],7
    jne .ok
    mov qword [rcx],95
.ok:
    xor eax,eax
    ret
.failure:
    mov rax,0x8000000000000005
    ret
exit_boot:
    cmp rcx,12345
    jne wrong
    inc dword [exits]
    cmp edx,[exits]
    jne wrong
    cmp dword [scenario],3
    je get_map.failure
    mov rax,0x8000000000000002
    cmp dword [scenario],2
    je .done
    cmp edx,[scenario]
    jbe .done
    xor eax,eax
.done:
    ret
wrong:
    mov dword [failed],1
    mov eax,1
    ret

%macro check 4
    mov dword [scenario],%1
    mov dword [maps_taken],0
    mov dword [exits],0
    call final_map
    cmp eax,%2
    jne .failed
    cmp dword [maps_taken],%3
    jne .failed
    cmp dword [exits],%4
    jne .failed
%endmacro
global sl_Kernel.KernelMain
sl_Kernel.KernelMain:
    sub rsp,8
    check 0,0,1,1
    check 1,0,2,2
    check 2,2,4,4
    check 3,2,1,1
    check 4,1,1,0
    check 5,1,1,0
    check 6,1,1,0
    check 7,1,1,0
    ; Cross the counter boundary, fill the ring, lose a key-up, drain
    ; exactly the original bytes, observe a single reset and reuse it.
    mov dword [scenario],8
    mov dword [key_head],-100
    mov dword [key_tail],-100
    xor ecx,ecx
.fill:
    mov eax,ecx
    call key_push
    inc ecx
    cmp ecx,KEY_CAPACITY
    jb .fill
    mov al,170
    call key_push
    xor ecx,ecx
.drain:
    call key_pop
    cmp al,cl
    jne .failed
    inc ecx
    cmp ecx,KEY_CAPACITY
    jb .drain
    call key_pop
    test eax,eax
    jnz .failed
    call key_pop
    cmp eax,-1
    jne .failed
    mov al,28
    call key_push
    call key_pop
    cmp eax,28
    jne .failed
    mov eax,[failed]
    add rsp,8
    ret
.failed:
    mov eax,[scenario]
    inc eax
    add rsp,8
    ret
