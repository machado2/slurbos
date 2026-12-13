; Text of floating values. The digits are the shortest decimal that reads
; back as the same value, found with exact big-integer arithmetic (Steele
; and White, as refined by Burger and Dybvig). Integers up to 21 digits
; print without an exponent, as do values from 1e-6; others use e notation.
; Infinity, -Infinity and NaN are spelled out and negative zero keeps its sign.
global sl_double_text,sl_float_text

FL_LIMBS equ 20                        ; 1280-bit numbers
FL_R equ 0
FL_S equ 160
FL_PLUS equ 320
FL_MINUS equ 480
FL_T equ 640
FL_DIGITS equ 800
FL_OUT equ 840
FL_FRAME equ 896

; Input rax: the binary64 bits.
sl_double_text:
    call fl_enter
    mov rbx,rax
    shr rbx,63
    mov rcx,rax
    shr rcx,52
    and ecx,0x7FF
    mov rdx,0x000FFFFFFFFFFFFF
    and rdx,rax
    cmp ecx,0x7FF
    je fl_special
    xor r14d,r14d
    test ecx,ecx
    jz .subnormal
    test rdx,rdx
    jnz .normal
    cmp ecx,1
    jbe .normal
    mov r14d,1                         ; the gap below is half the gap above
.normal:
    bts rdx,52
    sub ecx,1075
    movsxd r13,ecx
    jmp .go
.subnormal:
    mov r13,-1074
.go:
    mov r12,rdx
    jmp fl_digits

; Input eax: the binary32 bits.
sl_float_text:
    call fl_enter
    mov ebx,eax
    shr ebx,31
    mov ecx,eax
    shr ecx,23
    and ecx,0xFF
    mov edx,eax
    and edx,0x7FFFFF
    cmp ecx,0xFF
    je fl_special
    xor r14d,r14d
    test ecx,ecx
    jz .subnormal
    test edx,edx
    jnz .normal
    cmp ecx,1
    jbe .normal
    mov r14d,1
.normal:
    bts edx,23
    sub ecx,150
    movsxd r13,ecx
    jmp .go
.subnormal:
    mov r13,-149
.go:
    mov r12,rdx
    jmp fl_digits

; rdx fraction, rbx sign.
fl_special:
    lea rsi,[rel fl_nan]
    mov ecx,3
    test rdx,rdx
    jnz fl_text
    lea rsi,[rel fl_infinity]
    mov ecx,8
    test rbx,rbx
    jz fl_text
    lea rsi,[rel fl_negative_infinity]
    mov ecx,9
    jmp fl_text

; r12 significand, r13 binary exponent, r14 lower gap flag, rbx sign.
fl_digits:
    test r12,r12
    jnz .nonzero
    lea rsi,[rel fl_negative_zero+1]
    mov ecx,1
    test rbx,rbx
    jz fl_text
    dec rsi
    inc ecx
    jmp fl_text
.nonzero:
    ; Boundaries may be included when the significand is even.
    mov r15d,r12d
    not r15d
    and r15d,1
    test r13,r13
    js .negative
    lea rcx,[r13+r14+1]                ; R = f * 2^(e+1+lower)
    lea rdi,[rbp+FL_R]
    mov rax,r12
    call fl_shift
    lea rcx,[r14+1]                    ; S = 2^(1+lower)
    lea rdi,[rbp+FL_S]
    call fl_power
    lea rcx,[r13+r14]                  ; M+ = 2^(e+lower)
    lea rdi,[rbp+FL_PLUS]
    call fl_power
    mov rcx,r13                        ; M- = 2^e
    lea rdi,[rbp+FL_MINUS]
    call fl_power
    jmp .scale
.negative:
    lea rcx,[r14+1]                    ; R = f * 2^(1+lower)
    lea rdi,[rbp+FL_R]
    mov rax,r12
    call fl_shift
    mov rcx,1                          ; S = 2^(1-e+lower)
    sub rcx,r13
    add rcx,r14
    lea rdi,[rbp+FL_S]
    call fl_power
    mov rcx,r14                        ; M+ = 2^lower
    lea rdi,[rbp+FL_PLUS]
    call fl_power
    xor ecx,ecx                        ; M- = 1
    lea rdi,[rbp+FL_MINUS]
    call fl_power
