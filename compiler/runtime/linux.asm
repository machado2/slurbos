; Linux application adapter for the private synchronous profile. All
; persistent values live in checked, demand-mapped allocation regions.
; windows.asm assembles the same adapter for Windows: "system" is then a
; call into a layer that supplies these Linux system calls over kernel32.
bits 64
default rel
%ifdef WINDOWS
    %define system call os_call
    %define RECOMMIT
section .slmeta rdata align=1
    db "SLM1 windows-app-x64 stack16 i32 b32 str64 sync Platform",10
    db "+Platform.Abort 0",10
    db "SLM1 windows-app-x64 stack16 i32 b32 str64 sync Console",10
    db "+Console.Print 3",10
%else
    %ifdef SLURBOS
        extern guest_system
        %define system call guest_system
        %define RECOMMIT
        %define SYSTEM_NAME "slurbos-app-x64"
    %else
        %define system syscall
        %define SYSTEM_NAME "linux-app-x64"
    %endif
section .note.GNU-stack noalloc noexec nowrite progbits
section .slmeta progbits alloc noexec nowrite align=1
    db "SLM1 ", SYSTEM_NAME, " stack16 i32 b32 str64 sync Platform",10
    db "+Platform.Abort 0",10
    db "SLM1 ", SYSTEM_NAME, " stack16 i32 b32 str64 sync Console",10
    db "+Console.Print 3",10
section sltrace progbits alloc noexec nowrite align=8
%endif
section .bss
alignb 16
heap_regions: resq 1                ; append-only address ranges
heap_current: resq 1                ; current small-block region
; Immutable descriptors can escape into objects and other threads. Intern
; only the parameters actually used, never a pointer into a caller frame.
specialization_next: resq 1
specialization_limit: resq 1
specialization_buckets: resq 1024
specialization_lock: resd 1
alignb 8
lists: resq 96                      ; released blocks by size class
initial: resq 1                     ; the stack pointer at process entry
heap_lock: resd 1
poison: resb 1
counting: resb 1
alignb 8
live: resq 1                        ; blocks handed out and not released
allocations: resq 1                 ; profile mode includes free-list hits
digits: resb 32
%ifdef WINDOWS
main_trace: resq 2
%endif
traces: resq 1                      ; immutable list of provider trace tables
trace_next: resq 1
trace_limit: resq 1

section .rodata
fatal: db "panic: allocation or assertion",10,0
corrupt: db "panic: heap corruption",10,0
handler_failed: db "panic: failure in the unhandled-error handler",10,0
align 4
entry_main: dd 4
    db "Main"
align 4
entry_thread: dd 6
    db "thread"
heap_mode: db "SLURB_HEAP=poison",0
count_mode: db "SLURB_HEAP=count",0
profile_mode: db "SLURB_HEAP=profile",0
live_blocks: db "heap live ",0
total_blocks: db "heap allocations ",0
panicked: db "panic: ",0
asserted: db "panic: assertion failed",10,0
overflow: db "Overflow",0
division: db "DivideByZero",0
bounds: db "BoundsError",0
io: db "IoError",0
encoding: db "InvalidUtf8",0
cancelled: db "Cancelled",0
format: db "FormatError",0
domain: db "ApplicationError",0
location: db " at byte ",0
previous: db "caused by ",0
frame: db "  at ",0
dot: db ".",0
at_line: db " at line ",0
newline: db 10,0
%ifndef WINDOWS
absent: db "slurb: missing provider ",0
%endif
incompatible: db "slurb: incompatible provider ",0
lacks: db ": missing ",0
errors: dq domain,overflow,division,bounds,io,encoding,cancelled,format
section .text
; rax = template, rdx = address of parameter zero (descending), ecx = arity.
; The display name contains @0 through @7, the canonical key #0 through
; #7. The cache uses the template and all referenced descriptor pointers.
; A complete descriptor has two independent length-prefixed strings.
; Compute the complete size before reserving storage. Neither the
; template nor a substitution can be split across mapping boundaries.
%macro descriptor_size 2
    mov rsi,[r8+%1]
    mov r10d,[rsi]
    add rsi,4
    add r10,rsi
    xor edi,edi
%%scan:
    cmp rsi,r10
    jae %%end
    lodsb
    cmp al,%2
    je %%substitute
    inc rdi
    jmp %%scan
%%substitute:
    cmp rsi,r10
    jae sl_Platform.Abort
    lodsb
    sub al,'0'
    movzx eax,al
    cmp eax,8
    jae sl_Platform.Abort
    neg rax
    mov rax,[rsp+56+rax*8]
    test rax,rax
    jz sl_Platform.Abort
    mov rax,[rax+%1]
    mov ecx,[rax]
    add rdi,rcx
    jmp %%scan
%%end:
    cmp rdi,0x7fffffff
    ja sl_Platform.Abort
    add rdx,rdi
%endmacro
%macro expand_descriptor 2
    lea rax,[rdi+4]
    cmp rax,rdx
    ja sl_Platform.Abort
    mov [r11+80+%1],rdi
    mov rdi,rax
    mov rsi,[r8+%1]
    mov r10d,[rsi]
    add rsi,4
    add r10,rsi
%%expand:
    cmp rsi,r10
    jae %%ready
    lodsb
    cmp al,%2
    je %%parameter
    cmp rdi,rdx
    jae sl_Platform.Abort
    stosb
    jmp %%expand
