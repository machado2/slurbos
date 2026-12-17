; No host services other than standard handles and the process's own
; zero-filled pages. Streams use the same byte interface as the guest.
%include "common.inc"

%ifdef COMPILER
    %define BUFFER 8192
%else
    %define BUFFER 1
%endif
section .bss
alignb 4096
pages: resb ARENA_SIZE
%ifndef COMPILER
more: resb EXTENSION_MAX
%endif
%ifdef COMPILER
    ; The compiler keeps its source and tables in a private word array.
    %define WORDS (16 * 1024 * 1024)
words: resd WORDS
%endif
rx: resb BUFFER
tx: resb BUFFER+1
alignb 4
rx_pos: resd 1
rx_len: resd 1
tx_len: resd 1
%ifdef COMPILER
diagnostic: resb 1280
diagnostic_notes: resb 4+1024
%endif

section .data
failure: db "fatal: arithmetic or bounds",10
failure_len equ $-failure
io_error: db "fatal: output",10
io_len equ $-io_error
init_error: db "fatal: terminal",10
init_len equ $-init_error

section .text
global _start
_start:
    cld
    and rsp,-16
    mov [saved_sp],rsp
    lea rax,[pages]
    mov [arena],rax
%ifndef COMPILER
    lea rax,[more]
    mov [extension],rax
    mov dword [extent],(ARENA_SIZE + EXTENSION_MAX) / 4096
%endif
    call native_init
    test eax,eax
    jnz init_failed
    call ENTRY
    mov ebx,eax
    call flush
    jmp finish

api Read,0
    mov eax,[rx_pos]
    cmp eax,[rx_len]
    jb .byte
    sub rsp,8
%ifndef COMPILER
    ; Ctrl+C is a character while the console waits for a key, and an
    ; interrupt otherwise. One pressed as the wait began is the character.
    call native_typing
    xor eax,eax
    xchg eax,[break_flag]
    test eax,eax
    jz .wait
    mov byte [rx],3
    mov eax,1
    jmp .typed
.wait:
    call native_read
.typed:
    mov [read_status],eax
    call native_listen
    mov eax,[read_status]
%else
    call native_read
%endif
    add rsp,8
    test eax,eax
    js .error
    jz invalid
    mov [rx_len],eax
    xor eax,eax
.byte:
    lea rdx,[rx]
    movzx ecx,byte [rdx+rax]
    inc eax
    mov [rx_pos],eax
    mov eax,ecx
    ret
.error:
    mov eax,-2
    ret

%ifndef COMPILER
; Interrupt(n) makes the nth later poll report Ctrl+C, so that a test can
; stop a command at each scheduling step.
section .bss
alignb 4
break_polls: resd 1
break_flag: resd 1                      ; Ctrl+C seen by the host's handler
read_status: resd 1
api Interrupt,1
    mov eax,[ARG1]
    test eax,eax
    js invalid
    mov [break_polls],eax
    xor eax,eax
    ret
api Interrupted,0
    xor eax,eax
    xchg eax,[break_flag]
    test eax,eax
    jnz .pressed
    mov eax,[break_polls]
    test eax,eax
    jz .done
    dec eax
    mov [break_polls],eax
    setz al
    movzx eax,al
.done:
    ret
.pressed:
    ; What was typed before the key is not for the next prompt.
    sub rsp,8
    call native_flush
    add rsp,8
    mov eax,1
    ret

; A hosted screen is a surface in memory. The adapter shows it in a window
; when it can (native_screen_open sets screen_window), and otherwise keeps
; it without one, as for SLURB_SCREEN=none, so that tests can still check
; every pixel through the frame hash. While a window is open the clock
; follows real time.
%include "screen.inc"
section .bss
alignb 16
surface: resb SCREEN_BYTES
screen_window: resd 1
; Input events from the window: one producer (the window's thread on
; Windows, the kernel itself on Linux) and the kernel as the consumer.
input_head: resd 1
input_tail: resd 1
input_events: resd 256
pointer_buttons: resd 1
section .text
; Queue event EAX, or drop it when the ring is full. Clobbers EDX and R8.
input_push:
    mov edx,[input_head]
    sub edx,[input_tail]
    cmp edx,256
    jae .full
    mov edx,[input_head]
    and edx,255
    lea r8,[input_events]
    mov [r8+rdx*4],eax
    inc dword [input_head]
.full:
    ret
; A pointer event at ECX, EDX with the buttons in pointer_buttons, kept
; on the screen. Clobbers EAX, ECX, EDX and R8.
pointer_push:
    test ecx,ecx
    jns .left
    xor ecx,ecx
.left:
    cmp ecx,SCREEN_WIDTH - 1
    jle .right
    mov ecx,SCREEN_WIDTH - 1
.right:
    test edx,edx
    jns .top
    xor edx,edx
