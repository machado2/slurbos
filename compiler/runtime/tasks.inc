; Tasks and per-thread executors. r13 is the current task record:
;   0 entry, 8 argument bytes, 16 outcome (zero while running), 24 cancel
;   request, 28 thread ID or pool completion, 32 executor, 40 waiting task,
;   48 next ready task, 56 stack mapping, 64 drop context, 192 runtime call
;   site, 200 saved stack pointer, 208 protection depth, 212 thread
;   outcome bits (1 failed, 2 abandoned, 4 worker done, 8 owner done), 216 linked cancellation token,
;   224 thread entry, 232 the handler a thread reports an abandoned failure
;   to (zero for the executable's), 240 result drop routine, 248 detached flag.
;   250 independent local root, 251 has entered, 252 pool root.
;   Prepared tasks store their variable argument block after the fixed record.
; Thread outcome state 4 marks a thread that finished. A record goes back
; to the heap when its handle is waited. A detached task's record is
; released by the next task to run, and the record of an abandoned thread
; once the thread has left it.
; The handle of a child started through an asynchronous reference entry
; has no stack. It holds the call storage instead: 64 argument copies,
; 232 success storage, 240 error slot, 248 storage form of the result.
; A local child runs on its own stack and the thread that started it. It
; switches only when a task waits, yields, sleeps or waits for a descriptor.
; An executor holds its thread's ready queue and readiness descriptor:
;   0 head, 8 tail, 16 pool load, 24 epoll descriptor plus one, 32 pending waits, 40 TID,
;   48 task of the last native call, 56 next executor, 64 scheduler flag,
;   65 pool worker, 72 a finished detached task, released by the next task to run.
; A spawned thread embeds its executor at bytes 80..175 of the record.
; The registry holds only live threads. Its lock protects insertion,
; callback lookup and unlinking, never user code or allocation.
; On Windows an executor also holds the bounds of its thread's own stack,
; 80 the base and 88 the limit, which the thread block names while a task
; without a mapped stack runs.
%define TASK_BYTES 256
%define EXEC_BYTES 96
%define STACK_BYTES (1024 * 1024)
section .bss
alignb 16
main_task: resb TASK_BYTES
main_exec: resb EXEC_BYTES
section .data
executors: dq main_exec
executor_lock: dd 0
align 8
graveyard: dq 0                        ; abandoned threads that finished
section .rodata
deadlock: db "panic: deadlock, every task is waiting",10,0
plain: db "panic: suspension in a thread without an executor",10,0
foreign: db "panic: native callback on a thread without a Slurb task",10,0
section .text
global sl_start,sl_spawn,sl_wait,sl_join,sl_yield,sl_abandon,sl_native_resume
global sl_start_async,sl_async_enter
global sl_thread_plain,sl_thread_exec,sl_cancelled,sl_cancel_with,sl_cancel_protect
global sl_sync_drive

; Windows finds the stack a thread runs on through its thread block when
; it delivers an exception, so a task switch names the stack of the task
; it enters there. native_bounds records the bounds of the thread's own
; stack in the executor in the given register. Other systems need neither.
%macro native_bounds 1
    %ifdef WINDOWS
        push rcx
        mov rcx,[gs:abs 8]
        mov [%1+80],rcx
        mov rcx,[gs:abs 16]
        mov [%1+88],rcx
        pop rcx
    %endif
%endmacro
; Leaving the task in r13 for the one in rax. Clobbers rcx and r8.
%macro adopt_stack 0
    %ifdef WINDOWS
        mov rcx,[r13+32]
        cmp qword [r13+56],0
        jne %%mapped
        mov r8,[gs:abs 16]
        mov [rcx+88],r8                ; the thread's own stack may have grown
%%mapped:
        mov r8,[rax+56]
        test r8,r8
        jz %%own
        add r8,4096
        mov [gs:abs 16],r8
        add r8,STACK_BYTES-4096
        mov [gs:abs 8],r8
        jmp %%named
%%own:
        mov r8,[rcx+80]
        mov [gs:abs 8],r8
        mov r8,[rcx+88]
        mov [gs:abs 16],r8
%%named:
    %endif
%endmacro

; Called once by _start with r13 at the main task.
tasks_init:
    lea rax,[main_exec]
    mov [r13+32],rax
    mov byte [rax+64],1
    native_bounds rax
    mov eax,186
    system
    mov [main_exec+40],eax
    ret

; Make an owned copy of argument slots before returning to the caller.
; The compiler has already checked the transfer or scoped loan.
%macro prepare 0
    shl ecx,4
    mov r8d,ecx
    add ecx,TASK_BYTES
    call sl_allocate
    mov [rax],rdx
    mov [rax+8],r8
    lea rdi,[rax+TASK_BYTES]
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
    system
    test rax,rax
    js .done
    push rax
    mov rdi,rax
    mov esi,4096
    xor edx,edx
    mov eax,10
    system
    test rax,rax
    jns .mapped
    pop rdi
    push rax
    mov esi,STACK_BYTES
    mov eax,11
    system
.mapped:
    pop rax
.done:
    ret

; start: enqueue the child on the current thread and return its handle.
global sl_submit
sl_submit:
    mov r10,[rsp]
    mov [r13+192],r10
    prepare
    mov byte [rax+252],1
    mov dword [rax+28],1
    jmp sl_start.mapped
sl_start_root:
    prepare
    mov byte [rax+250],1
    jmp sl_start.mapped
sl_start:
    mov r10,[rsp]
    mov [r13+192],r10
    prepare
.mapped:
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
    cmp byte [rax+252],0
    jne pool_queue
    push rax
    call make_ready
    pop rax
    ret
.failed:
    xchg rax,[rsp]
    call sl_free
    pop rax
    jmp io_error

task_start:
    mov byte [r13+251],1              ; the entry owns its arguments now
    call reap
    mov rax,r13
    xor ebp,ebp
    call run_task
    cmp byte [r13+252],0
    je .local
    call report_thread_failure
    jmp .reap
.local:
    cmp byte [r13+250],0
    je .scoped
    ; An independent root that failed after it was abandoned reports now.
    mov rax,[r13+16]
    mov rax,[rax+8]
    test rax,rax
    jz .scoped
    or dword [r13+212],1
    test dword [r13+212],2
    jz .scoped
    mov rdx,[r13+232]
    lea rcx,[entry_thread]
    call unhandled
.scoped:
    cmp byte [r13+248],0
    je .joined
.reap:
    mov rdx,[r13+32]
    mov [rdx+72],r13
    ; Even the last root must leave its stack to complete a join.
    ; Wake the pool dispatcher when no other task can reap it.
    cmp byte [rdx+65],0
    je .joined
    cmp qword [rdx],0
    jne .joined
    mov edi,[rdx-80+24]
    call pool_signal
.joined:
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
    adopt_stack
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
    jmp reap
.same:
    ret
.plain:
    lea rsi,[plain]
    call message
    mov edi,134
    jmp exit

; The handle's drop glue supplies the result destructor at offset 240.
; Only detached roots use it. A reference entry has already delivered
; its result. Preserve the scheduler's registers across user Drop hooks.
drop_outcome:
    push rbp
    mov rbp,rsp
    push rax
    push rbx
    push rcx
    push rdx
    push rsi
    push rdi
    push r8
    push r9
    push r10
    push r11
    push r12
    and rsp,-16
    mov rbx,[rax+16]
    test rbx,rbx
    jz .done
    mov rcx,[rax+240]
    mov rdx,[rax+64]
    mov rax,[rbx+8]
    test rax,rax
    jz .value
    call sl_release_error
    jmp .free
.value:
    test rcx,rcx
    jz .free
    mov rax,[rbx]
    call rcx
    mov rbx,[rbp-8]
    mov rbx,[rbx+16]
.free:
    mov rax,rbx
    call sl_free
.done:
    lea rsp,[rbp-88]
    pop r12
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdi
    pop rsi
    pop rdx
    pop rcx
    pop rbx
    pop rax
    pop rbp
    ret

; Release the stack, outcome cell and record a finished detached task
; left behind. It runs on the stack of the next task. Preserves rsi, rdi
; and r8-r10.
reap:
    mov rdx,[r13+32]
    mov rax,[rdx+72]
    test rax,rax
    jz .none
    mov qword [rdx+72],0
    push rdi
    push rsi
    push rax
    mov rdi,[rax+56]
    mov esi,STACK_BYTES
    mov eax,11
    system
    mov rax,[rsp]
    cmp byte [rax+252],0
    je .detached
    call pool_complete
    pop rax
    jmp .restore
.detached:
    call drop_outcome
    pop rax
    call sl_release
.restore:
    pop rsi
    pop rdi
.none:
    ret

; No task is ready: wait for a registered descriptor. rdx is the executor
; and is preserved.
idle:
    cmp qword [rdx+32],0
    je .deadlock
    mov r10,-1
    jmp .collect
.poll:
    xor r10d,r10d
.collect:
    push rdx
    push r10
    sub rsp,96
.wait:
    mov edi,[rdx+24]
    dec edi
    mov rsi,rsp
    mov edx,8
    mov r10,[rsp+96]
    mov eax,232
    system
    mov rdx,[rsp+104]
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
    mov rdx,[rsp+104]
    inc ecx
    jmp .event
.done:
    add rsp,104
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
    system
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
    system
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
    system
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
    ; A continuously ready task must not starve descriptor completions
    ; or the pool inbox just because the executor never goes idle.
    cmp qword [rdx+32],0
    je .ready
    call idle.poll
.ready:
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
    mov rdi,[rax+56]
    test rdi,rdi
    jz .released
    push rax
    mov esi,STACK_BYTES
    mov eax,11
    system
    pop rax
.released:
    ; The handle is consumed: its record and the call storage of an
    ; asynchronous child go back. The outcome belongs to the waiter. A
    ; cancellation token made in the task holds the record a while longer.
    mov rdx,rax
    mov rax,[rdx+224]
    call sl_free
    mov rax,rdx
    mov rdx,[rdx+16]
    call sl_release
    mov rax,rdx
    ret

; start on an imported function: rdx is its asynchronous reference entry,
; ecx the argument count, r8d a bit per borrowed argument, r9d the storage
; form of the result. The handle owns the call storage until completion.
sl_start_async:
    mov r10,[rsp]
    mov [r13+192],r10
    push rbx
    mov r10d,ecx
    mov r11d,r8d
    mov ecx,TASK_BYTES
    call sl_allocate
    mov rbx,rax
    mov [rbx+248],r9d
    mov rcx,[r13+32]
    mov [rbx+32],rcx
    lea rsi,[rsp+16]
    lea rdi,[rbx+64]
    mov ecx,r10d
    shl ecx,4
    rep movsb
    lea ecx,[r10*8+8]
    call sl_allocate
    mov [rbx+224],rax
    xor ecx,ecx
.slot:
    cmp ecx,r10d
    jae .enter
    mov esi,r10d                       ; the first argument is the highest
    sub esi,ecx
    dec esi
    shl esi,4
    lea rdi,[rbx+64+rsi]
    bt r11d,ecx
    jnc .owned
    mov rdi,[rdi]                      ; a borrow passes its referent
.owned:
    mov [rax+rcx*8],rdi
    inc ecx
    jmp .slot
.enter:
    mov r10,rdx
%ifdef WINDOWS
    ; The Windows convention: four registers, then the error slot and the
    ; continuation above 32 bytes the callee may use.
    mov rcx,r13
    mov rdx,rax
    xor r8d,r8d
    lea r9,[rbx+232]
    lea r11,[rbx+240]
    lea rax,[async_done]
    push rax
    push rbx
    push r11
    sub rsp,32
    call r10
    add rsp,56
%else
    mov rdi,r13
    mov rsi,rax
    xor edx,edx
    lea rcx,[rbx+232]
    lea r8,[rbx+240]
    lea rax,[async_done]
    push rax
    push rbx
    call r10
    add rsp,16
%endif
    mov rax,rbx
    pop rbx
    ret

; The continuation of such a child, entered with the platform convention
; on its thread: publish the outcome and wake the task that waits for it.
async_done:
    push rbx
%ifdef WINDOWS
    mov rbx,rcx
%else
    mov rbx,rdi
%endif
    mov rax,[rbx+240]
    test rax,rax
    jnz .failed
    mov ecx,[rbx+248]
    mov rax,[rbx+232]
    cmp ecx,6
    je .whole
    mov eax,eax
    cmp ecx,5
    je .whole
    cmp ecx,1
    jne .signed_byte
    movzx eax,al
.signed_byte:
    cmp ecx,2
    jne .word
    movsx eax,al
.word:
    cmp ecx,3
    jne .signed_word
    movzx eax,ax
.signed_word:
    cmp ecx,4
    jne .whole
    movsx eax,ax
.whole:
    call sl_success
    jmp .publish
.failed:
    call sl_failure
.publish:
    mov [rbx+16],rax
    mov rax,[rbx+40]
    test rax,rax
    jz .done
    call make_ready
.done:
    pop rbx
    ret

; The asynchronous reference entry of the sync entry in rax: call context
; rdi, slots rsi, generic rdx, success storage rcx, error slot r8 and the
; continuation at [rsp+8]. Queue a detached task of the caller's thread
; that runs the sync entry and resumes the continuation, and return. With
; no stack for the task, complete at once with the error.
sl_async_enter:
    push rbx
    push r12
    push r13
    mov r12,rax
%ifdef WINDOWS
    mov r13,rcx
    mov ecx,TASK_BYTES
    call sl_allocate
    mov rbx,rax
    lea rax,[async_body]
    mov [rbx],rax
    mov qword [rbx+8],0
    mov [rbx+64],r12
    mov [rbx+72],rdx
    mov [rbx+80],r8
    mov [rbx+88],r9
    mov rax,[rsp+64]
    mov [rbx+96],rax
    mov rax,[rsp+72]
    mov [rbx+104],rax
    mov rax,[rsp+80]
    mov [rbx+112],rax
%else
    mov r13,rdi
    push rcx
    mov ecx,TASK_BYTES
    call sl_allocate
    pop rcx
    mov rbx,rax
    lea rax,[async_body]
    mov [rbx],rax
    mov qword [rbx+8],0
    mov [rbx+64],r12
    mov [rbx+72],rsi
    mov [rbx+80],rdx
    mov [rbx+88],rcx
    mov [rbx+96],r8
    mov rax,[rsp+32]
    mov [rbx+104],rax
    mov rax,[rsp+40]
    mov [rbx+112],rax
%endif
    mov rax,[r13+32]
    mov [rbx+32],rax
    mov byte [rbx+248],1
    call map_stack
    test rax,rax
    js .failed
    mov [rbx+56],rax
    lea rdx,[rax+STACK_BYTES-72]
    mov [rbx+200],rdx
    xor ecx,ecx
    mov [rdx],rcx
    mov [rdx+8],rcx
    mov [rdx+16],rbx
    mov [rdx+24],rcx
    mov [rdx+32],rcx
    mov [rdx+40],rcx
    lea rcx,[task_start]
    mov [rdx+48],rcx
    mov rax,rbx
    call make_ready
    jmp .return
.failed:
    mov r8d,eax
    neg r8d
    mov eax,4
    xor edx,edx
    xor r9d,r9d
    xor r11d,r11d
    call occurrence
    mov rcx,[rbx+96]
    mov [rcx],rax
%ifdef WINDOWS
    mov rcx,[rbx+104]
    sub rsp,40
    call [rbx+112]
    add rsp,40
%else
    mov rdi,[rbx+104]
    call [rbx+112]
%endif
    mov rax,rbx
    call sl_free
.return:
    pop r13
    pop r12
    pop rbx
    ret
; The task behind an asynchronous entry. The sync entry stores the value
; or the error before the continuation runs.
async_body:
%ifdef WINDOWS
    sub rsp,56
    mov rcx,r13
    mov rdx,[r13+72]
    mov r8,[r13+80]
    mov r9,[r13+88]
    mov rax,[r13+96]
    mov [rsp+32],rax
    call [r13+64]
    mov rcx,[r13+104]
    call [r13+112]
    add rsp,56
%else
    sub rsp,8
    mov rdi,r13
    mov rsi,[r13+72]
    mov rdx,[r13+80]
    mov rcx,[r13+88]
    mov r8,[r13+96]
    call [r13+64]
    mov rdi,[r13+104]
    call [r13+112]
    add rsp,8
%endif
    xor eax,eax
    ret

; spawn: r9 is the thread entry the compiler selected for the target.
sl_spawn:
    mov r10,[rsp]
    mov [r13+192],r10
    call reap_threads
    prepare
    mov [rax+224],r9
    mov [rax+232],r11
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
    system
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
    system
    ud2
.release:
    push rax
    call release_stack
    pop rax
.failed:
    push rax
    mov rax,r13
    call sl_free
    pop rax
    pop r13
    jmp io_error

release_stack:
    mov rdi,[r13+56]
    mov esi,STACK_BYTES
    mov eax,11
    system
    ret

lock_executors:
    lock bts dword [executor_lock],0
    jnc .held
.wait:
    pause
    cmp dword [executor_lock],0
    jne .wait
    jmp lock_executors
.held:
    ret

; Thread entries. A target proven synchronous gets the plain entry, which
; records the thread for native callbacks but installs no scheduler.
sl_thread_exec:
    mov dl,1
    jmp thread_entry
sl_thread_plain:
    xor edx,edx
thread_entry:
    call register_executor
    mov rax,r13
    call run_task
    call report_thread_failure
    jmp finish_thread

report_thread_failure:
    mov rax,[r13+16]
    cmp qword [rax+8],0
    je .ok
    mov eax,1
    lock xadd [r13+212],eax
    test eax,2
    jz .ok
    mov rax,[r13+16]
    mov rax,[rax+8]
    mov rdx,[r13+232]
    lea rcx,[entry_thread]
    call unhandled
.ok:
    ret

register_executor:
    movzx r8d,dl
    mov eax,186
    system
    lea rdi,[r13+80]
    mov [rdi+40],eax
    call lock_executors
    mov rax,[executors]
    mov [rdi+56],rax
    mov [executors],rdi
    mov dword [executor_lock],0
    mov [rdi+64],r8b
    mov [r13+32],rdi
    native_bounds rdi
    ret

finish_thread:
    ; Independent local roots still belong to this worker. Finish them
    ; before closing the readiness descriptor and retiring their owner.
    call drain_executor
    call reap
    mov rbx,[r13+32]
    mov edi,[rbx+24]
    test edi,edi
    jz .closed
    dec edi
    mov eax,3
    system
.closed:
    call lock_executors
    lea rdx,[executors]
.unlink:
    mov rax,[rdx]
    cmp rax,rbx
    je .found
    lea rdx,[rax+56]
    jmp .unlink
.found:
    mov rax,[rbx+56]
    mov [rdx],rax
    mov dword [executor_lock],0
    ; A thread abandoned before it finished leaves its record to the
    ; next spawn or abandon, which runs after the thread is gone.
    mov eax,4
    lock xadd [r13+212],eax
    test eax,8
    jz .kept
    mov rdi,r13
    call bury
.kept:
    ret

; Link the thread record in rdi into the graveyard. Clobbers rax.
bury:
    mov rax,[graveyard]
.again:
    mov [rdi+48],rax
    lock cmpxchg [graveyard],rdi
    jne .again
    ret

; Release abandoned threads that have ended: the kernel clears a record's
; TID when its thread is gone. Preserves every register.
reap_threads:
    cmp qword [graveyard],0
    jne .some
    ret
.some:
    push rax
    push rbx
    push rcx
    push rdx
    push rsi
    push rdi
    push r11
    xor ebx,ebx
    xchg rbx,[graveyard]
.next:
    test rbx,rbx
    jz .done
    mov rdx,rbx
    mov rbx,[rbx+48]
    cmp dword [rdx+28],0
    je .gone
    mov rdi,rdx
    call bury
    jmp .next
.gone:
    push rdx
    mov rdi,[rdx+56]
    mov esi,STACK_BYTES
    mov eax,11
    system
    pop rax
    call drop_outcome
    call sl_release
    jmp .next
.done:
    pop r11
    pop rdi
    pop rsi
    pop rdx
    pop rcx
    pop rbx
    pop rax
    ret

; A thread handle dropped without wait. Report a failure once, whether the
; thread fails before or after it was abandoned.
sl_abandon:
    test rax,rax
    jz .done
    call reap_threads
    mov edx,2
    lock xadd [rax+212],edx
    test edx,1
    jz .reported
    push rax
    mov rdx,[rax+232]
    mov rax,[rax+16]
    mov rax,[rax+8]
    lea rcx,[entry_thread]
    call unhandled
    pop rax
.reported:
    cmp byte [rax+252],0
    jne pool_abandon
    ; Both sides must finish using the occurrence before a third thread
    ; can reclaim it. The second side to finish publishes the record.
    mov edx,8
    lock xadd [rax+212],edx
    test edx,4
    jz .done
    mov rdi,rax
    call bury
.done:
    ret

sl_join:
    cmp byte [rax+252],0
    jne pool_join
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
    xchg r13,[rsp]                     ; the waiting task suspends, not its thread
    call blocking
    test eax,eax
    jns .resume
    call sl_yield                      ; resource pressure cannot strand siblings
.resume:
    xchg r13,[rsp]
    jmp .wait
.done:
    call release_stack
    mov rdx,[r13+16]
    mov rax,r13
    call sl_release
    mov rax,rdx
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
    lea rsi,[r13+TASK_BYTES]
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

drain_executor:
.drain:
    mov rdx,[r13+32]
    cmp qword [rdx],0
    jne .others
    cmp qword [rdx+32],0
    je .done
    call idle
    jmp .drain
.others:
    mov rax,r13
    call make_ready
    call suspend
    jmp .drain
.done:
    ret

; The blocking entry of a callback that may suspend. rdx is the Slurb
; function and ecx its argument count; the arguments lie above the return
; address, as for sl_start. The callback runs as a task of the calling
; thread and is driven here until its value is available. The thread's
; other tasks and their pending waits are set aside meanwhile, so only the
; callback, the tasks it starts and the completions they wait for run.
sl_sync_drive:
    push rdx
    push rcx
    mov ecx,80
    call sl_allocate
    pop rcx
    pop rdx
    pop qword [rax]                    ; the return address
    mov [rax+8],rbx
    mov rbx,rax
    mov rax,[r13+32]
    mov r8,[rax]
    mov [rbx+16],r8
    mov r8,[rax+8]
    mov [rbx+24],r8
    mov r8d,[rax+24]
    mov [rbx+32],r8
    mov r8,[rax+32]
    mov [rbx+40],r8
    mov r8,[rax+48]
    mov [rbx+48],r8
    movzx r8d,byte [rax+64]
    mov [rbx+56],r8
    xor r8d,r8d
    mov [rax],r8
    mov [rax+8],r8
    mov [rax+24],r8d
    mov [rax+32],r8
    mov byte [rax+64],1
    call sl_start
    call sl_wait
    mov [rbx+64],rax
    ; Tasks the callback left behind finish before the native caller runs.
    call drain_executor
.restore:
    mov rdx,[r13+32]
    mov edi,[rdx+24]
    test edi,edi
    jz .closed
    dec edi
    mov eax,3
    system
    mov rdx,[r13+32]
.closed:
    mov r8,[rbx+16]
    mov [rdx],r8
    mov r8,[rbx+24]
    mov [rdx+8],r8
    mov r8,[rbx+32]
    mov [rdx+24],r8d
    mov r8,[rbx+40]
    mov [rdx+32],r8
    mov r8,[rbx+48]
    mov [rdx+48],r8
    mov r8,[rbx+56]
    mov [rdx+64],r8b
    mov r9,[rbx+64]
    push qword [rbx]
    mov rax,rbx
    mov rbx,[rbx+8]
    push r9
    call sl_free
    pop rax
    cmp qword [rax+8],0
    jne .failed
    mov rax,[rax]
    ret
.failed:
    ; No capture encloses a native boundary: the failure is reported there.
    mov rax,[rax+8]
    add rsp,8
    jmp sl_rethrow

; Native calls record their task at [executor+48]. A callback finds the
; current thread's executor and resumes that task in r13. Keeps the
; argument registers.
sl_native_resume:
    push rcx
    push r11
    mov eax,186
    system
    call lock_executors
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
    mov dword [executor_lock],0
    pop r11
    pop rcx
    ret
.foreign:
    mov dword [executor_lock],0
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
    mov rax,[rbp]
    mov rax,[rax+16]
    call sl_free                       ; the closure itself
    pop rcx
    pop rax
    pop rbp
    ret

; Blocking system calls. A call that may block its thread, such as file
; I/O or waiting for another thread, runs on a worker thread while the
; calling task is suspended, so the other tasks of its thread keep running.
; The completion wakes the task on its own thread through an event
; descriptor registered with that thread's executor. A thread without
; another ready or waiting task makes the call itself.
; A job is queued on its task's stack: 0 next, 8 system call, 16 rdi,
; 24 rsi, 32 rdx, 40 r10, 48 result, 56 event descriptor.
%define WORKER_LIMIT 32
%ifdef WINDOWS
    %define WORKER_STACK (256 * 1024)  ; opening a file converts its path there
%else
    %define WORKER_STACK (64 * 1024)
%endif
section .bss
alignb 8
job_head: resq 1
job_tail: resq 1
job_lock: resd 1
job_signal: resd 1                  ; changes on every submission
job_count: resd 1                   ; queued jobs
workers: resd 1                     ; started workers
resting: resd 1                     ; workers waiting for a job
section .text
%macro job_acquire 0
%%spin:
    mov ecx,1
    xchg ecx,[job_lock]
    test ecx,ecx
    jz %%held
    pause
    jmp %%spin
%%held:
%endmacro
%macro job_release 0
    mov dword [job_lock],0
%endmacro

; System call eax with rdi, rsi, rdx and r10. Result in rax. Preserves what
; a system call preserves. r13 is the calling task.
blocking:
    push rbx
    mov rbx,[r13+32]
    cmp byte [rbx+64],0
    je .direct
    mov rcx,[rbx]
    or rcx,[rbx+32]
    jz .direct
    push r8
    push r9
    push r10
    push rdi
    push rsi
    push rdx
    sub rsp,64
    mov [rsp+8],rax
    mov [rsp+16],rdi
    mov [rsp+24],rsi
    mov [rsp+32],rdx
    mov [rsp+40],r10
    xor edi,edi
    mov esi,0x80800                    ; EFD_CLOEXEC | EFD_NONBLOCK
    mov eax,290
    system
    test eax,eax
    js .unavailable
    mov [rsp+56],rax
    mov qword [rsp],0
    job_acquire
    ; Never leave a stack job queued with no worker. Initialize the first
    ; worker under the lock, before exposing the request to other threads.
    xor r11d,r11d
    cmp dword [workers],0
    jne .queue
    inc dword [workers]
    call start_worker
    test rax,rax
    js .rollback
    mov r11d,1
.queue:
    mov rax,[job_tail]
    test rax,rax
    jz .first
    mov [rax],rsp
    jmp .last
.first:
    mov [job_head],rsp
.last:
    mov [job_tail],rsp
    inc dword [job_signal]
    inc dword [job_count]
    xor eax,eax
    test r11d,r11d
    jnz .enough
    mov ecx,[job_count]
    cmp ecx,[resting]
    jbe .enough
    cmp dword [workers],WORKER_LIMIT
    jae .enough
    inc dword [workers]
    mov eax,1
.enough:
    job_release
    test eax,eax
    jz .wake
    call start_worker
.wake:
    lea rdi,[job_signal]
    mov esi,1                          ; FUTEX_WAKE
    mov edx,1
    mov eax,202
    system
    mov edi,[rsp+56]
    mov esi,1                          ; EPOLLIN
    call wait_fd
    test eax,eax
    jns .complete
.poll:                                 ; no readiness registration: poll
    mov edi,[rsp+56]
    lea rsi,[rsp]
    mov edx,8
    xor eax,eax
    system
    cmp rax,8
    je .complete
    call sl_yield                      ; let the matching producer run
    jmp .poll
.complete:
    mov edi,[rsp+56]
    mov eax,3
    system
    mov rax,[rsp+48]
.restore:
    add rsp,64
    pop rdx
    pop rsi
    pop rdi
    pop r10
    pop r9
    pop r8
    pop rbx
    ret
.rollback:
    job_release
    mov edi,[rsp+56]
    mov eax,3
    system
.unavailable:
    ; Do not fall back to a blocking syscall when another runnable task
    ; might be its only producer. File calls report IoError, joins retry.
    mov rax,-12
    jmp .restore
.direct:
    pop rbx
    system
    ret

; The caller reserved one worker. Release the reservation on failure,
; including the stack mapping if thread creation failed.
start_worker:
    xor edi,edi
    mov esi,WORKER_STACK
    mov edx,3
    mov r10d,0x22
    mov r8,-1
    xor r9d,r9d
    mov eax,9
    system
    test rax,rax
    js .failed
    lea rsi,[rax+WORKER_STACK]
    mov edi,0x50f00                    ; VM, FS, FILES, SIGHAND, THREAD, SYSVSEM
    xor edx,edx
    xor r10d,r10d
    xor r8d,r8d
    mov eax,56
    system
    test rax,rax
    jz worker
    js .unmap
    ret
.unmap:
    push rax
    lea rdi,[rsi-WORKER_STACK]
    mov esi,WORKER_STACK
    mov eax,11
    system
    pop rax
.failed:
    lock dec dword [workers]
    ret

worker:
    job_acquire
    mov rbx,[job_head]
    test rbx,rbx
    jz .rest
    mov rax,[rbx]
    mov [job_head],rax
    test rax,rax
    jnz .taken
    mov [job_tail],rax
.taken:
    dec dword [job_count]
    job_release
    mov rax,[rbx+8]
    mov rdi,[rbx+16]
    mov rsi,[rbx+24]
    mov rdx,[rbx+32]
    mov r10,[rbx+40]
    system
    mov [rbx+48],rax
    mov edi,[rbx+56]                   ; the record is the task's from here on
    push 1
    mov rsi,rsp
    mov edx,8
    mov eax,1
    system
    pop rax
    jmp worker
.rest:
    mov edx,[job_signal]
    inc dword [resting]
    job_release
    lea rdi,[job_signal]
    xor esi,esi                        ; FUTEX_WAIT
    xor r10d,r10d
    mov eax,202
    system
    job_acquire
    dec dword [resting]
    job_release
    jmp worker

; Main has returned. Unlink abandoned local roots whose entry has
; never run, then drop their owned closures without executing their
; bodies. A suspended task already owns its arguments on its stack.
discard_unstarted:
    lea rbx,[main_exec]
.next:
    mov rax,[rbx]
    test rax,rax
    jz .done
    cmp byte [rax+250],1
    jne .skip
    cmp byte [rax+248],1
    jne .skip
    cmp byte [rax+251],0
    jne .skip
    mov rcx,[rax+48]
    mov [rbx],rcx
    test rcx,rcx
    jnz .release
    lea rdx,[main_exec]
    xor ecx,ecx
    cmp rdx,rbx
    je .tail
    lea rcx,[rbx-48]
.tail:
    mov [rdx+8],rcx
.release:
    push rbx
    push rax
    mov rdi,[rax+56]
    mov esi,STACK_BYTES
    mov eax,11
    system
    mov rax,[rsp]
    mov rax,[rax+TASK_BYTES]
    push rax
    push rax
    call [rax+8]
    pop rax
    pop rax
    call sl_free
    pop rax
    call sl_release
    pop rbx
    jmp .next
.skip:
    lea rbx,[rax+48]
    jmp .next
.done:
    ret

; Executor.SubmitLocal: start an independent root on the current thread.
; Its handle may be awaited once or abandoned.
global sl_submit_local,sl_abandon_local
sl_submit_local:
    pop r10
    mov [r13+192],r10
    push r10
    jmp sl_start_root
sl_abandon_local:
    test rax,rax
    jz .done
    or dword [rax+212],2
    cmp qword [rax+16],0
    jne .finished
    mov byte [rax+248],1               ; its stack is reaped when it completes
    ret
.finished:
    push rbx
    mov rbx,rax
    mov rdi,[rbx+56]
    test rdi,rdi
    jz .unmapped
    mov esi,STACK_BYTES
    mov eax,11
    system
.unmapped:
    mov rax,[rbx+16]
    mov rax,[rax+8]
    test rax,rax
    jz .release
    mov rdx,[rbx+232]
    lea rcx,[entry_thread]
    call unhandled
.release:
    mov rax,rbx
    call drop_outcome
    call sl_release
    pop rbx
.done:
    ret

%include "pool.inc"

; A mutex is [state][value]: state 0 is free, 1 held and 2 held with
; waiters. Lock blocks the calling thread and returns the mutex in rax.
global sl_mutex_lock,sl_mutex_unlock
sl_mutex_lock:
    mov rdi,rax
    xor eax,eax
    mov edx,1
    lock cmpxchg [rdi],edx
    jz .held
.contend:
    mov eax,2
    xchg [rdi],eax
    test eax,eax
    jz .held
    push rdi
    push rdi
    xor esi,esi                        ; FUTEX_WAIT while the state is 2
    mov edx,2
    xor r10d,r10d
    mov eax,202
    system
    pop rdi
    pop rdi
    jmp .contend
.held:
    mov rax,rdi
    ret

; Release the mutex in rax and wake one waiter. A null guard is ignored.
sl_mutex_unlock:
    test rax,rax
    jz .done
    mov rdi,rax
    xor eax,eax
    xchg [rdi],eax
    cmp eax,2
    jne .done
    mov esi,1                          ; FUTEX_WAKE
    mov edx,1
    mov eax,202
    system
.done:
    ret