%%parameter:
    cmp rsi,r10
    jae sl_Platform.Abort
    lodsb
    sub al,'0'
    movzx eax,al
    cmp eax,8
    jae sl_Platform.Abort
    neg rax
    mov rax,[rsp+56+rax*8]
    test rax,rax
    jz sl_Platform.Abort
    mov rax,[rax+%1]
    mov ecx,[rax]
    lea r9,[rdi+rcx]
    cmp r9,rdx
    ja sl_Platform.Abort
    mov r9,rsi
    lea rsi,[rax+4]
    rep movsb
    mov rsi,r9
    jmp %%expand
%%ready:
    mov r9,[r11+80+%1]
    lea rax,[rdi-4]
    sub rax,r9
    mov [r9],eax
%endmacro
global sl_specialize
sl_specialize:
    mov r8,rax
    mov r9d,ecx
    sub rsp,80
    mov rdi,rsp
    xor eax,eax
    mov ecx,8
    rep stosq
    mov rsi,[r8+32]
    mov r10d,[rsi]
    add rsi,4
    add r10,rsi
.scan:
    cmp rsi,r10
    jae .hash
    lodsb
    cmp al,'#'
    jne .scan
    cmp rsi,r10
    jae sl_Platform.Abort
    lodsb
    sub al,'0'
    movzx eax,al
    cmp eax,r9d
    jae sl_Platform.Abort
    cmp eax,8
    jae sl_Platform.Abort
    neg rax
    mov rcx,[rdx+rax*8]
    mov [rsp+56+rax*8],rcx
    jmp .scan
.hash:
    ; Exact comparison below resolves collisions. Ignore unused type
    ; arguments so forwarding a specialization reuses the same entry.
    mov rax,r8
    mov ecx,8
.mix:
    rol rax,13
    xor rax,[rsp+rcx*8-8]
    imul rax,rax,0x1b3
    loop .mix
    mov rdi,rax
    shr rdi,32
    xor edi,eax
    shr edi,3
    and edi,1023
    lea rax,[specialization_buckets]
    lea rax,[rax+rdi*8]
    mov [rsp+64],rax
.lock:
    mov eax,1
    xchg eax,[specialization_lock]
    test eax,eax
    jz .lookup
    pause
    jmp .lock
.lookup:
    mov rax,[rsp+64]
    mov r11,[rax]
.compare:
    test r11,r11
    jz .new
    cmp [r11+8],r8
    jne .next
    lea rdi,[r11+16]
    mov rsi,rsp
    mov ecx,8
    repe cmpsq
    je .return
.next:
    mov r11,[r11]
    jmp .compare
.new:
    ; Records have process lifetime, like the static descriptors.
    ; Grow in 64 KiB chunks and map an oversize record contiguously.
    mov edx,120+8
    descriptor_size 24,'@'
    descriptor_size 32,'#'
    add rdx,7
    and rdx,-8
    mov r11,[specialization_next]
    lea rax,[r11+rdx]
    cmp rax,[specialization_limit]
    jbe .fits
    lea rsi,[rdx+65535]
    and rsi,-65536
    mov [rsp+72],rsi
    call heap_map
    test rax,rax
    jle sl_Platform.Abort
    mov r11,rax
    add rax,[rsp+72]
    mov [specialization_limit],rax
.fits:
    mov rdx,[specialization_limit]
    mov [r11+8],r8
    lea rdi,[r11+16]
    mov rsi,rsp
    mov ecx,8
    rep movsq
    mov rsi,r8
    mov ecx,3
    rep movsq
    lea rdi,[r11+120]
    expand_descriptor 24,'@'
    expand_descriptor 32,'#'
    add rdi,7
    and rdi,-8
    mov [specialization_next],rdi
    mov rax,[rsp+64]
    mov rcx,[rax]
    mov [r11],rcx
    mov [rax],r11
.return:
    lea rax,[r11+80]
    mov dword [specialization_lock],0
    add rsp,80
    ret

global sl_retain,sl_release,sl_last_holder,sl_release_error
global sl_Platform.Abort,sl_Console.Print,sl_allocate,sl_free,sl_report_unhandled,sl_panic_text,sl_assert_failed,sl_check_provider
global sl_raise,sl_rethrow,sl_success,sl_failure,sl_read,sl_write
%ifdef WINDOWS
; The runtime may be a library of its own, so the executable hands over
; what a Linux runtime object links against: rcx the entry, rdx the startup
; routine, r8 the selected handler or zero, r9d bit 0 for an entry without
; a value and bit 1 for one that takes the arguments, then the bounds of
; the executable's trace table on the stack.
%define ENTRY qword [entry_point]
%define sl_startup qword [startup_point]
section .bss
alignb 8
entry_point: resq 1
startup_point: resq 1
sl_unhandled_handler: resq 1
run_flags: resd 1
section .text
global sl_run
sl_run:
    mov [entry_point],rcx
    mov [startup_point],rdx
    mov [sl_unhandled_handler],r8
    mov [run_flags],r9d
    mov rax,[rsp+40]
    mov [main_trace],rax
    mov rax,[rsp+48]
    mov [main_trace+8],rax
    and rsp,-16
    sub rsp,32
    call os_init                    ; the arguments, laid out as Linux does
    add rsp,32
    mov rbx,rax
%else
; The initial stack begins with argc, not a caller's return address.
; Explicitly terminate a native unwind at this entry, even with arguments.
section .eh_frame progbits alloc noexec nowrite align=8
..@entry_cie:
    dd ..@entry_fde - $ - 4, 0
    db 1,'zR',0,1,0x78,16,1,0x1b
    db 0x0c,7,0,0x07,16             ; CFA = rsp, RIP undefined
    times (-($-..@entry_cie)) & 7 db 0
