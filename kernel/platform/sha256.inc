; SHA-256, written from the description in FIPS 180-4. The supervisor
; core frames messages and builds HMAC and PBKDF2 on these primitives.
; Only the block function and the repeated rounds of a sign-in code run
; here, so that guessing costs an attacker about as much as it costs us.
; Fixed layout at the start of SEAL_BASE, shared with core/seals.slurb:
; 0 state (eight native words), 32 block, 96 inner pad state, 128 outer
; pad state, 160 accumulated result.
%define SEAL_AREA 0x1600000
CONST
align 16
sha_initial:
    dd 0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19
sha_rounds:
    dd 0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5
    dd 0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174
    dd 0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da
    dd 0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967
    dd 0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85
    dd 0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070
    dd 0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3
    dd 0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2

section .text
; Mix the 64 bytes at rsi into the state at r15. Keeps rsi and r15, clobbers the
; volatile registers, rdi, rbx, rbp and r12 to r14.
sha_mix:
    sub rsp,64*4+8
%assign i 0
%rep 16
    mov eax,[rsi+i*4]
    bswap eax
    mov [rsp+i*4],eax
%assign i i+1
%endrep
%rep 48
    mov eax,[rsp+(i-15)*4]
    mov edx,eax
    mov ecx,eax
    ror eax,7
    ror edx,18
    shr ecx,3
    xor eax,edx
    xor eax,ecx
    mov ebx,[rsp+(i-2)*4]
    mov edx,ebx
    mov ecx,ebx
    ror ebx,17
    ror edx,19
    shr ecx,10
    xor ebx,edx
    xor ebx,ecx
    add eax,ebx
    add eax,[rsp+(i-16)*4]
    add eax,[rsp+(i-7)*4]
    mov [rsp+i*4],eax
%assign i i+1
%endrep
    lea r14,[sha_rounds]
    mov eax,[r15]
    mov ebx,[r15+4]
    mov ecx,[r15+8]
    mov edx,[r15+12]
    mov r8d,[r15+16]
    mov r9d,[r15+20]
    mov r10d,[r15+24]
    mov r11d,[r15+28]
; a to h by name, then the round number.
%macro sha_round 9
    mov ebp,%5
    mov edi,%5
    ror ebp,6
    ror edi,11
    xor ebp,edi
    ror edi,14
    xor ebp,edi
    add %8,ebp
    mov ebp,%6
    xor ebp,%7
    and ebp,%5
    xor ebp,%7
    add %8,ebp
    add %8,[r14+(%9)*4]
    add %8,[rsp+(%9)*4]
    add %4,%8
    mov ebp,%1
    mov edi,%1
    ror ebp,2
    ror edi,13
    xor ebp,edi
    ror edi,9
    xor ebp,edi
    add %8,ebp
    mov edi,%1
    mov r12d,%1
    or edi,%2
    and r12d,%2
    and edi,%3
    or edi,r12d
    add %8,edi
%endmacro
%assign i 0
%rep 8
    sha_round eax,ebx,ecx,edx,r8d,r9d,r10d,r11d,i+0
    sha_round r11d,eax,ebx,ecx,edx,r8d,r9d,r10d,i+1
    sha_round r10d,r11d,eax,ebx,ecx,edx,r8d,r9d,i+2
    sha_round r9d,r10d,r11d,eax,ebx,ecx,edx,r8d,i+3
    sha_round r8d,r9d,r10d,r11d,eax,ebx,ecx,edx,i+4
    sha_round edx,r8d,r9d,r10d,r11d,eax,ebx,ecx,i+5
    sha_round ecx,edx,r8d,r9d,r10d,r11d,eax,ebx,i+6
    sha_round ebx,ecx,edx,r8d,r9d,r10d,r11d,eax,i+7
%assign i i+8
%endrep
    add [r15],eax
    add [r15+4],ebx
    add [r15+8],ecx
    add [r15+12],edx
    add [r15+16],r8d
    add [r15+20],r9d
    add [r15+24],r10d
    add [r15+28],r11d
    ; Leave no message schedule of a code or a key on the stack.
    mov rdi,rsp
    xor eax,eax
    mov ecx,32
    rep stosq
    add rsp,64*4+8
    ret

; Copy eight words from rsi to rdi. The second form swaps their bytes.
sha_copy:
    movups xmm0,[rsi]
    movups xmm1,[rsi+16]
    movups [rdi],xmm0
    movups [rdi+16],xmm1
    ret
