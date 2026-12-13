; Local arrays use R15 as a base for indexed, position-independent access.
%define slot(array, index) r15 + (array - local_names) + index
%define INT_TYPE 0
%define BOOL_TYPE 1

check_depth:
    inc dword [depth]
    cmp dword [depth], MAX_DEPTH
    ja .too_deep
    ret
.too_deep:
    fail "seed nesting limit exceeded"

; Search backwards through active declarations. ECX is the first index to
; consider. Block exit deactivates entries, preserving their metadata.
lookup:
    push rdi
    push rsi
    mov eax, [local_count]
    mov r9d, ecx
.loop:
    cmp eax, r9d
    jbe .missing
    dec eax
    cmp byte [slot(active,rax)], 0
    je .loop
    mov ecx, [token_size]
    cmp ecx, [slot(local_sizes,rax*4)]
    jne .loop
    mov rsi, [token]
    mov rdi, [slot(local_names,rax*8)]
    repe cmpsb
    jne .loop
    jmp .done
.missing:
    mov eax, -1
.done:
    pop rsi
    pop rdi
    ret

resolve:
    call identifier
    xor ecx, ecx
    call lookup
    test eax, eax
    js .unknown
    ret
.unknown:
    fail "unknown local"

block:
    call check_depth
    require "{"
    push rbx
    push rbp
    mov ebp, [scope_start]
    mov eax, [local_count]
    mov [scope_start], eax
    xor ebx, ebx
.loop:
    when "}", .end
    cmp dword [token_size], 0
    je .missing
    call statement
    or ebx, eax
    jmp .loop
.end:
    push rdi
    mov edx, [scope_start]
    mov ecx, [local_count]
    sub ecx, edx
    lea rdi, [slot(active,rdx)]
    xor eax, eax
    rep stosb
    pop rdi
    mov [scope_start], ebp
    mov eax, ebx
    pop rbp
    pop rbx
    dec dword [depth]
    ret
.missing:
    fail "expected '}'"

; A statement returns one if every path through it returns from Main.
statement:
%ifdef BRIDGE
    when "while", bridge_while
%endif
    when "let", declare_local
    when "if", branch
    when "return", return_value
    string "{"
    call is_token
    jnz block
%ifdef BRIDGE
    call is_call
    jnz bridge_statement
%endif
    call resolve
    cmp byte [slot(writable,rax)], 0
    je .immutable
    push rbx
    mov ebx, eax
    call advance
    require "="
    call expression
    cmp al, [slot(local_types,rbx)]
    jne .mismatch
    require ";"
    mov eax, ebx
    call store_value
    pop rbx
    xor eax, eax
    ret
.immutable:
    fail "assignment to immutable local"
.mismatch:
    fail "assignment changes the local's type"

declare_local:
    push rbx
    mov ebx, [local_count]
    cmp ebx, MAX_LOCALS
    jae .limit
    string "mut"
    call match_token
    mov [slot(writable,rbx)], al
    call identifier
    mov ecx, [scope_start]
    call lookup
    test eax, eax
    jns .duplicate
    mov rax, [token]
    mov [slot(local_names,rbx*8)], rax
    mov eax, [token_size]
    mov [slot(local_sizes,rbx*4)], eax
    mov eax, [token_line]
    mov [slot(local_lines,rbx*4)], eax
    mov eax, [token_column]
    mov [slot(local_columns,rbx*4)], eax
    call advance
    require "="
    call expression
    mov [slot(local_types,rbx)], al
    require ";"
    mov byte [slot(active,rbx)], 1
    inc dword [local_count]
    mov eax, ebx
    call store_value
    pop rbx
    xor eax, eax
    ret
.limit:
    fail "seed local limit exceeded"
.duplicate:
    fail "duplicate local in this block"

return_value:
    call expression
    test eax, eax
    jnz .wrong
    require ";"
    call emit_return
    mov eax, 1
    ret
.wrong:
    fail "Main must return int"

branch:
    require "("
    call expression
    cmp eax, BOOL_TYPE
    jne .invalid
    require ")"
    call jump_if_zero
    push rax
    call block
    push rax
    string "else"
    call match_token
    jz .single
    call jump_forward
    xchg rax, [rsp+8]
    call patch_jump
    call block
    pop rdx
    and edx, eax
    pop rax
    call patch_jump
    mov eax, edx
    ret
