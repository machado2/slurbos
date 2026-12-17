; The Linux system calls the runtime uses, over kernel32. os_call takes the
; call number in eax and arguments in rdi, rsi, rdx, r10, r8 and r9, and
; returns the value or a negative Linux error number in rax. It preserves
; every other register.
;
; A descriptor is an index into a table of objects:
;   file    0 kind 1, 8 handle
;   socket  0 kind 2, 8 the other end or zero once that is closed, 16 the
;           bytes sent to this end, 24 first unread byte, 28 unread count,
;           32 a pending reset, 40 the pair's allocation
;   event   0 kind 3, 8 counter
;   timer   0 kind 4, 8 deadline in microseconds or zero
;   epoll   0 kind 5, 8 registrations, 16 next epoll object
; A registration is 0 next, 8 descriptor, 12 wanted events (zero once
; reported: the runtime registers one-shot only), 16 the caller's data.
; Sockets, events and timers exist only inside the process, so one lock
; guards them and every change advances a generation word that waiting
; threads watch with WaitOnAddress.
%define FD_LIMIT 16384
%define SOCK_BYTES (256 * 1024)
%define PAIR_BYTES (4096 + 2 * SOCK_BYTES)
%define K_FILE 1
%define K_SOCK 2
%define K_EVENT 3
%define K_TIMER 4
%define K_EPOLL 5
extern ExitProcess,ExitThread,GetStdHandle,WriteFile,ReadFile,CreateFileW,CloseHandle,GetLastError
extern VirtualAlloc,VirtualFree,VirtualProtect,VirtualQuery
extern CreateThread,ResumeThread,GetCurrentThreadId,SwitchToThread
extern TlsAlloc,TlsGetValue,TlsSetValue
extern GetProcessHeap,HeapAlloc,HeapFree
extern QueryPerformanceCounter,QueryPerformanceFrequency
extern MultiByteToWideChar,WideCharToMultiByte,GetCommandLineW,GetEnvironmentVariableA
extern GetConsoleMode,SetConsoleOutputCP
extern WaitOnAddress,WakeByAddressSingle,WakeByAddressAll
extern LoadLibraryExA,GetProcAddress

section .bss
alignb 8
fds: resq FD_LIMIT
os_heap: resq 1
os_frequency: resq 1
os_epolls: resq 1
os_lock: resd 1
os_generation: resd 1
os_tls: resd 1
fd_hint: resd 1
alignb 8
os_standard: resq 2*3                  ; the objects of descriptors 0 to 2
section .rdata
heap_variable: db "SLURB_HEAP",0
absent: db "slurb: missing provider ",0
; Windows error numbers and the Linux ones reported for them.
os_errors:
    db 2,2, 3,2, 5,13, 6,9, 32,16, 80,17, 183,17, 87,22, 109,32, 232,32
    db 112,28, 206,36, 123,2, 0,5
section .text

; LOCAL(n): the n-th eight-byte scratch slot of the frame, 1 to 12.
%define LOCAL(n) rbp-104-8*(n)
os_call:
    push rbp
    mov rbp,rsp
    push rbx                           ; rbp-8
    push rcx
    push rdx                           ; rbp-24
    push rsi                           ; rbp-32
    push rdi                           ; rbp-40
    push r8                            ; rbp-48
    push r9                            ; rbp-56
    push r10                           ; rbp-64
    push r11
    push r12                           ; rbp-80
    push r13                           ; rbp-88
    push r14                           ; rbp-96
    push r15                           ; rbp-104
    sub rsp,104
    and rsp,-16
    sub rsp,64                         ; home space and four more arguments
    cmp eax,1
    je os_write
    test eax,eax
    jz os_read
    cmp eax,202
    je os_futex
    cmp eax,232
    je os_epoll_wait
    cmp eax,233
    je os_epoll_ctl
    cmp eax,44
    je os_write
    cmp eax,3
    je os_close
    cmp eax,2
    je os_open
    cmp eax,9
    je os_map
    cmp eax,10
    je os_protect
    cmp eax,11
    je os_unmap
    cmp eax,24
    je os_yield
    cmp eax,28
    je os_heap_pages
    cmp eax,53
    je os_pair
    cmp eax,56
    je os_clone
    cmp eax,60
    je os_exit
    cmp eax,186
    je os_thread_id
    cmp eax,231
    je os_exit_process
    cmp eax,283
    je os_timer
    cmp eax,286
    je os_timer_set
    cmp eax,290
    je os_event
    cmp eax,291
    je os_epoll
    mov rax,-38                        ; ENOSYS
os_done:
    lea rsp,[rbp-104]
    pop r15
    pop r14
    pop r13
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
    pop rbp
    ret
os_bad:
    call os_release
    mov rax,-9                         ; EBADF
    jmp os_done
; The last Windows error as a negative Linux error number.
os_error:
    call GetLastError
    lea rdx,[os_errors]
.seek:
    movzx ecx,byte [rdx]
    test ecx,ecx
    jz .found
    cmp ecx,eax
    je .found
    add rdx,2
    jmp .seek
