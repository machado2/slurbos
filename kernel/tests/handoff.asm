; The real loader's last two calls and its machine secret against
; ordinary host functions.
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
runtime_table:
    times 72 db 0
    dq get_variable
    dq 0
    dq set_variable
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
; The fake store: 0 empty, 1 full, 2 read error, 3 wrong size, 4 wrong
; attributes, 5 refuses writes, 6 loses writes.
store: resd 1
writes: resd 1
filled: resd 1
machine_ready: resd 1
machine_secret: resb 32
variable: resb 32

%include "x86_64/handoff.inc"
%include "x86_64/identity.inc"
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
; A fixed pattern stands in for the processor's random source.
fill_secret:
    inc dword [filled]
    lea rdx,[machine_secret]
    xor eax,eax
.next:
    lea ecx,[rax+7]
    mov [rdx+rax],cl
    inc eax
    cmp eax,32
    jb .next
    cmp dword [scenario],7              ; no random source
    je .none
    stc
    ret
.none:
    clc
    ret
; Both calls check the shared name, vendor and stack argument.
%macro variable_call 0
    lea rax,[rsp+8]
    test eax,15
    jnz wrong
    lea rax,[secret_name]
    cmp rcx,rax
    jne wrong
    lea rax,[secret_vendor]
    cmp rdx,rax
    jne wrong
%endmacro
get_variable:
    variable_call
    cmp qword [r9],32
    jne wrong
    cmp dword [store],2
    je get_map.failure
    cmp dword [store],0
    je .missing
    cmp dword [store],5
    jae .missing
    mov rdx,[rsp+40]
    lea rcx,[variable]
    movups xmm0,[rcx]
    movups xmm1,[rcx+16]
    movups [rdx],xmm0
    movups [rdx+16],xmm1
    mov dword [r8],3
    cmp dword [store],3
    jne .attributes
    mov qword [r9],31
.attributes:
    cmp dword [store],4
    jne .read
    mov dword [r8],7
.read:
    xor eax,eax
    ret
.missing:
    mov rax,0x800000000000000E
    ret
set_variable:
    variable_call
    cmp r8d,3
    jne wrong
    cmp r9,32
    jne wrong
    inc dword [writes]
    cmp dword [store],5
    je get_map.failure
    cmp dword [store],6
    je .lost
    mov rdx,[rsp+40]
    lea rcx,[variable]
    movups xmm0,[rdx]
    movups xmm1,[rdx+16]
    movups [rcx],xmm0
    movups [rcx+16],xmm1
    mov dword [store],1
.lost:
    xor eax,eax
    ret

; Store state, ready flag, writes and first byte of the secret after
; the call. A refused secret must not stay in memory.
%macro secret 4
    mov dword [store],%1
    mov dword [writes],0
    mov dword [machine_ready],9
    lea rcx,[runtime_table]
    call machine_key
    cmp dword [machine_ready],%2
    jne .failed
    cmp dword [writes],%3
    jne .failed
    cmp byte [machine_secret],%4
    jne .failed
    cmp qword [secret_copy+24],0
    jne .failed
%endmacro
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
    ; A missing secret is created once and then read back unchanged.
    mov dword [scenario],20
    secret 0,1,1,7
    mov byte [machine_secret],0
    mov dword [scenario],21
    secret 1,1,0,7
    cmp dword [filled],1
    jne .failed
    cmp byte [machine_secret+31],38
    jne .failed
    ; An error, another shape or a lost write leaves none behind, and
    ; never replaces the firmware's value.
    mov qword [machine_secret],0
    mov dword [scenario],22
    secret 2,0,0,0
    mov dword [scenario],23
    secret 3,0,0,0
    mov dword [scenario],24
    secret 4,0,0,0
    mov dword [scenario],25
    secret 5,0,1,0
    mov dword [scenario],26
    secret 6,0,1,0
    mov dword [scenario],27
    xor ecx,ecx
    call machine_key
    cmp dword [machine_ready],0
    jne .failed
    mov dword [scenario],7
    secret 0,0,0,0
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
