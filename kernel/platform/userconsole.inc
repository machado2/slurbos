; Console calls always use the right granted on handle 1. Literal
; inspection uses only the calling process's own address space.
%ifdef HOST_WAIT
    %define USE_ReadKey
    %define USE_PutChar
    %define USE_TextByte
    %define USE_TextLength
    %define USE_Exchange
%endif
; Pause the authenticated console controller at a request boundary.
; The supervisor returns a status after servicing the message page.
%ifdef USE_Exchange
sl_User.Exchange:
    mov ebx,1
    wait_call 47
%endif
%ifdef USE_ReadKey
sl_User.ReadKey:
    mov ebx,1
    wait_call 32
%endif
%ifdef USE_PutChar
sl_User.PutChar:
    mov ebx,1
    mov esi,[rsp+8]
    wait_call 33
%endif
%ifdef USE_TextLength
sl_User.TextLength:
    mov rax,[rsp+8]
    mov eax,[rax]
    ret
%endif
%ifdef USE_TextByte
sl_User.TextByte:
    mov rdx,[rsp+24]
    mov eax,[rsp+8]
    cmp eax,[rdx]
    jae .invalid
    movzx eax,byte [rdx+rax+4]
    ret
.invalid:
    mov eax,-1
    ret
%endif