.found:
    movzx eax,byte [rdx+1]
    neg rax
    jmp os_done

os_acquire:
    push rax
.spin:
    mov eax,1
    xchg [os_lock],eax
    test eax,eax
    jz .held
    pause
    jmp .spin
.held:
    pop rax
    ret
os_release:
    mov dword [os_lock],0
    ret
; Tell waiting threads that a descriptor changed. Called with the frame's
; stack, outside the lock. Preserves the registers Windows preserves.
os_notify:
    sub rsp,40
    lock inc dword [os_generation]
    lea rcx,[os_generation]
    call WakeByAddressAll
    add rsp,40
    ret
; The object of descriptor edi in rax, or zero. Called with the lock held.
os_object:
    xor eax,eax
    cmp edi,FD_LIMIT
    jae .none
    mov eax,edi
    lea rcx,[fds]
    mov rax,[rcx+rax*8]
.none:
    ret
; Give the object in rax the lowest free descriptor, in eax, or -EMFILE.
; Called with the lock held.
os_place:
    mov ecx,[fd_hint]
    lea rdx,[fds]
.seek:
    cmp ecx,FD_LIMIT
    jae .full
    cmp qword [rdx+rcx*8],0
    je .free
    inc ecx
    jmp .seek
.free:
    mov [rdx+rcx*8],rax
    lea eax,[rcx+1]
    mov [fd_hint],eax
    mov eax,ecx
    ret
.full:
    mov rax,-24
    ret
; A zeroed block of ecx bytes from the process heap, in rax or zero.
os_block:
    sub rsp,40
    mov r8d,ecx
    mov edx,8
    mov rcx,[os_heap]
    call HeapAlloc
    add rsp,40
    ret
; Release the block in rcx.
os_unblock:
    sub rsp,40
    mov r8,rcx
    xor edx,edx
    mov rcx,[os_heap]
    call HeapFree
    add rsp,40
    ret
; Microseconds on the performance counter, in rax.
os_now:
    sub rsp,56
    lea rcx,[rsp+32]
    call QueryPerformanceCounter
    mov rax,[rsp+32]
    mov ecx,1000000
    mul rcx
    div qword [os_frequency]
    add rsp,56
    ret
; The epoll events the object in rdx is ready for, in eax. Called with the
; lock held; a timer is judged by the caller. Preserves all but rax, rcx.
os_ready:
    mov eax,[rdx]
    cmp eax,K_SOCK
    je .sock
    cmp eax,K_EVENT
    je .event
    mov eax,5
    ret
.event:
    xor eax,eax
    cmp qword [rdx+8],0
    setne al
    ret
.sock:
    xor eax,eax
    mov rcx,[rdx+8]
    test rcx,rcx
    jz .both                           ; the other end is closed
    cmp dword [rcx+28],SOCK_BYTES
    jae .input
    or eax,4
.input:
    cmp dword [rdx+28],0
    jne .readable
    cmp dword [rdx+32],0
    je .done
.readable:
    or eax,1
.done:
    ret
.both:
    mov eax,5
    ret

; write and sendto: rdi descriptor, rsi bytes, rdx count.
os_write:
    mov rbx,rsi
    mov r12,rdx
    call os_acquire
    call os_object
    test rax,rax
    jz os_bad
    mov ecx,[rax]
    cmp ecx,K_SOCK
    je .sock
    cmp ecx,K_EVENT
    je .event
    cmp ecx,K_FILE
    jne os_bad
    mov rcx,[rax+8]
    call os_release
    ; A windowed program can start without a console. Discard output
    ; only for an absent standard stream. A supplied handle still uses
    ; WriteFile, including its actual errors and short writes.
    test byte [run_flags],4
    jz .write
    cmp edi,1
    jb .write
    cmp edi,2
    ja .write
    test rcx,rcx
    jz .absent
    cmp rcx,-1
    jne .write
.absent:
    mov rax,r12
    jmp os_done
.write:
    mov rdx,rbx
    mov r8d,r12d
    lea r9,[LOCAL(1)]
    mov dword [r9],0
    mov qword [rsp+32],0
    call WriteFile
    test eax,eax
    jz os_error
    mov eax,[LOCAL(1)]
    jmp os_done
.event:
    mov rcx,[rbx]
    add [rax+8],rcx
    call os_release
    call os_notify
    mov eax,8
    jmp os_done
.sock:
    mov r14,[rax+8]
    test r14,r14
    jz .closed
    mov eax,[r14+28]
    mov r13d,SOCK_BYTES
    sub r13d,eax                       ; room
    jz .full
    cmp r13,r12
    cmova r13,r12                      ; bytes taken
    add eax,[r14+24]
    and eax,SOCK_BYTES-1               ; where they go
    mov edx,SOCK_BYTES
    sub edx,eax
    cmp edx,r13d
    cmova edx,r13d                     ; up to the end of the buffer
    mov rdi,[r14+16]
    add rdi,rax
    mov rsi,rbx
    mov ecx,edx
    rep movsb
    mov ecx,r13d
    sub ecx,edx
    mov rdi,[r14+16]
    rep movsb
    add [r14+28],r13d
    call os_release
    call os_notify
    mov rax,r13
    jmp os_done
