; Resumable descriptor I/O. A Pipe is a connected pair of nonblocking local
; stream sockets: [0] the reading end, [4] the writing end, -1 once closed.
; Operations that would block register the descriptor with the executor
; and suspend the task, so other tasks on the thread keep running.
section .text
global sl_pipe_open,sl_pipe_write,sl_pipe_read,sl_pipe_close,sl_pipe_reset,sl_pipe_drop
global sl_sleep,sl_thread_id

sl_pipe_open:
    mov r10,[rsp]
    mov [r13+192],r10
    mov ecx,8
    call sl_allocate
    push rax
    mov edi,1                          ; AF_UNIX
    mov esi,0x80801                    ; SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC
    xor edx,edx
    mov r10,rax
    mov eax,53
    system
    test eax,eax
    js .failed
    pop rax
    ret
.failed:
    pop rdx
    jmp io_error

; Write the text at [rsp+8] to the pipe at [rsp+24].
sl_pipe_write:
    mov r10,[rsp]
    mov [r13+192],r10
    mov rax,[rsp+24]
    mov edi,[rax+4]
    mov eax,-32                        ; EPIPE after Close
    test edi,edi
    js io_error
    mov rax,[rsp+8]
    mov edx,[rax]
    lea rsi,[rax+4]
.more:
    test edx,edx
    jz .done
    mov r10d,0x4000                    ; MSG_NOSIGNAL
    xor r8d,r8d
    xor r9d,r9d
    mov eax,44
    system
    cmp eax,-4
    je .more
    cmp eax,-11
    je .wait
    test rax,rax
    js io_error
    add rsi,rax
    sub edx,eax
    jmp .more
.wait:
    push rsi
    mov esi,4                          ; EPOLLOUT
    call wait_fd
    pop rsi
    test eax,eax
    js io_error
    jmp .more
.done:
    ret

; Read the pipe at [rsp+8] to end of input as strict UTF-8 text.
sl_pipe_read:
    mov r10,[rsp]
    mov [r13+192],r10
    mov rax,[rsp+8]
    mov edi,[rax]
    mov ebx,8                          ; strict text, keep the descriptor
    jmp read_descriptor

; Close the writing end: the reader sees end of input.
sl_pipe_close:
    mov rax,[rsp+8]
close_writer:
    mov edi,[rax+4]
    test edi,edi
    js .done
    mov dword [rax+4],-1
    mov eax,3
    system
.done:
    ret

; Make the reader's next read fail: close the writing end while it holds
; unread data, which Linux reports to the peer as ECONNRESET.
sl_pipe_reset:
    mov rax,[rsp+8]
    push rax
    push 0
    mov edi,[rax]
    mov rsi,rsp
    mov edx,1
    mov r10d,0x4000
    xor r8d,r8d
    xor r9d,r9d
    mov eax,44
    system
    add rsp,8
    pop rax
    jmp close_writer

; Drop glue: rax is the pipe or null.
sl_pipe_drop:
    test rax,rax
    jz .done
    push rax
    mov edi,[rax]
    test edi,edi
    js .second
    mov eax,3
    system
.second:
    mov rax,[rsp]
    mov edi,[rax+4]
    test edi,edi
    js .closed
    mov eax,3
    system
.closed:
    pop rax
    jmp sl_free
.done:
    ret

; Timer.Sleep(milliseconds) at [rsp+8]: suspend on a monotonic timer.
sl_sleep:
    mov r10,[rsp]
    mov [r13+192],r10
    movsxd rax,dword [rsp+8]
    test rax,rax
    jg .timer
    jmp sl_yield
.timer:
    push rax
    mov edi,1                          ; CLOCK_MONOTONIC
    mov esi,0x80800                    ; TFD_NONBLOCK | TFD_CLOEXEC
    mov eax,283
    system
    test eax,eax
    js .failed
    pop rcx
    push rax
    sub rsp,32
    mov qword [rsp],0
    mov qword [rsp+8],0
    mov rax,rcx
    xor edx,edx
    mov ecx,1000
    div rcx
    mov [rsp+16],rax
    imul rdx,rdx,1000000
    mov [rsp+24],rdx
    mov edi,[rsp+32]
    xor esi,esi
    mov rdx,rsp
    xor r10d,r10d
    mov eax,286
    system
    add rsp,32
    test eax,eax
    js .close
    mov edi,[rsp]
    mov esi,1                          ; EPOLLIN
    call wait_fd
.close:
    pop rdi
    push rax
    mov eax,3
    system
    pop rax
    test eax,eax
    js io_error
    ret
.failed:
    pop rdx
    jmp io_error

sl_thread_id:
    mov eax,186
    system
    ret
