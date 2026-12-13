; Private build of the assembly seed for bootstrapping compiler.slurb.
; Reuse its lexer, scopes, expressions and type checks. NASM resolves forward
; calls. Only the Slurb compiler is trusted as input to this intermediate step.
%macro line 1
    put %1
    mov al, 10
    stosb
%endmacro

bridge:
    ; The seed caps input at INPUT_LIMIT and reserves 64 output bytes per
    ; input byte, well above the bridge's largest expansion.
    cmp byte [want_object], 1
    jne usage
    cmp dword [module_size], 8
    jne .bad
    mov rax, 'Compiler'
    mov rcx, [module_name]
    cmp [rcx], rax
    jne .bad
    lea r15, [local_names]
    lea rdi, [object]
    line "bits 64"
    line "section .text"
    line "global sl_Compiler.Main"
.import:
    when "import", .external
    jmp .function
.external:
    require "Platform"
    require "."
    put "extern sl_Platform."
    call name
    line ""
    put "%define sl_Compiler."
    call name
    put " sl_Platform."
    call name
    line ""
    call advance
    require ";"
    jmp .import
.function:
    cmp dword [token_size], 0
    je host_publish
    require "int"
    put "sl_Compiler."
    call name
    line ":"
    line "push rbp"
    line "mov rbp,rsp"
    line "sub rsp,3072"
    call advance
    require "("
    mov dword [local_count], 0
    when ")", .body
.param:
    mov ebx, [local_count]
    cmp ebx, 8
    jae .bad
    mov byte [slot(local_types,rbx)], 0
    when "int", .param_name
    require "string"
    mov byte [slot(local_types,rbx)], 2
.param_name:
    call identifier
    mov rax, [token]
    mov [slot(local_names,rbx*8)], rax
    mov eax, [token_size]
    mov [slot(local_sizes,rbx*4)], eax
    mov byte [slot(writable,rbx)], 0
    mov byte [slot(active,rbx)], 1
    put "mov rax,[rbp+.argc*16-"
    mov eax, ebx
    shl eax, 4
    call append_uint
    line "]"
    mov eax, ebx
    call store_value
    inc dword [local_count]
    call advance
    when ",", .param
    require ")"
.body:
    put ".argc equ "
    mov eax, [local_count]
    call append_uint
    line ""
    call block
    test eax, eax
    jnz .function
.bad:
    fail "invalid stage-zero compiler input"

name:
    call identifier
    push rsi
    mov rsi, [token]
    mov ecx, [token_size]
    rep movsb
    pop rsi
    ret

is_call:
    mov rdx, rsi
.loop:
    cmp byte [rdx], ' '
    jne .end
    inc rdx
    jmp .loop
.end:
    cmp byte [rdx], '('
    sete al
    test al, al
    ret

bridge_statement:
    call bridge_call
    require ";"
    xor eax, eax
    ret

bridge_call:
    push rbx
    push rbp
    push r12
    call identifier
    mov rbp, [token]
    mov r12d, [token_size]
    call advance
    require "("
    xor ebx, ebx
    when ")", .done
.arg:
    call expression
    line "push rax"
    line "push rax"
    add ebx, 16
    when ",", .arg
    require ")"
.done:
    put "call sl_Compiler."
    push rsi
    mov rsi, rbp
    mov ecx, r12d
    rep movsb
    pop rsi
    line ""
    put "add rsp,"
    mov eax, ebx
    call append_uint
    line ""
    pop r12
    pop rbp
    pop rbx
    xor eax, eax
    ret

bridge_text:
    push rbx
    mov rbx, [token]
    lea rax, [source]
    sub rbx, rax
    put "lea rax,[rel .s"
    mov eax, ebx
    call append_uint
    line "]"
    put "jmp .e"
    mov eax, ebx
    call append_uint
    line ""
    put ".s"
    mov eax, ebx
    call append_uint
    put ": dd .e"
    mov eax, ebx
    call append_uint
    line "-$-4"
    mov r8, [token]
    inc r8
    lea r9, [rsi-1]
.loop:
    cmp r8, r9
    je .end
    put "db "
    movzx eax, byte [r8]
    inc r8
    cmp al, 92
    jne .emit
    mov al, [r8]
    inc r8
    cmp al, 'n'
    jne .emit
    mov al, 10
.emit:
    call append_uint
    line ""
    jmp .loop
.end:
    put ".e"
    mov eax, ebx
    call append_uint
    line ":"
    pop rbx
    call advance
    mov eax, 2
    ret

bridge_while:
    mov rax, rdi
    push rax
    call patch_jump
    require "("
    call expression
    cmp eax, BOOL_TYPE
    jne .bad
    require ")"
    call jump_if_zero
    push rax
    call block
    put "jmp .L"
    mov rax, [rsp+8]
    call label_number
    line ""
    pop rax
    call patch_jump
    pop rax
    xor eax, eax
    ret
.bad:
    fail "while condition must be bool"

jump_if_zero:
    line "test eax,eax"
    put "jz .L"
    jmp new_label
jump_forward:
    put "jmp .L"
new_label:
    push rdi
    mov rax, rdi
    call label_number
    line ""
    pop rax
    ret
patch_jump:
    push rdx
    push rax
    put ".L"
    pop rax
    call label_number
    line ":"
    pop rdx
    ret
label_number:
    lea rcx, [object]
    sub eax, ecx
    jmp append_uint

emit_literal:
    push rax
    put "mov eax,"
    pop rax
    call append_uint
    line ""
    ret
store_value:
    push rax
    put "mov [rbp-"
    pop rax
    lea eax, [rax*8+8]
    call append_uint
    line "],rax"
    ret
load_left:
    push rax
    put "mov r8,[rbp-"
    jmp offset
load_value:
    push rax
    put "mov rax,[rbp-"
offset:
    pop rax
    lea eax, [rax*8+8]
    call append_uint
    line "]"
    ret
emit_return:
    line "leave"
    line "ret"
    ret
emit_not:
    line "xor eax,1"
    ret
emit_negate:
    line "neg eax"
    ret
emit_binary:
    cmp eax, 1
    je .add
    cmp eax, 2
    je .sub
    cmp eax, 3
    je .mul
    cmp eax, 5
    jbe .divide
    push rax
    line "cmp r8d,eax"
    put "db 15,"
    pop rax
    call append_uint
    line ",192"
    line "movzx eax,al"
    mov eax, BOOL_TYPE
    ret
.divide:
    push rax
    line "xchg r8d,eax"
    line "cdq"
    line "idiv r8d"
    pop rax
    cmp eax, 4
    je .int
    line "mov eax,edx"
    jmp .int
.add:
    line "add eax,r8d"
    jmp .int
.sub:
    line "sub r8d,eax"
    line "mov eax,r8d"
    jmp .int
.mul:
    line "imul eax,r8d"
.int:
    xor eax, eax
    ret
