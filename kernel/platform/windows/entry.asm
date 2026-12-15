%define TARGET_ID 2
%define WINDOWS
%include "host.inc"
extern GetStdHandle, GetConsoleMode, SetConsoleMode, ReadFile, WriteFile
extern GetLastError, ExitProcess
%ifndef COMPILER
extern SetConsoleCtrlHandler, FlushConsoleInputBuffer, GetCurrentProcess, GetCurrentThread
extern DuplicateHandle, SuspendThread, ResumeThread, GetThreadContext, SetThreadContext, Sleep
extern current_slot, preempt_entry, twin_begin, twin_end
extern GetEnvironmentVariableW, GetModuleHandleW, CreateEventW, SetEvent, CreateThread
extern WaitForSingleObject, CloseHandle, QueryPerformanceCounter, QueryPerformanceFrequency
extern SetProcessDPIAware, RegisterClassExW, LoadCursorW, AdjustWindowRect, CreateWindowExW
extern GetMessageW, TranslateMessage, DispatchMessageW, DefWindowProcW, BeginPaint, EndPaint
extern InvalidateRect, PostMessageW, DestroyWindow, PostQuitMessage, SetDIBitsToDevice
extern SetCapture, ReleaseCapture, GetKeyState
%endif

section .bss
alignb 8
input: resq 1
output: resq 1
errors: resq 1
mode: resd 1
raw_mode: resd 1
count: resd 1
changed: resb 1
console_out: resb 1
%ifndef COMPILER
alignb 16
context: resb 1232                      ; CONTEXT of the main thread
main_thread: resq 1
watching: resd 1
%endif

section .text
native_init:
    sub rsp,40
    mov ecx,-10
    call GetStdHandle
    mov [input],rax
    mov ecx,-11
    call GetStdHandle
    mov [output],rax
    mov ecx,-12
    call GetStdHandle
    mov [errors],rax
    mov rcx,[output]
    lea rdx,[count]
    call GetConsoleMode
    test eax,eax
    setnz [console_out]
    mov rcx,[input]
    lea rdx,[mode]
    call GetConsoleMode
    test eax,eax
    jz .done
    mov rcx,[input]
    mov edx,[mode]
    and edx,~7                  ; no line editing, echo or processed Ctrl+C
    or edx,0x200                ; VT input turns arrows into escape sequences
    mov [raw_mode],edx
    call SetConsoleMode
    test eax,eax
    jnz .raw
    mov rcx,[input]             ; older hosts still support Ctrl+P/Ctrl+N
    mov edx,[mode]
    and edx,~7
    mov [raw_mode],edx
    call SetConsoleMode
    test eax,eax
    jz .fail
.raw:
    mov byte [changed],1
%ifndef COMPILER
    ; Processed input turns Ctrl+C into a call on a new thread, which
    ; needs a handle to this one.
    call GetCurrentProcess
    mov [rsp+32],rax            ; borrow the frame for the pseudo handle
    call GetCurrentThread
    mov rdx,rax
    mov rcx,[rsp+32]
    mov r8,rcx
    lea r9,[main_thread]
    sub rsp,32
    mov qword [rsp+32],0
    mov qword [rsp+40],0
    mov qword [rsp+48],2        ; DUPLICATE_SAME_ACCESS
    call DuplicateHandle
    add rsp,32
    test eax,eax
    jz .fail
    xor ecx,ecx                 ; a parent may have left Ctrl+C ignored
    xor edx,edx
    call SetConsoleCtrlHandler
    lea rcx,[on_control]
    mov edx,1
    call SetConsoleCtrlHandler
    test eax,eax
    jz .fail
%endif
    xor eax,eax
.done:
    add rsp,40
    ret
.fail:
    mov eax,-1
    jmp .done

native_restore:
    cmp byte [changed],0
    je .done
    sub rsp,40
    mov rcx,[input]
    mov edx,[mode]
    call SetConsoleMode
    add rsp,40
    test eax,eax
    jnz .done
    mov ebx,1
.done:
    ret

