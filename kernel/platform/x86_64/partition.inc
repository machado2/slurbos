; The SlurbOS partition of a GUID partitioned disk (UEFI 2.10, chapter 5).
; Nothing outside that partition is ever written. Both checksums must
; match before any address is believed. The backup table is not consulted:
; the firmware needs the primary one to start from this disk.
section .data
align 8
volume_type: dd 0xe8135226                  ; e8135226-2403-42cd-89a3-445d5b058270
    dw 0x2403,0x42cd
    db 0x89,0xa3,0x44,0x5d,0x5b,0x05,0x82,0x70
system_type: dd 0xc12a7328              ; EFI system partition
    dw 0xf81f,0x11d2
    db 0xba,0x4b,0x00,0xa0,0xc9,0x3e,0xc9,0x3b
section .bss
alignb 8
boot_partition: resb 16
boot_media: resd 1                      ; the loader came from a GPT disk
disk_base: resd 1                       ; first sector of the volume
disk_limit: resd 1                      ; its length, or 0 for a whole disk

section .text
; ram_disk holds sector zero. The table is read behind it. Returns
; 0 = no SlurbOS disk, 1 = found, 2 = a volume is named but unusable.
find_volume:
    push rbx
    push r12
    push r13
    push r14
    lea rbx,[ram_disk]
    cmp word [rbx+510],0xaa55
    jne .none
    cmp byte [rbx+450],0xee              ; protective MBR
    jne .none
    xor r12d,r12d
.read:
    lea r9d,[r12+1]
    xor r8d,r8d
    mov rdi,r12
    shl rdi,9
    lea rdi,[rbx+rdi+512]
    call ata_sector
    test eax,eax
    jnz .none
    inc r12d
    cmp r12d,33
    jb .read
    lea rsi,[rbx+512]
    mov rax,0x5452415020494645          ; "EFI PART"
    cmp [rsi],rax
    jne .none
    cmp dword [rsi+8],0x10000
    jne .none
    cmp dword [rsi+12],92
    jne .none
    cmp qword [rsi+24],1
    jne .none
    cmp qword [rsi+72],2
    jne .none
    cmp dword [rsi+80],128
    jne .none
    cmp dword [rsi+84],128
    jne .none
    mov r13d,[rsi+16]
    mov dword [rsi+16],0
    mov ecx,92
    call crc32
    cmp eax,r13d
    jne .none
    lea rsi,[rbx+1024]
    mov ecx,16384
    call crc32
    cmp eax,[rbx+600]
    jne .none

    xor r12d,r12d                       ; volumes seen
    mov r14d,[boot_media]
    xor r14d,1                          ; 1 once this is the right disk
    lea rsi,[rbx+1024]
    mov ecx,128
.entry:
    mov rax,[rsi]
    mov rdx,[rsi+8]
    cmp rax,[volume_type]
    jne .system
    cmp rdx,[volume_type+8]
    jne .next
    inc r12d
    mov r8,[rsi+32]
    mov r9,[rsi+40]
    jmp .next
.system:
    cmp rax,[system_type]
    jne .next
    cmp rdx,[system_type+8]
    jne .next
    mov rax,[rsi+16]
    cmp rax,[boot_partition]
    jne .next
    mov rax,[rsi+24]
    cmp rax,[boot_partition+8]
    jne .next
    mov r14d,1
.next:
    sub rsi,-128
    dec ecx
    jnz .entry
    test r12d,r12d
    jz .none
    mov eax,2
    cmp r12d,1
    jne .done
    test r14d,r14d
    jz .done
    ; The driver addresses 24 bits of sectors, the first 8 GiB.
    cmp r8,34
    jb .done
    cmp r9,r8
    jb .done
    cmp r9,0xffffff
    ja .done
    cmp r9,[rbx+560]                    ; last usable sector
    ja .done
    mov [disk_base],r8d
    sub r9d,r8d
    inc r9d
    mov [disk_limit],r9d
    mov eax,1
    jmp .done
.none:
    xor eax,eax
.done:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

; CRC-32 of ecx bytes at rsi, as the partition table defines it.
crc32:
    mov eax,-1
.byte:
    movzx edx,byte [rsi]
    inc rsi
    xor eax,edx
    mov edx,8
.bit:
    shr eax,1
    jnc .even
    xor eax,0xedb88320
.even:
    dec edx
    jnz .bit
    dec ecx
    jnz .byte
    not eax
    ret
