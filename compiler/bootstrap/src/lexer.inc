; Reject ill-formed input before lexing, including inside comments.
validate_text:
    mov r8, rsi
.next:
    cmp r8, [source_end]
    jae .done
    movzx eax, byte [r8]
    test eax, eax
    jz .nul
    cmp al, 0x80
    jb .single
    cmp al, 0xc2
    jb .invalid
    cmp al, 0xf4
    ja .invalid
    mov ecx, 1
    cmp al, 0xe0
    jb .check
    mov ecx, 2
    jne .surrogate
    cmp byte [r8+1], 0xa0
    jb .invalid
.surrogate:
    cmp al, 0xed
    jne .four
    cmp byte [r8+1], 0xa0
    jae .invalid
.four:
    cmp al, 0xf0
    jb .check
    mov ecx, 3
    jne .limit
    cmp byte [r8+1], 0x90
    jb .invalid
.limit:
    cmp al, 0xf4
    jne .check
    cmp byte [r8+1], 0x90
    jae .invalid
.check:
    mov r9d, ecx
.continuation:
    mov al, [r8+rcx]
    and al, 0xc0
    cmp al, 0x80
    jne .invalid
    dec ecx
    jnz .continuation
    inc r8
    add r8, r9
    jmp .next
.single:
    inc r8
    jmp .next
.done:
    ret
.nul:
    string ": unexpected NUL byte"
    jmp .bad
.invalid:
    string ": InvalidUtf8"
.bad:
    push rdx
    lea rdi, [message]
    lea rdx, [filename]
    call append_string
    put ": byte "
    sub r8, rsi
    mov eax, r8d
    call append_uint
    pop rdx
    call append_string
    jmp report_error

; CF set for an ASCII letter or underscore.
letter:
    cmp al, '_'
    je .yes
    or al, 32
    sub al, 'a'
    cmp al, 26
    ret
.yes:
    stc
    ret

next_line:
    lodsb
    cmp al, 13
    jne .count
    cmp byte [rsi], 10
    jne .count
    inc rsi
.count:
    mov [line_start], rsi
    inc dword [line_number]
    ret

mark:
    mov [token], rsi
    mov eax, [line_number]
    mov [token_line], eax
    mov rax, rsi
    sub rax, [line_start]
    inc eax
    mov [token_column], eax
    ret

advance:
    mov al, [rsi]
    cmp al, ' '
    je .space
    cmp al, 9
    je .space
    cmp al, 10
    je .newline
    cmp al, 13
    je .newline
    cmp word [rsi], '//'
    je .line_comment
    cmp word [rsi], '/*'
    je .block_comment
    call mark
    mov al, [rsi]
    test al, al
    jz .done
    inc rsi
%ifdef BRIDGE
    cmp al, '"'
    je .quoted
%endif
    cmp al, '0'
    jb .punctuation
    cmp al, '9'
    jbe .number
    call letter
    jc .name
.punctuation:
    mov al, [rsi-1]
    cmp al, '!'
    je .equals
    cmp al, '<'
    jb .done
    cmp al, '>'
    ja .done
.equals:
    cmp byte [rsi], '='
    jne .done
    inc rsi
    jmp .done
.name:
    mov al, [rsi]
    call letter
    jc .more
    mov al, [rsi]
    sub al, '0'
    cmp al, 10
    jae .done
.more:
    inc rsi
    jmp .name
.number:
    mov al, [rsi]
    sub al, '0'
    cmp al, 10
    jae .done
    inc rsi
    jmp .number
%ifdef BRIDGE
.quoted:
    lodsb
    cmp al, '"'
    je .done
    cmp al, 92
    jne .regular
    lodsb
.regular:
    cmp al, 32
    jae .quoted
    fail "invalid string literal"
%endif
.done:
    mov rax, rsi
    sub rax, [token]
    mov [token_size], eax
    ret
.space:
    inc rsi
    jmp advance
.newline:
    call next_line
    jmp advance
.line_comment:
    mov al, [rsi]
    test al, al
    jz advance
    cmp al, 10
    je .newline
    cmp al, 13
    je .newline
    inc rsi
    jmp .line_comment
.block_comment:
    call mark
    add rsi, 2
.comment_loop:
    cmp word [rsi], '*/'
    je .close
    mov al, [rsi]
    test al, al
    jz .unterminated
    cmp al, 10
    je .comment_line
    cmp al, 13
    je .comment_line
    inc rsi
    jmp .comment_loop
.comment_line:
    call next_line
    jmp .comment_loop
.close:
    add rsi, 2
    jmp advance
.unterminated:
    fail "unterminated block comment"

; Return nonzero for exact equality with the string in RDX.
is_token:
    mov r8, [token]
    xor ecx, ecx
.compare:
    cmp ecx, [token_size]
    je .end
    mov al, [rdx+rcx]
    cmp al, [r8+rcx]
    jne .no
    inc ecx
    jmp .compare
.end:
    cmp byte [rdx+rcx], 0
    jne .no
    mov eax, 1
    test eax, eax
    ret
.no:
    xor eax, eax
    ret

match_token:
    call is_token
    jz .done
    call advance
    mov eax, 1
    test eax, eax
.done:
    ret

section .rdata
reserved:
    db "_",0,"let",0,"mut",0,"if",0,"else",0,"true",0,"false",0,"int",0,"bool",0
    db "module",0,"return",0,"while",0,"class",0,"enum",0,"interface",0,"void",0
    db "import",0,"public",0,"private",0,"static",0,"ref",0,"in",0,"where",0
    db "start",0,"wait",0,"spawn",0,"sync",0,"match",0,"foreach",0,"break",0
    db "continue",0,"unsafe",0,"extern",0,"try",0,"catch",0,"fail",0,"fn",0,"intrinsic",0,0
section .text
identifier:
    mov rax, [token]
    mov al, [rax]
    call letter
    jnc .invalid
    lea rdx, [reserved]
.word:
    call is_token
    jnz .reserved
.skip:
    inc rdx
    cmp byte [rdx-1], 0
    jne .skip
    cmp byte [rdx], 0
    jne .word
    ret
.invalid:
    fail "expected an identifier"
.reserved:
    fail "expected an identifier, found a reserved word"
