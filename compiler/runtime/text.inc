; Text operations for the Linux application runtime. A string is a 32-bit
; byte count followed by UTF-8 bytes. Strings are immutable, so results may
; share a receiver when no bytes change. Inputs: rax receiver, rdx argument.
global sl_concat,sl_int_text,sl_long_text,sl_ulong_text,sl_char_text,sl_text_before,sl_text_after
global sl_text_contains,sl_text_starts,sl_text_ends,sl_text_trim
global sl_text_split,sl_text_parse,sl_text_count,sl_text_copy

; Copy ecx bytes from rsi into a new string. Result rax.
sl_text_copy:
new_text:
    push rcx
    push rsi
    add ecx,4
    call sl_allocate
    pop rsi
    pop rcx
    mov [rax],ecx
    lea rdi,[rax+4]
    rep movsb
    ret

sl_concat:
    mov r8,rax
    mov r9,rdx
    mov ecx,[r8]
    add ecx,[r9]
    jc sl_Platform.Abort
    push rcx
    add ecx,4
    call sl_allocate
    pop rcx
    mov [rax],ecx
    lea rdi,[rax+4]
    lea rsi,[r8+4]
    mov ecx,[r8]
    rep movsb
    lea rsi,[r9+4]
    mov ecx,[r9]
    rep movsb
    ret

; Signed decimal text of eax.
sl_int_text:
    sub rsp,16
    lea rdi,[rsp+15]
    mov r8d,eax
    mov ecx,eax
    test ecx,ecx
    jns .digits
    neg ecx
.digits:
    mov eax,ecx
    xor edx,edx
    mov r9d,10
    div r9d
    add dl,'0'
    mov [rdi],dl
    dec rdi
    mov ecx,eax
    test ecx,ecx
    jnz .digits
    test r8d,r8d
    jns .done
    mov byte [rdi],'-'
    dec rdi
.done:
    lea rsi,[rdi+1]
    lea rcx,[rsp+16]
    sub rcx,rsi
    call new_text
    add rsp,16
    ret

; Decimal text of the signed 64-bit value in rax.
sl_long_text:
    sub rsp,32
    lea rdi,[rsp+31]
    mov r8,rax
    mov rcx,rax
    test rcx,rcx
    jns .digits
    neg rcx
.digits:
    mov rax,rcx
    xor edx,edx
    mov r9d,10
    div r9
    add dl,'0'
    mov [rdi],dl
    dec rdi
    mov rcx,rax
    test rcx,rcx
    jnz .digits
    test r8,r8
    jns .done
    mov byte [rdi],'-'
    dec rdi
.done:
    lea rsi,[rdi+1]
    lea rcx,[rsp+32]
    sub rcx,rsi
    call new_text
    add rsp,32
    ret

; Decimal text of the unsigned 64-bit value in rax.
sl_ulong_text:
    sub rsp,32
    lea rdi,[rsp+31]
    mov rcx,rax
.digits:
    mov rax,rcx
    xor edx,edx
    mov r9d,10
    div r9
    add dl,'0'
    mov [rdi],dl
    dec rdi
    mov rcx,rax
    test rcx,rcx
    jnz .digits
    lea rsi,[rdi+1]
    lea rcx,[rsp+32]
    sub rcx,rsi
    call new_text
    add rsp,32
    ret

; UTF-8 text of the scalar in eax.
sl_char_text:
    sub rsp,16
    mov rdi,rsp
    cmp eax,0x80
    jb .one
    cmp eax,0x800
    jb .two
    cmp eax,0x10000
    jb .three
    mov edx,eax
    shr edx,18
    or dl,0xf0
    mov [rdi],dl
    inc rdi
    mov edx,eax
    shr edx,12
    and dl,0x3f
    or dl,0x80
    mov [rdi],dl
    inc rdi
    jmp .tail2
.three:
    mov edx,eax
    shr edx,12
    or dl,0xe0
    mov [rdi],dl
    inc rdi
.tail2:
    mov edx,eax
    shr edx,6
    and dl,0x3f
    or dl,0x80
    mov [rdi],dl
    inc rdi
    jmp .tail1
.two:
    mov edx,eax
    shr edx,6
    or dl,0xc0
    mov [rdi],dl
    inc rdi
.tail1:
    and al,0x3f
    or al,0x80
.one:
    mov [rdi],al
    inc rdi
    mov rsi,rsp
    mov rcx,rdi
    sub rcx,rsi
    call new_text
    add rsp,16
    ret

; Byte offset of the first occurrence of rdx in rax, or -1, in r10.
find:
    mov r10d,-1
    mov ecx,[rax]
    mov r11d,[rdx]
    xor r9d,r9d
    test r11d,r11d
    jz .found
    sub ecx,r11d
    jb .done
