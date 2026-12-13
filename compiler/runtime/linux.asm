; Linux application adapter for the private synchronous profile. All
; persistent values live in a checked per-process allocation region.
bits 64
default rel
section .note.GNU-stack noalloc noexec nowrite progbits
section .slmeta progbits alloc noexec nowrite align=1
    db "SLM1 linux-app-x64 stack16 i32 b32 str64 sync Platform",10
    db "+Platform.Abort 0",10
    db "SLM1 linux-app-x64 stack16 i32 b32 str64 sync Console",10
    db "+Console.Print 3",10
section sltrace progbits alloc noexec nowrite align=8
section .bss
alignb 16
heap: resb 64*1024*1024
heap_end:
digits: resb 32
traces: resq 2*16                   ; trace tables of checked providers
trace_count: resq 1

section .data
cursor: dq heap
section .rodata
fatal: db "panic: allocation or assertion",10,0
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
incompatible: db "slurb: incompatible provider ",0
lacks: db ": missing ",0
errors: dq domain,overflow,division,bounds,io,encoding,cancelled,format
section .text
global _start,sl_Platform.Abort,sl_Console.Print,sl_allocate,sl_panic_text,sl_assert_failed,sl_check_provider
global sl_raise,sl_rethrow,sl_success,sl_failure,sl_read,sl_write
extern ENTRY, sl_startup
_start:
    xor ebp,ebp
    lea r13,[main_task]
    call tasks_init
    xor r15d,r15d                   ; nearest capture
    xor r14d,r14d                   ; handled occurrence
    call sl_startup                 ; check providers, initialize modules
    call ENTRY
%ifdef VOID_MAIN
    xor eax,eax
%endif
    mov edi,eax
exit:
    mov eax,231
    syscall
    ud2

; Input rcx byte count, result rax. Preserve all other registers except rcx.
sl_allocate:
    add rcx,15
    jc sl_Platform.Abort
    and rcx,-16
    push rdx
    mov rdx,rcx
.retry:
    mov rax,[cursor]
    mov rcx,rdx
    add rcx,rax
    jc sl_Platform.Abort
    cmp rcx,heap_end
    ja sl_Platform.Abort
    lock cmpxchg [cursor],rcx
    jne .retry
    pop rdx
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
    mov ecx,48+8*32
    call sl_allocate
    pop r11
    pop r9
    pop r8
    pop rdx
    pop rcx
    mov [rax],ecx
    mov [rax+8],edx
    mov [rax+16],r14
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
extern __start_sltrace,__stop_sltrace
lookup:
    lea r10,[__start_sltrace]
    lea r11,[__stop_sltrace]
    xor r8d,r8d                     ; next provider table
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
    cmp r8,[trace_count]
    jae .none
    mov r9,r8
    shl r9,4
    lea r10,[traces]
    mov r11,[r10+r9+8]
    mov r10,[r10+r9]
    inc r8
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
    sub rsp,8
    mov rbx,rax
    mov r12,rdi
    mov r13,rsi
    mov r8,[trace_count]
    cmp r8,16
    jae .expect
    shl r8,4
    lea r9,[traces]
    mov [r9+r8],rdx
    mov [r9+r8+8],rcx
    inc qword [trace_count]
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
    add rsp,8
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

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
    call print_report
    jmp failed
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
    test eax,eax
    jnz io_error
    ret
write_all:
    test edx,edx
    jz .done
.retry:
    mov eax,1
    syscall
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
    syscall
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
    call write_all
    mov ebx,eax
    mov eax,3
    syscall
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
    lea ecx,[r8*2+4]
    call sl_allocate
    mov rsi,r9
    mov rdi,rax
    lea ecx,[r8+4]
    rep movsb
    mov rsi,rdi
    pop rdi
    mov r9,rax
    mov edx,r8d
    shl r8d,1
.space:
    cmp edx,8192
    jbe .read
    mov edx,8192
.read:
    xor eax,eax
    syscall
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
    syscall
    test r10d,r10d
    cmovnz eax,r10d
    jmp .closed
.kept:
    mov eax,r10d
.closed:
    and ebx,7
    test eax,eax
    js io_error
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
    ; Decode into the original region for strict text. Lossy decoding
    ; may grow, so start its output after the original byte buffer.
    mov r8,r10
    test ebx,ebx
    jz .decode
    mov ecx,[r9]
    lea ecx,[rcx+rcx*2+4]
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
    cmp r8,heap_end-4
    ja sl_Platform.Abort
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
    mov eax,5
    jmp raise_runtime
.replace:
    cmp r8,heap_end-4
    ja sl_Platform.Abort
    mov dword [r8],0xbdbfef
    add r8,3
    jmp .decode
.end:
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
    rep movsq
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
%include "dict.inc"
%include "float.inc"
%include "iter.inc"
%include "parse.inc"
%include "io.inc"