%ifndef COMPILER
; Ctrl+C or Ctrl+Break, on a thread of its own. While the kernel has not
; taken the key, send the main thread to yield whenever it runs a process's
; own code, and look again every 10 ms. One thread watches at a time.
on_control:
    cmp ecx,1
    ja .other
    push rbx
    push rsi
    sub rsp,40
    mov dword [break_flag],1
.claim:
    mov eax,1
    xchg eax,[watching]
    test eax,eax
    jnz .leave
.watch:
    cmp dword [break_flag],0
    je .release
    call redirect
    mov ecx,10
    call Sleep
    jmp .watch
.release:
    mov dword [watching],0
    cmp dword [break_flag],0    ; a key that came as this thread let go
    jne .claim
.leave:
    add rsp,40
    pop rsi
    pop rbx
    mov eax,1
    ret
.other:
    xor eax,eax
    ret

redirect:
    sub rsp,40
    cmp dword [current_slot],0
    je .done
    mov rcx,[main_thread]
    call SuspendThread
    cmp eax,-1
    je .done
    mov dword [context+0x30],0x100001   ; CONTEXT_CONTROL
    mov rcx,[main_thread]
    lea rdx,[context]
    call GetThreadContext
    test eax,eax
    jz .resume
    cmp dword [current_slot],0
    je .resume
    mov rax,[context+0xf8]      ; Rip
    cmp rax,[twin_begin]
    jb .resume
    cmp rax,[twin_end]
    jae .resume
    mov rcx,[context+0x98]      ; Rsp
    sub rcx,136
    mov [rcx],rax
    mov [context+0x98],rcx
    mov rax,[preempt_entry]
    mov [context+0xf8],rax
    mov rcx,[main_thread]
    lea rdx,[context]
    call SetThreadContext
.resume:
    mov rcx,[main_thread]
    call ResumeThread
.done:
    add rsp,40
    ret

; The console reads keys with Ctrl+C as a character, and otherwise lets
; Ctrl+C interrupt. Discard what was typed before an interrupt.
native_typing:
    mov edx,[raw_mode]
    jmp switch_mode
native_listen:
    mov edx,[raw_mode]
    or edx,1                    ; ENABLE_PROCESSED_INPUT
switch_mode:
    cmp byte [changed],0
    je .done
    sub rsp,40
    mov rcx,[input]
    call SetConsoleMode
    add rsp,40
.done:
    ret
native_flush:
    cmp byte [changed],0
    je .done
    sub rsp,40
    mov rcx,[input]
    call FlushConsoleInputBuffer
    add rsp,40
.done:
    ret
%endif

native_read:
    sub rsp,40
    mov rcx,[input]
    lea rdx,[rx]
    mov r8d,BUFFER
    lea r9,[count]
    mov qword [rsp+32],0
    call ReadFile
    test eax,eax
    jnz .received
    call GetLastError
    cmp eax,109                 ; closed pipe = EOF
    setne al
    movzx eax,al
    neg eax
    jmp .done
.received:
    mov eax,[count]
.done:
    add rsp,40
    ret

native_stderr:
    mov rax,[errors]
    jmp write_bytes
native_stdout:
    mov rax,[output]
write_bytes:
    sub rsp,72
    mov [rsp+40],rax
    mov [rsp+48],rcx
    mov [rsp+56],edx
.retry:
    mov rcx,[rsp+40]
    mov rdx,[rsp+48]
    mov r8d,[rsp+56]
    lea r9,[count]
    mov qword [rsp+32],0
    call WriteFile
    test eax,eax
    jz .failed
    mov eax,[count]
    test eax,eax
    jz .failed
    add [rsp+48],rax
    sub [rsp+56],eax
    jnz .retry
    xor eax,eax
    add rsp,72
    ret
.failed:
    mov eax,-1
    add rsp,72
    ret

native_exit:
    sub rsp,32
    call ExitProcess