..@entry_fde:
    dd ..@entry_end - $ - 4
    dd $ - ..@entry_cie
    dd _start - $
    dd exit - _start
    db 0
    times (-($-..@entry_fde)) & 7 db 0
..@entry_end:
section .text
global _start:function
extern ENTRY, sl_startup, sl_unhandled_handler
_start:
    mov rbx,rsp
%endif
    mov [initial],rbx
    ; Look for the heap test mode after the arguments.
    mov rax,[rbx]
    lea rdx,[rbx+rax*8+16]
.variable:
    mov rsi,[rdx]
    add rdx,8
    test rsi,rsi
    jz .started
    mov rcx,rsi
    lea rdi,[heap_mode]
.compare:
    mov al,[rdi]
    cmp al,[rsi]
    jne .other
    inc rsi
    inc rdi
    test al,al
    jnz .compare
    mov byte [poison],1
    jmp .variable
    ; SLURB_HEAP=count also poisons, and reports the live blocks at exit.
.other:
    mov rsi,rcx
    lea rdi,[count_mode]
.counted:
    mov al,[rdi]
    cmp al,[rsi]
    jne .profile
    inc rsi
    inc rdi
    test al,al
    jnz .counted
    mov byte [poison],1
    mov byte [counting],1
    jmp .variable
    ; Report cumulative allocations without poisoning freed storage.
.profile:
    mov rsi,rcx
    lea rdi,[profile_mode]
.profiled:
    mov al,[rdi]
    cmp al,[rsi]
    jne .variable
    inc rsi
    inc rdi
    test al,al
    jnz .profiled
    mov byte [counting],2
    jmp .variable
.started:
    xor ebp,ebp
    lea r13,[main_task]
    call tasks_init
    xor r15d,r15d                   ; nearest capture
    xor r14d,r14d                   ; handled occurrence
    call sl_startup                 ; check providers, initialize modules
%ifdef WINDOWS
    %define MAIN_ARGS
    test byte [run_flags],2
    jz .plain
%endif
%ifdef MAIN_ARGS
    ; Main owns a Vector<string> of the arguments after the program name.
    mov rbx,[initial]
    mov r12,[rbx]
    dec r12
    mov ecx,24
    call sl_allocate
    mov r14,rax
    mov [rax],r12d
    mov [rax+8],r12d
    lea rcx,[r12*8]
    call sl_allocate
    mov [r14+16],rax
    xor edx,edx
.argument:
    cmp rdx,r12
    jae .enter
    mov rsi,[rbx+rdx*8+16]
    xor ecx,ecx
.length:
    cmp byte [rsi+rcx],0
    je .copy
    inc ecx
    jmp .length
.copy:
    mov r8d,ecx
    add ecx,4
    call sl_allocate
    mov [rax],r8d
    lea rdi,[rax+4]
    mov ecx,r8d
    rep movsb
    mov rcx,[r14+16]
    mov [rcx+rdx*8],rax
    inc rdx
    jmp .argument
.enter:
    mov rax,r14
    xor r14d,r14d
    push rax
    push rax
    call ENTRY
    add rsp,16
%else
    call ENTRY
%endif
%ifdef WINDOWS
    jmp .entered
.plain:
    call ENTRY
.entered:
    test byte [run_flags],1
    jz .valued
    xor eax,eax
.valued:
%endif
%ifdef VOID_MAIN
    xor eax,eax
%endif
    push rax
    call discard_unstarted
    pop rdi
exit:
    call reap_threads
    mov al,[counting]
    test al,al
    je .leave
    mov byte [counting],0
    push rdi
    push rdi
    cmp al,2
    je .total
    lea rsi,[live_blocks]
    call message
    mov rax,[live]
    jmp .number
.total:
    lea rsi,[total_blocks]
    call message
    mov rax,[allocations]
.number:
    call sl_long_text
    mov edx,[rax]
    lea rsi,[rax+4]
    mov edi,2
    call write_all
    lea rsi,[newline]
    call message
    pop rdi
    pop rdi
.leave:
    mov eax,231
    system
    ud2

; Heap blocks carry a 16-byte header: the size class, the count of owners
; beyond the first (for values that share storage) and a state mark.
; Classes 1 to 64 hold multiples of 16 bytes up to 1024, and class k+54
; holds 2^k bytes for k from 11 to 31. A released block waits in the list
; of its class and is zeroed when it is handed out again, so every block
; starts as zeros. Fresh blocks come from private zero-filled mappings.
%define ALLOCATED 0x6b636f6c62206c73
%define RELEASED 0x646565726620736c
%define REGION_BYTES (4*1024*1024)
%define LARGE_CLASS (54+20)

; Membership test for constant vs managed values. ZF set for constants.
; Mappings keep their header page for the lifetime of this process.
; Aligned loads are sufficient on x64: each new region is initialized
; in full before publication, and its used end can only advance.
heap_member:
    mov rcx,[heap_regions]
.next:
    test rcx,rcx
    jz .done
    cmp rax,rcx
    jb .outside
    cmp rax,[rcx+8]
    jb .done
.outside:
    mov rcx,[rcx]
    jmp .next
.done:
    ret

; Map rsi bytes of zero-filled memory, preserving the private ABI.
heap_map:
    push rcx
    push rdx
    push rdi
    push r8
    push r9
    push r10
    push r11
    xor edi,edi
    mov edx,3
    mov r10d,0x22
    mov r8,-1
    xor r9d,r9d
    mov eax,9
    system
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdi
    pop rdx
    pop rcx
    ret

