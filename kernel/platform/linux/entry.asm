%define TARGET_ID 1
%include "host.inc"

section .data
ignore_pipe: dq 1,0,0,0
%ifndef COMPILER
; SA_SIGINFO, SA_ONSTACK, SA_RESTART and SA_RESTORER, blocking SIGINT
; and SIGALRM while either handler runs.
on_break: dq on_signal,0x1c000004,restore_signal,0x2002
retry: dq 0,0,0,10000                   ; one SIGALRM 10 ms later
%endif
section .bss
original: resb 36
raw: resb 36
listen: resb 36
changed: resb 1
%ifndef COMPILER
extern current_slot, preempt_entry, twin_begin, twin_end
alignb 16
signal_stack: resb 65536
alt: resq 3
%endif

section .text
native_init:
    mov eax,13                  ; rt_sigaction(SIGPIPE, SIG_IGN)
    mov edi,13
    lea rsi,[ignore_pipe]
    xor edx,edx
    mov r10d,8
    syscall
    test eax,eax
    jnz .done
    xor edi,edi
    mov esi,0x5401              ; TCGETS, leave pipes alone
    lea rdx,[original]
    mov eax,16
    syscall
    test eax,eax
    js .pipe
    lea rsi,[original]
    lea rdi,[raw]
    mov ecx,36
    rep movsb
    and dword [raw],~0x5e0      ; CR, LF, IXON, ISTRIP
    and dword [raw+12],~0x804b  ; ICANON, ECHO, ECHONL, ISIG, IEXTEN
    mov word [raw+22],0x0100    ; VTIME = 0, VMIN = 1
    lea rdx,[raw]
    call set_term
    test eax,eax
    jnz .done
    mov byte [changed],1
%ifndef COMPILER
    ; While the kernel works, Ctrl+C raises SIGINT. Nothing else does,
    ; and the queue of typed keys stays until the kernel flushes it.
    lea rsi,[raw]
    lea rdi,[listen]
    mov ecx,36
    rep movsb
    or dword [listen+12],0x81   ; ISIG, NOFLSH
    mov byte [listen+17],3      ; VINTR
    mov byte [listen+18],0      ; no VQUIT
    mov byte [listen+27],0      ; no VSUSP
    lea rax,[signal_stack]
    mov [alt],rax
    mov qword [alt+16],65536
    mov eax,131                 ; sigaltstack
    lea rdi,[alt]
    xor esi,esi
    syscall
    test eax,eax
    jnz .done
    mov edi,2                   ; SIGINT
    call catch
    jnz .done
    mov edi,14                  ; SIGALRM
    call catch
    jnz .done
%endif
.pipe:
    xor eax,eax
.done:
    ret

native_restore:
    cmp byte [changed],0
    je .done
    lea rdx,[original]
    call set_term
    test eax,eax
    jz .done
    mov ebx,1
.done:
    ret

%ifndef COMPILER
catch:
    mov eax,13
    lea rsi,[on_break]
    xor edx,edx
    mov r10d,8
    syscall
    test eax,eax
    ret

; Ctrl+C, or the retry it armed. If a process is running its own code,
; send it to yield so that the kernel sees the key. Otherwise, or while
; the kernel has not taken the key, look again in 10 ms: a process may
; be about to start, or be inside a call that must finish first.
on_signal:
    cmp edi,2
    jne .pending
    mov dword [break_flag],1
.pending:
    cmp dword [break_flag],0
    je .done
    cmp dword [current_slot],0
    je .later
    mov rax,[rdx+168]           ; uc_mcontext RIP
    cmp rax,[twin_begin]
    jb .later
    cmp rax,[twin_end]
    jae .later
    mov rcx,[rdx+160]           ; RSP
    sub rcx,136
    mov [rcx],rax
    mov [rdx+160],rcx
    mov rax,[preempt_entry]
    mov [rdx+168],rax
.later:
    mov eax,38                  ; setitimer(ITIMER_REAL)
    xor edi,edi
    lea rsi,[retry]
    xor edx,edx
    syscall
.done:
    ret
