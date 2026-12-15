; Both compiler adapters collect related locations until the fatal error.
; The caller supplies a dword length followed by 1024 bytes at NOTE_AREA,
; and at least 1280 bytes at the primary diagnostic destination. The three
; stack16 arguments are the reason, line and column, in source order.
%macro format_diagnostic 0
    mov eax,[rsp+24]
    call append_uint
    mov al,':'
    stosb
    mov eax,[rsp+8]
    call append_uint
    mov ax,': '
    stosw
    mov rsi,[rsp+40]
    lodsd
    cmp eax,200
    ja sl_Platform.Abort
    mov ecx,eax
    rep movsb
    mov al,10
    stosb
%endmacro

%macro save_note 0
    mov eax,[NOTE_AREA]
    cmp eax,1024-256
    ja %%full
    lea rdi,[NOTE_AREA+4]
    add rdi,rax
    format_diagnostic
    lea rdx,[NOTE_AREA+4]
    sub rdi,rdx
    mov [NOTE_AREA],edi
%%full:
    xor eax,eax
    ret
%endmacro

%macro primary_and_notes 0
    format_diagnostic
    mov ecx,[NOTE_AREA]
    cmp ecx,1024
    ja sl_Platform.Abort
    lea rsi,[NOTE_AREA+4]
    rep movsb
%endmacro
