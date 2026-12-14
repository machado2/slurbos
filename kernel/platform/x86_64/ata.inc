; Optional primary master (legacy IDE PIO, 512 byte sectors). Only the
; disposable SlurbOS fixture carries the full marker in sector zero.
section .rdata
disk_signature: db "SlurbOS scratch disk v3",0
signature_len equ $-disk_signature
geometry_signature: db "SlurbOS scratch disk v4",0
section .text
disk_init:
    mov dx,0x3f6
    mov al,2                           ; nIEN
    out dx,al
    xor r9d,r9d
    xor r8d,r8d
    lea rdi,[ram_disk]
    call ata_sector
    test eax,eax
    jnz .absent
    lea rdi,[ram_disk]
    lea rsi,[disk_signature]
    mov ecx,signature_len
    repe cmpsb
    jne .geometry
    mov dword [volume_version],3
    mov dword [directory_blocks],256
    mov dword [data_sectors],32511
    jmp .mounted
.geometry:
    lea rdi,[ram_disk]
    lea rsi,[geometry_signature]
    mov ecx,signature_len
    repe cmpsb
    jne .absent
    ; Four little-endian words: sector count, directory sector count
    ; and their complements. Reject inconsistent or oversized fixtures.
    mov eax,[rdi]
    mov ecx,[rdi+4]
    mov edx,[rdi+8]
    not edx
    cmp eax,edx
    jne .absent
    mov edx,[rdi+12]
    not edx
    cmp ecx,edx
    jne .absent
    cmp eax,32768
    jb .absent
    cmp eax,524288
    ja .absent
    test ecx,1
    jnz .absent
    cmp ecx,256
    jb .absent
    cmp ecx,4096
    ja .absent
    sub eax,ecx
    dec eax
    mov [directory_blocks],ecx
    mov [data_sectors],eax
.mounted:
    mov byte [disk_mode],1
.absent:
    lea rdi,[ram_disk]
    xor eax,eax
    mov ecx,64
    rep stosq
    ret

ata_transfer:
    inc r9d
ata_sector:
    mov dx,0x1f6
    mov al,0xe0
    out dx,al
    mov dx,0x3f6
    in al,dx
    in al,dx
    in al,dx
    in al,dx
    mov dx,0x1f7
    mov ecx,100000
.wait:
    in al,dx
    cmp al,0xff
    je invalid
    test al,al
    jz invalid
    test al,0x80
    jz .start
    loop .wait
    jmp invalid
.start:
    mov dx,0x1f2
    mov al,1
    out dx,al
    inc dx
    mov eax,r9d
    out dx,al
    inc dx
    shr eax,8
    out dx,al
    inc dx
    shr eax,8
    out dx,al
    mov dx,0x1f7
    mov al,0x20
    test r8d,r8d
    jz .send
    mov al,0x30
.send:
    out dx,al
    mov r10b,8
    call ata_poll
    test eax,eax
    jnz invalid
    mov dx,0x1f0
    mov ecx,256
    test r8d,r8d
    jnz .write
    rep insw
    jmp ata_done
.write:
    mov rsi,rdi
    rep outsw
    jmp ata_done
ata_flush:
    mov dx,0x1f7
    mov al,0xe7
    out dx,al
ata_done:
    xor r10d,r10d
ata_poll:
    mov dx,0x3f6
    in al,dx
    in al,dx
    in al,dx
    in al,dx
    mov dx,0x1f7
    mov ecx,1000000
.wait:
    in al,dx
    test al,0x80
    jnz .retry
    test al,0x21
    jnz invalid
    and al,8
    cmp al,r10b
    je .ok
.retry:
    pause
    loop .wait
    jmp invalid
.ok:
    xor eax,eax
    ret
