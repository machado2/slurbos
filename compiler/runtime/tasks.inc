; Tasks and per-thread executors. r13 is the current task record:
;   0 entry, 8 argument bytes, 16 outcome (zero while running), 24 cancel
;   request, 28 Linux TID of a thread, 32 executor, 40 waiting task,
;   48 next ready task, 56 stack mapping, 64 arguments, 192 runtime call
;   site, 200 saved stack pointer, 208 protection depth, 212 thread
;   outcome state (1 failed, 2 abandoned), 216 linked cancellation token,
;   224 thread entry.
; A local child runs on its own stack and the thread that started it. It
; switches only when a task waits, yields, sleeps or waits for a descriptor.
; An executor holds its thread's ready queue and readiness descriptor:
;   0 head, 8 tail, 24 epoll descriptor plus one, 32 pending waits, 40 TID,
;   48 task of the last native call, 56 next executor, 64 scheduler flag.
%define TASK_BYTES 256
%define EXEC_BYTES 80
%define STACK_BYTES (1024 * 1024)
section .bss
alignb 16
main_task: resb TASK_BYTES
main_exec: resb EXEC_BYTES
section .data
executors: dq main_exec
section .rodata
deadlock: db "panic: deadlock, every task is waiting",10,0
plain: db "panic: suspension in a thread without an executor",10,0
foreign: db "panic: native callback on a thread without a Slurb task",10,0
section .text
global sl_start,sl_spawn,sl_wait,sl_join,sl_yield,sl_abandon,sl_native_resume
global sl_thread_plain,sl_thread_exec,sl_cancelled,sl_cancel_with,sl_cancel_protect

; Called once by _start with r13 at the main task.
tasks_init:
    lea rax,[main_exec]
    mov [r13+32],rax
    mov byte [rax+64],1
    mov eax,186
    syscall
    mov [main_exec+40],eax
    ret

; Make an owned copy of argument slots before returning to the caller.
; The compiler has already checked the transfer or scoped loan.
%macro prepare 0
    shl ecx,4
    mov r8d,ecx
    mov ecx,TASK_BYTES
    call sl_allocate
    mov [rax],rdx
    mov [rax+8],r8
    lea rdi,[rax+64]
    lea rsi,[rsp+8]
    mov ecx,r8d
    rep movsb
%endmacro

; Map a stack with an inaccessible lowest page. Result in rax or -errno.
map_stack:
    xor edi,edi
    mov esi,STACK_BYTES
    mov edx,3
    mov r10d,0x22
    mov r8,-1
    xor r9d,r9d
    mov eax,9
    syscall
    test rax,rax
    js .done
    push rax
    mov rdi,rax
    mov esi,4096
    xor edx,edx
    mov eax,10
    syscall
    pop rax
.done:
    ret

; start: enqueue the child on the current thread and return its handle.
sl_start:
    mov r10,[rsp]
    mov [r13+192],r10
    prepare
    push rax
    call map_stack
    test rax,rax
    js .failed
    mov rdx,rax
    pop rax
    mov [rax+56],rdx
    mov rcx,[r13+32]
    mov [rax+32],rcx
    ; The first switch pops six registers and returns into task_start.
    lea rdx,[rdx+STACK_BYTES-72]
    mov [rax+200],rdx
    xor ecx,ecx
    mov [rdx],rcx
    mov [rdx+8],rcx
    mov [rdx+16],rax
    mov [rdx+24],rcx
    mov [rdx+32],rcx
    mov [rdx+40],rcx
    lea rcx,[task_start]
    mov [rdx+48],rcx
    push rax
    call make_ready
    pop rax
    ret
.failed:
    pop rdx
    jmp io_error

task_start:
    mov rax,r13
    xor ebp,ebp
    call run_task
    mov rax,[r13+40]
    test rax,rax
    jz .gone
    call make_ready
.gone:
    call suspend
    ud2

; Append the task in rax to its executor's ready queue.
make_ready:
    mov rdx,[rax+32]
    mov qword [rax+48],0
    mov rcx,[rdx+8]
    test rcx,rcx
    jz .first
    mov [rcx+48],rax
    jmp .last
.first:
    mov [rdx],rax
.last:
    mov [rdx+8],rax
    ret

; Leave the current task without requeueing it and run the next ready
; one. Returns when the current task is made ready and scheduled again.
; Preserves rbx, rbp and r12-r15, like an ordinary call.
suspend:
    mov rdx,[r13+32]
    cmp byte [rdx+64],0
    je .plain
.pick:
    mov rax,[rdx]
    test rax,rax
    jnz .run
    call idle
    jmp .pick