sha_emit:
%assign i 0
%rep 8
    mov eax,[r15+i*4]
    bswap eax
    mov [r13+32+i*4],eax
%assign i i+1
%endrep
    ret

%macro sha_enter 0
    push rbx
    push rbp
    push r12
    push r13
    push r14
    push r15
    sub rsp,8
    cld
    lea r13,[work+SEAL_AREA]
    mov r15,r13
%endmacro
%macro sha_leave 0
    add rsp,8
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbp
    pop rbx
    xor eax,eax
    ret
%endmacro

; Start a message with the initial state.
api HashStart,0
    lea rdx,[sha_initial]
    lea rcx,[work+SEAL_AREA]
    movups xmm0,[rdx]
    movups xmm1,[rdx+16]
    movups [rcx],xmm0
    movups [rcx+16],xmm1
    xor eax,eax
    ret

; Mix the 64 supervisor bytes at an address into the state.
api HashBlock,1
    mov eax,[ARG1]
    add eax,63
    jc invalid
    call locate
    mov eax,[ARG1]
    call locate
    mov rsi,rdx
    sha_enter
    call sha_mix
    sha_leave

; Run further PBKDF2 rounds. The block begins with the previous HMAC
; and the accumulated result already contains it. Only the pad states
; derived from the code are needed, never the code.
api Stretch,1
    mov eax,[ARG1]
    cmp eax,10000000
    ja invalid
    sha_enter
    push rax
    push rax
    ; A 32-byte message after a 64-byte pad block has a fixed ending.
    lea rdi,[r13+64]
    xor eax,eax
    mov ecx,4
    rep stosq
    mov byte [r13+64],0x80
    mov word [r13+94],0x0003            ; 768 bits, big-endian
.round:
    sub dword [rsp],1
    jb .done
    lea rsi,[r13+96]
    mov rdi,r13
    call sha_copy
    lea rsi,[r13+32]
    call sha_mix
    call sha_emit
    lea rsi,[r13+128]
    mov rdi,r13
    call sha_copy
    lea rsi,[r13+32]
    call sha_mix
    call sha_emit
    movups xmm0,[r13+160]
    movups xmm1,[r13+176]
    movups xmm2,[r13+32]
    movups xmm3,[r13+48]
    pxor xmm0,xmm2
    pxor xmm1,xmm3
    movups [r13+160],xmm0
    movups [r13+176],xmm1
    jmp .round
.done:
    pop rax
    pop rax
    sha_leave

; One byte of a secret that never leaves this machine, or -1 without one.
; The loader keeps it in firmware storage. Hosted kernels lose their
; volume at exit, so a value for this run serves the same purpose.
api Secret,1
%if TARGET_ID != 3
    cmp dword [machine_ready],0
    jne .ready
    sub rsp,8
    call fill_secret
    add rsp,8
    mov dword [machine_ready],1
.ready:
%endif
    cmp dword [machine_ready],1
    jne invalid
    mov eax,[ARG1]
    cmp eax,32
    jae invalid
    lea rdx,[machine_secret]
    movzx eax,byte [rdx+rax]
    ret

; One unpredictable byte for a salt, or -1 without a hardware source.
api Entropy,0
    push rbx
    call random_word
    pop rbx
    jnc .none
    movzx eax,al
    ret
.none:
%if TARGET_ID = 3
    jmp invalid
%else
    rdtsc
    imul eax,eax,0x9e3779b1
    shr eax,24
    ret
%endif

; Return 64 random bits in rax and set carry, or clear carry. The
; cpuid instruction changes rbx, which callers save.
random_word:
    mov eax,1
    cpuid
    bt ecx,30
    jnc .none
    mov ecx,32
.retry:
    rdrand rax
    jc .done
    dec ecx
    jnz .retry
.none:
    clc
.done:
    ret

; Fill the machine secret. Carry set on success.
fill_secret:
    push rbx
    push rdi
    sub rsp,8
    lea rdi,[machine_secret]
    mov dword [rsp],4
.next:
    call random_word
%if TARGET_ID = 3
    jnc .done
%else
    jc .store
    rdtsc
    shl rdx,32
    or rax,rdx
    mov rcx,0x9e3779b97f4a7c15
    imul rax,rcx
.store:
%endif
    mov [rdi],rax
    add rdi,8
    dec dword [rsp]
    jnz .next
    stc
.done:
    lea rsp,[rsp+8]
    pop rdi
    pop rbx
    ret

section .bss
alignb 16
machine_secret: resb 32
machine_ready: resd 1
