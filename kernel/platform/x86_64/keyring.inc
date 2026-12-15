; IRQ1 and the fallback controller drain run with interrupts disabled on
; the BSP. Unsigned head - tail stays valid through 32-bit wraparound.
; Never block an interrupt on a reader. After overflow, insert a reset
; marker before accepting new bytes so a lost key-up cannot latch Shift.
%define KEY_CAPACITY 4096
section .bss
alignb 4
key_head: resd 1
key_tail: resd 1
key_reset: resb 1
key_codes: resb KEY_CAPACITY
section .text

; Queue AL, preserving RCX (controller drain count).
key_push:
    cmp byte [key_reset],0
    jne .done
    mov edx,[key_head]
    sub edx,[key_tail]
    cmp edx,KEY_CAPACITY
    jae .full
    mov edx,[key_head]
    and edx,KEY_CAPACITY-1
    lea r8,[key_codes]
    mov [r8+rdx],al
    inc dword [key_head]
.done:
    ret
.full:
    mov byte [key_reset],1
    ret

; A byte, zero to reset the decoder, or -1 for an empty queue.
key_pop:
    mov edx,[key_tail]
    cmp edx,[key_head]
    je .empty
    and edx,KEY_CAPACITY-1
    lea r8,[key_codes]
    movzx eax,byte [r8+rdx]
    inc dword [key_tail]
    ret
.empty:
    movzx eax,byte [key_reset]
    mov byte [key_reset],0
    dec eax
    ret
