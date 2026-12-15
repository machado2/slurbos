; The display: one surface of SCREEN_WIDTH by SCREEN_HEIGHT pixels, each a
; 32-bit 0x00RRGGBB value, rows SCREEN_WIDTH * 4 bytes apart. The core owns
; the policy (which process may draw). These primitives only copy pixels
; out of a validated frame and hand rectangles to the platform's device:
;   screen_device_open    0 when the surface can be shown, otherwise -1
;   screen_device_copy    rsi source, edi surface offset, ecx bytes (whole
;                         pixels within one surface row)
;   screen_device_show    edi x, esi y, edx width, ecx height
;   screen_device_pixel   eax pixel index, returns its 0x00RRGGBB value
;   screen_device_close   gives the screen back to the text console
%define SCREEN_WIDTH 1024
%define SCREEN_HEIGHT 768
%define SCREEN_BYTES (SCREEN_WIDTH * SCREEN_HEIGHT * 4)
%define ARG4 rsp+56

section .bss
alignb 4
screen_open: resd 1

; ScreenOpen(): the surface size as width * 65536 + height, or -1.
api ScreenOpen,0
    cmp dword [screen_open],0
    jne invalid
    sub rsp,8
    call screen_device_open
    add rsp,8
    test eax,eax
    jnz invalid
    mov dword [screen_open],1
    mov eax,SCREEN_WIDTH * 65536 + SCREEN_HEIGHT
    ret

; ScreenCopy(frame, offset, target, bytes): copy whole pixels from a frame
; to the surface. Neither range may leave its page or surface row.
api ScreenCopy,1111
    cmp dword [screen_open],0
    je invalid
    mov ecx,[ARG1]                      ; bytes
    mov eax,[ARG2]                      ; target
    mov edx,[ARG3]                      ; offset
    test ecx,ecx
    jle invalid
    test ecx,3
    jnz invalid
    test eax,3
    jnz invalid
    cmp edx,0
    jl invalid
    cmp edx,4096
    ja invalid
    lea r8d,[rdx+rcx]
    cmp r8d,4096
    ja invalid
    cmp eax,0
    jl invalid
    cmp eax,SCREEN_BYTES
    jae invalid
    mov r8d,eax
    and r8d,SCREEN_WIDTH * 4 - 1
    add r8d,ecx
    cmp r8d,SCREEN_WIDTH * 4
    ja invalid
    mov eax,[ARG4]
    cmp eax,16
    jb invalid
    cmp eax,[extent]
    jae invalid
    push rbx
    call frame_address
    pop rbx
    mov esi,[ARG3]                      ; offset in the frame
    add rsi,rdx
    mov edi,[ARG2]                      ; offset in the surface
    mov ecx,[ARG1]
    sub rsp,8
    call screen_device_copy
    add rsp,8
    xor eax,eax
    ret

; ScreenShow(x, y, width, height): show a rectangle the copies changed.
api ScreenShow,1111
    cmp dword [screen_open],0
    je invalid
    mov edi,[ARG4]
    mov esi,[ARG3]
    mov edx,[ARG2]
    mov ecx,[ARG1]
    mov eax,edi
    or eax,esi
    or eax,edx
    or eax,ecx
    js invalid
    lea eax,[rdi+rdx]
    cmp eax,SCREEN_WIDTH
    ja invalid
    lea eax,[rsi+rcx]
    cmp eax,SCREEN_HEIGHT
    ja invalid
    sub rsp,8
    call screen_device_show
    add rsp,8
    xor eax,eax
    ret

; ScreenClose(): a hash of the frame as it is shown, then the console
; returns. FNV-1a over each pixel's 24-bit value, one step per pixel.
api ScreenClose,0
    cmp dword [screen_open],0
    je invalid
    push rbx
    push r12
    sub rsp,8
    mov ebx,2166136261
    xor r12d,r12d
.pixel:
    mov eax,r12d
    call screen_device_pixel
    and eax,0x00ffffff
    xor ebx,eax
    imul ebx,ebx,16777619
    inc r12d
    cmp r12d,SCREEN_WIDTH * SCREEN_HEIGHT
    jb .pixel
    mov [rsp],rbx                       ; closing may run Slurb code
    call screen_device_close
    mov dword [screen_open],0
    mov eax,[rsp]
    add rsp,8
    pop r12
    pop rbx
    ret