.closed:
    call os_release
    mov rax,-32                        ; EPIPE
    jmp os_done
.full:
    call os_release
    mov rax,-11                        ; EAGAIN
    jmp os_done

; read: rdi descriptor, rsi buffer, rdx size.
os_read:
    mov rbx,rsi
    mov r12,rdx
    call os_acquire
    call os_object
    test rax,rax
    jz os_bad
    mov ecx,[rax]
    cmp ecx,K_SOCK
    je .sock
    cmp ecx,K_EVENT
    je .event
    cmp ecx,K_FILE
    jne os_bad
    mov rcx,[rax+8]
    call os_release
    mov rdx,rbx
    mov r8d,r12d
    lea r9,[LOCAL(1)]
    mov dword [r9],0
    mov qword [rsp+32],0
    call ReadFile
    test eax,eax
    jnz .read
    call GetLastError
    cmp eax,109                        ; the writer closed a pipe
    je .read
    cmp eax,38
    jne os_error
.read:
    mov eax,[LOCAL(1)]
    jmp os_done
.event:
    xor ecx,ecx
    xchg rcx,[rax+8]
    call os_release
    test rcx,rcx
    jz .again
    mov [rbx],rcx
    mov eax,8
    jmp os_done
.sock:
    mov r14,rax
    mov r13d,[r14+28]
    test r13d,r13d
    jz .empty
    cmp r13,r12
    cmova r13,r12
    mov eax,[r14+24]
    mov edx,SOCK_BYTES
    sub edx,eax
    cmp edx,r13d
    cmova edx,r13d
    mov rsi,[r14+16]
    add rsi,rax
    mov rdi,rbx
    mov ecx,edx
    rep movsb
    mov ecx,r13d
    sub ecx,edx
    mov rsi,[r14+16]
    rep movsb
    add eax,r13d
    and eax,SOCK_BYTES-1
    mov [r14+24],eax
    sub [r14+28],r13d
    call os_release
    call os_notify
    mov rax,r13
    jmp os_done
.empty:
    xor eax,eax
    xchg eax,[r14+32]
    mov rcx,[r14+8]
    call os_release
    test eax,eax
    jnz .reset
    xor eax,eax
    test rcx,rcx
    jz os_done                         ; end of input
.again:
    mov rax,-11
    jmp os_done
.reset:
    mov rax,-104                       ; ECONNRESET
    jmp os_done

; open: rdi path, esi flags. The path becomes UTF-16 on this stack.
os_open:
    mov rbx,rdi
    mov r12d,esi
    sub rsp,4096
    or byte [rsp],0
    sub rsp,4096
    or byte [rsp],0
    sub rsp,64
    lea r13,[rsp+64]
    mov ecx,65001                      ; CP_UTF8
    mov edx,8                          ; MB_ERR_INVALID_CHARS
    mov r8,rbx
    mov r9d,-1
    mov [rsp+32],r13
    mov dword [rsp+40],4096
    call MultiByteToWideChar
    test eax,eax
    jz .invalid
    mov edx,0x80000000                 ; GENERIC_READ
    mov eax,r12d
    and eax,3
    jz .access
    mov edx,0x40000000                 ; GENERIC_WRITE
    cmp eax,1
    je .append
    mov edx,0xc0000000
.append:
    test r12d,0x400
    jz .access
    mov edx,4                          ; FILE_APPEND_DATA
.access:
    mov eax,3                          ; OPEN_EXISTING
    test r12d,0x40
    jz .kept
    mov eax,4                          ; OPEN_ALWAYS
    test r12d,0x200
    jz .disposed
    mov eax,2                          ; CREATE_ALWAYS
    jmp .disposed
.kept:
    test r12d,0x200
    jz .disposed
    mov eax,5                          ; TRUNCATE_EXISTING
.disposed:
    mov rcx,r13
    mov r8d,7                          ; others may read, write and delete
    xor r9d,r9d
    mov [rsp+32],eax
    mov dword [rsp+40],0x80
    mov qword [rsp+48],0
    call CreateFileW
    cmp rax,-1
    je os_error
    mov r14,rax
    mov ecx,16
    call os_block
    test rax,rax
    jz .unplaced
    mov dword [rax],K_FILE
    mov [rax+8],r14
    mov r15,rax
    call os_acquire
    call os_place
    call os_release
    test eax,eax
    jns os_done
    mov rcx,r15
    call os_unblock
.unplaced:
    mov rcx,r14
    call CloseHandle
    mov rax,-24
    jmp os_done
.invalid:
    mov rax,-22
    jmp os_done