; A large block owns its mapping. Keep the first page (region, block
; header and free-list link), and give the remaining pages back to the
; OS while idle. Poison mode deliberately keeps the overwritten bytes.
; RAX payload, RDX class, EDI 4 for discard or 0 for explicit recommit.
heap_pages:
    push rax
    push rcx
    push rdx
    push rsi
    push rdi
    push r11
    lea ecx,[rdx-54]
    mov esi,1
    shl rsi,cl
    mov edx,edi
    lea rdi,[rax+4096-48]
    mov eax,28                         ; madvise(MADV_DONTNEED)
    system
    test edx,edx
    jnz .done                           ; discard is a best-effort hint
    test rax,rax
    js sl_Platform.Abort
.done:
    pop r11
    pop rdi
    pop rsi
    pop rdx
    pop rcx
    pop rax
    ret

; Input rcx byte count, result rax. Preserve all other registers except rcx.
sl_allocate:
    add rcx,15
    jc sl_Platform.Abort
    and rcx,-16
    jnz .sized
    mov ecx,16
.sized:
    push rdx
    push rdi
    mov rdx,rcx
    shr rdx,4
    cmp rcx,1024
    jbe .list
    lea rdx,[rcx-1]
    bsr rdx,rdx
    cmp edx,30
    ja sl_Platform.Abort
    lea ecx,[rdx+1]
    mov eax,1
    shl rax,cl
    mov rcx,rax
    add edx,55
.list:
    lea rdi,[lists]
    lea rdi,[rdi+rdx*8]
.spin:
    mov eax,1
    xchg [heap_lock],eax
    test eax,eax
    jz .locked
    pause
    jmp .spin
.locked:
    ; The allocator lock covers both paths, including reused blocks.
    cmp byte [counting],2
    jne .tracked
    inc qword [allocations]
.tracked:
    mov rax,[rdi]
    test rax,rax
    jz .fresh
    push qword [rax]
    pop qword [rdi]
    mov dword [heap_lock],0
%ifdef RECOMMIT
    cmp edx,LARGE_CLASS
    jb .committed
    cmp byte [poison],0
    jne .committed
    xor edi,edi
    call heap_pages
%ifdef SLURBOS
    ; A successful SlurbOS Commit accepts only uncommitted pages.
    ; Their first fault supplies zeros. Clear just the payload that
    ; shared the retained page with the 32 + 16 byte headers.
    mov ecx,4096-48
%endif
.committed:
%endif
    lock inc qword [live]
    mov rdi,ALLOCATED
    mov [rax-8],rdi
    push rax
    mov rdi,rax
    shr rcx,3
    xor eax,eax
    rep stosq
    pop rax
    pop rdi
    pop rdx
    ret
.fresh:
    ; The size-class lock also serializes carving and publication.
    ; Region header: previous, used end, mapping end, reserved.
    cmp edx,LARGE_CLASS
    jae .large
    mov rdi,[heap_current]
    test rdi,rdi
    jz .small
    mov rax,[rdi+8]
    lea rcx,[rax+rcx+16]
    cmp rcx,[rdi+16]
    jbe .carve
    sub rcx,rax
    sub rcx,16
.small:
    push rsi
    mov esi,REGION_BYTES
    jmp .map
.large:
    push rsi
    lea rsi,[rcx+4096]
.map:
    call heap_map
    test rax,rax
    jle .failed
    mov rdi,rax
    add rsi,rax
    mov [rdi+16],rsi
    pop rsi
    mov rax,[heap_regions]
    mov [rdi],rax
    lea rax,[rdi+32]
    lea rcx,[rax+rcx+16]
    mov [rdi+8],rcx
    mov [heap_regions],rdi
    cmp edx,LARGE_CLASS
    jae .carve
    mov [heap_current],rdi
.carve:
    mov [rdi+8],rcx
    mov [rax],rdx
    mov rdi,ALLOCATED
    mov [rax+8],rdi
    mov dword [heap_lock],0
    add rax,16
    lock inc qword [live]
    pop rdi
    pop rdx
    ret
.failed:
    mov dword [heap_lock],0
    jmp sl_Platform.Abort

; Release the block at rax. Null and addresses outside the heap, such as
; constant data, are ignored. Releasing anything but a live block is a
; fatal error. Preserves every register. With SLURB_HEAP=poison in the
; environment a released block is overwritten, so a later use of it reads
; no plausible value.
sl_free:
    push rcx
    call heap_member
    jz .done
    mov rcx,ALLOCATED
    cmp [rax-8],rcx
    jne .corrupt
    mov rcx,RELEASED
    mov [rax-8],rcx
    lock dec qword [live]
    push rdx
    mov edx,[rax-16]
    cmp byte [poison],0
    jne .poison
    cmp edx,LARGE_CLASS
    jb .link
    push rdi
    mov edi,4
    call heap_pages
    pop rdi
    jmp .link
.poison:
    push rdi
    push rax
    mov rdi,rax
    mov rcx,rdx
    shl rcx,4
    cmp rdx,64
    jbe .fill
    lea ecx,[rdx-54]
    mov eax,1
    shl rax,cl
    mov rcx,rax
.fill:
    shr rcx,3
    mov rax,0xdddddddddddddddd
    rep stosq
    pop rax
    pop rdi
.link:
    mov ecx,1
    xchg [heap_lock],ecx
    test ecx,ecx
    jz .locked
    pause
    jmp .link
.locked:
    lea rcx,[lists]
    push qword [rcx+rdx*8]
    pop qword [rax]
    mov [rcx+rdx*8],rax
    mov dword [heap_lock],0
    pop rdx
.done:
    pop rcx
    ret
.corrupt:
    lea rsi,[corrupt]
    call message
    mov edi,134
    jmp exit

