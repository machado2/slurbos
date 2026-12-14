; One scheduler owns the entire pager. Slots are 4 KiB. Neither boot
; keys, per-write sequence numbers nor authenticators go to the disk.
; ATA accepts a swap area only via the explicit marker in ata.inc.
; Hosts model the same medium in volatile memory for the test suite.
%define SWAP_MAX 8192
section .bss
alignb 16
swap_keys: resb 176*2
swap_buffer: resb 4096
swap_tags: resb SWAP_MAX*16
swap_serials: resq SWAP_MAX
swap_serial: resq 1
swap_slot: resd 1
swap_frame: resd 1
swap_sector: resd 1
swap_start: resd 1
swap_pages: resd 1
swap_count: resd 1
swap_checked: resd 1
%if TARGET_ID != 3
swap_medium: resb SWAP_MAX*4096
%endif
CONST
align 16
swap_test_key: db 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
swap_test_input: db 0,17,34,51,68,85,102,119,136,153,170,187,204,221,238,255
swap_test_result: db 0x69,0xc4,0xe0,0xd8,0x6a,0x7b,0x04,0x30,0xd8,0xcd,0xb7,0x80,0x70,0xb4,0xc5,0x5a

section .text
; AES-128 round keys from xmm0 to [rdi].
swap_expand:
    movdqa [rdi],xmm0
%assign rk 16
%rep 10
%if rk = 144
    aeskeygenassist xmm1,xmm0,0x1b
%elif rk = 160
    aeskeygenassist xmm1,xmm0,0x36
%else
    aeskeygenassist xmm1,xmm0,(1 << (rk/16-1))
%endif
    pshufd xmm1,xmm1,0xff
    movdqa xmm2,xmm0
%rep 3
    pslldq xmm2,4
    pxor xmm0,xmm2
%endrep
    pxor xmm0,xmm1
    movdqa [rdi+rk],xmm0
%assign rk rk+16
%endrep
    ret

%macro swap_encrypt 1
    pxor %1,[rdi]
%assign rk 16
%rep 9
    aesenc %1,[rdi+rk]
%assign rk rk+16
%endrep
    aesenclast %1,[rdi+160]
%endmacro

api SwapSlots,0
    cmp dword [swap_checked],0
    jne .done
    mov dword [swap_checked],1
%if TARGET_ID = 3
    cmp dword [swap_start],0
    je .off
%endif
    push rbx
    mov eax,1
    cpuid
    pop rbx
    and ecx,(1<<25)|(1<<30)
    cmp ecx,(1<<25)|(1<<30)         ; AES-NI and RDRAND
    jne .off
    lea rdi,[swap_keys]
    movdqa xmm0,[swap_test_key]
    call swap_expand
    movdqa xmm0,[swap_test_input]
    swap_encrypt xmm0
    pcmpeqb xmm0,[swap_test_result]
    pmovmskb eax,xmm0
    cmp eax,65535
    jne .off
    mov edx,2
.key:
    xor esi,esi
.random:
    mov ecx,32
.retry:
    rdrand rax
    jc .got
    loop .retry
    jmp .off
.got:
    mov [rdi+rsi],rax
    add esi,8
    cmp esi,16
    jb .random
    movdqa xmm0,[rdi]
    call swap_expand
    add rdi,176
    dec edx
    jnz .key
%if TARGET_ID = 3
    mov eax,[swap_pages]
    mov [swap_count],eax
%else
    mov dword [swap_count],SWAP_MAX
%endif
    jmp .clean
.off:
    lea rdi,[swap_keys]
    xor eax,eax
    mov ecx,44
    rep stosq
.clean:
    pxor xmm0,xmm0
    pxor xmm1,xmm1
    pxor xmm2,xmm2
.done:
    mov eax,[swap_count]
    ret

; Encrypt/decrypt the buffer with CTR. The high 64 bits form a unique
; write number, the low 64 bits count blocks within that write.
swap_ctr:
    lea rdi,[swap_keys]
    lea rsi,[swap_buffer]
    lea rcx,[swap_serials]
    mov eax,[swap_slot]
    movq xmm3,[rcx+rax*8]
    xor ecx,ecx