; close: edi descriptor. Registrations of the descriptor go with it.
os_close:
    xor r12d,r12d                      ; blocks to release
    xor r13d,r13d                      ; a handle to close
    xor r14d,r14d                      ; a socket pair to release
    call os_acquire
    call os_object
    test rax,rax
    jz os_bad
    mov rbx,rax
    mov eax,edi
    lea rcx,[fds]
    mov qword [rcx+rax*8],0
    cmp edi,3
    jb .hinted
    cmp edi,[fd_hint]
    jae .hinted
    mov [fd_hint],edi
.hinted:
    mov rsi,[os_epolls]
.epoll:
    test rsi,rsi
    jz .kind
    lea rdx,[rsi+8]
.node:
    mov rax,[rdx]
    test rax,rax
    jz .next
    cmp [rax+8],edi
    jne .keep
    mov rcx,[rax]
    mov [rdx],rcx
    mov [rax],r12
    mov r12,rax
    jmp .node
.keep:
    mov rdx,rax
    jmp .node
.next:
    mov rsi,[rsi+16]
    jmp .epoll
.kind:
    mov eax,[rbx]
    cmp eax,K_SOCK
    je .sock
    cmp eax,K_EPOLL
    je .set
    cmp eax,K_FILE
    jne .block
    cmp edi,3
    jb .released                       ; the standard handles stay open
    mov r13,[rbx+8]
.block:
    mov [rbx],r12
    mov r12,rbx
    jmp .released
.set:
    lea rdx,[os_epolls]
.unlink:
    mov rax,[rdx]
    cmp rax,rbx
    je .unlinked
    lea rdx,[rax+16]
    jmp .unlink
.unlinked:
    mov rax,[rbx+16]
    mov [rdx],rax
.drain:
    mov rax,[rbx+8]
    test rax,rax
    jz .block
    mov rcx,[rax]
    mov [rbx+8],rcx
    mov [rax],r12
    mov r12,rax
    jmp .drain
.sock:
    mov rax,[rbx+8]
    test rax,rax
    jz .last
    mov qword [rax+8],0
    cmp dword [rbx+28],0
    je .released
    mov dword [rax+32],1               ; unread bytes reset the other end
    jmp .released
.last:
    mov r14,[rbx+40]
.released:
    call os_release
    call os_notify
.free:
    test r12,r12
    jz .freed
    mov rcx,r12
    mov r12,[r12]
    call os_unblock
    jmp .free
.freed:
    test r13,r13
    jz .closed
    mov rcx,r13
    call CloseHandle
.closed:
    test r14,r14
    jz .done
    mov rcx,r14
    xor edx,edx
    mov r8d,0x8000                     ; MEM_RELEASE
    call VirtualFree
.done:
    xor eax,eax
    jmp os_done

; mmap of private zeroed memory: rsi bytes.
os_map:
    xor ecx,ecx
    mov rdx,rsi
    mov r8d,0x3000                     ; MEM_COMMIT | MEM_RESERVE
    mov r9d,4                          ; PAGE_READWRITE
    call VirtualAlloc
    test rax,rax
    jnz os_done
    mov rax,-12
    jmp os_done
; mprotect: rdi address, rsi bytes, edx zero for no access.
os_protect:
    mov rcx,rdi
    mov r8d,1                          ; PAGE_NOACCESS
    test edx,edx
    jz .set
    mov r8d,4
.set:
    mov rdx,rsi
    lea r9,[LOCAL(1)]
    call VirtualProtect
    test eax,eax
    jz os_error
    xor eax,eax
    jmp os_done
; The shared allocator keeps the region header and its reservation.
; Recommit just the decommitted payload when it is reused.
os_heap_pages:
    mov rcx,rdi
    test edx,edx
    mov rdx,rsi
    jz .commit
    mov r8d,0x4000                     ; MEM_DECOMMIT
    call VirtualFree
    jmp os_done
.commit:
    mov r8d,0x1000                     ; MEM_COMMIT
    mov r9d,4                          ; PAGE_READWRITE
    call VirtualAlloc
    test rax,rax
    jnz os_done
    mov rax,-12
    jmp os_done
; munmap of a whole mapping: rdi address.
os_unmap:
    mov rcx,rdi
    xor edx,edx
    mov r8d,0x8000
    call VirtualFree
    xor eax,eax
    jmp os_done
os_yield:
    call SwitchToThread
    xor eax,eax
    jmp os_done
os_thread_id:
    call GetCurrentThreadId
    jmp os_done
os_exit_process:
    mov ecx,edi
    call ExitProcess

; socketpair: r10 receives two descriptors of connected stream ends. Both
; objects and their buffers are one allocation.
os_pair:
    mov rbx,r10
    xor ecx,ecx
    mov edx,PAIR_BYTES
    mov r8d,0x3000
    mov r9d,4
    call VirtualAlloc
    test rax,rax
    jz .memory
    mov r12,rax
    lea r13,[r12+64]
    mov dword [r12],K_SOCK
    mov dword [r13],K_SOCK
    mov [r12+8],r13
    mov [r13+8],r12
    lea rax,[r12+4096]
    mov [r12+16],rax
    add rax,SOCK_BYTES
    mov [r13+16],rax
    mov [r12+40],r12
    mov [r13+40],r12
    call os_acquire
    mov rax,r12
    call os_place
    test eax,eax
    js .full
    mov [rbx],eax
    mov r14d,eax
    mov rax,r13
    call os_place
    test eax,eax
    js .half
    mov [rbx+4],eax
    call os_release
    xor eax,eax
    jmp os_done