; Immutable text and byte blocks are shared: every holder owns one count.
; sl_retain adds a holder of the block at rax and sl_release removes one,
; releasing the block with its last holder. Both ignore null and constant
; data and preserve every register.
sl_retain:
    push rcx
    call heap_member
    jz .done
    mov rcx,ALLOCATED
    cmp [rax-8],rcx
    jne sl_free.corrupt
    lock inc dword [rax-12]
.done:
    pop rcx
    ret
sl_release:
    push rcx
    call heap_member
    jz .done
    mov rcx,ALLOCATED
    cmp [rax-8],rcx
    jne sl_free.corrupt
    lock dec dword [rax-12]
    jns .done
    mov dword [rax-12],0
    pop rcx
    jmp sl_free
.done:
    pop rcx
    ret
; Remove one holder of the block in rax and report with ZF set that it was
; the last one, so the caller releases what the block holds and frees it.
; A null or constant value has no last holder.
sl_last_holder:
    push rcx
    call heap_member
    jz .held
    mov rcx,ALLOCATED
    cmp [rax-8],rcx
    jne sl_free.corrupt
    lock dec dword [rax-12]
    jns .held
    mov dword [rax-12],0
    pop rcx
    cmp eax,eax
    ret
.held:
    pop rcx
    test rsp,rsp
    ret
; Remove one holder of the occurrence in rax. The last one releases the
; payload through the glue its type's name table carries, the prior
; occurrence, and the block. Every register is preserved.
sl_release_error:
    push rcx
    call sl_last_holder
    jnz .done
    push rdx
    push rsi
    push rdi
    push r8
    push r9
    push r10
    push r11
    push rax
    mov rcx,[rax+40]
    test rcx,rcx
    jz .prior
    mov rdx,[rax+304]
    test rdx,rdx
    jz .plain
    mov rcx,[rdx]
    sub rdx,8                      ; descending specialization context
    jmp .drop
.plain:
    mov rcx,[rcx-8]
.drop:
    test rcx,rcx
    jz .prior
    mov rax,[rax+24]
    call rcx
.prior:
    mov rax,[rsp]
    mov rax,[rax+16]
    call sl_release_error
    pop rax
    call sl_free
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdi
    pop rsi
    pop rdx
.done:
    pop rcx
    ret

; A result stores a success word and a null or owned occurrence pointer.
sl_success:
    xor edx,edx
    jmp pack
sl_failure:
    mov rdx,rax
    xor eax,eax
pack:
    push rax
    mov ecx,16
    call sl_allocate
    pop qword [rax]
    mov [rax+8],rdx
    ret

; A capture saves its predecessor, handler PC, frame and prior context.
; A failure restores the exact expression stack, including any outer
; argument temporaries, without invoking code in a discarded frame.
; An occurrence holds the type code, position, prior occurrence, payload,
; frame count and up to 32 return addresses ordered from the origin out.
; Slurb code calls sl_raise, so its return address identifies the origin.
sl_raise:
    pop r9
raise_with:
    call occurrence
    jmp sl_rethrow
; A runtime operation reports at the Slurb call site recorded on entry.
raise_runtime:
    mov r9,[r13+192]
    jmp raise_with
occurrence:
    push rax
    push rdx
    push r8
    push r9
    push r11
    push r10
    mov ecx,48+8*32+8
    call sl_allocate
    pop r10
    pop r11
    pop r9
    pop r8
    pop rdx
    pop rcx
    mov [rax],ecx
    mov [rax+8],edx
    cmp ecx,100000                 ; an instantiated nominal error
    jae .descriptor
    xor r10d,r10d
.descriptor:
    mov [rax+304],r10
    mov [rax+16],r14
    xchg rax,r14                    ; the occurrence holds its prior one
    call sl_retain
    xchg rax,r14
    mov [rax+24],r8
    cmp ecx,8
    jae .named
    xor r11d,r11d
.named:
    mov [rax+40],r11
    lea rdi,[rax+48]
    xor ecx,ecx
    test r9,r9
    jz .chain
    mov [rdi],r9
    add rdi,8
    inc ecx
.chain:
    mov rsi,rbp
    lea r10,[run_task.returned]
.walk:
    test rsi,rsi
    jz .end
    cmp ecx,32
    jae .end
    mov rdx,[rsi+8]
    cmp rdx,r10
    je .end
    mov [rdi],rdx
    add rdi,8
    inc ecx
    mov rsi,[rsi]
    jmp .walk
.end:
    mov [rax+32],ecx
    ret

; Name of the Slurb function containing return address rdx, or zero.
global sl_trace_names
%ifdef WINDOWS
lookup:
    mov r10,[main_trace]
    mov r11,[main_trace+8]
%else
extern __start_sltrace,__stop_sltrace
lookup:
    lea r10,[__start_sltrace]
    lea r11,[__stop_sltrace]
%endif
    mov r8,[traces]                 ; snapshot for this lookup
.next:
    cmp r10,r11
    jae .table
    cmp rdx,[r10]
    jbe .skip
    cmp rdx,[r10+8]
    ja .skip
    mov rsi,[r10+16]
    ret
.skip:
    add r10,24
    jmp .next
.table:
    test r8,r8
    jz .none
    mov r10,[r8]
    mov r11,[r8+8]
    mov r8,[r8+16]
    jmp .next
.none:
    xor esi,esi
    ret