.scale:
    xor r12d,r12d                      ; decimal exponent k
.up:
    ; While R + M+ reaches S, scale S up.
    call fl_high
    test eax,eax
    jz .down
    lea rdi,[rbp+FL_S]
    call fl_times10
    inc r12
    jmp .up
.down:
    ; While 10 (R + M+) stays below S, scale the others up.
    lea rdi,[rbp+FL_T]
    lea rsi,[rbp+FL_R]
    lea rdx,[rbp+FL_PLUS]
    call fl_add
    lea rdi,[rbp+FL_T]
    call fl_times10
    lea rsi,[rbp+FL_T]
    lea rdi,[rbp+FL_S]
    call fl_reach
    test eax,eax
    jnz .generate
    call fl_scale_rest
    dec r12
    jmp .down
.generate:
    xor r13d,r13d                      ; digit count
.digit:
    call fl_scale_rest
    xor r14d,r14d
.divide:
    lea rsi,[rbp+FL_R]
    lea rdi,[rbp+FL_S]
    call fl_compare
    test eax,eax
    js .quotient
    lea rdi,[rbp+FL_R]
    lea rsi,[rbp+FL_S]
    call fl_subtract
    inc r14d
    jmp .divide
.quotient:
    lea rsi,[rbp+FL_MINUS]             ; low: R within M- of zero
    lea rdi,[rbp+FL_R]
    call fl_reach
    push rax
    call fl_high                       ; high: R within M+ of S
    pop rcx
    mov edx,ecx
    or edx,eax
    jnz .last
    lea edx,[r14d+'0']
    mov [rbp+FL_DIGITS+r13],dl
    inc r13
    cmp r13,24
    jb .digit
    jmp .format
.last:
    test ecx,ecx
    jz .up_digit
    test eax,eax
    jz .emit
    ; Both ends are in range: take the nearer, 2R against S, and the even
    ; digit when both are equally near.
    lea rdi,[rbp+FL_T]
    lea rsi,[rbp+FL_R]
    lea rdx,[rbp+FL_R]
    call fl_add
    lea rsi,[rbp+FL_T]
    lea rdi,[rbp+FL_S]
    call fl_compare
    test eax,eax
    js .emit
    jnz .up_digit
    test r14d,1
    jz .emit
.up_digit:
    inc r14d
.emit:
    lea edx,[r14d+'0']
    mov [rbp+FL_DIGITS+r13],dl
    inc r13
.format:
    ; Digits d1..dn in FL_DIGITS, r13 = n, value 0.d1..dn * 10^r12.
    lea rdi,[rbp+FL_OUT]
    test rbx,rbx
    jz .positive
    mov byte [rdi],'-'
    inc rdi
.positive:
    cmp r12,0
    jle .small
    cmp r12,21
    jg .exponent
    xor ecx,ecx
.whole:
    cmp rcx,r12
    jge .point
    mov al,'0'
    cmp rcx,r13
    jge .pad
    mov al,[rbp+FL_DIGITS+rcx]
.pad:
    mov [rdi],al
    inc rdi
    inc rcx
    jmp .whole
.point:
    cmp rcx,r13
    jge .done
    mov byte [rdi],'.'
    inc rdi
.fraction:
    cmp rcx,r13
    jge .done
    mov al,[rbp+FL_DIGITS+rcx]
    mov [rdi],al
    inc rdi
    inc rcx
    jmp .fraction
.small:
    cmp r12,-6
    jle .exponent
    mov word [rdi],'0.'
    add rdi,2
    mov rcx,r12
.zeros:
    test rcx,rcx
    jz .rest
    mov byte [rdi],'0'
    inc rdi
    inc rcx
    jmp .zeros
.rest:
    xor ecx,ecx
    jmp .fraction
.exponent:
    mov al,[rbp+FL_DIGITS]
    mov [rdi],al
    inc rdi
    cmp r13,1
    je .mark
    mov byte [rdi],'.'
    inc rdi
    mov ecx,1
.tail:
    cmp rcx,r13
    jge .mark
    mov al,[rbp+FL_DIGITS+rcx]
    mov [rdi],al
    inc rdi
    inc rcx
    jmp .tail
.mark:
    mov byte [rdi],'e'
    mov byte [rdi+1],'+'
    lea rax,[r12-1]
    test rax,rax
    jns .magnitude
    mov byte [rdi+1],'-'
    neg rax
