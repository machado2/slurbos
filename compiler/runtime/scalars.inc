; Text units for the application runtime: the Unicode scalars of a
; string. Strings hold valid UTF-8, so decoding needs no tables. Grapheme
; clusters and normalization are not implemented.
global sl_text_scalars

; Pack the bytes of the Vector<byte> in rax into a new byte block.
global sl_bytes_pack
sl_bytes_pack:
    push rax
    mov ecx,[rax]
    add ecx,4
    call sl_allocate
    pop rsi
    mov ecx,[rsi]
    mov [rax],ecx
    mov rsi,[rsi+16]
    lea rdi,[rax+4]
    test ecx,ecx
    jz .done
.next:
    mov dl,[rsi]
    mov [rdi],dl
    add rsi,8
    inc rdi
    dec ecx
    jnz .next
.done:
    ret

; Decode the scalar at rsi with ecx bytes left: eax, rsi and ecx advance.
; Clobbers edx and r8.
uc_decode:
    movzx eax,byte [rsi]
    inc rsi
    dec ecx
    cmp eax,0x80
    jb .done
    mov edx,1
    cmp eax,0xe0
    jb .two
    mov edx,2
    cmp eax,0xf0
    jb .three
    mov edx,3
    and eax,7
    jmp .more
.two:
    and eax,0x1f
    jmp .more
.three:
    and eax,0x0f
.more:
    shl eax,6
    movzx r8d,byte [rsi]
    and r8d,0x3f
    or eax,r8d
    inc rsi
    dec ecx
    dec edx
    jnz .more
.done:
    ret

; Iterators over a string: [0] next, [8] drop, [16] the text, [24] the
; byte offset of the next unit.
sl_text_scalars:
    lea rdx,[scalars_next]
units:
    call sl_retain                     ; the iterator holds its text
    push rax
    push rdx
    mov ecx,32
    call sl_allocate
    pop qword [rax]
    lea rdx,[units_drop]
    mov [rax+8],rdx
    pop qword [rax+16]
    ret
units_drop:
    push rax
    mov rax,[rax+16]
    call sl_release
    pop rax
    jmp sl_free

scalars_next:
    mov rdi,rax
    mov rdx,[rdi+16]
    mov r9d,[rdi+24]
    mov ecx,[rdx]
    sub ecx,r9d
    jbe .none
    lea rsi,[rdx+4+r9]
    call uc_decode
    mov rdx,[rdi+16]
    lea rdx,[rdx+4]
    sub rsi,rdx
    mov [rdi+24],esi
    jmp sl_success
.none:
    xor eax,eax
    ret
