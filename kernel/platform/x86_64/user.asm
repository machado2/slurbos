; Flat position-independent application, assembled separately from the
; kernel. ENTRY names the program's entry and SOURCE its compiled module.
; USE_Name includes the stub of each call the module makes, so an image
; carries only what it uses.
; A process sees its image read-only at the bottom of its address space,
; a page holding its message buffer, a stack that ends at STACK and a heap
; that begins there.
bits 64
default rel
%define USER_BASE 0x0000008000000000
%define BUFFER (USER_BASE + 0x20000)
%define SPACE 0x8000000
section .text
    call ENTRY
    mov edi,eax
    xor eax,eax
    int 0x80
    ud2

; System calls: eax number, ebx handle, rdi address, esi length, edx.
%ifdef USE_Print
sl_Console.Print:
    mov rdi,[rsp+8]
    mov ebx,1
    mov eax,1
    int 0x80
    ret
%endif
%ifdef USE_Send
sl_User.Send:                           ; Send(handle, length)
    mov ebx,[rsp+24]
    mov esi,[rsp+8]
    mov rdi,BUFFER
    mov eax,2
    int 0x80
    ret
%endif
%ifdef USE_Receive
sl_User.Receive:                        ; Receive(handle)
    mov ebx,[rsp+8]
    mov esi,64
    mov rdi,BUFFER
    mov eax,3
    int 0x80
    ret
%endif
%ifdef USE_Yield
sl_User.Yield:
    mov eax,4
    int 0x80
    ret
%endif
%ifdef USE_Ticks
sl_User.Ticks:
    mov eax,5
    int 0x80
    ret
%endif
%ifdef USE_ReadFile
sl_User.ReadFile:                       ; ReadFile(handle)
    mov ebx,[rsp+8]
    mov esi,127
    mov rdi,BUFFER
    mov eax,6
    int 0x80
    ret
%endif
%ifdef USE_Grow
sl_User.Grow:                           ; Grow(pages)
    mov esi,[rsp+8]
    mov eax,7
    int 0x80
    ret
%endif
%ifdef USE_Channel
sl_User.Channel:
    mov eax,8
    int 0x80
    ret
%endif
%ifdef USE_Share
sl_User.Share:                          ; Share(handle, rights)
    mov ebx,[rsp+24]
    mov esi,[rsp+8]
    mov eax,9
    int 0x80
    ret
%endif
%ifdef USE_Close
sl_User.Close:                          ; Close(handle)
    mov ebx,[rsp+8]
    mov eax,10
    int 0x80
    ret
%endif
%ifdef USE_Pass
sl_User.Pass:                           ; Pass(handle, length, moved handle)
    mov ebx,[rsp+40]
    mov esi,[rsp+24]
    mov edx,[rsp+8]
    mov rdi,BUFFER
    mov eax,11
    int 0x80
    ret
%endif
sl_Platform.Abort:
sl_Channel.Terminate:
    ud2
%ifdef USE_Get
sl_Channel.Get:
sl_User.Get:                            ; Get(index)
    mov eax,[rsp+8]
    cmp eax,516
    jae sl_Platform.Abort
    mov rdx,BUFFER
    movzx eax,byte [rdx+rax]
    ret
%endif
%ifdef USE_Set
sl_User.Set:                            ; Set(index, value)
    mov eax,[rsp+24]
    cmp eax,516
    jae sl_Platform.Abort
    mov rdx,BUFFER
    mov ecx,[rsp+8]
    mov [rdx+rax],cl
    xor eax,eax
    ret
%endif
; The process's own memory by address. An address it does not have ends it.
%ifdef USE_Peek
sl_User.Peek:                           ; Peek(address)
    mov eax,[rsp+8]
    cmp eax,SPACE
    jae sl_Platform.Abort
    mov rdx,USER_BASE
    movzx eax,byte [rdx+rax]
    ret
%endif
%ifdef USE_Poke
sl_User.Poke:                           ; Poke(address, value)
    mov eax,[rsp+24]
    cmp eax,SPACE
    jae sl_Platform.Abort
    mov rdx,USER_BASE
    mov ecx,[rsp+8]
    mov [rdx+rax],cl
    xor eax,eax
    ret
%endif
%include SOURCE