.run:
    mov rcx,[rax+48]
    mov [rdx],rcx
    test rcx,rcx
    jnz .switch
    mov qword [rdx+8],0
.switch:
    cmp rax,r13
    je .same
    push rbp
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov [r13+200],rsp
    mov r13,rax
    mov rsp,[r13+200]
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    pop rbp
.same:
    ret
.plain:
    lea rsi,[plain]
    call message
    mov edi,134
    jmp exit

; No task is ready: wait for a registered descriptor. rdx is the executor
; and is preserved.
idle:
    cmp qword [rdx+32],0
    je .deadlock
    push rdx
    sub rsp,96
.wait:
    mov edi,[rdx+24]
    dec edi
    mov rsi,rsp
    mov edx,8
    mov r10,-1
    mov eax,232
    syscall
    mov rdx,[rsp+96]
    cmp eax,-4
    je .wait
    test eax,eax
    js .deadlock
    xor ecx,ecx
.event:
    cmp ecx,eax
    jae .done
    imul r8d,ecx,12
    push rax
    push rcx
    mov rax,[rsp+16+r8+4]
    dec qword [rdx+32]
    call make_ready
    pop rcx
    pop rax
    mov rdx,[rsp+96]
    inc ecx
    jmp .event
.done:
    add rsp,96
    pop rdx
    ret
.deadlock:
    lea rsi,[deadlock]
    call message
    mov edi,134
    jmp exit

; Suspend until descriptor edi reports the epoll events in esi. Preserves
; rsi, rdi, rdx and r8-r10 for the read and write loops. eax is zero or
; -errno from registration.
wait_fd:
    push rbx
    push rsi
    push rdi
    push rdx
    push r8
    push r9
    push r10
    mov rbx,[r13+32]
    cmp dword [rbx+24],0
    jne .have
    push rdi
    push rsi
    mov edi,0x80000
    mov eax,291
    syscall
    pop rsi
    pop rdi
    test eax,eax
    js .done
    inc eax
    mov [rbx+24],eax
.have:
    sub rsp,16
    or esi,0x40000000                  ; EPOLLONESHOT
    mov [rsp],esi
    mov [rsp+4],r13
    mov edx,edi
    mov edi,[rbx+24]
    dec edi
    mov esi,1
    mov r10,rsp
    mov eax,233
    syscall
    test eax,eax
    js .registered
    inc qword [rbx+32]
    call suspend
    mov edi,[rbx+24]
    dec edi
    mov esi,2
    mov edx,[rsp+48]
    xor r10d,r10d
    mov eax,233
    syscall
    xor eax,eax
.registered:
    add rsp,16
.done:
    pop r10
    pop r9
    pop r8
    pop rdx
    pop rdi
    pop rsi
    pop rbx
    ret

sl_yield:
    mov rdx,[r13+32]
    cmp qword [rdx],0
    je .empty
    mov rax,r13
    call make_ready
    call suspend
.empty:
    ret

; wait on a local child: suspend until it completes, then release its stack.
sl_wait:
    cmp qword [rax+16],0
    jne .done
    mov [rax+40],r13
    push rax
    call suspend
    pop rax
.done:
    push rax
    mov rdi,[rax+56]
    mov esi,STACK_BYTES
    mov eax,11
    syscall
    pop rax
    mov rax,[rax+16]
    ret

; spawn: r9 is the thread entry the compiler selected for the target.
sl_spawn:
    mov r10,[rsp]
    mov [r13+192],r10
    prepare
    mov [rax+224],r9
    push r13
    mov r13,rax
    call map_stack
    test rax,rax
    js .failed
    mov [r13+56],rax
    lea rsi,[rax+STACK_BYTES]
    lea rdx,[r13+28]
    mov r10,rdx
    ; VM, FS, FILES, SIGHAND, THREAD, SYSVSEM, PARENT_SETTID, CHILD_CLEARTID
    mov edi,0x350f00
    mov eax,56
    syscall
    test rax,rax
    jz .child
    js .release
    mov rax,r13
    pop r13
    ret
.child:
    xor ebp,ebp
    xor r14d,r14d
    xor r15d,r15d
    call [r13+224]
    xor edi,edi
    mov eax,60
    syscall
    ud2
.release:
    push rax
    call release_stack
    pop rax
.failed:
    pop r13
    jmp io_error

release_stack:
    mov rdi,[r13+56]
    mov esi,STACK_BYTES
    mov eax,11
    syscall
    ret

; Thread entries. A target proven synchronous gets the plain entry, which
; records the thread for native callbacks but installs no scheduler.
sl_thread_exec:
    mov dl,1
    jmp thread_entry