.half:
    lea rcx,[fds]
    mov qword [rcx+r14*8],0
    mov [fd_hint],r14d
.full:
    call os_release
    mov rcx,r12
    xor edx,edx
    mov r8d,0x8000
    call VirtualFree
    mov rax,-24
    jmp os_done
.memory:
    mov rax,-12
    jmp os_done

; eventfd2, timerfd_create and epoll_create1: a new object of its kind.
os_event:
    mov r12d,K_EVENT
    jmp os_create
os_timer:
    mov r12d,K_TIMER
    jmp os_create
os_epoll:
    mov r12d,K_EPOLL
os_create:
    mov ecx,24
    call os_block
    test rax,rax
    jz os_pair.memory
    mov rbx,rax
    mov [rbx],r12d
    call os_acquire
    cmp r12d,K_EPOLL
    jne .place
    mov rax,[os_epolls]
    mov [rbx+16],rax
    mov [os_epolls],rbx
.place:
    mov rax,rbx
    call os_place
    test eax,eax
    jns .placed
    cmp r12d,K_EPOLL
    jne .placed
    mov rcx,[rbx+16]
    mov [os_epolls],rcx
.placed:
    call os_release
    test eax,eax
    jns os_done
    mov r12,rax
    mov rcx,rbx
    call os_unblock
    mov rax,r12
    jmp os_done

; timerfd_settime: edi timer, rdx a pair of seconds and nanoseconds for
; the interval, which is unused, and then for the first expiry.
os_timer_set:
    mov rbx,rdx
    mov r12d,edi
    call os_now
    mov rcx,rax
    mov rax,[rbx+24]
    xor edx,edx
    mov r8d,1000
    div r8
    imul rdx,[rbx+16],1000000
    add rax,rdx                        ; microseconds from now
    jz .armed
    add rax,rcx
.armed:
    mov r13,rax
    mov edi,r12d
    call os_acquire
    call os_object
    test rax,rax
    jz os_bad
    mov [rax+8],r13
    call os_release
    xor eax,eax
    jmp os_done

; epoll_ctl: edi set, esi 1 to add and 2 to remove, edx descriptor, r10
; the wanted events and eight bytes of data.
os_epoll_ctl:
    mov r12d,edx
    cmp esi,1
    jne .remove
    mov rbx,r10
    mov ecx,24
    call os_block
    test rax,rax
    jz os_pair.memory
    mov r13,rax
    mov [r13+8],r12d
    mov eax,[rbx]
    mov [r13+12],eax
    mov rax,[rbx+4]
    mov [r13+16],rax
    call os_acquire
    call os_object
    test rax,rax
    jz .unknown
    lea rdx,[rax+8]
.tail:
    mov rax,[rdx]
    test rax,rax
    jz .append
    mov rdx,rax
    jmp .tail
.append:
    mov [rdx],r13
    call os_release
    xor eax,eax
    jmp os_done
.unknown:
    call os_release
    mov rcx,r13
    call os_unblock
    mov rax,-9
    jmp os_done
.remove:
    call os_acquire
    call os_object
    test rax,rax
    jz os_bad
    lea rdx,[rax+8]
.seek:
    mov rax,[rdx]
    test rax,rax
    jz .absent
    cmp [rax+8],r12d
    je .found
    mov rdx,rax
    jmp .seek
.found:
    mov rcx,[rax]
    mov [rdx],rcx
    call os_release
    mov rcx,rax
    call os_unblock
    xor eax,eax
    jmp os_done
.absent:
    call os_release
    mov rax,-2
    jmp os_done

; epoll_wait, polling or without a time limit: edi set, rsi room for edx events of an
; event word and eight bytes of data. Descriptors are reported in the order
; they were registered, then expired timers by deadline.
os_epoll_wait:
    mov r12,rsi
    mov r13d,edx
    mov r14d,edi
.again:
    call os_now
    mov r15,rax
    call os_acquire
    mov eax,[os_generation]
    mov [LOCAL(1)],eax
    mov edi,r14d
    call os_object
    test rax,rax
    jz os_bad
    mov rbx,rax
    xor r9d,r9d                        ; events reported
    mov r11,-1                         ; the earliest deadline to come
    mov rsi,[rbx+8]
.node:
    test rsi,rsi
    jz .pick
    cmp dword [rsi+12],0
    je .next
    mov eax,[rsi+8]
    lea rdx,[fds]
    mov rdx,[rdx+rax*8]
    test rdx,rdx
    jz .next
    cmp dword [rdx],K_TIMER
    je .next
    call os_ready
    and eax,[rsi+12]
    jz .next
    cmp r9d,r13d
    jae .collected
    lea rcx,[r9+r9*2]
    mov [r12+rcx*4],eax
    mov rax,[rsi+16]
    mov [r12+rcx*4+4],rax
    mov dword [rsi+12],0
    inc r9d