restore_signal:
    mov eax,15                  ; rt_sigreturn
    syscall
%endif

; The console reads keys with Ctrl+C as a character, and otherwise lets
; Ctrl+C interrupt. Discard what was typed before an interrupt.
native_typing:
    lea rdx,[raw]
    jmp switch_term
native_listen:
    lea rdx,[listen]
switch_term:
    cmp byte [changed],0
    je .done
    call set_term
.done:
    ret
native_flush:
    cmp byte [changed],0
    je .done
    xor edi,edi
    mov esi,0x540b              ; TCFLSH
    xor edx,edx                 ; TCIFLUSH
    mov eax,16
    syscall
.done:
    ret

set_term:
    xor edi,edi
    mov esi,0x5402
    mov eax,16
    syscall
    cmp eax,-4
    je set_term
    ret

native_read:
    xor eax,eax
    xor edi,edi
    lea rsi,[rx]
    mov edx,BUFFER
    syscall
    cmp eax,-4
    je native_read
    ret

native_stderr:
    mov edi,2
    jmp write_bytes
native_stdout:
    mov edi,1
write_bytes:
    mov rsi,rcx
.retry:
    mov eax,1
    syscall
    cmp eax,-4
    je .retry
    test eax,eax
    jle .failed
    add rsi,rax
    sub edx,eax
    jnz .retry
    xor eax,eax
    ret
.failed:
    mov eax,-1
    ret

native_exit:
    mov edi,ecx
    mov eax,60
    syscall

%ifndef COMPILER
; The screen in an X11 window, spoken directly over the server's local
; socket for DISPLAY=:N. SLURB_SCREEN=none, another kind of DISPLAY, or a
; server that refuses keeps the surface without a window. Requests use the
; server's id base: the window is base + 1 and its graphics context base + 2.
; The window asks for Expose, key, button and motion events. Each Expose
; paints the whole surface again at the next clock tick; keys, through the
; server's keyboard map, and the pointer become input events, and Ctrl+C
; is Ctrl+C for the kernel.
section .data
x_directory: db "/tmp/.X11-unix/X"
X_DIRECTORY equ $-x_directory
display_variable: db "DISPLAY="
screen_variable: db "SLURB_SCREEN=none"
x_setup: db 0x6c,0
    dw 11,0,0,0,0
align 4
x_create:                               ; CreateWindow
    db 1,0
    dw 10
    dd 0,0                              ; window, root
    dw 0,0,SCREEN_WIDTH,SCREEN_HEIGHT,0,1
    dd 0,0x802,0,0x804d                 ; parent's visual, black, events
x_name:                                 ; ChangeProperty WM_NAME STRING
    db 18,0
    dw 10
    dd 0,39,31
    db 8,0,0,0
    dd 14
    db "SlurbOS screen",0,0
x_hints:                                ; ChangeProperty WM_NORMAL_HINTS
    db 18,0
    dw 24
    dd 0,40,41
    db 32,0,0,0
    dd 18
    dd 0x30,0,0,0,0,SCREEN_WIDTH,SCREEN_HEIGHT,SCREEN_WIDTH,SCREEN_HEIGHT
    dd 0,0,0,0,0,0,0,0,0
x_map:                                  ; MapWindow
    db 8,0
    dw 2
    dd 0
x_context:                              ; CreateGC
    db 55,0
    dw 4
    dd 0,0,0
X_REQUESTS equ $-x_create
; Keysyms that are not characters, with the console's codes.
align 4
x_special: dd 0xff08,8, 0xff09,9, 0xfe20,9, 0xff0d,13, 0xff8d,13, 0xff1b,27, 0xffff,127
           dd 0xff51,2, 0xff52,16, 0xff53,6, 0xff54,14, 0
section .bss
alignb 8
x_socket: resd 1
x_window: resd 1
x_gc: resd 1
x_root: resd 1
x_rows: resd 1                          ; image rows in one request
x_pending: resd 1
x_expose: resd 1
x_error: resd 1
x_keys: resd 512                        ; keysyms per keycode, plain and shifted
x_image: resb 24
x_event: resb 32
x_address: resb 112
alignb 16
x_reply: resb 65536
next_tick: resq 2                       ; CLOCK_MONOTONIC timespec
now: resq 2
section .text