%ifndef COMPILER
; The screen in a window of its own thread, which paints the surface on
; request. SLURB_SCREEN=none keeps the surface without a window, and so
; does a failure to make one.
%define WM_DESTROY 0x0002
%define WM_CLOSE 0x0010
%define WM_PAINT 0x000f
%define WM_ERASEBKGND 0x0014
%define WM_SCREEN_CLOSE 0x8001          ; WM_APP + 1
%define WINDOW_STYLE 0x00ca0000         ; caption, system menu, minimize box
section .data
screen_variable: dw __utf16__("SLURB_SCREEN"),0
screen_none: dw __utf16__("none"),0
window_class_name: dw __utf16__("SlurbOSScreen"),0
window_title: dw __utf16__("SlurbOS screen"),0
align 4
bitmap_info:                            ; BITMAPINFOHEADER, top-down 32-bit
    dd 40, SCREEN_WIDTH, -SCREEN_HEIGHT
    dw 1, 32
    dd 0, 0, 0, 0, 0, 0
section .bss
alignb 8
window: resq 1
window_thread: resq 1
shift_held: resd 1                      ; Shift is down in the window
window_ready: resq 1
window_class: resb 80                   ; WNDCLASSEXW
paint: resb 72                          ; PAINTSTRUCT
window_rect: resd 4
screen_setting: resw 8
class_ready: resd 1
alignb 8
next_tick: resq 1
counter: resq 1
section .text
native_screen_open:
    push rbx
    sub rsp,48
    lea rcx,[screen_variable]
    lea rdx,[screen_setting]
    mov r8d,8
    call GetEnvironmentVariableW
    cmp eax,4
    jne .window
    lea rsi,[screen_setting]
    lea rdi,[screen_none]
    mov ecx,4
    repe cmpsw
    je .done
.window:
    call SetProcessDPIAware
    xor ecx,ecx
    xor edx,edx
    xor r8d,r8d
    xor r9d,r9d
    call CreateEventW
    test rax,rax
    jz .done
    mov [window_ready],rax
    xor ecx,ecx
    xor edx,edx
    lea r8,[window_main]
    xor r9d,r9d
    mov qword [rsp+32],0
    mov qword [rsp+40],0
    call CreateThread
    mov [window_thread],rax
    test rax,rax
    jz .ready
    mov rcx,[window_ready]
    mov edx,-1
    call WaitForSingleObject
.ready:
    mov rcx,[window_ready]
    call CloseHandle
    cmp qword [window],0
    jne .shown
    mov rcx,[window_thread]             ; no window: the thread has ended
    test rcx,rcx
    jz .done
    mov edx,-1
    call WaitForSingleObject
    mov rcx,[window_thread]
    call CloseHandle
    jmp .done
.shown:
    mov qword [next_tick],0
    mov dword [screen_window],1
.done:
    xor eax,eax
    add rsp,48
    pop rbx
    ret

native_screen_show:
    sub rsp,40
    mov rcx,[window]
    xor edx,edx
    xor r8d,r8d
    call InvalidateRect
    add rsp,40
    ret

native_screen_close:
    sub rsp,40
    mov rcx,[window]
    mov edx,WM_SCREEN_CLOSE
    xor r8d,r8d
    xor r9d,r9d
    call PostMessageW
    mov rcx,[window_thread]
    mov edx,-1
    call WaitForSingleObject
    mov rcx,[window_thread]
    call CloseHandle
    mov qword [window],0
    add rsp,40
    ret

; A clock tick while the window is open: wait for the next 10 ms mark of
; the performance counter. Sleep rounds up to the system's timer, so a
; late tick is followed by early ones until the clock has caught up.
; The window's thread queues input as it arrives.
native_input:
    ret

native_nap:
    push rbx
    sub rsp,32
    lea rcx,[counter]
    call QueryPerformanceFrequency
    mov rax,[counter]
    xor edx,edx
    mov ecx,100
    div rcx
    mov rbx,rax                         ; counts in 10 ms
    lea rcx,[counter]
    call QueryPerformanceCounter
    mov rax,[counter]
    mov rcx,[next_tick]
    test rcx,rcx
    jz .restart
    mov rdx,rax
    sub rdx,rcx
    imul r8,rbx,100                     ; more than a second behind
    cmp rdx,r8
    jg .restart
