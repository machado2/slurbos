; Numbers from text. Integers check their range. Floating values round
; correctly: an x87 estimate is refined by comparing the exact decimal value
; with the halfway points beside the candidate, using big integers. Up to
; 800 significant digits are kept; any nonzero digit beyond them is kept as
; a sticky digit, which cannot change the rounding because every halfway
; point has fewer digits. Input rax: the text. A failure raises Format (7)
; or Overflow (1) at the call site in r12d.
global sl_text_parse_long,sl_text_parse_ulong,sl_text_parse_float,sl_text_parse_double

PL_LIMBS equ 72                        ; 4608-bit numbers
PL_DIGITS equ 800
PL_A equ 0
PL_B equ 576
PL_D equ 1152
PL_N equ 1968
PL_E equ 1976
PL_SIGN equ 1984
PL_BITS equ 1992
PL_F equ 2000
PL_KMIN equ 2008
PL_INF equ 2016
PL_TMP equ 2024
PL_M equ 2032
PL_K equ 2040
PL_TOP equ 2048
PL_FRAME equ 2056

sl_text_parse_long:
    mov ecx,[rax]
    lea rsi,[rax+4]
    xor r8d,r8d
    test ecx,ecx
    jz .format
    cmp byte [rsi],'-'
    jne .plus
    mov r8d,1
    jmp .sign
.plus:
    cmp byte [rsi],'+'
    jne .digits
.sign:
    inc rsi
    dec ecx
    jz .format
.digits:
    xor eax,eax
.next:
    movzx edx,byte [rsi]
    sub edx,'0'
    cmp edx,9
    ja .format
    imul rax,rax,10
    jo .overflow
    sub rax,rdx
    jo .overflow
    inc rsi
    dec ecx
    jnz .next
    test r8d,r8d
    jnz .done
    neg rax
    jo .overflow
.done:
    ret
.format:
    mov eax,7
    jmp pl_raise
.overflow:
    mov eax,1
pl_raise:
    mov edx,r12d
    xor r8d,r8d
    pop r9
    jmp raise_with

sl_text_parse_ulong:
    mov ecx,[rax]
    lea rsi,[rax+4]
    test ecx,ecx
    jz .format
    cmp byte [rsi],'+'
    jne .digits
    inc rsi
    dec ecx
    jz .format
.digits:
    xor eax,eax
    mov r9d,10
.next:
    movzx r10d,byte [rsi]
    sub r10d,'0'
    cmp r10d,9
    ja .format
    mul r9
    jc .overflow
    add rax,r10
    jc .overflow
    inc rsi
    dec ecx
    jnz .next
    ret
.format:
    mov eax,7
    jmp pl_raise
.overflow:
    mov eax,1
    jmp pl_raise

sl_text_parse_double:
    mov r10d,52
    mov r11,-1074
    mov r9,0x7ff0000000000000
    jmp pl_real
sl_text_parse_float:
    mov r10d,23
    mov r11,-149
    mov r9d,0x7f800000
pl_real:
    push rbp
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp,PL_FRAME
    mov rbp,rsp
    mov [rbp+PL_F],r10
    mov [rbp+PL_KMIN],r11
    mov [rbp+PL_INF],r9
    mov qword [rbp+PL_TOP],310
    cmp r10d,52
    je .text
    mov qword [rbp+PL_TOP],40
.text:
    mov ecx,[rax]
    lea rsi,[rax+4]
    xor ebx,ebx
    test ecx,ecx
    jz .format
    mov dl,[rsi]
    cmp dl,'-'
    jne .plus
    mov ebx,1
    jmp .signed
.plus:
    cmp dl,'+'
    jne .body
.signed:
    inc rsi
    dec ecx
    jz .format
.body:
    mov [rbp+PL_SIGN],rbx
    cmp ecx,8
    jne .nan
    mov rdx,'Infinity'
    cmp [rsi],rdx
    jne .number
    mov rax,[rbp+PL_INF]
    jmp .result
.nan:
    cmp ecx,3
    jne .number
    cmp word [rsi],'Na'
    jne .number
    cmp byte [rsi+2],'N'
    jne .number
    mov rax,[rbp+PL_INF]
    mov ecx,[rbp+PL_F]
    dec ecx
    mov edx,1
    shl rdx,cl
    or rax,rdx
    jmp .finish
    ; Significant digits without leading zeros, and the decimal exponent.
.number:
    xor r8d,r8d
    xor r9d,r9d
    xor r10d,r10d
    xor r11d,r11d
    xor r13d,r13d
