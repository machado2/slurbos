; The timeout is always in edx. A zero timeout polls once.
%ifdef HOST_WAIT
    %define USE_BeginRead
    %define USE_BeginWrite
    %define USE_BeginTruncate
    %define USE_CopyFile
    %define USE_BeginCopy
    %define USE_PollFile
    %define USE_WaitFile
    %define USE_CancelFile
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
%macro submit_file 2
%ifdef USE_%1
sl_User.%1:
    mov ebx,[rsp+40]
    mov edx,[rsp+24]
    mov esi,[rsp+8]
    mov rdi,BUFFER
    wait_call %2
%endif
%endmacro
submit_file BeginRead,39
submit_file BeginWrite,40
%macro file_pair 2
%ifdef USE_%1
sl_User.%1:
    mov ebx,[rsp+24]
    mov edx,[rsp+8]
    wait_call %2
%endif
%endmacro
file_pair BeginTruncate,41
file_pair CopyFile,45
file_pair BeginCopy,46
%macro file_ticket 2
%ifdef USE_%1
sl_User.%1:
    mov ebx,[rsp+8]
    wait_call %2
%endif
%endmacro
file_ticket PollFile,42
file_ticket WaitFile,43
file_ticket CancelFile,44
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