.wait:
    cmp rax,[next_tick]
    jge .due
    mov rax,[next_tick]
    sub rax,[counter]
    imul rax,rax,10
    xor edx,edx
    div rbx
    lea ecx,[rax+1]
    call Sleep
    lea rcx,[counter]
    call QueryPerformanceCounter
    mov rax,[counter]
    jmp .wait
.restart:
    mov [next_tick],rax
.due:
    add [next_tick],rbx
    add rsp,32
    pop rbx
    ret

; The window's thread: make the window, report it and run its messages.
window_main:
    push rbx
    sub rsp,144                         ; 12 arguments and a MSG at rsp+96
    cmp dword [class_ready],0
    jne .made
    xor ecx,ecx
    call GetModuleHandleW
    mov rbx,rax
    lea rdx,[window_class]
    mov dword [rdx],80
    lea rax,[window_procedure]
    mov [rdx+8],rax
    mov [rdx+24],rbx
    xor ecx,ecx
    mov edx,32512                       ; IDC_ARROW
    call LoadCursorW
    mov [window_class+40],rax
    lea rax,[window_class_name]
    mov [window_class+64],rax
    lea rcx,[window_class]
    call RegisterClassExW
    test eax,eax
    jz .failed
    mov dword [class_ready],1
.made:
    xor ecx,ecx
    call GetModuleHandleW
    mov rbx,rax
    lea rcx,[window_rect]
    mov dword [rcx],0
    mov dword [rcx+4],0
    mov dword [rcx+8],SCREEN_WIDTH
    mov dword [rcx+12],SCREEN_HEIGHT
    mov edx,WINDOW_STYLE
    xor r8d,r8d
    call AdjustWindowRect
    xor ecx,ecx
    lea rdx,[window_class_name]
    lea r8,[window_title]
    mov r9d,WINDOW_STYLE | 0x10000000   ; visible
    mov dword [rsp+32],0x80000000       ; CW_USEDEFAULT
    mov dword [rsp+40],0x80000000
    mov eax,[window_rect+8]
    sub eax,[window_rect]
    mov [rsp+48],rax
    mov eax,[window_rect+12]
    sub eax,[window_rect+4]
    mov [rsp+56],rax
    mov qword [rsp+64],0
    mov qword [rsp+72],0
    mov [rsp+80],rbx
    mov qword [rsp+88],0
    call CreateWindowExW
    mov [window],rax
.failed:
    mov rcx,[window_ready]
    call SetEvent
    cmp qword [window],0
    je .end
.message:
    lea rcx,[rsp+96]
    xor edx,edx
    xor r8d,r8d
    xor r9d,r9d
    call GetMessageW
    test eax,eax
    jle .end
    lea rcx,[rsp+96]
    call TranslateMessage
    lea rcx,[rsp+96]
    call DispatchMessageW
    jmp .message
.end:
    xor eax,eax
    add rsp,144
    pop rbx
    ret

; Pointer messages carry the buttons held after the event and a position
; that may lie outside the window while a button holds the capture. Keys
; come as characters, except the arrows and Delete, and Tab with Shift
; held, which the window tracks itself, is 137. Ctrl+C in the window is
; Ctrl+C for the kernel.
window_procedure:
    push rbx
    sub rsp,96
    mov rbx,rcx
    cmp edx,WM_PAINT
    je .paint
    cmp edx,0x200                       ; WM_MOUSEMOVE
    jb .keys
    cmp edx,0x208                       ; WM_MBUTTONUP
    jbe .pointer
.keys:
    cmp edx,0x102                       ; WM_CHAR
    je .character
    cmp edx,0x100                       ; WM_KEYDOWN
    je .key
    cmp edx,0x101                       ; WM_KEYUP
    je .key_up
    cmp edx,8                           ; WM_KILLFOCUS
    je .unfocused
    cmp edx,WM_ERASEBKGND
    je .erased
    cmp edx,WM_CLOSE                    ; only the kernel closes it
    je .handled
    cmp edx,WM_SCREEN_CLOSE
    je .destroy
    cmp edx,WM_DESTROY
    je .destroyed
    call DefWindowProcW
    jmp .out