; The value after rsi's ecx bytes "NAME=..." in the environment, or 0.
find_variable:
    mov r8,[saved_sp]
    mov rax,[r8]
    lea r8,[r8+rax*8+16]
.next:
    mov rdi,[r8]
    test rdi,rdi
    jz .none
    add r8,8
    mov r9,rsi
    mov r10d,ecx
.compare:
    mov al,[r9]
    cmp al,[rdi]
    jne .next
    inc r9
    inc rdi
    dec r10d
    jnz .compare
    mov rax,rdi
    ret
.none:
    xor eax,eax
    ret

; Write or read edx bytes at rsi on the server's socket: 0, or -1.
x_write:
    mov edi,[x_socket]
    mov eax,1
    syscall
    cmp eax,-4
    je x_write
    test eax,eax
    jle .failed
    add rsi,rax
    sub edx,eax
    jnz x_write
    xor eax,eax
    ret
.failed:
    mov eax,-1
    ret
x_read:
    mov edi,[x_socket]
    xor eax,eax
    syscall
    cmp eax,-4
    je x_read
    test eax,eax
    jle .failed
    add rsi,rax
    sub edx,eax
    jnz x_read
    xor eax,eax
    ret
.failed:
    mov eax,-1
    ret

; Wait until the server has handled every request: 0, or -1 when one of
; them failed or the connection broke.
x_sync:
    lea rsi,[x_event]
    mov dword [rsi],0x0001002b          ; GetInputFocus
    mov edx,4
    call x_write
    test eax,eax
    jnz .failed
    mov dword [x_error],0
.packet:
    lea rsi,[x_event]
    mov edx,32
    call x_read
    test eax,eax
    jnz .failed
    mov al,[x_event]
    cmp al,1
    je .reply
    test al,al
    jnz .event
    mov dword [x_error],1
    jmp .packet
.event:
    call x_handle
    jmp .packet
.reply:
    mov eax,[x_error]
    neg eax
    ret
.failed:
    mov eax,-1
    ret

; The event in x_event.
x_handle:
    movzx eax,byte [x_event]
    and eax,0x7f
    cmp eax,12                          ; Expose
    je .expose
    cmp eax,2                           ; KeyPress
    je .key
    cmp eax,4                           ; ButtonPress
    je .press
    cmp eax,5                           ; ButtonRelease
    je .release
    cmp eax,6                           ; MotionNotify
    je .point
    ret
.expose:
    mov dword [x_expose],1
    ret
.press:
    call x_button
    or [pointer_buttons],eax
    jmp .point
.release:
    call x_button
    not eax
    and [pointer_buttons],eax
.point:
    movsx ecx,word [x_event+24]
    movsx edx,word [x_event+26]
    jmp pointer_push
.key:
    movzx eax,byte [x_event+1]
    movzx edx,word [x_event+28]         ; Shift 1, Lock 2, Control 4
    lea r8,[x_keys]
    lea r8,[r8+rax*8]
    mov eax,[r8]
    test edx,1
    jz .plain
    mov eax,[r8+4]
.plain:
    cmp eax,0x20
    jb .special
    cmp eax,0x7e
    ja .special
    mov ecx,eax
    or ecx,0x20
    cmp ecx,'a'
    jb .character
    cmp ecx,'z'
    ja .character
    test edx,4
    jnz .control
    test edx,2
    jz .character
    xor eax,0x20                        ; Caps Lock swaps the case
    jmp .character
.control:
    lea eax,[rcx-96]
    cmp eax,3
    jne .character
    mov dword [break_flag],1
    ret
.special:
    lea r8,[x_special]
.find:
    mov ecx,[r8]
    test ecx,ecx
    jz .ignored
    cmp ecx,eax
    je .found
    add r8,8
    jmp .find
.found:
    mov eax,[r8+4]
    cmp eax,9
    jne .character
    test edx,1
    jz .character
    mov eax,137                         ; Shift+Tab