.next:
    mov rsi,[rsi]
    jmp .node
.pick:
    cmp r9d,r13d
    jae .collected
    xor r10d,r10d
    mov r8,-1
    mov rsi,[rbx+8]
.timer:
    test rsi,rsi
    jz .picked
    cmp dword [rsi+12],0
    je .later
    mov eax,[rsi+8]
    lea rdx,[fds]
    mov rdx,[rdx+rax*8]
    test rdx,rdx
    jz .later
    cmp dword [rdx],K_TIMER
    jne .later
    mov rax,[rdx+8]
    test rax,rax
    jz .later
    cmp rax,r15
    ja .pending
    cmp rax,r8
    jae .later
    mov r8,rax
    mov r10,rsi
    jmp .later
.pending:
    cmp rax,r11
    jae .later
    mov r11,rax
.later:
    mov rsi,[rsi]
    jmp .timer
.picked:
    test r10,r10
    jz .collected
    lea rcx,[r9+r9*2]
    mov dword [r12+rcx*4],1
    mov rax,[r10+16]
    mov [r12+rcx*4+4],rax
    mov dword [r10+12],0
    inc r9d
    jmp .pick
.collected:
    call os_release
    mov eax,r9d
    test eax,eax
    jnz os_done
    cmp qword [rbp-64],0                ; saved r10 timeout
    je os_done
    mov r9d,-1                         ; no limit
    cmp r11,-1
    je .wait
    mov rax,r11
    sub rax,r15
    add rax,999
    xor edx,edx
    mov ecx,1000
    div rcx
    mov r9d,0x7fffffff
    cmp rax,r9
    cmovb r9,rax                       ; milliseconds, rounded up
.wait:
    lea rcx,[os_generation]
    lea rdx,[LOCAL(1)]
    mov r8d,4
    call WaitOnAddress
    jmp .again

; futex: rdi a word, esi 0 to wait while it holds edx and 1 to wake edx
; waiters.
os_futex:
    mov rcx,rdi
    test esi,esi
    jnz .wake
    mov [LOCAL(1)],edx
    lea rdx,[LOCAL(1)]
    mov r8d,4
    mov r9d,-1
    call WaitOnAddress
    xor eax,eax
    jmp os_done
.wake:
    cmp edx,1
    jne .all
    call WakeByAddressSingle
    xor eax,eax
    jmp os_done
.all:
    call WakeByAddressAll
    xor eax,eax
    jmp os_done

; clone of a thread: rdi flags, rsi the top of its stack, rdx and r10 a
; word that holds the thread's identifier while it runs. The new thread
; continues after the call with every register of the caller and zero in
; rax, on the given stack. Windows starts it on a small stack of its own,
; which it returns to when it exits, so the mapped one can be released as
; soon as the identifier word is cleared.
; The thread's record: 0 where to continue, 8 its stack, 16 the identifier
; word or zero, 24 the caller's registers, 128 its stack pointer on the
; Windows stack, 136 and 144 that stack's bounds.
os_clone:
    mov r12,rdi
    mov r13,rdx
    mov r14,r10
    mov r15,rsi
    mov ecx,160
    call os_block
    test rax,rax
    jz os_pair.memory
    mov rbx,rax
    mov rax,[rbp+8]
    mov [rbx],rax
    mov [rbx+8],r15
    xor eax,eax
    test r12d,0x200000                 ; CLONE_CHILD_CLEARTID
    cmovnz rax,r14
    mov [rbx+16],rax
    mov rax,[rbp-8]
    mov [rbx+24],rax                   ; rbx
    mov rax,[rbp]
    mov [rbx+32],rax                   ; rbp
    mov rax,[rbp-80]
    mov [rbx+40],rax                   ; r12
    mov rax,[rbp-88]
    mov [rbx+48],rax
    mov rax,[rbp-96]
    mov [rbx+56],rax
    mov rax,[rbp-104]
    mov [rbx+64],rax                   ; r15
    mov rax,[rbp-40]
    mov [rbx+72],rax                   ; rdi
    mov rax,[rbp-32]
    mov [rbx+80],rax                   ; rsi
    mov rax,[rbp-24]
    mov [rbx+88],rax                   ; rdx
    mov rax,[rbp-48]
    mov [rbx+96],rax                   ; r8
    mov rax,[rbp-56]
    mov [rbx+104],rax                  ; r9
    mov rax,[rbp-64]
    mov [rbx+112],rax                  ; r10
    xor ecx,ecx
    mov edx,65536
    lea r8,[os_thread]
    mov r9,rbx
    mov dword [rsp+32],0x10004         ; suspended, the size is a reservation
    lea rax,[LOCAL(1)]
    mov [rsp+40],rax
    call CreateThread
    test rax,rax
    jz .failed
    mov r15,rax
    mov eax,[LOCAL(1)]
    test r12d,0x100000                 ; CLONE_PARENT_SETTID
    jz .start
    mov [r13],eax
