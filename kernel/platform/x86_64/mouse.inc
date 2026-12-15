; The pointer. IRQ12 and the controller drain, with interrupts off on the
; BSP, assemble three-byte PS/2 packets into an absolute position on the
; 1024 by 768 screen, starting in its middle. A packet's first byte has
; bit 3 set; a byte that cannot start one is dropped until the stream is
; in step again.
;
; Under VMware the hypervisor's absolute pointer replaces the relative
; packets, so that the pointer follows the host's (and a VNC client's)
; exactly. Its protocol runs over the backdoor I/O port. Once it is on,
; a PS/2 packet only says that positions are waiting there, each four
; words: buttons and flags, x, y and the wheel, with x and y scaled to
; 0..65535. Elsewhere the port does not answer and PS/2 stays.
;
; Each position becomes a pointer event, 0x2000_0000 + buttons << 20 +
; y << 10 + x, in a ring of 64. A move with the same buttons as the newest
; queued event replaces it, so a slow reader sees where the pointer is now
; without losing a press or a release.
%define POINTER_CAPACITY 64
%define POINTER_WIDTH 1024             ; the screen's size
%define POINTER_HEIGHT 768
%define BACKDOOR_MAGIC 0x564d5868
%define BACKDOOR_PORT 0x5658
%define BACKDOOR_VERSION 10
%define ABSOLUTE_DATA 39
%define ABSOLUTE_STATUS 40
%define ABSOLUTE_COMMAND 41
%define ABSOLUTE_ENABLE 0x45414552
%define ABSOLUTE_REQUEST 0x53424152
%define ABSOLUTE_ID 0x3442554a
%define ABSOLUTE_ERROR 0xffff0000
section .data
align 4
pointer_x: dd 512
pointer_y: dd 384
section .bss
alignb 4
pointer_head: resd 1
pointer_tail: resd 1
pointer_events: resd POINTER_CAPACITY
mouse_bytes: resd 1
mouse_packets: resd 1
mouse_answers: resd 1                   ; the answers to setup, in bytes
pointer_absolute: resd 1                       ; the hypervisor's pointer is on
mouse_count: resb 1
mouse_packet: resb 3
section .text

; One backdoor call: command ECX with argument EBX. The answer comes in
; EAX, EBX, ECX and EDX; ESI and EDI may change too.
backdoor:
    mov eax,BACKDOOR_MAGIC
    mov dx,BACKDOOR_PORT
    in eax,dx
    ret

; Turn on the hypervisor's absolute pointer if there is one. Called once
; the PS/2 mouse reports, before interrupts are on.
absolute_init:
    push rbx
    push rsi
    push rdi
    push r9
    mov ebx,~BACKDOOR_MAGIC
    mov ecx,BACKDOOR_VERSION
    call backdoor
    cmp ebx,BACKDOOR_MAGIC
    jne .done
    call absolute_enable
.done:
    pop r9
    pop rdi
    pop rsi
    pop rbx
    ret
absolute_enable:
    mov ebx,ABSOLUTE_ENABLE
    mov ecx,ABSOLUTE_COMMAND
    call backdoor
    mov r9d,1000
.status:
    xor ebx,ebx
    mov ecx,ABSOLUTE_STATUS
    call backdoor
    cmp eax,ABSOLUTE_ERROR
    je .off
    test ax,ax
    jnz .identify
    dec r9d
    jnz .status
    jmp .off
.identify:
    mov ebx,1
    mov ecx,ABSOLUTE_DATA
    call backdoor
    cmp eax,ABSOLUTE_ID
    jne .off
    mov ebx,ABSOLUTE_REQUEST
    mov ecx,ABSOLUTE_COMMAND
    call backdoor
    mov dword [pointer_absolute],1
    ret
.off:
    mov dword [pointer_absolute],0
    ret

; Take byte AL, preserving RCX (the controller drain count).
mouse_push:
    inc dword [mouse_bytes]
    movzx edx,byte [mouse_count]
    test edx,edx
    jnz .store
    test al,8
    jz .done
.store:
    lea r8,[mouse_packet]
    mov [r8+rdx],al
    inc edx
    mov [mouse_count],dl
    cmp edx,3
    jb .done
    mov byte [mouse_count],0
    inc dword [mouse_packets]
    push rbx
    push rcx
    push rsi
    push rdi
    push r9
    cmp dword [pointer_absolute],0
    je .relative
    call absolute_drain
    jmp .back
