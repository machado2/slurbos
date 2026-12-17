; Wait(ticks) returns an input event, a channel handle ready to receive,
; or 0 when the ticks have passed. A negative count waits for ever.
; Screen() claims the screen and returns its size as width * 65536 + height,
; or -1. Present(x, y, width, height, buffer) shows a rectangle of 0x00RRGGBB
; pixels whose rows are width * 4 bytes apart. The position travels in ebx
; and the size in esi, 16 bits each, so each value must be 0..65535.
%macro screen_trap 1
    mov eax,%1
%ifdef HOST_SCREEN
    jmp host_call
%else
    int 0x80
    ret
%endif
%endmacro
%ifdef USE_Screen
sl_User.Screen:
    screen_trap 48
%endif
%ifdef USE_Wait
sl_User.Wait:
    mov edx,[rsp+8]
    screen_trap 50
%endif
; PresentRows adds a byte stride in edx. The original entry still means
; that rows are tightly packed. Both reject truncated arguments here.
%macro present_call 3
%ifdef USE_%1
sl_User.%1:
    mov eax,[rsp+72+%3]
    mov ebx,[rsp+56+%3]
    mov ecx,[rsp+40+%3]
    mov esi,[rsp+24+%3]
    mov edx,eax
    or edx,ebx
    or edx,ecx
    or edx,esi
    test edx,0xffff0000
    jnz .refused
    shl ebx,16
    or ebx,eax
    shl esi,16
    or esi,ecx
    mov edi,[rsp+8+%3]
%if %3
    mov edx,[rsp+8]
%endif
%ifndef HOST_SCREEN
    mov rax,USER_BASE
    add rdi,rax
%endif
    screen_trap %2
.refused:
    mov eax,-1
    ret
%endif
%endmacro
present_call Present,49,0
present_call PresentRows,55,16