.top:
    cmp edx,SCREEN_HEIGHT - 1
    jle .bottom
    mov edx,SCREEN_HEIGHT - 1
.bottom:
    mov eax,[pointer_buttons]
    shl eax,20
    shl edx,10
    or eax,edx
    or eax,ecx
    or eax,0x20000000
    jmp input_push

; Pointer(n) reports the guest's mouse; a host has none.
api Pointer,1
    xor eax,eax
    ret

; Input() is the next event from the window, -1 for none, or -2 when the
; screen has no window and the kernel reads input from the console.
api Input,0
    cmp dword [screen_open],0
    je .none
    cmp dword [screen_window],0
    je .script
    sub rsp,8
    call native_input
    add rsp,8
    mov edx,[input_tail]
    cmp edx,[input_head]
    je .none
    and edx,255
    lea r8,[input_events]
    mov eax,[r8+rdx*4]
    inc dword [input_tail]
    ret
.script:
    mov eax,-2
    ret
.none:
    mov eax,-1
    ret
screen_device_open:
    mov eax,[input_head]
    mov [input_tail],eax
    mov dword [pointer_buttons],0
    sub rsp,8
    lea rdi,[surface]
    mov ecx,SCREEN_BYTES / 8
    xor eax,eax
    rep stosq
    call native_screen_open
    add rsp,8
    xor eax,eax
    ret
screen_device_copy:
    lea rax,[surface]
    add rdi,rax
    rep movsb
    ret
screen_device_show:
%ifdef TRACE_SCREEN
    ; Test builds alone may send damage and the affected rows to a pipe.
    ; Keep the host's native window and the normal kernel output untouched.
    cmp dword [screen_window],0
    jne .native
    sub rsp,40
    mov dword [rsp],"SRF1"
    mov [rsp+4],edi                     ; x, y, width, height
    mov [rsp+8],esi
    mov [rsp+12],edx
    mov [rsp+16],ecx
    mov rcx,rsp
    mov edx,20
    call native_stderr
    mov eax,[rsp+8]
    imul eax,SCREEN_WIDTH*4
    lea rcx,[surface]
    add rcx,rax
    mov edx,[rsp+16]
    imul edx,SCREEN_WIDTH*4
    call native_stderr
    add rsp,40
    ret
.native:
%endif
    cmp dword [screen_window],0
    je .done
    sub rsp,8
    call native_screen_show
    add rsp,8
.done:
    ret
screen_device_pixel:
    lea rdx,[surface]
    mov eax,[rdx+rax*4]
    ret
screen_device_close:
    cmp dword [screen_window],0
    je .done
    sub rsp,8
    call native_screen_close
    add rsp,8
    mov dword [screen_window],0
.done:
    ret
%endif

api Write,1
    mov eax,[ARG1]
    cmp eax,255
    ja invalid
%ifndef COMPILER
    cmp byte [quiet],0
    jne .done
%endif
    mov ecx,[tx_len]
    lea rdx,[tx]
%ifdef WINDOWS
    cmp byte [console_out],0
    je .byte
    cmp al,10
    jne .byte
    mov byte [rdx+rcx],13
    inc ecx
.byte:
%endif
    mov [rdx+rcx],al
    inc ecx
    mov [tx_len],ecx
    cmp ecx,BUFFER
    jb .done
    sub rsp,8
    call flush
    add rsp,8
.done:
    xor eax,eax
    ret

flush:
    mov edx,[tx_len]
    test edx,edx
    jz .done
    mov dword [tx_len],0
    lea rcx,[tx]
    sub rsp,8
    call native_stdout
    add rsp,8
    test eax,eax
    jnz output_failed
.done:
    ret

api Abort,0
    lea rcx,[failure]
    mov edx,failure_len
    jmp fatal
init_failed:
    lea rcx,[init_error]
    mov edx,init_len
    jmp fatal
output_failed:
    lea rcx,[io_error]
    mov edx,io_len
fatal:
    mov rsp,[saved_sp]
    call native_stderr
    mov ebx,1
finish:
    call native_restore
    mov ecx,ebx
    jmp native_exit

%ifdef COMPILER
api Load,1
    mov eax,[ARG1]
    cmp eax,WORDS
    jae sl_Platform.Abort
    lea rdx,[words]
    mov eax,[rdx+rax*4]
    ret

api Store,11
    mov ecx,[ARG2]
    cmp ecx,WORDS
    jae sl_Platform.Abort
    mov eax,[ARG1]
    lea rdx,[words]
    mov [rdx+rcx*4],eax
    ret

%define NOTE_AREA diagnostic_notes
%include "diagnostic.inc"
api Note,311
    save_note

api Error,311
    lea rdi,[diagnostic]
    primary_and_notes
    lea rcx,[diagnostic]
    sub rdi,rcx
    mov edx,edi
    jmp fatal
%include "decimal.inc"
%endif