sl_thread_plain:
    xor edx,edx
thread_entry:
    mov ecx,EXEC_BYTES
    call sl_allocate
    mov [rax+64],dl
    mov [r13+32],rax
    mov rdi,rax
    mov eax,186
    syscall
    mov [rdi+40],eax
    mov rax,[executors]
.publish:
    mov [rdi+56],rax
    lock cmpxchg [executors],rdi
    jne .publish
    mov rax,r13
    call run_task
    mov rax,[r13+16]
    cmp qword [rax+8],0
    je .ok
    mov eax,1
    lock xadd [r13+212],eax
    test eax,2
    jz .ok
    mov rax,[r13+16]
    mov rax,[rax+8]
    call print_report
.ok:
    ret

; A thread handle dropped without wait. Report a failure once, whether the
; thread fails before or after it was abandoned.
sl_abandon:
    test rax,rax
    jz .done
    mov edx,2
    lock xadd [rax+212],edx
    test edx,1
    jz .done
    mov rax,[rax+16]
    mov rax,[rax+8]
    jmp print_report
.done:
    ret

sl_join:
    push r13
    mov r13,rax
.wait:
    mov edx,[r13+28]
    test edx,edx
    jz .done
    lea rdi,[r13+28]
    xor esi,esi                        ; FUTEX_WAIT, kernel clears and wakes
    xor r10d,r10d
    mov eax,202
    syscall
    jmp .wait
.done:
    call release_stack
    mov rax,[r13+16]
    pop r13
    ret

run_task:
    push rbp
    mov rbp,rsp
    push r13
    push r14
    push r15
    sub rsp,8
    mov r13,rax
    xor r14d,r14d
    push r14
    push rbp
    lea rdx,[.error]
    push rdx
    push r15
    mov r15,rsp
    mov rcx,[r13+8]
    sub rsp,rcx
    mov rdi,rsp
    lea rsi,[r13+64]
    rep movsb
    call [r13]
.returned:
    call sl_success
    jmp .save
.error:
    call sl_failure
.save:
    mov [r13+16],rax
    lea rsp,[rbp-24]
    pop r15
    pop r14
    pop r13
    pop rbp
    ret

; Native calls record their task at [executor+48]. A callback finds the
; current thread's executor and resumes that task in r13. Keeps the
; argument registers.
sl_native_resume:
    push rcx
    push r11
    mov eax,186
    syscall
    mov r13,[rel executors]
.find:
    test r13,r13
    jz .foreign
    cmp [r13+40],eax
    je .found
    mov r13,[r13+56]
    jmp .find
.found:
    mov r13,[r13+48]
    test r13,r13
    jz .foreign
    pop r11
    pop rcx
    ret
.foreign:
    lea rsi,[foreign]
    call message
    mov edi,134
    jmp exit

; Cancellation is observable when the task or its linked token has a
; request and no protection is active. Result in eax.
sl_cancelled:
    xor eax,eax
    cmp dword [r13+208],0
    jne .done
    mov eax,[r13+24]
    mov rdx,[r13+216]
    test rdx,rdx
    jz .done
    or eax,[rdx+24]
.done:
    ret

; Cancellation.With(token, f) and Cancellation.Protect(f). The closure is
; at [rsp+8], the token at [rsp+24]. Both restore the previous state and
; drop the closure on every exit, then return f's value or rethrow.
sl_cancel_with:
    push rbp
    mov rbp,rsp
    push qword [r13+216]
    mov rax,[rbp+32]
    mov [r13+216],rax
    call cancel_call
    pop rdx
    mov [r13+216],rdx
    pop rbp
    test rcx,rcx
    jnz sl_rethrow
    ret
sl_cancel_protect:
    push rbp
    mov rbp,rsp
    push rax
    inc dword [r13+208]
    call cancel_call
    dec dword [r13+208]
    pop rdx
    pop rbp
    test rcx,rcx
    jnz sl_rethrow
    ret
; Call the closure at [rbp+16] of the caller under a capture. Result in
; rax with rcx zero, or the occurrence in rax with rcx nonzero.
cancel_call:
    push rbp
    mov rbp,rsp
    push r14
    push rbp
    lea rax,[.failed]
    push rax
    push r15
    mov r15,rsp
    mov rax,[rbp]
    mov rax,[rax+16]
    push rax
    push rax
    call [rax]
    add rsp,16
    pop r15
    add rsp,24
    xor ecx,ecx
    jmp .drop
.failed:
    mov ecx,1
.drop:
    push rax
    push rcx
    mov rax,[rbp]
    mov rax,[rax+16]
    call [rax+8]
    pop rcx
    pop rax
    pop rbp
    ret