.next:
    cmp r9d,ecx
    ja .done
    lea rsi,[rax+4+r9]
    lea rdi,[rdx+4]
    push rcx
    mov ecx,r11d
    repe cmpsb
    pop rcx
    je .found
    inc r9d
    jmp .next
.found:
    mov r10d,r9d
.done:
    ret

sl_text_before:
    call find
    test r10d,r10d
    js .whole
    lea rsi,[rax+4]
    mov ecx,r10d
    jmp new_text
.whole:
    jmp sl_retain                      ; the receiver itself, held once more

sl_text_after:
    call find
    test r10d,r10d
    js .none
    mov ecx,[rax]
    sub ecx,r10d
    sub ecx,[rdx]
    lea rsi,[rax+4+r10]
    mov r8d,[rdx]
    add rsi,r8
    jmp new_text
.none:
    xor ecx,ecx
    jmp new_text

sl_text_contains:
    call find
    xor eax,eax
    test r10d,r10d
    setns al
    ret

sl_text_starts:
    mov ecx,[rdx]
    cmp ecx,[rax]
    ja .no
    lea rsi,[rax+4]
    lea rdi,[rdx+4]
    test ecx,ecx
    repe cmpsb
    jne .no
    mov eax,1
    ret
.no:
    xor eax,eax
    ret

sl_text_ends:
    mov ecx,[rdx]
    mov r8d,[rax]
    sub r8d,ecx
    jb sl_text_starts.no
    lea rsi,[rax+4+r8]
    lea rdi,[rdx+4]
    test ecx,ecx
    repe cmpsb
    jne sl_text_starts.no
    mov eax,1
    ret

; Remove leading and trailing ASCII space, tab, CR and LF.
sl_text_trim:
    lea rsi,[rax+4]
    mov ecx,[rax]
.left:
    test ecx,ecx
    jz .copy
    movzx edx,byte [rsi]
    call blank
    jne .right
    inc rsi
    dec ecx
    jmp .left
.right:
    movzx edx,byte [rsi+rcx-1]
    call blank
    jne .copy
    dec ecx
    jmp .right
.copy:
    jmp new_text
blank:
    cmp dl,' '
    je .yes
    cmp dl,9
    je .yes
    cmp dl,10
    je .yes
    cmp dl,13
.yes:
    ret

; Split rax at each occurrence of rdx into a new Vector<string>. An empty
; separator yields one element holding the receiver.
sl_text_split:
    push rbx
    push r12
    push r13
    push r14
    mov r12,rax
    mov r13,rdx
    mov ecx,24
    call sl_allocate
    mov r14,rax
    ; The vector holds the receiver once more when it becomes an element.
    ; The remainders in between belong to the loop.
    mov rax,r12
    call sl_retain
    cmp dword [r13],0
    jne .loop
    mov rax,r12
    mov rdi,r14
    call sl_append
    jmp .done
.loop:
    mov rax,r12
    mov rdx,r13
    call find
    test r10d,r10d
    js .last
    lea rsi,[r12+4]
    mov ecx,r10d
    call new_text
    mov rdi,r14
    call sl_append
    mov rax,r12
    mov rdx,r13
    call sl_text_after
    xchg r12,rax
    call sl_release
    jmp .loop
.last:
    mov rax,r12
    mov rdi,r14
    call sl_append
.done:
    mov rax,r14
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

; Count the Unicode scalars of valid UTF-8 text in rax.
sl_text_count:
    mov ecx,[rax]
    lea rsi,[rax+4]
    xor eax,eax
.next:
    test ecx,ecx
    jz .done
    mov dl,[rsi]
    and dl,0xc0
    cmp dl,0x80
    je .skip
    inc eax
.skip:
    inc rsi
    dec ecx
    jmp .next
.done:
    ret

; Parse optional sign and decimal digits as a checked int. Malformed text
; signals FormatError, an unrepresentable value Overflow, at site r12d.
sl_text_parse:
    mov ecx,[rax]
    lea rsi,[rax+4]
    xor r8d,r8d
    test ecx,ecx
    jz .format
    cmp byte [rsi],'-'
    jne .plus
    mov r8d,1
    jmp .sign
.plus:
    cmp byte [rsi],'+'
    jne .digits
.sign:
    inc rsi
    dec ecx
    jz .format
.digits:
    xor eax,eax
.next:
    movzx edx,byte [rsi]
    sub edx,'0'
    cmp edx,9
    ja .format
    movsxd rax,eax
    imul rax,rax,10
    sub rax,rdx
    cmp rax,-2147483648
    jl .overflow
    inc rsi
    dec ecx
    jnz .next
    test r8d,r8d
    jnz .negative
    neg rax
    cmp rax,2147483647
    jg .overflow
.negative:
    ret
.format:
    mov eax,7
    jmp .raise
.overflow:
    mov eax,1
.raise:
    mov edx,r12d
    xor r8d,r8d
    pop r9
    jmp raise_with