.scan:
    test ecx,ecx
    jz .scanned
    movzx edx,byte [rsi]
    cmp dl,'.'
    jne .digit
    test r11d,r11d
    jnz .format
    mov r11d,1
    jmp .advance
.digit:
    sub edx,'0'
    cmp edx,9
    ja .exponent
    mov r10d,1
    test r8d,r8d
    jnz .keep
    test edx,edx
    jnz .keep
    sub r9,r11
    jmp .advance
.keep:
    cmp r8d,PL_DIGITS
    jae .drop
    mov [rbp+PL_D+r8],dl
    inc r8d
    sub r9,r11
    jmp .advance
.drop:
    or r13d,edx
    test r11d,r11d
    jnz .advance
    inc r9
.advance:
    inc rsi
    dec ecx
    jmp .scan
.exponent:
    cmp edx,'e'-'0'
    je .power
    cmp edx,'E'-'0'
    jne .format
.power:
    test r10d,r10d
    jz .format
    inc rsi
    dec ecx
    jz .format
    xor r14d,r14d
    xor r15d,r15d
    mov dl,[rsi]
    cmp dl,'-'
    jne .eplus
    mov r14d,1
    jmp .esign
.eplus:
    cmp dl,'+'
    jne .edigits
.esign:
    inc rsi
    dec ecx
    jz .format
.edigits:
    movzx edx,byte [rsi]
    sub edx,'0'
    cmp edx,9
    ja .format
    cmp r15d,100000
    jae .esaturated
    imul r15d,r15d,10
    add r15d,edx
.esaturated:
    inc rsi
    dec ecx
    jnz .edigits
    test r14d,r14d
    jz .eadd
    neg r15
.eadd:
    add r9,r15
    jmp .collected
.scanned:
    test r10d,r10d
    jz .format
.collected:
    test r13d,r13d
    jz .sticky
    mov byte [rbp+PL_D+r8],1
    inc r8d
    dec r9
.sticky:
    xor eax,eax
    test r8d,r8d
    jz .result
    mov [rbp+PL_N],r8
    mov [rbp+PL_E],r9
    lea rdx,[r8+r9]
    cmp rdx,[rbp+PL_TOP]
    jg .overflow
    mov rcx,[rbp+PL_TOP]
    add rcx,20
    neg rcx
    cmp rdx,rcx
    jl .result
    ; Estimate from the first 18 digits.
    mov ecx,r8d
    cmp ecx,18
    jbe .few
    mov ecx,18
.few:
    xor eax,eax
    xor edi,edi
.leading:
    cmp edi,ecx
    jae .estimate
    imul rax,rax,10
    movzx edx,byte [rbp+PL_D+rdi]
    add rax,rdx
    inc edi
    jmp .leading
.estimate:
    mov rdx,r9
    add rdx,r8
    sub rdx,rcx
    mov [rbp+PL_TMP],rax
    fild qword [rbp+PL_TMP]
    mov r10,rdx
    test r10,r10
    jns .magnitude
    neg r10
.magnitude:
    fld1
    mov qword [rbp+PL_TMP],10
    fild qword [rbp+PL_TMP]
.square:
    test r10,r10
    jz .powered
    test r10,1
    jz .twice
    fmul st1,st0
.twice:
    fmul st0,st0
    shr r10,1
    jmp .square
.powered:
    fstp st0
    test rdx,rdx
    js .divide
    fmulp st1,st0
    jmp .round
.divide:
    fdivp st1,st0
.round:
    cmp qword [rbp+PL_F],52
    jne .single
    fstp qword [rbp+PL_TMP]
    mov rax,[rbp+PL_TMP]
    jmp .estimated
.single:
    fstp dword [rbp+PL_TMP]
    mov eax,[rbp+PL_TMP]
.estimated:
    cmp rax,[rbp+PL_INF]
    jb .candidate
    mov rax,[rbp+PL_INF]
    dec rax
.candidate:
    mov [rbp+PL_BITS],rax
    mov r15d,64
.refine:
    mov rax,[rbp+PL_BITS]
    mov ecx,[rbp+PL_F]
    mov edx,1
    shl rdx,cl
    lea r10,[rdx-1]
    mov r11,rax
    and r11,r10
    shr rax,cl
    mov r14,[rbp+PL_KMIN]
    test rax,rax
    jz .subnormal
    or r11,rdx
    lea r14,[rax+r14-1]
