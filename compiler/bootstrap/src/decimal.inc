; Append the unsigned value in EAX in decimal to RDI.
append_uint:
    mov ecx, 10
    xor edx, edx
    div ecx
    push rdx
    test eax, eax
    jz .digit
    call append_uint
.digit:
    pop rax
    add al, '0'
    stosb
    ret
