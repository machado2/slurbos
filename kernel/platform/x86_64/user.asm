; Flat position-independent application, assembled separately from the kernel.
bits 64
default rel
section .text
%ifdef SERVICE
    call sl_Digest.Compute
%else
    call sl_Hello.Main
%endif
    mov edi,eax
    xor eax,eax
    int 0x80
    ud2

sl_Console.Print:
    mov rdi,[rsp+8]
    mov ebx,1
    mov eax,1
    int 0x80
    ret
sl_Platform.Abort:
    ud2
%ifdef SERVICE
sl_Channel.Get:
    mov eax,[rsp+8]
    cmp eax,516
    jae sl_Platform.Abort
    mov rdx,0x0000008000002000
    movzx eax,byte [rdx+rax]
    ret
sl_Channel.Terminate:
    ud2
%include "digest.asm"
%else
%include "hello.asm"
%endif