.character:
    or eax,0x10000000
    jmp input_push
.ignored:
    ret

; The bit of the button in x_event: 1 left, 4 middle, 2 right, else 0.
x_button:
    movzx ecx,byte [x_event+1]
    xor eax,eax
    cmp ecx,1
    jne .middle
    mov eax,1
.middle:
    cmp ecx,2
    jne .right
    mov eax,4
.right:
    cmp ecx,3
    jne .done
    mov eax,2
.done:
    ret

; Read the events waiting on the socket: 0, or -1 when it broke.
x_events:
    mov eax,16                          ; ioctl FIONREAD
    mov edi,[x_socket]
    mov esi,0x541b
    lea rdx,[x_pending]
    syscall
    test eax,eax
    jnz .failed
    cmp dword [x_pending],32
    jb .done
    lea rsi,[x_event]
    mov edx,32
    call x_read
    test eax,eax
    jnz .failed
    call x_handle
    jmp x_events
.done:
    xor eax,eax
    ret
.failed:
    mov eax,-1
    ret

; The keyboard map, for keycodes rsi up to rsi + rcx: 0, or -1.
x_keyboard:
    push rbx
    push r12
    lea rdi,[x_event]
    mov dword [rdi],0x00020065          ; GetKeyboardMapping
    mov [rdi+4],sil
    mov [rdi+5],cl
    mov word [rdi+6],0
    mov ebx,esi
    mov r12d,ecx
    lea rsi,[x_event]
    mov edx,8
    call x_write
    test eax,eax
    jnz .failed
.packet:
    lea rsi,[x_reply]
    mov edx,32
    call x_read
    test eax,eax
    jnz .failed
    mov al,[x_reply]
    cmp al,1
    je .reply
    test al,al
    jz .failed
    mov rax,[x_reply]                   ; an event that came first
    mov [x_event],rax
    mov rax,[x_reply+8]
    mov [x_event+8],rax
    mov rax,[x_reply+16]
    mov [x_event+16],rax
    mov rax,[x_reply+24]
    mov [x_event+24],rax
    call x_handle
    jmp .packet
.reply:
    mov edx,[x_reply+4]
    shl edx,2
    cmp edx,65536 - 32
    ja .failed
    lea rsi,[x_reply+32]
    test edx,edx
    jz .table
    call x_read
    test eax,eax
    jnz .failed
.table:
    movzx r8d,byte [x_reply+1]          ; keysyms per keycode
    test r8d,r8d
    jz .failed
    mov eax,r8d
    imul eax,r12d
    shl eax,2
    shl dword [x_reply+4],2             ; the length in bytes
    cmp eax,[x_reply+4]
    ja .failed
    lea rsi,[x_reply+32]
    xor ecx,ecx
.code:
    cmp ecx,r12d
    jae .done
    lea edx,[rbx+rcx]
    cmp edx,255
    ja .done
    mov eax,ecx
    imul eax,r8d
    lea r9,[rsi+rax*4]
    mov eax,[r9]
    lea r10,[x_keys]
    mov [r10+rdx*8],eax
    cmp r8d,2
    jb .single
    mov r11d,[r9+4]
    test r11d,r11d
    jz .single
    mov eax,r11d
.single:
    mov [r10+rdx*8+4],eax
    inc ecx
    jmp .code
.done:
    xor eax,eax
    pop r12
    pop rbx
    ret
.failed:
    mov eax,-1
    pop r12
    pop rbx
    ret

x_close:
    mov edi,[x_socket]
    mov eax,3
    syscall
    ret

native_screen_open:
    push rbx
    push r12
    push r13
    lea rsi,[screen_variable]
    mov ecx,17
    call find_variable
    test rax,rax
    jz .display
    cmp byte [rax],0
    je .done
.display:
    lea rsi,[display_variable]
    mov ecx,8
    call find_variable
    test rax,rax
    jz .done
    cmp byte [rax],':'
    jne .done
    inc rax
    lea rdi,[x_address]
    mov word [rdi],1                    ; AF_UNIX
    add rdi,2
    lea rsi,[x_directory]
    mov ecx,X_DIRECTORY
    rep movsb
    xor ecx,ecx
