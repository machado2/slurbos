; Exit boot services using only the loader's reserved storage. The host
; harness supplies a fake service table to these same instructions.
; 0 success, 1 map failure, 2 exit failure. No further firmware calls
; are permitted after success.
section .text
final_map:
    sub rsp,40                         ; shadow space and fifth argument
    mov dword [attempts],4
.map:
    mov qword [map_length],MAP_BYTES
    lea rcx,[map_length]
    lea rdx,[memory_map]
    lea r8,[map_key]
    lea r9,[desc_size]
    lea rax,[desc_version]
    mov [rsp+32],rax
    mov rax,[services]
    call [rax+56]
    test rax,rax
    jnz .bad_map
    ; Each descriptor must contain at least the fields read by paging.
    ; Do not let an invalid stride wrap an iterator or expose a partial row.
    mov rax,[map_length]
    test rax,rax
    jz .bad_map
    cmp rax,MAP_BYTES
    ja .bad_map
    cmp qword [desc_size],40
    jb .bad_map
    xor edx,edx
    div qword [desc_size]
    test rdx,rdx
    jnz .bad_map
    mov rcx,[image_handle]
    mov rdx,[map_key]
    mov rax,[services]
    call [rax+232]
    test rax,rax
    jz .done
    mov rdx,0x8000000000000002          ; EFI_INVALID_PARAMETER (stale key)
    cmp rax,rdx
    jne .bad_exit
    dec dword [attempts]
    jnz .map
.bad_exit:
    mov eax,2
    jmp .done
.bad_map:
    mov eax,1
.done:
    add rsp,40
    ret
