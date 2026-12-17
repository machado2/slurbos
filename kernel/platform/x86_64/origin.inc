; Ask the firmware which medium the loader came from, before boot services
; end. A start from a GUID partition records that partition's identity.
; The driver later requires the same partition on the disk it opens, so
; another disk is never mistaken for the system disk. A start from the
; ISO or an unknown path records nothing.
section .data
align 8
loaded_image_id: dd 0x5b1b31a1
    dw 0x9562,0x11d2
    db 0x8e,0x3f,0x00,0xa0,0xc9,0x69,0x72,0x3b
device_path_id: dd 0x09576e91
    dw 0x6d3f,0x11d2
    db 0x8e,0x39,0x00,0xa0,0xc9,0x69,0x72,0x3b
section .bss
alignb 8
origin: resq 1

section .text
boot_origin:
    push rbx
    sub rsp,48
    mov dword [boot_media],0
    mov qword [origin],0
    mov rcx,[image_handle]
    lea rdx,[loaded_image_id]
    lea r8,[origin]
    mov rax,[services]
    call [rax+152]                      ; HandleProtocol
    test rax,rax
    jnz .done
    mov rax,[origin]
    test rax,rax
    jz .done
    mov rcx,[rax+24]                    ; DeviceHandle
    test rcx,rcx
    jz .done
    mov qword [origin],0
    lea rdx,[device_path_id]
    lea r8,[origin]
    mov rax,[services]
    call [rax+152]
    test rax,rax
    jnz .done
    mov rbx,[origin]
    test rbx,rbx
    jz .done
    mov ecx,64                          ; no real path is this long
.node:
    movzx eax,word [rbx+2]
    cmp eax,4
    jb .done
    cmp byte [rbx],0x7f
    je .done
    cmp word [rbx],0x0104               ; media device, hard drive
    jne .next
    cmp eax,42
    jb .done
    cmp word [rbx+40],0x0202            ; GUID partition table and signature
    jne .done
    mov rax,[rbx+24]
    mov [boot_partition],rax
    mov rax,[rbx+32]
    mov [boot_partition+8],rax
    mov dword [boot_media],1
    jmp .done
.next:
    add rbx,rax
    dec ecx
    jnz .node
.done:
    add rsp,48
    pop rbx
    ret