.paint:
    lea rdx,[paint]
    call BeginPaint
    mov rcx,rax
    xor edx,edx
    xor r8d,r8d
    mov r9d,SCREEN_WIDTH
    mov qword [rsp+32],SCREEN_HEIGHT
    mov qword [rsp+40],0
    mov qword [rsp+48],0
    mov qword [rsp+56],0
    mov qword [rsp+64],SCREEN_HEIGHT
    lea rax,[surface]
    mov [rsp+72],rax
    lea rax,[bitmap_info]
    mov [rsp+80],rax
    mov qword [rsp+88],0
    call SetDIBitsToDevice
    mov rcx,rbx
    lea rdx,[paint]
    call EndPaint
    jmp .handled
.pointer:
    mov [rsp+80],edx
    xor eax,eax
    test r8d,1                          ; MK_LBUTTON
    jz .no_left
    or eax,1
.no_left:
    test r8d,2                          ; MK_RBUTTON
    jz .no_right
    or eax,2
.no_right:
    test r8d,0x10                       ; MK_MBUTTON
    jz .no_middle
    or eax,4
.no_middle:
    mov [pointer_buttons],eax
    movsx ecx,r9w
    mov edx,r9d
    sar edx,16
    call pointer_push
    cmp dword [rsp+80],0x200
    je .handled
    cmp dword [pointer_buttons],0
    je .release
    ; Hold the capture only while a button of the real mouse is down.
    ; Taking it makes Windows report where the real pointer is.
    mov ecx,1                           ; VK_LBUTTON
    call GetKeyState
    test ax,ax
    js .capture
    mov ecx,2                           ; VK_RBUTTON
    call GetKeyState
    test ax,ax
    js .capture
    mov ecx,4                           ; VK_MBUTTON
    call GetKeyState
    test ax,ax
    jns .handled
.capture:
    mov rcx,rbx
    call SetCapture
    jmp .handled
.release:
    call ReleaseCapture
    jmp .handled
.character:
    mov eax,r8d
    cmp eax,3
    je .break
    cmp eax,1
    jb .handled
    cmp eax,126
    ja .handled
    cmp eax,9
    jne .typed
    cmp dword [shift_held],0
    je .typed
    mov eax,137                         ; Shift+Tab
.typed:
    or eax,0x10000000
    call input_push
    jmp .handled
.key_up:
    cmp r8d,0x10                        ; VK_SHIFT
    jne .default
.unfocused:
    mov dword [shift_held],0
.default:
    call DefWindowProcW
    jmp .out
.break:
    mov dword [break_flag],1
    xor ecx,ecx
    xor edx,edx
    lea r8,[on_control]
    xor r9d,r9d                         ; CTRL_C_EVENT
    mov qword [rsp+32],0
    mov qword [rsp+40],0
    call CreateThread
    test rax,rax
    jz .handled
    mov rcx,rax
    call CloseHandle
    jmp .handled
.key:
    cmp r8d,0x10                        ; VK_SHIFT
    jne .arrows
    mov dword [shift_held],1
    jmp .handled
.arrows:
    mov eax,2
    cmp r8d,0x25                        ; VK_LEFT
    je .special
    mov eax,16
    cmp r8d,0x26                        ; VK_UP
    je .special
    mov eax,6
    cmp r8d,0x27                        ; VK_RIGHT
    je .special
    mov eax,14
    cmp r8d,0x28                        ; VK_DOWN
    je .special
    mov eax,127
    cmp r8d,0x2e                        ; VK_DELETE
    jne .handled
.special:
    or eax,0x10000000
    call input_push
    jmp .handled
.erased:
    mov eax,1
    jmp .out
.destroy:
    call DestroyWindow
    jmp .handled
.destroyed:
    xor ecx,ecx
    call PostQuitMessage
.handled:
    xor eax,eax
.out:
    add rsp,96
    pop rbx
    ret
%endif
