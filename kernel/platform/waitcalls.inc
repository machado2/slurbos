; The timeout is always in edx. A zero timeout polls once.
%ifdef HOST_WAIT
    %define USE_Sleep
    %define USE_SendFor
    %define USE_ReceiveFor
%endif
%macro wait_call 1
    mov eax,%1
    %ifdef HOST_WAIT
        jmp host_call
    %else
        int 0x80
        ret
    %endif
%endmacro
%ifdef USE_Sleep
sl_User.Sleep:
    mov edx,[rsp+8]
    wait_call 29
%endif
%ifdef USE_SendFor
sl_User.SendFor:
    mov ebx,[rsp+40]
    mov esi,[rsp+24]
    mov edx,[rsp+8]
    mov rdi,BUFFER
    wait_call 30
%endif
%ifdef USE_ReceiveFor
sl_User.ReceiveFor:
    mov ebx,[rsp+24]
    mov esi,64
    mov edx,[rsp+8]
    mov rdi,BUFFER
    wait_call 31
%endif
