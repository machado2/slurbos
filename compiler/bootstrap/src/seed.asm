bits 64
default rel

; Private compiler convention: RSI scans input, RDI appends bytes. Each
; recursive parser saves its own state. RAX, RCX, RDX, R8-R11 are scratch.
%define INPUT_LIMIT 1048576
%define MAX_NAME_BYTES (INPUT_LIMIT + 1)
%define MAX_LOCALS 256
%define MAX_DEPTH 96
%define MAX_PATH_BYTES 131072

%macro string 1
    [section .rdata]
    %%value db %1, 0
    __?SECT?__
    lea rdx, [%%value]
%endmacro

%macro fail 1
    string %1
    jmp diagnostic
%endmacro

%macro require 1
    string %1
    call match_token
    jnz %%matched
    %strcat %%reason "expected '", %1, "'"
    fail %%reason
%%matched:
%endmacro

%macro when 2
    string %1
    call match_token
    jnz %2
%endmacro

%macro put 1
    string %1
    call append_string
%endmacro

section .bss
source:         resb INPUT_LIMIT + 8
source_end:     resq 1
token:          resq 1
token_size:     resd 1
line_start:     resq 1
line_number:    resd 1
token_line:     resd 1
token_column:   resd 1
module_name:    resq 1
module_size:    resd 1
local_count:    resd 1
scope_start:    resd 1
depth:          resd 1
scratch_count:  resd 1
max_slots:      resd 1
frame_size:     resd 1
want_object:    resb 1
target_elf:     resb 1
alignb 8
local_names:    resq MAX_LOCALS
local_sizes:    resd MAX_LOCALS
local_lines:    resd MAX_LOCALS
local_columns:  resd MAX_LOCALS
local_types:    resb MAX_LOCALS
writable:       resb MAX_LOCALS
active:         resb MAX_LOCALS
filename:       resb MAX_PATH_BYTES
message:        resb MAX_PATH_BYTES + 256
; A checked operator is the largest expansion of a source token. Reserve
; 64 bytes per input byte, plus metadata and headers, in zero-fill storage.
alignb 16
object:         resb 64 * INPUT_LIMIT + 2 * MAX_NAME_BYTES
code_start:     resq 1
code_size:      resd 1
metadata_start: resq 1

section .text
global _start
_start:
    cld
    jmp host_start

; Check the output suffix after conversion to an ASCII-compatible path.
output_format:
%ifdef BRIDGE
    ; The private stage-zero build produces NASM for compiler.slurb only.
    mov rdx, rsi
.scan:
    lodsb
    test al, al
    jnz .scan
    sub rsi, rdx
    cmp rsi, 5
    jb usage
    cmp dword [rdx+rsi-5], '.asm'
    jne usage
    ret
%else
    mov rdx, rsi
.scan:
    cmp byte [rsi], 0
    je .end
    inc rsi
    jmp .scan
.end:
    mov rax, rsi
    sub rax, rdx
    cmp rax, 2
    jb usage
    cmp word [rsi-2], '.o'
    je .elf
    cmp rax, 4
    jb usage
    cmp dword [rsi-4], '.obj'
    jne usage
    ret
.elf:
    mov byte [target_elf], 1
    ret
%endif

section .rdata
source_suffix: db '.slurb',0
source_suffix_size equ $ - source_suffix

section .text
; Require different source and object suffixes before opening either file.
check_source_path:
    lea rdx, [filename]
    mov rsi, rdx
.scan:
    lodsb
    test al, al
    jnz .scan
    ; Both the path and the suffix include the terminating NUL.
    lea rdi, [rdx+source_suffix_size]
    cmp rsi, rdi
    jb usage
    sub rsi, source_suffix_size
    lea rdi, [source_suffix]
    mov ecx, source_suffix_size
    repe cmpsb
    jne usage
    ret

; The host has loaded at most INPUT_LIMIT+1 bytes, EAX holds the length.
compile:
    cmp eax, INPUT_LIMIT
    ja too_large
    lea rsi, [source]
    lea rdx, [rsi+rax]
    mov [source_end], rdx
    call validate_text
    mov eax, [rsi]
    and eax, 0xffffff
    cmp eax, 0xbfbbef
    jne .no_bom
    add rsi, 3
.no_bom:
    mov [line_start], rsi
    mov dword [line_number], 1
    call advance
    when "module", .module
    jmp .entry
.module:
    call identifier
    mov rax, [token]
    mov [module_name], rax
    mov eax, [token_size]
    mov [module_size], eax
    call advance
    require ";"
.entry:
%ifdef BRIDGE
    jmp bridge
%else
    require "["
    require "OnUnhandled"
    require "("
    require "Std"
    require "."
    require "ReportUnhandled"
    require ")"
    require "]"
    require "int"
    require "Main"
    require "("
    require ")"
    call start_object
    call block
    test eax, eax
    jnz .returns
    fail "Main must return int on every path"
.returns:
    cmp dword [token_size], 0
    je .valid
    fail "the seed accepts one Main function per file"
.valid:
    cmp byte [want_object], 0
    je success
    call finish_object
    jmp host_publish
%endif

success:
    xor ecx, ecx
    jmp host_exit
usage:
    lea rdi, [message]
%ifdef BRIDGE
    put "usage: stage0 emit compiler.slurb compiler.asm"
%else
    put "usage: slurb check SOURCE.slurb | slurb emit SOURCE.slurb OUTPUT.o|OUTPUT.obj"
%endif
    mov ebx, 2
    jmp report
too_large:
    string "seed source limit is 1 MiB"
    jmp fatal
read_error:
    string "cannot read source file"
    jmp fatal
write_error:
    string "cannot publish output object"
    jmp fatal
fatal:
    lea rdi, [message]
    call append_string
    jmp report_error

diagnostic:
    push rdx
    lea rdi, [message]
    lea rdx, [filename]
    call append_string
    mov al, ':'
    stosb
    mov eax, [token_line]
    call append_uint
    mov al, ':'
    stosb
    mov eax, [token_column]
    call append_uint
    put ": error: "
    pop rdx
    call append_string
report_error:
    mov ebx, 1
report:
    mov al, 10
    stosb
    lea rdx, [message]
    sub rdi, rdx
    jmp host_report

append_string:
    mov al, [rdx]
    test al, al
    jz .end
    stosb
    inc rdx
    jmp append_string
.end:
    ret

%include "decimal.inc"
%include "lexer.inc"
%include "parser.inc"
%ifdef BRIDGE
%include "bridge.inc"
%else
%include "native.inc"
%include "object.inc"
%endif
%ifidn __?OUTPUT_FORMAT?__, win64
    %include "windows.inc"
%else
    %include "linux.inc"
    section .note.GNU-stack noalloc noexec nowrite progbits
%endif