.relative:
    movzx ebx,byte [r8]
    movzx edx,byte [r8+1]               ; x movement
    movzx esi,byte [r8+2]               ; y movement, upwards
    test ebx,0x10
    jz .x
    sub edx,256
.x:
    test ebx,0x20
    jz .y
    sub esi,256
.y:
    test ebx,0xc0                       ; overflow: keep the buttons only
    jz .move
    xor edx,edx
    xor esi,esi
.move:
    neg esi
    and ebx,7                           ; left 1, right 2, middle 4
    call pointer_move
.back:
    pop r9
    pop rdi
    pop rsi
    pop rcx
    pop rbx
.done:
    ret

; Read every position waiting in the hypervisor.
absolute_drain:
    xor ebx,ebx
    mov ecx,ABSOLUTE_STATUS
    call backdoor
    cmp eax,ABSOLUTE_ERROR
    je absolute_enable
    and eax,0xffff
    cmp eax,4
    jb .done
    mov ebx,4
    mov ecx,ABSOLUTE_DATA
    call backdoor
    mov esi,ecx
    mov ecx,eax
    xor eax,eax                         ; buttons: left 0x20, right 0x10, middle 8
    test ecx,0x20
    jz .no_left
    or eax,1
.no_left:
    test ecx,0x10
    jz .no_right
    or eax,2
.no_right:
    test ecx,8
    jz .no_middle
    or eax,4
.no_middle:
    test ecx,0x10000                    ; a relative report after all
    jnz .relative
    imul ebx,ebx,POINTER_WIDTH
    shr ebx,16
    imul esi,esi,POINTER_HEIGHT
    shr esi,16
    mov [pointer_x],ebx
    mov [pointer_y],esi
    xor edx,edx
    xor esi,esi
    mov ebx,eax
    call pointer_move
    jmp absolute_drain
.relative:
    mov edx,ebx
    mov ebx,eax
    call pointer_move
    jmp absolute_drain
.done:
    ret

; Move by EDX, ESI with buttons EBX and queue the event. Clobbers EAX,
; EDX, ESI and R8.
pointer_move:
    add edx,[pointer_x]
    jns .left
    xor edx,edx
.left:
    cmp edx,POINTER_WIDTH - 1
    jle .right
    mov edx,POINTER_WIDTH - 1
.right:
    mov [pointer_x],edx
    add esi,[pointer_y]
    jns .top
    xor esi,esi
.top:
    cmp esi,POINTER_HEIGHT - 1
    jle .bottom
    mov esi,POINTER_HEIGHT - 1
.bottom:
    mov [pointer_y],esi
    shl ebx,20
    shl esi,10
    or ebx,esi
    or ebx,edx
    or ebx,0x20000000
    mov edx,[pointer_head]
    cmp edx,[pointer_tail]
    je .append
    lea esi,[rdx-1]
    and esi,POINTER_CAPACITY-1
    lea r8,[pointer_events]
    mov eax,[r8+rsi*4]
    xor eax,ebx
    test eax,0x00700000
    jnz .append
    mov [r8+rsi*4],ebx                  ; the same buttons: move it
    ret
.append:
    sub edx,[pointer_tail]
    cmp edx,POINTER_CAPACITY
    jae .full
    mov edx,[pointer_head]
    and edx,POINTER_CAPACITY-1
    lea r8,[pointer_events]
    mov [r8+rdx*4],ebx
    inc dword [pointer_head]
.full:
    ret

; Pointer(n): 0 the bytes and 1 the packets the mouse has sent, 2 and 3
; the position, 4 its answers to the two setup commands, 0xfa each, and
; 5 whether the hypervisor's absolute pointer is on.
api Pointer,1
    mov eax,[ARG1]
    cmp eax,5
    ja invalid
    je .absolute
    cmp eax,4
    je .answers
    lea rdx,[mouse_bytes]
    cmp eax,1
    jbe .count
    lea rdx,[pointer_x - 8]
.count:
    mov eax,[rdx+rax*4]
    ret
.answers:
    mov eax,[mouse_answers]
    ret
.absolute:
    mov eax,[pointer_absolute]
    ret

; The oldest pointer event, or -1. Call with interrupts off.
pointer_pop:
    mov edx,[pointer_tail]
    cmp edx,[pointer_head]
    je .empty
    and edx,POINTER_CAPACITY-1
    lea r8,[pointer_events]
    mov eax,[r8+rdx*4]
    inc dword [pointer_tail]
    ret
.empty:
    mov eax,-1
    ret
