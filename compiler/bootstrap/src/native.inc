; Keep instruction templates separate from the compiler's instruction stream.
; Preserve the source cursor and accumulator while copying into the object.
%macro machine 1-*
    [section .rdata]
%%bytes:
    %rep %0
        db %1
        %rotate 1
    %endrep
    __?SECT?__
    push rsi
    lea rsi, [%%bytes]
    mov ecx, %0
    rep movsb
    pop rsi
%endmacro

section .bss
exit_chain: resd 1

section .text
start_object:
    lea r15, [local_names]
    lea rdi, [object]
    cmp byte [target_elf], 0
    jne .elf
    add rdi, coff_size
    jmp .start
.elf:
    add rdi, elf_size
.start:
    mov [code_start], rdi
    machine 0x48,0x81,0xec,0,0,0,0          ; sub rsp, frame size
    cmp byte [target_elf], 0
    jne .sysv
    machine 0x49,0x89,0xca,0x49,0x89,0xd3   ; r10 = rcx, r11 = rdx
    ret
.sysv:
    machine 0x49,0x89,0xfa,0x49,0x89,0xf3   ; r10 = rdi, r11 = rsi
    ret

emit_literal:
    machine 0xb8
    stosd
    ret

store_value:
    cmp eax, [max_slots]
    jb .emit
    lea ecx, [rax+1]
    mov [max_slots], ecx
.emit:
    machine 0x89,0x84,0x24                   ; mov [rsp+offset], eax
    jmp slot_offset
load_left:
    machine 0x44,0x8b,0x84,0x24              ; mov r8d, [rsp+offset]
    jmp slot_offset
load_value:
    machine 0x8b,0x84,0x24                   ; mov eax, [rsp+offset]
slot_offset:
    shl eax, 2
    stosd
    ret

jump_if_zero:
    machine 0x85,0xc0,0x0f,0x84              ; test eax,eax / jz rel32
    jmp reserve_displacement
jump_forward:
    machine 0xe9
reserve_displacement:
    mov rax, rdi
    add rdi, 4
    ret
patch_jump:
    mov rcx, rdi
    sub rcx, rax
    sub ecx, 4
    mov [rax], ecx
    ret

emit_binary:
    cmp eax, 1
    je .add
    cmp eax, 2
    je .sub
    cmp eax, 3
    je .mul
    machine 0x41,0x39,0xc0,0x0f              ; cmp r8d,eax / setcc al
    stosb
    machine 0xc0,0x0f,0xb6,0xc0              ; movzx eax,al
    mov eax, BOOL_TYPE
    ret
.add:
    machine 0x44,0x01,0xc0                   ; add eax,r8d
    jmp check_overflow
.sub:
    machine 0x41,0x29,0xc0,0x44,0x89,0xc0    ; sub r8d,eax / mov eax,r8d
    jmp check_overflow
.mul:
    machine 0x41,0x0f,0xaf,0xc0              ; imul eax,r8d
    jmp check_overflow
emit_not:
    machine 0x83,0xf0,1                      ; xor eax,1
    ret
emit_negate:
    machine 0xf7,0xd8                        ; neg eax
check_overflow:
    machine 0x0f,0x81                        ; jno success
    call reserve_displacement
    push rax
    machine 0x41,0xc7,0x03                   ; store line and column in SeedError
    mov eax, r13d
    stosd
    machine 0x41,0xc7,0x43,4
    mov eax, r14d
    stosd
    mov eax, 1
    call emit_literal
    call exit_jump
    pop rax
    call patch_jump
    xor eax, eax
    ret

emit_return:
    machine 0x41,0x89,0x02,0x31,0xc0         ; mov [r10],eax / xor eax,eax
exit_jump:
    ; Until finalization each displacement links to the previous exit.
    machine 0xe9
    mov rax, rdi
    sub rax, [code_start]
    xchg eax, [exit_chain]
    stosd
    ret

finish_object:
    mov rsi, [code_start]
    mov eax, [exit_chain]
.patch:
    test eax, eax
    jz .frame
    add rax, rsi
    mov edx, [rax]
    call patch_jump
    mov eax, edx
    jmp .patch
.frame:
    mov eax, [max_slots]
    lea eax, [rax*4+23]
    and eax, -16
    sub eax, 8
    mov [frame_size], eax
    mov [rsi+3], eax
    machine 0x48,0x81,0xc4                    ; add rsp, frame size
    stosd
    mov al, 0xc3
    stosb
    mov rax, rdi
    sub rax, rsi
    mov [code_size], eax
    add rdi, 7
    and rdi, -8
    call metadata
    cmp byte [target_elf], 0
    jne write_elf
    jmp write_coff
