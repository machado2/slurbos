; Optional primary master (legacy IDE PIO, 512 byte sectors). Only the
; marked SlurbOS scratch or paging devices permit disk writes.
section .bss
channel_failed: resb 1
ata_event: resb 1
alignb 4
ata_checked: resd 1
section .rdata
disk_signature: db "SlurbOS scratch disk v3",0
signature_len equ $-disk_signature
geometry_signature: db "SlurbOS scratch disk v4",0
swap_signature: db "SlurbOS swap v1",0
swap_signature_len equ $-swap_signature
start_signature: db "SlurbOS start 1",0
start_signature_len equ $-start_signature
paging_signature: db "SlurbOS paging disk v1",0
paging_signature_len equ $-paging_signature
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
    ; After a start from a system disk only that disk's volume will do.
    cmp dword [boot_media],0
    jne .partitions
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
    jne .paging
.declared:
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
    cmp dword [disk_limit],0
    je .fits
    cmp eax,[disk_limit]
    ja .absent
.fits:
    ; The optional page-aligned swap extent follows the declared filesystem.
    ; Never infer permission to write from spare space alone.
    push rcx
    call swap_marker
    pop rcx
    sub eax,ecx
    dec eax
    mov [directory_blocks],ecx
    mov [data_sectors],eax
    call start_marker
.mounted:
    mov byte [disk_mode],1
    cmp dword [disk_limit],0
    je .clear
    mov dword [volume_state],1
    jmp .clear
.paging:
    ; A dedicated device never replaces the RAM filesystem.
    lea rdi,[ram_disk]
    lea rsi,[paging_signature]
    mov ecx,paging_signature_len
    repe cmpsb
    jne .partitions
    mov eax,1
    call swap_marker
    jmp .clear
.partitions:
    call find_volume
    test eax,eax
    jz .absent
    mov dword [volume_state],2
    cmp eax,1
    jne .clear
    xor r9d,r9d
    xor r8d,r8d
    lea rdi,[ram_disk]
    call ata_sector
    test eax,eax
    jnz .absent
    lea rdi,[ram_disk]
    lea rsi,[geometry_signature]
    mov ecx,signature_len
    repe cmpsb
    je .declared
.absent:
    ; The boot medium or a partition promised a volume that is not usable.
    ; The RAM disk stands in, and the core starts its recovery console.
    mov eax,[boot_media]
    or eax,[disk_limit]
    jz .clear
    mov dword [volume_state],2
.clear:
    lea rdi,[ram_disk]
    xor eax,eax
    mov ecx,34*64                      ; sector zero and a partition table
    rep stosq
    ret

; The installer's choice of what opens after a start, with its complement.
; The kernel only reads it. The operator's own choice is a file record.
start_marker:
    lea rdi,[ram_disk+96]
    lea rsi,[start_signature]
    mov ecx,start_signature_len
    repe cmpsb
    jne .done
    mov eax,[rdi]
    cmp eax,1
    ja .done
    mov edx,eax
    not edx
    cmp [rdi+4],edx
    jne .done
    mov [start_mode],eax
.done:
    ret

; eax = first sector outside the filesystem. The marker also
; binds the start and length and their bitwise complements.
swap_marker:
    lea rdi,[ram_disk+64]
    lea rsi,[swap_signature]
    mov ecx,swap_signature_len
    repe cmpsb
    jne .done
    cmp [rdi],eax
    jne .done
    mov ecx,[rdi+4]
    test ecx,ecx
    jz .done
    cmp ecx,SWAP_MAX*8
    ja .done
    test ecx,7
    jnz .done
    mov edx,eax
    not edx
    cmp [rdi+8],edx
    jne .done
    mov edx,ecx
    not edx
    cmp [rdi+12],edx
    jne .done
    cmp dword [disk_limit],0
    je .inside
    lea edx,[rax+rcx]
    cmp edx,[disk_limit]
    ja .done
.inside:
    shr ecx,3
    mov [swap_pages],ecx
    mov [swap_start],eax
.done:
    ret

ata_transfer:
    cmp byte [channel_failed],0
    jne invalid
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
    add eax,[disk_base]
    out dx,al
    inc dx
    shr eax,8
    out dx,al
    inc dx
    shr eax,8
    out dx,al
    mov dx,0x1f7
    mov al,0x20
    test r8b,1
    jz .send
    mov al,0x30
.send:
    out dx,al
    cmp r8d,2
    jb .sync
    call ata_delay
    xor eax,eax
    ret
.sync:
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
    cmp byte [channel_failed],0
    jne invalid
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

ata_delay:
    mov dx,0x3f6
    in al,dx
    in al,dx
    in al,dx
    in al,dx
    ret

; Acknowledge the device before the two PICs. The scheduler is the
; only consumer of the data register, including synchronous drains.
; No process context, mapping or user memory is needed in the IRQ.
ata_irq:
    push rax
    push rdx
    mov dx,0x1f7
    in al,dx
    cmp byte [pending_state],1
    jne .eoi
    mov byte [ata_event],1
    inc dword [disk_irqs]
.eoi:
    mov al,0x20
    out 0xa0,al
    out 0x20,al
    pop rdx
    pop rax
    iretq

ata_quiet:
    mov dx,0x3f6
    mov al,2
    out dx,al
    ret

; CF = wait for an IRQ. PIO writes need the first data transfer
; before they interrupt. Reads interrupt at DRQ, not after data.
; A tick permits a fallback sample even if the edge was lost.
ata_waiting:
    cmp byte [pending_state],1
    jne .now
    cmp byte [ata_event],0
    jne .now
    mov eax,[ticks]
    cmp [ata_checked],eax
    jne .now
    cmp byte [pending_output],0
    je .read
    cmp byte [pending_finish],0
    je .now
    stc
    ret
.read:
    cmp byte [pending_finish],0
    jne .now
    stc
    ret
.now:
    clc
    ret

; One status sample per wakeup or data phase, including cache flush.
; A completion observed on the deadline wins. On timeout fence the
; device before releasing its private buffer or accepting another call.
poll_part:
    mov dx,0x1f7
    in al,dx
    cmp al,0xff
    je .failed
    test al,al
    jz .failed
    test al,0x80
    jnz .wait
    test al,0x21
    jnz .failed
    test al,8
    jz .idle
    cmp byte [pending_finish],0
    jne .wait
    mov dx,0x1f0
    mov ecx,256
    cmp byte [pending_output],0
    jne .write
    lea rdi,[pending_block]
    rep insw
    jmp .finish
.write:
    lea rsi,[pending_block]
    rep outsw
.finish:
    mov byte [pending_finish],1
    jmp ata_delay
.idle:
    cmp byte [pending_finish],0
    je .wait
    mov byte [pending_state],2
    jmp ata_quiet
.wait:
    mov eax,[ticks]
    sub eax,[pending_tick]
    cmp eax,100
    jb .out
    inc dword [disk_timeouts]
.failed:
    mov byte [channel_failed],1
    mov byte [pending_state],3
    jmp ata_quiet
.out:
    ret

drain_part:
    cmp byte [pending_state],1
    jne .done
    push rdi
    push rsi
    push rax
    push r8
    push r9
    mov r11d,1000000
.next:
    call poll_part
    cmp byte [pending_state],1
    jne .restore
    pause
    dec r11d
    jnz .next
    inc dword [disk_timeouts]
    mov byte [channel_failed],1
    mov byte [pending_state],3
    call ata_quiet
.restore:
    pop r9
    pop r8
    pop rax
    pop rsi
    pop rdi
.done:
    ret