; Check a shared library before Slurb initialization. rax holds its
; metadata, rdi a list of NUL-terminated lines ending with an empty one,
; rsi its file name and rdx..rcx its trace table. Every expected line must
; occur as a whole metadata line, or the process exits with status 1
; before any provider code beyond this query runs.
sl_check_provider:
    push rbx
    push r12
    push r13
    push r14
    sub rsp,24
    mov [rsp],rdx
    mov [rsp+8],rcx
    mov rbx,rax
    mov r12,rdi
    mov r13,rsi
.expect:
    cmp byte [r12],0
    je .accepted
    mov rsi,rbx
.line:
    cmp byte [rsi],0
    je .missing
    xor ecx,ecx
.compare:
    mov al,[r12+rcx]
    test al,al
    jz .ended
    cmp al,[rsi+rcx]
    jne .advance
    inc rcx
    jmp .compare
.ended:
    cmp byte [rsi+rcx],10
    je .found
.advance:
    mov al,[rsi]
    test al,al
    jz .missing
    inc rsi
    cmp al,10
    jne .advance
    jmp .line
.found:
    lea r12,[r12+rcx+1]
    jmp .expect
.missing:
    lea rsi,[incompatible]
    call message
    mov rsi,r13
    call message
    lea rsi,[lacks]
    call message
    mov rsi,r12
    call message
    lea rsi,[newline]
    call message
    mov edi,1
    jmp exit
.accepted:
    ; Startup and deferred loads serialize writers. Existing tasks may
    ; report failures concurrently. Publish each complete, permanent
    ; node with one aligned store, without moving an earlier table.
    mov rdx,[rsp]
    mov rcx,[rsp+8]
    cmp rdx,rcx
    jae .done
    mov r8,[traces]
.known:
    test r8,r8
    jz .record
    cmp [r8],rdx
    je .done
    mov r8,[r8+16]
    jmp .known
.record:
    mov rax,[trace_next]
    lea rsi,[rax+24]
    cmp rsi,[trace_limit]
    jbe .append
    mov esi,4096
    call heap_map
    test rax,rax
    jle sl_Platform.Abort
    lea rsi,[rax+4096]
    mov [trace_limit],rsi
.append:
    mov [rax],rdx
    mov [rax+8],rcx
    mov r8,[traces]
    mov [rax+16],r8
    lea rsi,[rax+24]
    mov [trace_next],rsi
    mov [traces],rax
.done:
    add rsp,24
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

%ifndef WINDOWS
; A deferred library could not be opened (rdi = 0) or a contracted
; entry was not found in the opened image (rdi = the symbol name).
global sl_provider_missing
sl_provider_missing:
    push rbx
    mov rbx,rsi
    mov r12,rdi
    lea rsi,[absent]
    test r12,r12
    jz .file
    lea rsi,[incompatible]
.file:
    call message
    mov rsi,rbx
    call message
    test r12,r12
    jz .done
    lea rsi,[lacks]
    call message
    mov rsi,r12
    call message
.done:
    lea rsi,[newline]
    call message
    mov edi,1
    jmp exit
%endif

; Vector<string> of the resolved frames of the occurrence in rax.
sl_trace_names:
    push rbx
    push r12
    push r13
    mov rbx,rax
    mov ecx,24
    call sl_allocate
    mov r12,rax
    xor r13d,r13d
.frame:
    cmp r13d,[rbx+32]
    jae .done
    mov rdx,[rbx+48+r13*8]
    inc r13d
    call lookup
    test rsi,rsi
    jz .frame
    xor ecx,ecx
.length:
    cmp byte [rsi+rcx],0
    je .copy
    inc ecx
    jmp .length
.copy:
    call new_text
    mov rdi,r12
    call sl_append
    jmp .frame
.done:
    mov rax,r12
    pop r13
    pop r12
    pop rbx
    ret

sl_rethrow:
    test r15,r15
    jz report
    mov rsp,r15
    pop r15
    pop rdx
    pop rbp
    pop r14
    jmp rdx

report:
    xor edx,edx
    lea rcx,[entry_main]
    push rax
    push rax
    call unhandled
    pop rax
    pop rax
    call sl_release_error
    jmp failed

; Report the unhandled occurrence in rax. rdx is the handler a thread was
; spawned with, or zero for the executable's own, and rcx names the entry
; the error escaped from. Without a selected handler this is the standard
; report. A failure escaping the handler is a panic, so reporting cannot
; recurse. Preserves rbx, r12 and r13 like print_report.
unhandled:
    test rdx,rdx
    jnz .custom
    mov rdx,[sl_unhandled_handler]
    test rdx,rdx
    jz print_report
.custom:
    push rbp
    mov rbp,rsp
    push rbx
    push r12
    push rdx
    push rax
    push rcx
    call sl_retain                  ; the wrapper owns an occurrence holder
    mov ecx,16
    call sl_allocate
    pop qword [rax+8]
    pop qword [rax]
    pop rdx
    and rsp,-16
    push rax                        ; the slot the handler borrows
    push r14
    push rbp
    lea rcx,[.escaped]
    push rcx
    push r15
    mov r15,rsp
    lea rax,[rsp+32]
    sub rsp,8
    push rax
    push rax
    call rdx
    mov rax,[r15+32]                ; the slot, unless the handler kept it
    call sl_last_holder
    jnz .kept
    push rax
    mov rax,[rax]
    call sl_release_error
    pop rax
    call sl_free
.kept:
    mov r15,[r15]
    mov rbx,[rbp-8]
    mov r12,[rbp-16]
    leave
    ret
.escaped:
    lea rsi,[handler_failed]
    call message
    mov edi,134
    jmp exit

; The standard report of the unhandled error in rax, for handlers.
sl_report_unhandled:
    mov rax,[rax]
    jmp print_report
