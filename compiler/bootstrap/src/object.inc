; The data section templates contain only object headers and static tables.
; Offsets into the variable code and metadata are patched after parsing.
section .text
metadata:
    mov [metadata_start], rdi
    mov eax, 'SLMD'
    stosd
    mov eax, 1
    stosd
    xor eax, eax
    stosq
    cmp byte [target_elf], 0
    jne .linux
    put '{"target":"windows-x86_64","abi":"slurb-seed-win64-1","lowered":"win64",'
    jmp .common
.linux:
    put '{"target":"linux-x86_64","abi":"slurb-seed-sysv64-1","lowered":"sysv64",'
.common:
    put '"package":"standalone","module":"'
    mov rsi, [module_name]
    mov ecx, [module_size]
    rep movsb
    put '","types":[{"name":"int","size":4,"align":4},{"name":"bool","size":1,"align":1}],'
    put '"functions":[{"name":"Main","native":"slurb_seed_Main","visibility":"module",'
    put '"parameters":[],"result":"int","lowered":"int32(result*,SeedError*)",'
    put '"suspends":false,"requiresExecutor":false,"returnOrigins":[],'
    put '"onUnhandled":"Std.ReportUnhandled","locals":['
    xor ebx, ebx
.local:
    cmp ebx, [local_count]
    jae .done
    test ebx, ebx
    jz .first
    mov al, ','
    stosb
.first:
    put '{"name":"'
    mov rsi, [slot(local_names,rbx*8)]
    mov ecx, [slot(local_sizes,rbx*4)]
    rep movsb
    put '","type":"'
    cmp byte [slot(local_types,rbx)], 0
    jne .bool
    put 'int'
    jmp .mutable
.bool:
    put 'bool'
.mutable:
    put '","mutable":'
    cmp byte [slot(writable,rbx)], 0
    je .immutable
    put 'true'
    jmp .location
.immutable:
    put 'false'
.location:
    put ',"scopeLocation":['
    mov eax, [slot(local_lines,rbx*4)]
    call append_uint
    mov al, ','
    stosb
    mov eax, [slot(local_columns,rbx*4)]
    call append_uint
    put '],"stackOffset":'
    lea eax, [rbx*4]
    call append_uint
    put ',"stackSlotBytes":4}'
    inc ebx
    jmp .local
.done:
    put ']}],"data":[],"conformances":[],"imports":[]}'
    mov rdx, [metadata_start]
    mov rax, rdi
    sub rax, rdx
    sub eax, 16
    mov [rdx+8], rax
    add rdi, 7
    and rdi, -8
    ret

%define off(x) (x - template)
%define field(x) rbx + off(x)

section .rdata
%define template coff
coff:
    dw 0x8664, 4
    dd 0, off(symbols), 2, 0
    db '.text',0,0,0
    dd 0,0
text_length: dd 0,coff_size,0,0,0,0x60500020
    db '.xdata',0,0
    dd 0,0,8,off(unwind),0,0,0,0x40300040
    db '.pdata',0,0
    dd 0,0,12,off(pdata),off(relocs),0,3,0x40300040
    db '.slmeta',0
    dd 0,0
meta_length: dd 0,0,0,0,0,0x40400040
unwind:
    db 1,7,1,0,7,0
    dw 0
pdata:
    dd 0,0,0
relocs:
    dd 0,0
    dw 3
    dd 4,0
    dw 3
    dd 8,1
    dw 3
symbols:
    dd 0,4,0
    dw 1,0x20
    db 2,0
    db '.xdata',0,0
    dd 0
    dw 2,0
    db 3,0
coff_strings:
    dd coff_strings_end - coff_strings
    db 'slurb_seed_Main',0
coff_strings_end:
    times (-($-coff)) & 15 db 0
coff_size equ $-coff

