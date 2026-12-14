; Executor.Submit roots have Thread handles and private guarded stacks.
; Up to eight persistent workers accept roots by outstanding count. Each
; has a dispatcher task with its own executor, a FIFO inbox and an event
; descriptor. Only that worker touches its ready list or resumes a task.
; Dispatcher offsets: 0 first, 8 last, 24 inbox event, 80 executor.
%define POOL_LIMIT 8
section .bss
alignb 16
pool_workers: resb TASK_BYTES * POOL_LIMIT
pool_size: resd 1
pool_lock: resd 1
section .text

; rax holds the prepared task. No failure is possible after publication.
pool_queue:
    push rbx
    push r12
    mov rbx,rax
    lea rax,[pool_lock]
    call sl_mutex_lock
    lea rsi,[pool_workers]
    mov ecx,[pool_size]
    mov edx,0x7fffffff
.scan:
    test ecx,ecx
    jz .full
    cmp [rsi+80+16],edx
    jae .next
    mov r12,rsi
    mov edx,[rsi+80+16]
    test edx,edx
    jz .enqueue
.next:
    add rsi,TASK_BYTES
    dec ecx
    jmp .scan
.full:
    cmp dword [pool_size],POOL_LIMIT
    jae .enqueue
    push r12
    mov r12,rsi
    call pool_create
    test rax,rax
    js .failed
    add rsp,8
    inc dword [pool_size]
.enqueue:
    lea rax,[r12+80]
    mov [rbx+32],rax
    lock inc dword [rax+16]
    mov rax,[r12+8]
    mov [r12+8],rbx
    test rax,rax
    jz .first
    mov [rax+48],rbx
    lea rax,[pool_lock]
    call sl_mutex_unlock
    jmp .done
.first:
    mov [r12],rbx
    lea rax,[pool_lock]
    call sl_mutex_unlock
    mov edi,[r12+24]
    call pool_signal
.done:
    mov rax,rbx
    pop r12
    pop rbx
    ret
.failed:
    pop r12
    cmp dword [pool_size],0
    jne .enqueue
    push rax
    lea rax,[pool_lock]
    call sl_mutex_unlock
    mov rdi,[rbx+56]
    mov esi,STACK_BYTES
    mov eax,11
    system
    mov rax,rbx
    call sl_free
    pop rax
    pop r12
    pop rbx
    jmp io_error

; Reserve the inbox, readiness set and guarded supervisor stack before
; publishing a worker. On failure retain the existing pool and roll back.
pool_create:
    xor edi,edi
    mov esi,0x80800
    mov eax,290
    system
    test rax,rax
    js .return
    mov [r12+24],eax
    mov edi,0x80000
    mov eax,291
    system
    test rax,rax
    js .event
    inc eax
    mov [r12+80+24],eax
    call map_stack
    test rax,rax
    js .epoll
    lea rsi,[rax+STACK_BYTES]
    mov edi,0x50f00
    xor edx,edx
    xor r10d,r10d
    xor r8d,r8d
    mov eax,56
    system
    test rax,rax
    jz pool_worker
    jns .return
    push rax
    lea rdi,[rsi-STACK_BYTES]
    mov esi,STACK_BYTES
    mov eax,11
    system
    pop rax
.epoll:
    push rax
    mov edi,[r12+80+24]
    dec edi
    mov eax,3
    system
    pop rax
.event:
    push rax
    mov edi,[r12+24]
    mov eax,3
    system
    pop rax
.return:
    ret

pool_worker:
    xor ebp,ebp
    xor r14d,r14d
    xor r15d,r15d
    mov r13,r12
    mov byte [r13+80+65],1
    mov dl,1
    call register_executor
.wait:
    mov edi,[r13+24]
    mov esi,1
    call wait_fd
    test eax,eax
    js sl_Platform.Abort
    push 0
.read:
    mov edi,[r13+24]
    mov rsi,rsp
    mov edx,8
    xor eax,eax
    system
    cmp rax,-4
    je .read
    add rsp,8
    cmp eax,8
    jne sl_Platform.Abort
    lea rax,[pool_lock]
    call sl_mutex_lock
    mov rbx,[r13]
    mov qword [r13],0
    mov qword [r13+8],0
    lea rax,[pool_lock]
    call sl_mutex_unlock
.drain:
    test rbx,rbx
    jz .wait
    mov rax,rbx
    mov rbx,[rbx+48]
    call make_ready
    jmp .drain

pool_signal:
    push 1
.again:
    mov rsi,rsp
    mov edx,8
    mov eax,1
    system
    cmp rax,-4
    je .again
    add rsp,8
    cmp eax,8
    jne sl_Platform.Abort
    ret

; The completion word at 28 has exactly one owner and one producer.
; 1 pending, 0 completed, -1 abandoned, 2 blocking join, 3+fd waiting
; executor. Publication is the producer's last access, except when the
; owner already abandoned it. Both sides finish reporting failures first.
pool_complete:
    mov rdx,[rax+32]
    lock dec dword [rdx+16]
    xor edx,edx
    xchg edx,[rax+28]
    cmp edx,1
    je .done
    test edx,edx
    js pool_discard
    cmp edx,2
    je .wake
    lea edi,[rdx-3]
    jmp pool_signal
.wake:
    lea rdi,[rax+28]
    mov esi,1
    mov edx,1
    mov eax,202
    system
.done:
    ret

pool_abandon:
    mov edx,-1
    xchg edx,[rax+28]
    test edx,edx
    jz pool_discard
    ret
pool_discard:
    call drop_outcome
    jmp sl_release

; A worker waiting for another root must keep dispatching, including
; when that root is assigned to the same worker. Use one event only for
; a live wait. If no descriptor is available, yield until completion.
pool_join:
    push rbx
    mov rbx,rax
    cmp dword [rbx+28],0
    je .done
    mov rdx,[r13+32]
    cmp byte [rdx+64],0
    je .plain
    xor edi,edi
    mov esi,0x80800
    mov eax,290
    system
    test rax,rax
    js .yield
    mov edi,eax
    lea edx,[rax+3]
    mov eax,1
    lock cmpxchg [rbx+28],edx
    jne .close
    mov esi,1
    call wait_fd
    test eax,eax
    jns .close
    ; A registration failed after reserving the notification. Consume
    ; the producer's write before closing, even if completion is visible.
    push 0
.poll:
    mov rsi,rsp
    mov edx,8
    xor eax,eax
    system
    cmp eax,8
    je .read
    push rdi
    call sl_yield
    pop rdi
    jmp .poll
.read:
    add rsp,8
.close:
    mov eax,3
    system
    jmp .done
.yield:
    call sl_yield
    cmp dword [rbx+28],0
    jne .yield
    jmp .done
.plain:
    mov edx,2
    mov eax,1
    lock cmpxchg [rbx+28],edx
    jne .done
.wait:
    lea rdi,[rbx+28]
    xor esi,esi
    mov edx,2
    xor r10d,r10d
    mov eax,202
    system
    cmp dword [rbx+28],0
    jne .wait
.done:
    mov rdx,[rbx+16]
    mov rax,rbx
    call sl_release
    mov rax,rdx
    pop rbx
    ret
