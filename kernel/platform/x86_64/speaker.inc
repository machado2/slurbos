; Optional write-only reader channel on COM2. COM1 remains exclusively
; the console. A transmission consists of RS, "SLR1", UTF-8 and LF.
; An empty announcement cancels pending speech. A later RS supersedes
; a partial transmission. Service one FIFO per tick, never wait for it.
section .bss
alignb 4
voice_left: resd 1
voice_at: resd 1
voice_buffer: resb 228
voice_staging: resb 220

section .text
speaker_request:
    mov ecx,[ARG2]                      ; command or staging offset
    mov eax,[ARG1]                      ; length or byte
    cmp ecx,-1
    je .open
    cmp ecx,-2
    je .publish
    cmp ecx,220
    jae .reject
    cmp eax,255
    ja .reject
    cmp eax,32
    jb .reject
    lea rdx,[voice_staging]
    mov [rdx+rcx],al
    xor eax,eax
    ret
.reject:
    mov eax,-1
    ret
.open:
    mov dx,0x2fd
    in al,dx
    cmp al,0xff
    je .reject
    mov dx,0x2f9
    xor al,al
    out dx,al
    mov dx,0x2fb
    mov al,0x80
    out dx,al
    mov dx,0x2f8
    mov al,1
    out dx,al
    inc dx
    xor al,al
    out dx,al
    mov dx,0x2fb
    mov al,3
    out dx,al
    mov dx,0x2fa
    mov al,7
    out dx,al
    mov dx,0x2fc
    mov al,3
    out dx,al
    xor eax,eax
    ret
.publish:
    cmp eax,220
    ja .reject
    ; The timer runs on this CPU. Publish the new length last so
    ; that it cannot see a mixture of two announcements.
    mov dword [voice_left],0
    mov dword [voice_at],0
    mov byte [voice_buffer],30
    mov dword [voice_buffer+1],'SLR1'
    push rdi
    push rsi
    cld
    lea rsi,[voice_staging]
    lea rdi,[voice_buffer+5]
    mov ecx,eax
    rep movsb
    mov byte [rdi],10
    mov edx,eax
    xor eax,eax
    lea rdi,[voice_staging]
    mov ecx,220
    rep stosb
    pop rsi
    pop rdi
    add edx,6
    mov [voice_left],edx
    ret

speaker_tick:
    push rcx
    push rdx
    push r8
    mov dx,0x2fd
    in al,dx
    cmp al,0xff
    je .cancel
    test al,0x20
    jz .out
    mov dx,0x2fa
    in al,dx
    and al,0xc0
    mov ecx,1
    cmp al,0xc0
    jne .one
    mov ecx,16
.one:
    lea r8,[voice_buffer]
    mov eax,[voice_at]
    add r8,rax
    mov dx,0x2f8
.send:
    mov al,[r8]
    out dx,al
    mov byte [r8],0
    inc r8
    inc dword [voice_at]
    dec dword [voice_left]
    jz .out
    loop .send
    jmp .out
.cancel:
    mov dword [voice_left],0
.out:
    pop r8
    pop rdx
    pop rcx
    ret