section .text
write_coff:
    push rdi
    lea rdi, [object]
    mov rbx, rdi
    lea rsi, [coff]
    mov ecx, coff_size
    rep movsb
    pop rdi
    mov eax, [code_size]
    mov [field(text_length)], eax
    mov [field(pdata)+4], eax
    mov rdx, [metadata_start]
    mov rax, rdi
    sub rax, rdx
    mov [field(meta_length)], eax
    sub rdx, rbx
    mov [field(meta_length)+4], edx
    mov eax, [frame_size]
    cmp eax, 128
    ja .large
    sub eax, 8
    shl eax, 1
    or al, 2
    mov [field(unwind)+5], al
    ret
.large:
    mov byte [field(unwind)+2], 2
    mov byte [field(unwind)+5], 1
    shr eax, 3
    mov [field(unwind)+6], ax
    ret
%undef template

; ELF64 ET_REL with one global function, an FDE and its PC-relative relocation.
section .rdata
%define template elf
%macro section_header 7
    dd %1 - strings, %2
    dq %3, 0, off(%4), %5
    dd %6, %7
%endmacro

elf:
    db 0x7f,'ELF',2,1,1,0
    dq 0
    dw 1,62
    dd 1
    dq 0,0,off(shdrs)
    dd 0
    dw 64,0,0,64,8,4
shdrs:
    times 64 db 0
elf_text:
    section_header str_text,1,6,elf_code,0,0,0
    dq 16,0
elf_meta:
    section_header str_meta,1,2,elf,0,0,0
    dq 8,0
    section_header str_sym,2,0,elf_symbols,48,4,1
    dq 8,24
    section_header str_strings,3,0,strings,strings_end-strings,0,0
    dq 1,0
    section_header str_stack,1,0,elf_code,0,0,0
    dq 1,0
    section_header str_frame,1,2,cie,frame_end-cie,0,0
    dq 8,0
    section_header str_rela,4,0x40,rela,24,3,6
    dq 8,24
elf_symbols:
    times 24 db 0
    dd str_entry-strings
    db 0x12,0
    dw 1
    dq 0,0
rela:
    dq fde_start-cie, (1<<32)|2, 0
cie:
    dd fde-cie-4,0
    db 1,'zR',0,1,0x78,16,1,0x1b
    db 0x0c,7,8,0x90,1
    times (-($-cie)) & 7 db 0
fde:
    dd frame_end-fde-4,$-cie+4
fde_start:
    dd 0,0
    db 0,0x47,0x0e                           ; after sub rsp: def_cfa_offset
cfa:
    db 0,0,0x04                              ; two-byte ULEB128, advance_loc4
to_ret:
    dd 0
    db 0x0e,8
    times (-($-cie)) & 7 db 0
frame_end:
strings:
    db 0
str_text: db '.text',0
str_meta: db '.slmeta',0
str_sym: db '.symtab',0
str_strings: db '.strtab',0
str_stack: db '.note.GNU-stack',0
str_frame: db '.eh_frame',0
str_rela: db '.rela.eh_frame',0
str_entry: db 'slurb_seed_Main',0
strings_end:
    times (-($-elf)) & 15 db 0
elf_code:
elf_size equ $-elf

section .text
write_elf:
    push rdi
    lea rdi, [object]
    mov rbx, rdi
    lea rsi, [elf]
    mov ecx, elf_size
    rep movsb
    pop rdi
    mov eax, [code_size]
    mov [field(elf_text)+32], rax
    mov [field(elf_symbols)+40], rax
    mov [field(fde_start)+4], eax
    sub eax, 8
    mov [field(to_ret)], eax
    mov eax, [frame_size]
    add eax, 8
    mov edx, eax
    or al, 0x80
    mov [field(cfa)], al
    shr edx, 7
    mov [field(cfa)+1], dl
    mov rdx, [metadata_start]
    mov rax, rdi
    sub rax, rdx
    mov [field(elf_meta)+32], rax
    sub rdx, rbx
    mov [field(elf_meta)+24], rdx
    ret
%undef template
