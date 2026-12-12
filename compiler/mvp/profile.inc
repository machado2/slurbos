; Private SlurbOS x64 ABI. All results in eax. Arguments are pushed left
; to right, 16 bytes each. Callers own arguments and align rsp before call.
; No red zone. Only rsp/rbp are preserved across internal calls.
bits 64
default rel
%ifidn __?OUTPUT_FORMAT?__,elf64
    section .note.GNU-stack noalloc noexec nowrite progbits
    %define CONST section .rodata
    %define META section .slmeta progbits alloc noexec nowrite align=1
%else
    %define CONST section .rdata
    %define META section .slmeta rdata align=1
%endif
%macro sl_header 1
    META
    db "SLM1 ", TARGET, " stack16 i32 b32 str64 sync ", %str(%1), 10
    db "-Platform.Abort 0", 10
    section .text
    extern sl_Platform.Abort
%endmacro

%macro sl_export 2
    META
    db "+", %str(%1), " ", %str(%2), 10
    section .text
    global sl_%1
sl_%1:
    push rbp
    mov rbp,rsp
    sub rsp, (.slots * 8 + 15) & ~15
%endmacro

%macro sl_import 2
    META
    db "-", %str(%1), " ", %str(%2), 10
    section .text
    extern sl_%1
    call sl_%1
%endmacro

%macro sl_string 1
    CONST
.s%1: dd .e%1 - $ - 4
%endmacro
%macro sl_endstring 1
.e%1:
    section .text
    lea rax,[rel .s%1]
%endmacro

%macro sl_divide 0
    test r8d,r8d
    jz sl_Platform.Abort
    cmp eax,0x80000000
    jne %%ok
    cmp r8d,-1
    je sl_Platform.Abort
%%ok:
    cdq
    idiv r8d
%endmacro