.digit:
    mov dl,[rax]
    cmp dl,'0'
    jb .number
    cmp dl,'9'
    ja .number
    mov [rdi],dl
    inc rdi
    inc rax
    inc ecx
    cmp ecx,6
    ja .done
    jmp .digit
.number:
    test ecx,ecx
    jz .done
    test dl,dl
    jz .named
    cmp dl,'.'
    jne .done
.named:
    mov byte [rdi],0
    lea rax,[x_address]
    sub rdi,rax
    lea r12d,[rdi+1]
    mov eax,41                          ; socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC)
    mov edi,1
    mov esi,0x80001
    xor edx,edx
    syscall
    test eax,eax
    js .done
    mov [x_socket],eax
    mov edi,eax
    mov eax,42                          ; connect
    lea rsi,[x_address]
    mov edx,r12d
    syscall
    test eax,eax
    jnz .close
    lea rsi,[x_setup]
    mov edx,12
    call x_write
    test eax,eax
    jnz .close
    lea rsi,[x_reply]
    mov edx,8
    call x_read
    test eax,eax
    jnz .close
    cmp byte [x_reply],1
    jne .close
    movzx edx,word [x_reply+6]
    shl edx,2
    cmp edx,65536 - 8
    ja .close
    lea r12,[x_reply+8+rdx]             ; end of the setup reply
    lea rsi,[x_reply+8]
    call x_read
    test eax,eax
    jnz .close
    lea rbx,[x_reply]
    cmp byte [rbx+30],0                 ; least significant byte first
    jne .close
    movzx eax,word [rbx+26]             ; most 4-byte units in a request
    sub eax,6
    shr eax,10                          ; a row is 1024 units
    test eax,eax
    jz .close
    cmp eax,SCREEN_HEIGHT
    jbe .rows
    mov eax,SCREEN_HEIGHT
.rows:
    mov [x_rows],eax
    mov eax,[rbx+12]
    lea ecx,[rax+1]
    mov [x_window],ecx
    lea ecx,[rax+2]
    mov [x_gc],ecx
    movzx ecx,word [rbx+24]             ; vendor, padded
    add ecx,3
    and ecx,~3
    lea r13,[rbx+40+rcx]
    movzx ecx,byte [rbx+29]
    xor edx,edx
.format:                                ; depth 24 must use 32 bits per pixel
    test ecx,ecx
    jz .formats
    cmp r13,r12
    jae .close
    cmp word [r13],0x2018
    jne .another
    mov edx,1
.another:
    add r13,8
    dec ecx
    jmp .format
.formats:
    test edx,edx
    jz .close
    lea rax,[r13+40]
    cmp rax,r12
    ja .close
    cmp byte [r13+38],24                ; first screen's root depth
    jne .close
    mov eax,[r13]
    mov [x_root],eax
    mov r8d,[r13+32]                    ; root visual
    movzx ecx,byte [r13+39]
    lea r9,[r13+40]
.depth:
    test ecx,ecx
    jz .close
    lea rax,[r9+8]
    cmp rax,r12
    ja .close
    movzx r10d,word [r9+2]
    lea r11,[r9+8]
.visual:
    test r10d,r10d
    jz .next
    lea rax,[r11+24]
    cmp rax,r12
    ja .close
    cmp [r11],r8d
    jne .other
    cmp dword [r11+8],0xff0000
    jne .close
    cmp dword [r11+12],0xff00
    jne .close
    cmp dword [r11+16],0xff
    jne .close
    jmp .create
.other:
    add r11,24
    dec r10d
    jmp .visual
.next:
    mov r9,r11
    dec ecx
    jmp .depth