.single:
    pop rax
    pop rax
    call patch_jump
    xor eax, eax
    ret
.invalid:
    fail "if condition must be bool"

; Operator records: spelling, precedence, condition code (or arithmetic ID).
section .rdata
ops:
    db "==",0,1,0x94, "!=",0,1,0x95
    db "<",0,0,2,0x9c, "<=",0,2,0x9e, ">",0,0,2,0x9f, ">=",0,2,0x9d
    db "+",0,0,3,1, "-",0,0,3,2, "*",0,0,4,3
%ifdef BRIDGE
    db "/",0,0,4,4, "%",0,0,4,5
%endif
    db 0
section .text

expression:
    mov eax, 1
parse_level:
    call check_depth
    push rbx
    push rbp
    push r12
    push r13
    push r14
    mov ebp, eax
    call operand
    mov ebx, eax
.next:
    lea r12, [ops]
.lookup:
    cmp byte [r12], 0
    je .done
    mov rdx, r12
    call is_token
    jnz .operator
    add r12, 5
    jmp .lookup
.operator:
    movzx eax, byte [r12+3]
    cmp eax, ebp
    jb .done
    mov r13d, [token_line]
    mov r14d, [token_column]
    mov eax, [local_count]
    add eax, [scratch_count]
    inc dword [scratch_count]
    call store_value
    call advance
    movzx eax, byte [r12+3]
    inc eax
    call parse_level
    cmp ebx, eax
    jne .mismatch
    cmp byte [r12+3], 1
    je .valid
    test ebx, ebx
    jnz .invalid
.valid:
    dec dword [scratch_count]
    mov eax, [local_count]
    add eax, [scratch_count]
    call load_left
    movzx eax, byte [r12+4]
    call emit_binary
    mov ebx, eax
    jmp .next
.done:
    mov eax, ebx
    pop r14
    pop r13
    pop r12
    pop rbp
    pop rbx
    dec dword [depth]
    ret
.mismatch:
    fail "operands must have the same type"
.invalid:
    fail "operator requires int operands"

operand:
%ifdef BRIDGE
    mov rax, [token]
    cmp byte [rax], '"'
    je bridge_text
%endif
    when "(", .group
    when "true", .true
    when "false", .false
    when "!", .not
    when "+", .positive
    string "-"
    call is_token
    jnz .negative
    call number_test
    jc .literal
%ifdef BRIDGE
    call is_call
    jnz bridge_call
%endif
    call resolve
    push rax
    call load_value
    call advance
    pop rdx
    movzx eax, byte [slot(local_types,rdx)]
    ret
.group:
    call expression
    push rax
    require ")"
    pop rax
    ret
.true:
    mov eax, 1
    jmp .bool
.false:
    xor eax, eax
.bool:
    call emit_literal
    mov eax, BOOL_TYPE
    ret
.not:
    mov eax, 5
    call parse_level
    test eax, eax
    jz .bad_not
    call emit_not
    mov eax, BOOL_TYPE
    ret
.positive:
    mov eax, 5
    call parse_level
    test eax, eax
    jnz .bad_sign
    ret
.negative:
    push r13
    push r14
    mov r13d, [token_line]
    mov r14d, [token_column]
    call advance
    call number_test
    jnc .negate
    call magnitude
    cmp eax, 0x80000000
    jne .negate
    call emit_literal
    call advance
    jmp .negative_done
.negate:
    mov eax, 5
    call parse_level
    test eax, eax
    jnz .bad_sign
    call emit_negate
.negative_done:
    pop r14
    pop r13
    xor eax, eax
    ret
.literal:
    call magnitude
    test eax, eax
    js bad_number
    call emit_literal
    call advance
    xor eax, eax
    ret
.bad_sign:
    fail "unary sign requires int"
.bad_not:
    fail "'!' requires bool"

number_test:
    mov rax, [token]
    mov al, [rax]
    sub al, '0'
    cmp al, 10
    ret

magnitude:
    mov rdx, [token]
    xor eax, eax
    mov r8d, 0x80000000
.loop:
    movzx ecx, byte [rdx]
    sub ecx, '0'
    imul rax, 10
    add rax, rcx
    cmp rax, r8
    ja bad_number
    inc rdx
    cmp rdx, rsi
    jb .loop
    ret
bad_number:
    fail "integer literal outside int range"