; Print the occurrence in rax, its trace and prior context to stderr.
print_report:
    push rbx
    push r12
    push r13
    mov rbx,rax
.next:
    mov eax,[rbx]
    mov r13,[rbx+40]
    test r13,r13
    jnz .domain
    cmp eax,7
    jbe .known
    xor eax,eax
.known:
    lea rsi,[errors]
    mov rsi,[rsi+rax*8]
    call message
    jmp .where
.domain:
    mov rsi,[r13]
    call message
    mov rdx,[rbx+24]
    cmp qword [r13+8],0
    je .tag
    mov rdx,[rdx]
.tag:
    cmp rdx,[r13+16]
    jae .where
    push rdx
    lea rsi,[dot]
    call message
    pop rdx
    mov rsi,[r13+24+rdx*8]
    call message
.where:
    mov eax,[rbx+8]
    test eax,eax
    js .line
    lea rsi,[location]
    call message
    mov eax,[rbx+8]
    lea rdi,[digits]
    call append_uint
    jmp .end
.line:
    lea rsi,[at_line]
    call message
    mov eax,[rbx+8]
    neg eax
    shr eax,16
    lea rdi,[digits]
    call append_uint
    mov al,':'
    stosb
    mov eax,[rbx+8]
    neg eax
    movzx eax,ax
    call append_uint
.end:
    mov al,10
    stosb
    xor al,al
    stosb
    lea rsi,[digits]
    call message
    xor r12d,r12d
.frames:
    cmp r12d,[rbx+32]
    jae .context
    mov rdx,[rbx+48+r12*8]
    inc r12d
    call lookup
    test rsi,rsi
    jz .frames
    push rsi
    lea rsi,[frame]
    call message
    pop rsi
    call message
    lea rsi,[newline]
    call message
    jmp .frames
.context:
    mov rbx,[rbx+16]
    test rbx,rbx
    jz .printed
    lea rsi,[previous]
    call message
    jmp .next
.printed:
    pop r13
    pop r12
    pop rbx
    ret
%include "decimal.inc"

; panic(message): print the message in rax and exit with status 134.
sl_panic_text:
    and rsp,-16
    push rax
    push rax
    lea rsi,[panicked]
    call message
    mov rsi,[rsp]
    mov edx,[rsi]
    add rsi,4
    mov edi,2
    call write_all
    lea rsi,[newline]
    call message
    mov edi,134
    jmp exit
sl_assert_failed:
    and rsp,-16
    lea rsi,[asserted]
    call message
    mov edi,134
    jmp exit
sl_Platform.Abort:
    lea rsi,[fatal]
    call message
failed:
    mov edi,1
    jmp exit
message:
    xor edx,edx
.size:
    cmp byte [rsi+rdx],0
    je .send
    inc edx
    jmp .size
.send:
    mov edi,2
    jmp write_all

sl_Console.Print:
    mov r10,[rsp]
    mov [r13+192],r10
    mov rsi,[rsp+8]
    mov edx,[rsi]
    add rsi,4
    mov edi,1
    call write_all
    ; Print owns its argument, like every callee.
    push rax
    mov rax,[rsp+16]
    call sl_release
    pop rax
    test eax,eax
    jnz io_error
    ret
write_all:
    test edx,edx
    jz .done
.retry:
    mov eax,1
    system
    cmp eax,-4
    je .retry
    test rax,rax
    jle .fail
    add rsi,rax
    sub edx,eax
    jnz .retry
.done:
    xor eax,eax
    ret
.fail:
    ret
; The same for a file: each write may run on the blocking I/O worker.
write_file:
    test edx,edx
    jz .done
.retry:
    mov eax,1
    call blocking
    cmp eax,-4
    je .retry
    test rax,rax
    jle .fail
    add rsi,rax
    sub edx,eax
    jnz .retry
.done:
    xor eax,eax
.fail:
    ret

; Path in rax, open flags in esi. Reject embedded NUL, including in
; otherwise valid UTF-8 text. Never truncate a path to fit the buffer.
open_file:
    mov ecx,[rax]
    cmp ecx,4095
    ja .invalid
    sub rsp,4096
    mov rdi,rsp
    xor edx,edx
.copy:
    cmp edx,ecx
    je .ready
    mov r8b,[rax+rdx+4]
    test r8b,r8b
    jz .invalid
    mov [rdi+rdx],r8b
    inc edx
    jmp .copy
.ready:
    mov byte [rdi+rdx],0
    mov edx,0o666
.open:
    mov eax,2
    call blocking
    cmp eax,-4
    je .open
    test eax,eax
    js io_error
    mov edi,eax
    add rsp,4096
    ret
.invalid:
    mov eax,-22
io_error:
    mov r8d,eax
    neg r8d
    mov eax,4
    mov edx,r12d
    jmp raise_runtime

sl_write:
    mov r10,[rsp]
    mov [r13+192],r10
    mov rax,[rsp+24]
    mov esi,0x80241                 ; O_CLOEXEC | O_WRONLY | O_CREAT | O_TRUNC
    call open_file
    mov rsi,[rsp+8]
    mov edx,[rsi]
    add rsi,4
    call write_file
    mov ebx,eax
    mov eax,3
    system
    test ebx,ebx
    cmovnz eax,ebx
    test eax,eax
    js io_error
    ret

; Mode 0 strict UTF-8, 1 lossy UTF-8, 2 bytes. Read to EOF even for
; non-seekable sources. Publish the allocation only after successful close.
sl_read:
    mov r10,[rsp]
    mov [r13+192],r10
    mov ebx,ecx
    mov rax,[rsp+8]
    mov esi,0x80000
    call open_file