.magnitude:
    add rdi,2
    ; At most three exponent digits.
    xor edx,edx
    mov ecx,100
    div ecx
    test eax,eax
    jz .tens
    add al,'0'
    mov [rdi],al
    inc rdi
    mov eax,edx
    xor edx,edx
    mov ecx,10
    div ecx
    jmp .two
.tens:
    mov eax,edx
    xor edx,edx
    mov ecx,10
    div ecx
    test eax,eax
    jz .one
.two:
    add al,'0'
    mov [rdi],al
    inc rdi
.one:
    add dl,'0'
    mov [rdi],dl
    inc rdi
.done:
    lea rsi,[rbp+FL_OUT]
    mov rcx,rdi
    sub rcx,rsi
fl_text:
    call new_text
    add rsp,FL_FRAME
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    pop rbp
    ret

; Save the registers generated code keeps (rbx, r12-r15 and rbp) and open
; the frame.
fl_enter:
    pop r8
    push rbp
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp,FL_FRAME
    mov rbp,rsp
    jmp r8

; R, M+ and M- times ten.
fl_scale_rest:
    lea rdi,[rbp+FL_R]
    call fl_times10
    lea rdi,[rbp+FL_PLUS]
    call fl_times10
    lea rdi,[rbp+FL_MINUS]
    jmp fl_times10

; Whether R + M+ reaches S. Uses T.
fl_high:
    lea rdi,[rbp+FL_T]
    lea rsi,[rbp+FL_R]
    lea rdx,[rbp+FL_PLUS]
    call fl_add
    lea rsi,[rbp+FL_T]
    lea rdi,[rbp+FL_S]
; Whether rsi reaches rdi: at least it for an even significand (r15d 1),
; else above it. Result eax 0 or 1.
fl_reach:
    call fl_compare
    test eax,eax
    jg .yes
    js .no
    mov eax,r15d
    ret
.yes:
    mov eax,1
    ret
.no:
    xor eax,eax
    ret

; Compare rsi with rdi: eax -1, 0 or 1.
fl_compare:
    mov ecx,FL_LIMBS-1
.next:
    mov rax,[rsi+rcx*8]
    cmp rax,[rdi+rcx*8]
    ja .above
    jb .below
    dec ecx
    jns .next
    xor eax,eax
    ret
.above:
    mov eax,1
    ret
.below:
    mov eax,-1
    ret

; rdi = rsi + rdx.
fl_add:
    mov r9,rdx
    xor ecx,ecx
    mov r10d,FL_LIMBS
    clc
.next:
    mov rax,[rsi+rcx*8]
    adc rax,[r9+rcx*8]
    mov [rdi+rcx*8],rax
    lea rcx,[rcx+1]
    dec r10d
    jnz .next
    ret

; rdi -= rsi.
fl_subtract:
    xor ecx,ecx
    mov r10d,FL_LIMBS
    clc
.next:
    mov rax,[rsi+rcx*8]
    sbb [rdi+rcx*8],rax
    lea rcx,[rcx+1]
    dec r10d
    jnz .next
    ret

; rdi *= 10.
fl_times10:
    xor r8d,r8d
    xor ecx,ecx
    mov r9d,10
.next:
    mov rax,[rdi+rcx*8]
    mul r9
    add rax,r8
    adc rdx,0
    mov [rdi+rcx*8],rax
    mov r8,rdx
    inc ecx
    cmp ecx,FL_LIMBS
    jb .next
    ret

; rdi = 2^rcx.
fl_power:
    mov eax,1
; rdi = rax * 2^rcx.
fl_shift:
    mov r8,rax
    mov r9,rcx
    push rdi
    xor eax,eax
    mov ecx,FL_LIMBS
    rep stosq
    pop rdi
    mov rcx,r9
    mov r10,rcx
    shr r10,6
    and ecx,63
    mov rax,r8
    xor edx,edx
    shld rdx,rax,cl
    shl rax,cl
    mov [rdi+r10*8],rax
    mov [rdi+r10*8+8],rdx
    ret

section .rodata
fl_nan: db "NaN"
fl_infinity: db "Infinity"
fl_negative_infinity: db "-Infinity"
fl_negative_zero: db "-0"
section .text
