; The same flat, position-independent compiler runs in ring 3 and as
; a trusted built-in twin in the hosted shell. The first 5 bytes jump
; to the guest entry. The host supplies its simulated workspace in r12.
bits 64
default rel
%define CONTROL 0x4000000
%define INPUT (CONTROL + 4096)
%define OUTPUT (INPUT + 0x100000)
%define LIMIT 0x400000
%define TOP (CONTROL + 0x600000)
section .text
    jmp guest
    times 5-($-$$) db 0x90             ; host entry stays at byte 5
host:
    mov [r12+CONTROL+16],rsp
    mov [r12+CONTROL+24],rbp
    lea rsp,[r12+TOP]
    call sl_Compiler.Main
finish:
    mov rsp,[r12+CONTROL+16]
    mov rbp,[r12+CONTROL+24]
    ret
guest:
    mov r12,0x0000008000040000
    call host
    mov edi,eax
    xor eax,eax
    int 0x80
    ud2

sl_Platform.Load:
    mov eax,[rsp+8]
    cmp eax,CONTROL/4
    jae sl_Platform.Abort
    mov eax,[r12+rax*4]
    ret
sl_Platform.Store:
    mov ecx,[rsp+24]
    cmp ecx,CONTROL/4
    jae sl_Platform.Abort
    mov eax,[rsp+8]
    mov [r12+rcx*4],eax
    ret
sl_Platform.Read:
    mov ecx,[r12+CONTROL+4]
    mov eax,-1
    cmp ecx,[r12+CONTROL]
    jae .end
    movzx eax,byte [r12+INPUT+rcx]
    inc dword [r12+CONTROL+4]
.end:
    ret
sl_Platform.Write:
    mov ecx,[r12+CONTROL+8]
    cmp ecx,LIMIT
    jae sl_Platform.Abort
    mov eax,[rsp+8]
    mov [r12+OUTPUT+rcx],al
    inc dword [r12+CONTROL+8]
    xor eax,eax
    ret
sl_Platform.Length:
    mov rax,[rsp+8]
    mov eax,[rax]
    ret
sl_Platform.Byte:
    mov rdx,[rsp+24]
    mov eax,[rsp+8]
    cmp eax,[rdx]
    jae .invalid
    movzx eax,byte [rdx+rax+4]
    ret
.invalid:
    mov eax,-1
    ret
sl_Platform.Error:
    lea rdi,[r12+OUTPUT]
    mov eax,[rsp+24]
    call append_uint
    mov al,58
    stosb
    mov eax,[rsp+8]
    call append_uint
    mov ax,0x203a
    stosw
    mov rsi,[rsp+40]
    lodsd
    cmp eax,256
    ja sl_Platform.Abort
    mov ecx,eax
    rep movsb
    mov al,10
    stosb
    lea rdx,[r12+OUTPUT]
    sub rdi,rdx
    mov [r12+CONTROL+8],edi
    mov eax,1
    jmp finish
sl_Platform.Abort:
    mov dword [r12+CONTROL+8],0
    mov eax,2
    jmp finish
%include "decimal.inc"
%ifdef TOOLKIT
; The native linker copies this audited startup object verbatim, then
; patches the entry jump. Each import has a signature and a relative
; offset. The last two dwords locate that table and the entry fixup.
sl_Compiler.Main:
    db 0xe9
entry_rel: dd 0
imports:
    db "Platform.Load,1",0
    dd sl_Platform.Load-$$
    db "Platform.Store,11",0
    dd sl_Platform.Store-$$
    db "Platform.Read,0",0
    dd sl_Platform.Read-$$
    db "Platform.Write,1",0
    dd sl_Platform.Write-$$
    db "Platform.Length,3",0
    dd sl_Platform.Length-$$
    db "Platform.Byte,31",0
    dd sl_Platform.Byte-$$
    db "Platform.Error,311",0
    dd sl_Platform.Error-$$
    db 0
    dd imports-$$, entry_rel-$$
%else
%include "stage3.asm"
%endif