.subnormal:
    mov [rbp+PL_M],r11
    mov [rbp+PL_K],r14
    lea rax,[r11*2+1]
    lea rdx,[r14-1]
    call pl_against
    test eax,eax
    jg .up
    jz .uptie
    mov r11,[rbp+PL_M]
    test r11,r11
    jz .found
    mov r14,[rbp+PL_K]
    mov ecx,[rbp+PL_F]
    mov edx,1
    shl rdx,cl
    cmp r11,rdx
    jne .even
    cmp r14,[rbp+PL_KMIN]
    je .even
    lea rax,[r11*4-1]
    lea rdx,[r14-2]
    jmp .lower
.even:
    lea rax,[r11*2-1]
    lea rdx,[r14-1]
.lower:
    call pl_against
    test eax,eax
    jg .found
    jz .lowtie
.down:
    dec qword [rbp+PL_BITS]
    jmp .again
.lowtie:
    test qword [rbp+PL_M],1
    jz .found
    jmp .down
.uptie:
    test qword [rbp+PL_M],1
    jz .found
.up:
    inc qword [rbp+PL_BITS]
    mov rax,[rbp+PL_BITS]
    cmp rax,[rbp+PL_INF]
    jae .overflow
.again:
    dec r15d
    jnz .refine
.found:
    mov rax,[rbp+PL_BITS]
.result:
    cmp qword [rbp+PL_SIGN],0
    je .finish
    mov ecx,[rbp+PL_F]
    add ecx,11
    cmp ecx,63
    je .sign64
    mov ecx,31
.sign64:
    mov edx,1
    shl rdx,cl
    or rax,rdx
.finish:
    lea rsp,[rbp+PL_FRAME]
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    pop rbp
    ret
.format:
    mov eax,7
    jmp .fail
.overflow:
    mov eax,1
.fail:
    lea rsp,[rbp+PL_FRAME]
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    pop rbp
    jmp pl_raise

; The sign of D * 10^E - rax * 2^rdx: eax -1, 0 or 1.
pl_against:
    push rdx
    push rax
    lea rdi,[rbp+PL_A]
    call pl_zero
    xor ebx,ebx
.load:
    cmp rbx,[rbp+PL_N]
    jae .loaded
    movzx r9d,byte [rbp+PL_D+rbx]
    mov r8d,10
    call pl_muladd
    inc rbx
    jmp .load
.loaded:
    lea rdi,[rbp+PL_B]
    call pl_zero
    pop rax
    mov [rdi],rax
    mov rbx,[rbp+PL_E]
    lea rdi,[rbp+PL_A]
    test rbx,rbx
    jns .ten
    neg rbx
    lea rdi,[rbp+PL_B]
.ten:
    test rbx,rbx
    jz .two
    mov r8d,10
    xor r9d,r9d
    call pl_muladd
    dec rbx
    jmp .ten
.two:
    pop rcx
    lea rdi,[rbp+PL_B]
    test rcx,rcx
    jns .shift
    neg rcx
    lea rdi,[rbp+PL_A]
.shift:
    call pl_shift
    lea rsi,[rbp+PL_A]
    lea rdi,[rbp+PL_B]
    mov ecx,PL_LIMBS-1
.compare:
    mov rax,[rsi+rcx*8]
    cmp rax,[rdi+rcx*8]
    ja .above
    jb .below
    dec ecx
    jns .compare
    xor eax,eax
    ret
.above:
    mov eax,1
    ret
.below:
    mov eax,-1
    ret

; rdi = 0, keeping rdi.
pl_zero:
    push rdi
    mov ecx,PL_LIMBS
    xor eax,eax
    rep stosq
    pop rdi
    ret

; rdi = rdi * r8 + r9.
pl_muladd:
    xor r10d,r10d
.limb:
    mov rax,[rdi+r10*8]
    mul r8
    add rax,r9
    adc rdx,0
    mov [rdi+r10*8],rax
    mov r9,rdx
    inc r10d
    cmp r10d,PL_LIMBS
    jb .limb
    ret

; rdi <<= rcx.
pl_shift:
    mov r8,rcx
    shr r8,6
    and ecx,63
    mov r10,PL_LIMBS-1
.limb:
    xor eax,eax
    mov r9,r10
    sub r9,r8
    js .store
    mov rax,[rdi+r9*8]
    xor edx,edx
    dec r9
    js .first
    mov rdx,[rdi+r9*8]
.first:
    shld rax,rdx,cl
.store:
    mov [rdi+r10*8],rax
    dec r10
    jns .limb
    ret