.start:
    mov rcx,r15
    call ResumeThread
    mov rcx,r15
    call CloseHandle
    mov eax,[LOCAL(1)]
    jmp os_done
.failed:
    mov rcx,rbx
    call os_unblock
    mov rax,-11
    jmp os_done

; A new thread: rcx is its record.
os_thread:
    push rbx
    sub rsp,80
    mov rbx,rcx
    mov ecx,[os_tls]
    mov rdx,rbx
    call TlsSetValue
    mov rcx,[rbx+8]
    dec rcx
    lea rdx,[rsp+32]
    mov r8d,48
    call VirtualQuery
    mov rax,[rsp+40]                   ; where the mapped stack begins
    add rsp,80
    mov [rbx+128],rsp
    mov rcx,[gs:abs 8]
    mov [rbx+136],rcx
    mov rcx,[gs:abs 16]
    mov [rbx+144],rcx
    mov [gs:abs 16],rax
    mov rsp,[rbx+8]
    mov [gs:abs 8],rsp
    mov rax,rbx
    mov rbp,[rax+32]
    mov r12,[rax+40]
    mov r13,[rax+48]
    mov r14,[rax+56]
    mov r15,[rax+64]
    mov rdi,[rax+72]
    mov rsi,[rax+80]
    mov rdx,[rax+88]
    mov r8,[rax+96]
    mov r9,[rax+104]
    mov r10,[rax+112]
    mov rbx,[rax+24]
    push qword [rax]
    xor eax,eax
    ret

; exit of the calling thread.
os_exit:
    mov ecx,[os_tls]
    call TlsGetValue
    test rax,rax
    jz .foreign
    mov rbx,rax
    mov rsp,[rbx+128]
    mov rax,[rbx+136]
    mov [gs:abs 8],rax
    mov rax,[rbx+144]
    mov [gs:abs 16],rax
    sub rsp,32
    mov rcx,[rbx+16]
    test rcx,rcx
    jz .quiet
    mov dword [rcx],0
    call WakeByAddressAll
.quiet:
    mov rcx,rbx
    call os_unblock
    add rsp,32
    pop rbx
    xor eax,eax
    ret
.foreign:
    xor ecx,ecx
    call ExitThread

; Load a Slurb library, check it and bind the importing image to it. rsi
; is the library's file name, rdi the metadata lines the importer expects,
; rcx the name of the library's metadata query and rdx a list of pairs, a
; symbol name and the slot for its address, ending with a null. The
; library comes from the program's directory or the system's. Nothing of
; it runs before the metadata is accepted, and the process ends with
; status 1 if the file or one of the symbols is missing.
global sl_attach_provider
sl_attach_provider:
    push rbp
    mov rbp,rsp
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp,40
    and rsp,-16
    mov r12,rsi
    mov r13,rdi
    mov r14,rdx
    mov r15,rcx
    mov rcx,r12
    xor edx,edx
    mov r8d,0xa00                      ; the application's directory, then system32
    call LoadLibraryExA
    test rax,rax
    jz .absent
    mov rbx,rax
    mov rcx,rbx
    mov rdx,r15
    call GetProcAddress
    test rax,rax
    jz .unnamed
    call rax
    mov rdi,r13
    mov rsi,r12
    call sl_check_provider
.bind:
    mov rdx,[r14]
    test rdx,rdx
    jz .bound
    mov rcx,rbx
    call GetProcAddress
    test rax,rax
    jz .missing
    mov rcx,[r14+8]
    mov [rcx],rax
    add r14,16
    jmp .bind
.bound:
    lea rsp,[rbp-40]
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    pop rbp
    ret
.absent:
    lea rsi,[absent]
    call message
    mov rsi,r12
    call message
    lea rsi,[newline]
    call message
    mov edi,1
    jmp exit
.missing:
    mov r15,[r14]
.unnamed:
    lea rsi,[incompatible]
    call message
    mov rsi,r12
    call message
    lea rsi,[lacks]
    call message
    mov rsi,r15
    call message
    lea rsi,[newline]
    call message
    mov edi,1
    jmp exit

; Prepare the layer and return the program's arguments as Linux passes
; them: a count, pointers to NUL-terminated UTF-8 arguments, a null, the
; environment entries the runtime reads and another null.
os_init:
    push rbp
    mov rbp,rsp
    push rbx
    push rsi
    push rdi
    push r12
    push r13
    push r14
    push r15
    sub rsp,104
    call GetProcessHeap
    mov [os_heap],rax
    call TlsAlloc
    mov [os_tls],eax
    lea rcx,[os_frequency]
    call QueryPerformanceFrequency
    mov dword [fd_hint],3
    ; Descriptors 0 to 2 are the standard handles.
    xor ebx,ebx