.create:
    lea rdi,[x_keys]
    mov ecx,512
    xor eax,eax
    rep stosd
    movzx esi,byte [rbx+34]             ; min-keycode
    movzx ecx,byte [rbx+35]
    sub ecx,esi
    jb .close
    inc ecx
    call x_keyboard
    test eax,eax
    jnz .close
    lea rbx,[x_reply]
    mov eax,[x_window]
    mov [x_create+4],eax
    mov [x_name+4],eax
    mov [x_hints+4],eax
    mov [x_map+4],eax
    mov [x_context+8],eax
    mov eax,[x_root]
    mov [x_create+8],eax
    mov eax,[x_gc]
    mov [x_context+4],eax
    lea rsi,[x_create]
    mov edx,X_REQUESTS
    call x_write
    test eax,eax
    jnz .close
    call x_sync
    test eax,eax
    jnz .close
    mov qword [next_tick],0
    mov dword [screen_window],1
    jmp .done
.close:
    call x_close
.done:
    xor eax,eax
    pop r13
    pop r12
    pop rbx
    ret

; Send rows esi up to esi + ecx in full-width bands, then wait for the
; server. A broken connection leaves the surface without a window.
native_screen_show:
    push rbx
    push r12
    push r13
    mov ebx,esi
    lea r12d,[rsi+rcx]
.band:
    cmp ebx,r12d
    jae .sync
    mov r13d,r12d
    sub r13d,ebx
    cmp r13d,[x_rows]
    jbe .image
    mov r13d,[x_rows]
.image:
    lea rsi,[x_image]                   ; PutImage, ZPixmap, depth 24
    mov word [rsi],0x0248
    mov eax,r13d
    shl eax,10
    add eax,6
    mov [rsi+2],ax
    mov eax,[x_window]
    mov [rsi+4],eax
    mov eax,[x_gc]
    mov [rsi+8],eax
    mov word [rsi+12],SCREEN_WIDTH
    mov [rsi+14],r13w
    mov word [rsi+16],0
    mov [rsi+18],bx
    mov dword [rsi+20],0x1800
    mov edx,24
    call x_write
    test eax,eax
    jnz .lost
    lea rsi,[surface]
    mov eax,ebx
    shl eax,12
    add rsi,rax
    mov edx,r13d
    shl edx,12
    call x_write
    test eax,eax
    jnz .lost
    add ebx,r13d
    jmp .band
.sync:
    call x_sync
    test eax,eax
    jz .done
.lost:
    call x_close
    mov dword [screen_window],0
.done:
    pop r13
    pop r12
    pop rbx
    ret

native_screen_close:
    jmp x_close

; Input() takes what the server has sent since it last looked.
native_input:
    call x_events
    test eax,eax
    jz .done
    call x_close
    mov dword [screen_window],0
.done:
    ret

; A clock tick while the window is open: wait for the next 10 ms mark,
; then read the server's events and paint everything again after an Expose.
native_nap:
    mov eax,228                         ; clock_gettime(CLOCK_MONOTONIC)
    mov edi,1
    lea rsi,[now]
    syscall
    mov rax,[now]
    mov rcx,[next_tick]
    test rcx,rcx
    jz .restart
    sub rax,rcx
    cmp rax,1                           ; more than a second behind
    jle .advance
.restart:
    mov rax,[now]
    mov rcx,[now+8]
    mov [next_tick],rax
    mov [next_tick+8],rcx
.advance:
    mov rax,[next_tick+8]
    add rax,10000000
    cmp rax,1000000000
    jb .nanoseconds
    sub rax,1000000000
    inc qword [next_tick]
.nanoseconds:
    mov [next_tick+8],rax
.sleep:
    mov eax,230                         ; clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME)
    mov edi,1
    mov esi,1
    lea rdx,[next_tick]
    xor r10d,r10d
    syscall
    cmp eax,-4
    je .sleep
    call x_events
    test eax,eax
    jnz .lost
.expose:
    cmp dword [x_expose],0
    je .done
    mov dword [x_expose],0
    xor edi,edi
    xor esi,esi
    mov edx,SCREEN_WIDTH
    mov ecx,SCREEN_HEIGHT
    jmp native_screen_show
.lost:
    call x_close
    mov dword [screen_window],0
.done:
    ret
%endif