read_descriptor:
    mov r8d,8192
    lea ecx,[r8+4]
    call sl_allocate
    mov r9,rax
    lea rsi,[r9+4]
.more:
    lea rdx,[r9+r8+4]
    sub rdx,rsi
    jnz .space
    push rdi
    lea rcx,[r8*2+4]
    call sl_allocate
    mov rsi,r9
    mov rdi,rax
    lea ecx,[r8+4]
    rep movsb
    mov rsi,rdi
    pop rdi
    xchg r9,rax
    call sl_free                    ; the outgrown buffer
    mov edx,r8d
    shl r8d,1
.space:
    cmp edx,8192
    jbe .read
    mov edx,8192
.read:
    xor eax,eax
    test ebx,8
    jnz .ready
    call blocking                   ; a file read may block its thread
    jmp .result
.ready:
    system                         ; a nonblocking descriptor reports -EAGAIN
.result:
    cmp eax,-4
    je .more
    cmp eax,-11
    je .wait
    test rax,rax
    jle .close
    add rsi,rax
    jmp .more
.wait:
    push rsi
    mov esi,1                          ; EPOLLIN
    call wait_fd
    pop rsi
    test eax,eax
    jns .more
.close:
    mov r10d,eax
    test ebx,8
    jnz .kept
    mov eax,3
    system
    test r10d,r10d
    cmovnz eax,r10d
    jmp .closed
.kept:
    mov eax,r10d
.closed:
    and ebx,7
    test eax,eax
    jns .complete
    xchg rax,r9
    call sl_free
    mov rax,r9
    jmp io_error
.complete:
    lea r10,[r9+4]
    mov rdi,rsi
    sub rsi,r10
    mov [r9],esi
    cmp ebx,2
    je .return
    mov rsi,r10
    cmp dword [r9],3
    jb .start
    cmp word [rsi],0xbbef
    jne .start
    cmp byte [rsi+2],0xbf
    jne .start
    add rsi,3
.start:
    ; Strict decoding never writes more bytes than it consumes.
    ; Lossy decoding expands each input byte to at most three bytes,
    ; with one padding byte for the final four-byte replacement store.
    mov r8,r10
    test ebx,ebx
    jz .decode
    mov ecx,[r9]
    lea rcx,[rcx+rcx*2+5]
    call sl_allocate
    mov r9,rax
    lea r8,[r9+4]
.decode:
    cmp rsi,rdi
    jae .end
    mov rdx,rsi
    movzx eax,byte [rsi]
    inc rsi
    cmp eax,128
    jb .copy
    cmp eax,194
    jb .bad
    cmp eax,244
    ja .bad
    mov ecx,1
    cmp eax,224
    jb .continuation
    inc ecx
    cmp eax,240
    jb .continuation
    inc ecx
.continuation:
    cmp rsi,rdi
    jae .bad
    movzx r11d,byte [rsi]
    cmp r11d,128
    jb .bad
    cmp r11d,191
    ja .bad
    cmp eax,224
    jne .not_e0
    cmp r11d,160
    jb .bad
.not_e0:
    cmp eax,237
    jne .not_ed
    cmp r11d,160
    jae .bad
.not_ed:
    cmp eax,240
    jne .not_f0
    cmp r11d,144
    jb .bad
.not_f0:
    cmp eax,244
    jne .valid
    cmp r11d,144
    jae .bad
.valid:
    xor eax,eax
    inc rsi
    dec ecx
    jnz .continuation
.copy:
    mov al,[rdx]
    mov [r8],al
    inc rdx
    inc r8
    cmp rdx,rsi
    jb .copy
    jmp .decode
.bad:
    test ebx,ebx
    jnz .replace
    sub rdx,r10
    mov rax,r9
    call sl_free
    mov eax,5
    jmp raise_runtime
.replace:
    mov dword [r8],0xbdbfef
    add r8,3
    jmp .decode
.end:
    test ebx,ebx
    jz .sized
    lea rax,[r10-4]                 ; lossy text left the byte buffer behind
    call sl_free
.sized:
    mov rcx,r8
    sub rcx,r9
    lea eax,[rcx-4]
    mov [r9],eax
.return:
    mov rax,r9
    ret

; Vector header: count, capacity, data pointer. Elements use eight bytes.
global sl_append,sl_clone_vector
sl_append:
    mov r9,rax
    mov r8,rdi
    mov edx,[rdi]
    cmp edx,[rdi+8]
    jb .store
    lea ecx,[rdx*2+4]
    mov [rdi+8],ecx
    shl rcx,3
    call sl_allocate
    mov rsi,[r8+16]
    mov [r8+16],rax
    mov rdi,rax
    mov ecx,edx
    mov rax,rsi
    rep movsq
    call sl_free
.store:
    mov rdi,[r8+16]
    mov [rdi+rdx*8],r9
    inc dword [r8]
    mov rax,r8
    ret

sl_clone_vector:
    mov rsi,rax
    mov ecx,24
    call sl_allocate
    mov r8,rax
    mov edx,[rsi]
    mov [rax],edx
    mov [rax+8],edx
    mov rsi,[rsi+16]
    lea ecx,[rdx*8]
    call sl_allocate
    mov [r8+16],rax
    mov rdi,rax
    mov ecx,edx
    rep movsq
    mov rax,r8
    ret

%include "tasks.inc"
%include "text.inc"
%include "scalars.inc"
%include "dict.inc"
%include "float.inc"
%include "iter.inc"
%include "parse.inc"
%include "io.inc"
%ifdef WINDOWS
    %include "kernel32.inc"
%endif