.loop:
    movd xmm0,ecx
    punpcklqdq xmm0,xmm3
    swap_encrypt xmm0
    pxor xmm0,[rsi]
    movdqa [rsi],xmm0
    add rsi,16
    inc ecx
    cmp ecx,256
    jb .loop
    ret

; Encrypt-then-MAC, independent key, fixed length CBC-MAC over
; exactly 257 blocks (slot and write number, then 4 KiB ciphertext).
swap_mac:
    lea rdi,[swap_keys+176]
    lea rsi,[swap_buffer]
    lea rcx,[swap_serials]
    mov eax,[swap_slot]
    movq xmm1,[rcx+rax*8]
    movd xmm0,eax
    punpcklqdq xmm0,xmm1
    swap_encrypt xmm0
    mov ecx,256
.loop:
    pxor xmm0,[rsi]
    swap_encrypt xmm0
    add rsi,16
    loop .loop
    shl eax,4
    lea rdx,[swap_tags]
    add rdx,rax
    ret

; r8d = 0 read or 1 write. Slot and sector numbers are already bounded.
swap_io:
%if TARGET_ID = 3
    call drain_part
    mov dword [swap_sector],0
.next:
    mov r9d,[swap_slot]
    shl r9d,3
    add r9d,[swap_start]
    mov eax,[swap_sector]
    add r9d,eax
    dec r9d                       ; ata_transfer adds the marker sector
    shl eax,9
    lea rdi,[swap_buffer]
    add rdi,rax
    call ata_transfer
    test eax,eax
    jnz invalid
    inc dword [swap_sector]
    cmp dword [swap_sector],8
    jb .next
    test r8d,r8d
    jnz ata_flush
%else
    mov eax,[swap_slot]
    shl eax,12
    lea rsi,[swap_medium]
    add rsi,rax
    lea rdi,[swap_buffer]
    test r8d,r8d
    jz .copy
    xchg rdi,rsi
.copy:
    mov ecx,512
    rep movsq
%endif
    xor eax,eax
    ret

%macro check_swap 0
    mov ecx,[ARG2]
    cmp ecx,[swap_count]
    jae invalid
    mov [swap_slot],ecx
    mov eax,[ARG1]
    cmp eax,16
    jb invalid
    cmp eax,[extent]
    jae invalid
    mov [swap_frame],eax
%endmacro
api SwapOut,11
    check_swap
    cmp qword [swap_serial],-1
    je invalid
    inc qword [swap_serial]
    mov rdx,[swap_serial]
    lea rsi,[swap_serials]
    mov [rsi+rcx*8],rdx
    call frame_address
    mov rsi,rdx
    lea rdi,[swap_buffer]
    mov ecx,512
    rep movsq
    call swap_ctr
    call swap_mac
    movdqa [rdx],xmm0
    mov r8d,1
    call swap_io
    test eax,eax
    jnz swap_failed
    ret

api SwapIn,11
    check_swap
    lea rdx,[swap_serials]
    cmp qword [rdx+rcx*8],0
    je invalid
    xor r8d,r8d
    call swap_io
    test eax,eax
    jnz invalid
    call swap_mac
    pcmpeqb xmm0,[rdx]
    pmovmskb eax,xmm0
    cmp eax,65535
    jne invalid
    call swap_ctr
    mov eax,[swap_frame]
    call frame_address
    mov rdi,rdx
    lea rsi,[swap_buffer]
    mov ecx,512
    rep movsq
    lea rdi,[swap_buffer]
    mov ecx,512
    xor eax,eax
    rep stosq
    ret
swap_failed:
    mov ecx,[swap_slot]
    call swap_invalidate
    jmp invalid

api SwapForget,1
    mov ecx,[ARG1]
    cmp ecx,[swap_count]
    jae invalid
swap_invalidate:
    lea rdx,[swap_serials]
    mov qword [rdx+rcx*8],0
    xor eax,eax
    ret

%if TARGET_ID != 3
; Corrupt the host's emulated medium so a test can require rejection.
api SwapDamage,1
    mov ecx,[ARG1]
    cmp ecx,[swap_count]
    jae invalid
    shl ecx,12
    lea rdx,[swap_medium]
    xor byte [rdx+rcx+4095],1
    xor eax,eax
    ret
%endif