.standard:
    mov ecx,-10
    sub ecx,ebx
    call GetStdHandle
    lea rcx,[os_standard]
    mov edx,ebx
    shl edx,4
    add rcx,rdx
    mov dword [rcx],K_FILE
    mov [rcx+8],rax
    lea rdx,[fds]
    mov [rdx+rbx*8],rcx
    inc ebx
    cmp ebx,3
    jb .standard
    ; A console shows the UTF-8 text the program writes.
    mov rcx,[os_standard+16+8]
    lea rdx,[rbp-64]
    call GetConsoleMode
    test eax,eax
    jz .line
    mov ecx,65001
    call SetConsoleOutputCP
.line:
    call GetCommandLineW
    mov rsi,rax
    xor ecx,ecx
.measure:
    cmp word [rsi+rcx*2],0
    je .measured
    inc ecx
    jmp .measure
.measured:
    ; One block: pointers, then the split UTF-16 text, then UTF-8.
    mov r12d,ecx                       ; units in the line
    lea r13d,[rcx+8]
    shl r13d,3                         ; bytes of pointers
    lea r14d,[rcx*2+8]                 ; bytes of UTF-16
    lea ecx,[r12+r12*2+64]
    add ecx,r12d                       ; UTF-8 and terminators
    add ecx,r13d
    add ecx,r14d
    call os_block
    test rax,rax
    jz sl_Platform.Abort
    mov rbx,rax                        ; the block
    lea rdi,[rbx+r13]                  ; UTF-16 output
    xor r15d,r15d                      ; arguments found
    ; The program name ends at a closing quote or at white space.
    mov [rbx+r15*8+8],rdi
    inc r15d
    cmp word [rsi],'"'
    jne .bare
    add rsi,2
.quoted:
    mov ax,[rsi]
    test ax,ax
    jz .named
    add rsi,2
    cmp ax,'"'
    je .named
    stosw
    jmp .quoted
.bare:
    mov ax,[rsi]
    test ax,ax
    jz .named
    cmp ax,' '
    je .named
    cmp ax,9
    je .named
    add rsi,2
    stosw
    jmp .bare
.named:
    xor eax,eax
    stosw
.argument:
    mov ax,[rsi]
    cmp ax,' '
    je .skip
    cmp ax,9
    jne .begin
.skip:
    add rsi,2
    jmp .argument
.begin:
    test ax,ax
    jz .split
    mov [rbx+r15*8+8],rdi
    inc r15d
    xor edx,edx                        ; inside quotes
.unit:
    ; 2n backslashes and a quote are n backslashes and a delimiter, 2n+1
    ; are n backslashes and a quote, and other backslashes are literal.
    xor ecx,ecx
.slashes:
    cmp word [rsi],'\'
    jne .counted
    add rsi,2
    inc ecx
    jmp .slashes
.counted:
    mov r8d,1                          ; copy the unit after them
    cmp word [rsi],'"'
    jne .emit
    test ecx,1
    jnz .halve
    xor r8d,r8d
    test edx,edx
    jz .toggle
    cmp word [rsi+2],'"'
    jne .toggle
    add rsi,2                          ; a doubled quote inside quotes
    mov r8d,1
    jmp .halve
.toggle:
    xor edx,1
.halve:
    shr ecx,1
.emit:
    mov ax,'\'
    rep stosw
    mov ax,[rsi]
    test ax,ax
    jz .ended
    test edx,edx
    jnz .inside
    cmp ax,' '
    je .ended
    cmp ax,9
    je .ended
.inside:
    test r8d,r8d
    jz .passed
    stosw
.passed:
    add rsi,2
    jmp .unit
.ended:
    xor eax,eax
    stosw
    jmp .argument
.split:
    mov [rbx],r15
    ; Convert each argument in place of its pointer.
    lea rdi,[rbx+r13]
    add rdi,r14                        ; UTF-8 output
    lea r14d,[r12+r12*2+32]
    add r14d,r12d                      ; room left
    xor r12d,r12d
.convert:
    cmp r12d,r15d
    jae .environment
    mov ecx,65001
    xor edx,edx
    mov r8,[rbx+r12*8+8]
    mov r9d,-1
    mov [rsp+32],rdi
    mov [rsp+40],r14d
    mov qword [rsp+48],0
    mov qword [rsp+56],0
    call WideCharToMultiByte
    test eax,eax
    jz sl_Platform.Abort
    mov [rbx+r12*8+8],rdi
    add rdi,rax
    sub r14d,eax
    inc r12d
    jmp .convert
.environment:
    mov qword [rbx+r15*8+8],0
    mov qword [rbx+r15*8+16],0
    mov qword [rbx+r15*8+24],0
    mov rax,'SLURB_HE'
    mov [rdi],rax
    mov dword [rdi+8],'AP=_'
    lea rcx,[heap_variable]
    lea rdx,[rdi+11]
    mov r8d,16
    call GetEnvironmentVariableA
    test eax,eax
    jz .done
    cmp eax,16
    jae .done
    mov [rbx+r15*8+16],rdi
.done:
    mov rax,rbx
    add rsp,104
    pop r15
    pop r14
    pop r13
    pop r12
    pop rdi
    pop rsi
    pop rbx
    pop rbp
    ret
