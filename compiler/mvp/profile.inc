; Private SlurbOS x64 ABI. All results in eax. Arguments are pushed left
; to right, 16 bytes each. Callers own arguments and align rsp before call.
; No red zone. Only rsp/rbp are preserved across internal calls.
bits 64
default rel
%ifidn __?OUTPUT_FORMAT?__,bin
    %define CONST section .rodata align=8
    %define META section .slmeta align=1
%elifidn __?OUTPUT_FORMAT?__,elf64
    section .note.GNU-stack noalloc noexec nowrite progbits
    %ifdef SHARED
        ; Absolute addresses in shared libraries are relocated at load time.
        %define ELF_SHARED
        %define CONST section .data.rel.ro align=8
    %else
        %define CONST section .rodata
    %endif
    %define META section .slmeta progbits alloc noexec nowrite align=1
%else
    ; A PE image imports through thunks and address slots the linker
    ; supplies, so code for a library is the same as for an executable.
    %define CONST section .rdata
    %define META section .slmeta rdata align=1
    %ifdef APPLICATION
        %define PE_APPLICATION
    %endif
%endif
%macro sl_header 1
    META
    db "SLM1 ", TARGET, " stack16 i32 b32 str64 sync ", %str(%1), 10
    db "-Platform.Abort 0", 10
    section .text
    %ifdef APPLICATION
        extern sl_raise, sl_rethrow, sl_success, sl_failure, sl_allocate, sl_free, sl_specialize
        extern sl_report_unhandled
        extern sl_start, sl_spawn, sl_wait, sl_join, sl_yield, sl_start_async, sl_async_enter
        extern sl_read, sl_write, sl_append, sl_clone_vector
        extern sl_concat, sl_int_text, sl_char_text, sl_text_before, sl_text_after
        extern sl_text_contains, sl_text_starts, sl_text_ends, sl_text_trim
        extern sl_text_split, sl_text_parse, sl_text_count, sl_trace_names
        extern sl_dict_new, sl_dict_find, sl_dict_insert, sl_dict_remove
        extern sl_dict_keys, sl_dict_clone, sl_text_copy, sl_panic_text, sl_assert_failed, sl_hash_text, sl_long_text, sl_ulong_text, sl_float_text, sl_double_text
        extern sl_iter_class_next, sl_iter_class_drop, sl_iter_map_next, sl_iter_map_drop, sl_iter_filter_next
        extern sl_abandon, sl_native_resume, sl_thread_plain, sl_thread_exec, sl_cancelled
        extern sl_cancel_with, sl_cancel_protect, sl_pipe_open, sl_pipe_write, sl_pipe_read
        extern sl_pipe_close, sl_pipe_reset, sl_pipe_drop, sl_sleep, sl_thread_id
        extern sl_text_parse_long, sl_text_parse_ulong, sl_text_parse_float, sl_text_parse_double
        extern sl_mutex_lock, sl_mutex_unlock, sl_submit, sl_submit_local, sl_abandon_local
        extern sl_text_scalars
        extern sl_bytes_pack
        extern sl_sync_drive, sl_retain, sl_release, sl_last_holder, sl_release_error
        %ifdef ELF_SHARED
            ; Shared libraries reach the runtime through the executable's PLT.
            %define sl_raise sl_raise wrt ..plt
            %define sl_rethrow sl_rethrow wrt ..plt
            %define sl_success sl_success wrt ..plt
            %define sl_failure sl_failure wrt ..plt
            %define sl_allocate sl_allocate wrt ..plt
            %define sl_specialize sl_specialize wrt ..plt
            %define sl_free sl_free wrt ..plt
            %define sl_report_unhandled sl_report_unhandled wrt ..plt
            %define sl_start sl_start wrt ..plt
            %define sl_start_async sl_start_async wrt ..plt
            %define sl_async_enter sl_async_enter wrt ..plt
            %define sl_spawn sl_spawn wrt ..plt
            %define sl_wait sl_wait wrt ..plt
            %define sl_join sl_join wrt ..plt
            %define sl_yield sl_yield wrt ..plt
            %define sl_abandon sl_abandon wrt ..plt
            %define sl_mutex_lock sl_mutex_lock wrt ..plt
            %define sl_text_scalars sl_text_scalars wrt ..plt
            %define sl_bytes_pack sl_bytes_pack wrt ..plt
            %define sl_sync_drive sl_sync_drive wrt ..plt
            %define sl_retain sl_retain wrt ..plt
            %define sl_release sl_release wrt ..plt
            %define sl_last_holder sl_last_holder wrt ..plt
            %define sl_release_error sl_release_error wrt ..plt
            %define sl_submit sl_submit wrt ..plt
            %define sl_submit_local sl_submit_local wrt ..plt
            %define sl_abandon_local sl_abandon_local wrt ..plt
            %define sl_mutex_unlock sl_mutex_unlock wrt ..plt
            %define sl_native_resume sl_native_resume wrt ..plt
            %define sl_thread_plain sl_thread_plain wrt ..plt
            %define sl_thread_exec sl_thread_exec wrt ..plt
            %define sl_cancelled sl_cancelled wrt ..plt
            %define sl_cancel_with sl_cancel_with wrt ..plt
            %define sl_cancel_protect sl_cancel_protect wrt ..plt
            %define sl_pipe_open sl_pipe_open wrt ..plt
            %define sl_pipe_write sl_pipe_write wrt ..plt
            %define sl_pipe_read sl_pipe_read wrt ..plt
            %define sl_pipe_close sl_pipe_close wrt ..plt
            %define sl_pipe_reset sl_pipe_reset wrt ..plt
            %define sl_pipe_drop sl_pipe_drop wrt ..plt
            %define sl_sleep sl_sleep wrt ..plt
            %define sl_thread_id sl_thread_id wrt ..plt
            %define sl_read sl_read wrt ..plt
            %define sl_write sl_write wrt ..plt
            %define sl_append sl_append wrt ..plt
            %define sl_clone_vector sl_clone_vector wrt ..plt
            %define sl_concat sl_concat wrt ..plt
            %define sl_int_text sl_int_text wrt ..plt
            %define sl_char_text sl_char_text wrt ..plt
            %define sl_text_before sl_text_before wrt ..plt
            %define sl_text_after sl_text_after wrt ..plt
            %define sl_text_contains sl_text_contains wrt ..plt
            %define sl_text_starts sl_text_starts wrt ..plt
            %define sl_text_ends sl_text_ends wrt ..plt
            %define sl_text_trim sl_text_trim wrt ..plt
            %define sl_text_split sl_text_split wrt ..plt
            %define sl_text_parse sl_text_parse wrt ..plt
            %define sl_text_count sl_text_count wrt ..plt
            %define sl_trace_names sl_trace_names wrt ..plt
            %define sl_dict_new sl_dict_new wrt ..plt
            %define sl_dict_find sl_dict_find wrt ..plt
            %define sl_dict_insert sl_dict_insert wrt ..plt
            %define sl_dict_remove sl_dict_remove wrt ..plt
            %define sl_dict_keys sl_dict_keys wrt ..plt
            %define sl_dict_clone sl_dict_clone wrt ..plt
            %define sl_text_copy sl_text_copy wrt ..plt
            %define sl_panic_text sl_panic_text wrt ..plt
            %define sl_assert_failed sl_assert_failed wrt ..plt
            %define sl_hash_text sl_hash_text wrt ..plt
            %define sl_long_text sl_long_text wrt ..plt
            %define sl_ulong_text sl_ulong_text wrt ..plt
            %define sl_float_text sl_float_text wrt ..plt
            %define sl_double_text sl_double_text wrt ..plt
            %define sl_text_parse_long sl_text_parse_long wrt ..plt
            %define sl_text_parse_ulong sl_text_parse_ulong wrt ..plt
            %define sl_text_parse_float sl_text_parse_float wrt ..plt
            %define sl_text_parse_double sl_text_parse_double wrt ..plt
        %endif
    %endif
    %ifnidn __?OUTPUT_FORMAT?__,bin
        extern sl_Platform.Abort
    %endif
    %ifdef ELF_SHARED
        %define sl_Platform.Abort sl_Platform.Abort wrt ..plt
    %endif
%endmacro

; sl_address register, symbol: the address of a runtime routine, through
; the GOT in a shared library.
%macro sl_address 2
    %ifdef ELF_SHARED
        mov %1,[rel %2 wrt ..got]
    %else
        lea %1,[rel %2]
    %endif
%endmacro

; Linux hosted code has one common DWARF CIE per module. PC-relative
; addresses keep the frame data read-only in both images and libraries.
%ifdef APPLICATION
    %ifidn __?OUTPUT_FORMAT?__,elf64
        %define SL_FRAMES
        section .eh_frame progbits alloc noexec nowrite align=8
..@sl_cie:
        dd ..@sl_cie_end - $ - 4,0
        db 1,'zR',0,1,0x78,16,1,0x1b
        db 0x0c,7,8,0x90,1           ; CFA = rsp + 8, RIP at CFA - 8
        times (-($-..@sl_cie)) & 7 db 0
..@sl_cie_end:
        section .text
    %endif
%endif

%macro sl_frame 0
.frame_start:
    push rbp
    mov rbp,rsp
    sub rsp, (.slots * 8 + 15) & ~15
    %ifdef APPLICATION
        push r14
        push r15
    %endif
    %ifdef SL_FRAMES
%%body:
        section .eh_frame
.fde:
        dd .fde_end - .fde - 4
        dd $ - ..@sl_cie
        dd .frame_start - $
        dd .frame_end - .frame_start
        db 0                           ; empty augmentation
        db 0x41,0x0e,16,0x86,2         ; after push rbp
        db 0x43,0x0d,6                 ; after mov rbp,rsp
        db 0x04
        dd %%body - .frame_start - 4
        ; .slots is rounded to an even count. Encode the saved r14
        ; and r15 offsets as two-byte ULEBs, including large frames.
        db 0x8e,128 | ((.slots+3) & 127),(.slots+3) >> 7
        db 0x8f,128 | ((.slots+4) & 127),(.slots+4) >> 7
        %xdefine SL_ROW %%body
        section .text
    %endif
%endmacro

%macro sl_export 2-3 1
    META
    db "+", %str(%1), " ", %str(%2)
    %ifnidn %3,1
        db ">", %str(%3)
    %endif
    db 10
    section .text
    %ifdef SL_FRAMES
        global sl_%1:function (sl_%1.frame_end - sl_%1)
    %else
        global sl_%1
    %endif
sl_%1:
    sl_frame
%endmacro

; Shared text and byte blocks. sl_keep gives the value in rax another
; holder and sl_unshare removes one. Kernels hold only constant text.
%macro sl_keep 0
    %ifdef APPLICATION
        call sl_retain
    %endif
%endmacro
%macro sl_unshare 0
    %ifdef APPLICATION
        call sl_release
    %endif
%endmacro
; A shared cell with parts: ZF is set when the holder being removed was the
; last, so the glue goes on to release the parts and the cell.
%macro sl_last 0
    %ifdef APPLICATION
        call sl_last_holder
    %else
        cmp eax,eax
    %endif
%endmacro
; An error occurrence: its last holder releases payload and prior context.
%macro sl_unerror 0
    %ifdef APPLICATION
        call sl_release_error
    %endif
%endmacro

; panic(message) with the message in rax, and a failed Assert. Both end the
; process without unwinding. Kernels stop through Platform.Abort.
%macro sl_panic 0
    %ifdef APPLICATION
        jmp sl_panic_text
    %else
        jmp sl_Platform.Abort
    %endif
%endmacro
%macro sl_assert 0
    %ifdef APPLICATION
        jmp sl_assert_failed
    %else
        jmp sl_Platform.Abort
    %endif
%endmacro

; A module-private function such as a lambda body.
%macro sl_local 1
    section .text
%1:
    sl_frame
%endmacro

; The function an executable selected to report unhandled errors.
%macro sl_unhandled 1
    %ifdef APPLICATION
        global sl_unhandled_handler
        section .data
sl_unhandled_handler: dq sl_%1
        section .text
    %endif
%endmacro

%macro sl_import 2-3 1
    META
    db "-", %str(%1), " ", %str(%2)
    %ifnidn %3,1
        db ">", %str(%3)
    %endif
    db 10
    section .text
    %ifnidn __?OUTPUT_FORMAT?__,bin
        extern sl_%1
    %endif
    %ifdef ELF_SHARED
        call sl_%1 wrt ..plt
    %else
        call sl_%1
    %endif
%endmacro

; Public module storage: sl_static name, contract exports the eight-byte
; slot that follows, and sl_dataref register, symbol loads the address of an
; imported one. ELF images reach it through the global offset table, so an
; executable and a shared library agree on the one slot. A PE application
; image reaches it through the address slot __imp_name: the import table
; entry when another image exports the storage, otherwise a slot the build
; driver defines in the image itself.
%macro sl_static 2
    META
    db "+", %str(%1), " ", %str(%2), 10
    section .data
    %ifdef ELF_SHARED
        global sl_%1:data 8
    %else
        global sl_%1
    %endif
sl_%1:
%endmacro
%macro sl_dataref 2
    %ifdef SLURBOS
        ; The static SLX link resolves all public slots in the same image.
        lea %1,[rel %2]
    %elifidn __?OUTPUT_FORMAT?__,elf64
        mov %1,[rel %2 wrt ..got]
    %elifdef PE_APPLICATION
        extern __imp_%2
        mov %1,[rel __imp_%2]
    %else
        lea %1,[rel %2]
    %endif
%endmacro

; The name table of a public error type is exported under its qualified
; name, and importers identify the type by that one table.
%macro sl_nametable 1
    %ifdef ELF_SHARED
        global sl_names.%1:data 24
    %else
        global sl_names.%1
    %endif
sl_names.%1:
%endmacro
%macro sl_nameref 2
    %ifnidn __?OUTPUT_FORMAT?__,bin
        extern sl_names.%2
    %endif
    sl_dataref %1,sl_names.%2
%endmacro

; sl_bind name, contract[, result]: record a checked import that is
; referenced as data, such as an interface table entry.
%macro sl_bind 2-3 1
    META
    db "-", %str(%1), " ", %str(%2)
    %ifnidn %3,1
        db ">", %str(%3)
    %endif
    db 10
    section .text
    %ifnidn __?OUTPUT_FORMAT?__,bin
        extern sl_%1
    %endif
%endmacro

; Reference entries (slurb-sysv64-1 and slurb-win64-1): the sync entry of a
; public function for separately compiled callers sharing the runtime. The
; call context is the calling task. Slots point to argument storage, and a
; failure is captured and returned as an owned error with status 1.
; The asynchronous entry takes the same five arguments and a two-word
; continuation on the stack. It returns at once; the runtime runs the sync
; entry as a task of the caller's thread and then resumes the continuation.
%macro sl_reference_enter 1
    %ifdef APPLICATION
        %ifdef ELF_SHARED
            global sl_async.%1:function
        %else
            global sl_async.%1
        %endif
sl_async.%1:
        lea rax,[rel %%sync]
        jmp sl_async_enter
    %endif
    %ifdef ELF_SHARED
        global sl_ref.%1:function
    %else
        global sl_ref.%1
    %endif
sl_ref.%1:
%%sync:
    push rbp
    mov rbp,rsp
    push rbx
    push r12
    push r13
    push r14
    push r15
    push rdi
    push rsi
    %ifidn __?OUTPUT_FORMAT?__,win64
        mov r13,rcx
        mov rbx,rdx
        push qword [rbp+48]
        push r9
        push r9
    %else
        mov r13,rdi
        mov rbx,rsi
        push r8
        push rcx                    ; success storage: the body may use any
        push rcx                    ; register, so it is kept in the frame
    %endif
    push r14
    push rbp
    lea rax,[rel .failed]
    push rax
    push r15
    mov r15,rsp
%endmacro
; sl_reference_leave size: store the success value of that many bytes.
%macro sl_reference_leave 1
    pop r15
    add rsp,24
    mov rcx,[rbp-72]
    %if %1 == 1
        mov [rcx],al
    %elif %1 == 2
        mov [rcx],ax
    %elif %1 == 4
        mov [rcx],eax
    %elif %1 == 8
        mov [rcx],rax
    %endif
    xor eax,eax
    jmp .leave
.failed:
    mov rcx,[rbp-64]
    mov [rcx],rax
    mov eax,1
.leave:
    lea rsp,[rbp-56]
    pop rsi
    pop rdi
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    pop rbp
    ret
%endmacro
; sl_refcall name, signature[, result]: call a reference entry with the
; success storage at rsp, the error slot at rsp+8 and the slots at rsp+16,
; and continue a returned failure in this task.
%macro sl_refcall 2-3 1
    META
    db "-", %str(%1), " ", %str(%2)
    %ifnidn %3,1
        db ">", %str(%3)
    %endif
    db 10
    section .text
    %ifnidn __?OUTPUT_FORMAT?__,bin
        extern sl_ref.%1
    %endif
    %ifidn __?OUTPUT_FORMAT?__,win64
        mov rcx,r13
        lea rdx,[rsp+16]
        xor r8d,r8d
        mov r9,rsp
        lea rax,[rsp+8]
        sub rsp,48
        mov [rsp+32],rax
        call sl_ref.%1
        add rsp,48
    %else
        mov rdi,r13
        lea rsi,[rsp+16]
        xor edx,edx
        mov rcx,rsp
        lea r8,[rsp+8]
        %ifdef ELF_SHARED
            call sl_ref.%1 wrt ..plt
        %else
            call sl_ref.%1
        %endif
    %endif
    test eax,eax
    jz %%done
    mov rax,[rsp+8]
    jmp sl_rethrow
%%done:
%endmacro

; sl_startasync name, signature[, result]: start an imported function as
; a local child through its asynchronous reference entry. The arguments
; are pushed, ecx holds their count, r8d a bit per borrowed argument and
; r9d the storage form of the result.
%macro sl_startasync 2-3 1
    META
    db "-", %str(%1), " ", %str(%2)
    %ifnidn %3,1
        db ">", %str(%3)
    %endif
    db 10
    section .text
    extern sl_async.%1
    sl_address rdx,sl_async.%1
    call sl_start_async
%endmacro

; rax is the occurrence, rdx the expected descriptor. Called only
; after checking the declaration. Compare the complete qualified type
; codes, since descriptors may be instantiated in different images.
%macro sl_compare_error_type 0
    mov rsi,[rax+304]
    test rsi,rsi
    jnz %%named
    cmp rsi,rdx
    jmp %%end
%%named:
    mov rsi,[rsi+32]
    mov rdi,[rdx+32]
    mov ecx,[rsi]
    cmp ecx,[rdi]
    jne %%end
    add rsi,4
    add rdi,4
    repe cmpsb
%%end:
%endmacro

; Raw scalar calls use the platform ABI. A nested callback may issue
; another native call on a different task. Restore the previous
; registration on every successful return, including nested calls.
%macro sl_native_begin 1
    mov rax,[r13+32]
    push qword [rax+48]
    mov [rax+48],r13
    push rbx
    mov rbx,rsp
    and rsp,-16
    ; Each argument needs at most one slot. Windows always requires
    ; four home slots. Only actual spills are written on System V.
    %ifdef PE_APPLICATION
        %if %1 < 4
            sub rsp,32
        %else
            sub rsp,((%1+1)&~1)*8
        %endif
    %elif %1 > 6
        sub rsp,((%1+1)&~1)*8
    %endif
    %assign sl_spill 0
    %assign sl_vectors 0
%endmacro
%macro sl_native_finish 0
    mov rsp,rbx
    pop rbx
    mov rdx,[r13+32]
    pop qword [rdx+48]
%endmacro

; Save incoming registers before finding the calling thread. In
; particular, a Windows thread-id lookup may change volatile XMM state.
%macro sl_native_entry 2
    section .text
    %if %2
        %ifdef ELF_SHARED
            global %1:function
        %else
            global %1
        %endif
    %endif
$%1:
    push rbp
    mov rbp,rsp
    push rbx
    push r12
    push r13
    push r14
    push r15
    %ifdef PE_APPLICATION
        push rdi
        push rsi
        sub rsp,160
        %assign sl_xmm 6
        %rep 10
            movdqu [rsp+(sl_xmm-6)*16],xmm%+sl_xmm
            %assign sl_xmm sl_xmm+1
        %endrep
    %endif
    %assign sl_spill 0
%endmacro
; position, register class index, kind (integer, double, float),
; scalar type. Memory arguments preserve declaration order across
; register classes, and narrow native integers may have undefined
; upper bits. The incoming frame pointer stays fixed as we push.
%macro sl_native_param 4
    %ifdef PE_APPLICATION
        %if %1 > 3
            mov rax,[rbp+16+8*%1]
        %elif %3 == 1
            movq rax,xmm%1
        %elif %3 == 2
            movd eax,xmm%1
        %elif %1 == 0
            mov rax,rcx
        %elif %1 == 1
            mov rax,rdx
        %elif %1 == 2
            mov rax,r8
        %else
            mov rax,r9
        %endif
    %elif (%3 == 0 && %2 >= 6) || (%3 != 0 && %2 >= 8)
        mov rax,[rbp+16+8*sl_spill]
        %assign sl_spill sl_spill+1
    %elif %3 == 1
        movq rax,xmm%2
    %elif %3 == 2
        movd eax,xmm%2
    %elif %2 == 0
        mov rax,rdi
    %elif %2 == 1
        mov rax,rsi
    %elif %2 == 2
        mov rax,rdx
    %elif %2 == 3
        mov rax,rcx
    %elif %2 == 4
        mov rax,r8
    %else
        mov rax,r9
    %endif
    %if %4 == 14
        movsx eax,al
    %elif %4 == 15
        movsx eax,ax
    %elif %4 == 6
        movzx eax,al
    %elif %4 == 16
        movzx eax,ax
    %endif
    push rax
    push rax
%endmacro
%macro sl_native_ready 0
    call sl_native_resume
    xor ebp,ebp                     ; stop traces before the native frames
    xor r14d,r14d
    xor r15d,r15d
%endmacro
; Arguments were evaluated once, left to right, before alignment.
; rbx points to the saved registration and the original stack.
%macro sl_native_arg 4
    %ifdef PE_APPLICATION
        %if %1 >= 4
            mov rax,[rbx+16+%4]
            mov [rsp+8*%1],rax
        %elif %3 == 1
            movq xmm%1,[rbx+16+%4]
        %elif %3 == 2
            movd xmm%1,[rbx+16+%4]
        %elif %1 == 0
            mov rcx,[rbx+16+%4]
        %elif %1 == 1
            mov rdx,[rbx+16+%4]
        %elif %1 == 2
            mov r8,[rbx+16+%4]
        %else
            mov r9,[rbx+16+%4]
        %endif
    %elif (%3 == 0 && %2 >= 6) || (%3 != 0 && %2 >= 8)
        mov rax,[rbx+16+%4]
        mov [rsp+8*sl_spill],rax
        %assign sl_spill sl_spill+1
    %elif %3 == 1
        movq xmm%2,[rbx+16+%4]
        %assign sl_vectors %2+1
    %elif %3 == 2
        movd xmm%2,[rbx+16+%4]
        %assign sl_vectors %2+1
    %elif %2 == 0
        mov rdi,[rbx+16+%4]
    %elif %2 == 1
        mov rsi,[rbx+16+%4]
    %elif %2 == 2
        mov rdx,[rbx+16+%4]
    %elif %2 == 3
        mov rcx,[rbx+16+%4]
    %elif %2 == 4
        mov r8,[rbx+16+%4]
    %else
        mov r9,[rbx+16+%4]
    %endif
%endmacro
%macro sl_native_leave 0
    %ifdef PE_APPLICATION
        %assign sl_xmm 6
        %rep 10
            movdqu xmm%+sl_xmm,[rsp+(sl_xmm-6)*16]
            %assign sl_xmm sl_xmm+1
        %endrep
        add rsp,160
        pop rsi
        pop rdi
    %endif
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    pop rbp
    ret
%endmacro

; sl_drive name, effect: how the native entry of a Slurb body reaches it.
; A body that cannot suspend is called directly. One that may suspend is
; driven to completion on the calling thread (sync).
%macro sl_drive 2
    section .text
drive@%1:
    %if %2
        lea rdx,[rel sl_%1]
        jmp sl_sync_drive
    %else
        jmp sl_%1
    %endif
%endmacro

; Suspension contracts. sl_effect records whether a public function may
; suspend, sl_uses the effect a module relied on for an import. Kernel
; profiles omit them. sl_thread emits the thread entry for a spawn target:
; plain for a target proven synchronous, otherwise one with an executor.
%macro sl_effect 2
    %ifdef APPLICATION
        META
        db "+", %str(%1), "/effect ", %str(%2), 10
        section .text
    %endif
%endmacro
%macro sl_uses 2
    %ifdef APPLICATION
        META
        db "-", %str(%1), "/effect ", %str(%2), 10
        section .text
    %endif
%endmacro
; sl_layout +Module.Class or -Module.Class: the field layout a module
; publishes or was compiled against.
%macro sl_layout 2
    %ifdef APPLICATION
        META
        db %str(%1), "/layout ", %str(%2), 10
        section .text
    %endif
%endmacro
%macro sl_thread 2
thread@%1:
    %if %2
        jmp sl_thread_exec
    %else
        jmp sl_thread_plain
    %endif
%endmacro

; A foreign function, bound by the system loader. The $ prefix in the call keeps names
; such as abs from reading as assembler keywords. A Windows callee owns 32
; bytes of home space below any arguments passed in memory.
%macro sl_native_address 1
    extern %1
    %ifdef PE_APPLICATION
        lea rax,[rel $%1]
    %else
        mov rax,[rel $%1 wrt ..got]
    %endif
%endmacro

%macro sl_native 1
    %ifnidn __?OUTPUT_FORMAT?__,bin
        extern %1
    %endif
    %ifdef PE_APPLICATION
        call $%1
    %else
        ; A fixed foreign declaration may describe one call shape of an
        ; external variadic function. SysV requires its XMM count in AL,
        ; even for an integer-only list ending in a null pointer.
        %if sl_vectors == 0
            xor eax,eax
        %else
            mov eax,sl_vectors
        %endif
        call $%1 wrt ..plt
    %endif
%endmacro

%macro sl_string 1
    CONST
.s%1: dd .e%1 - $ - 4
%endmacro
%macro sl_endstring 1
.e%1:
    section .text
    lea rax,[rel .s%1]
%endmacro

%macro sl_equal_text 0
    mov ecx,[rax]
    cmp ecx,[r8]
    jne %%done
    lea rsi,[rax+4]
    lea rdi,[r8+4]
    repe cmpsb
%%done:
%endmacro

%macro sl_guard 3
    %ifdef APPLICATION
        %1 %%failed
        jmp %%ok
%%failed:
        mov eax,%2
        mov edx,%3
        call sl_raise
%%ok:
    %else
        %1 sl_Platform.Abort
    %endif
%endmacro

; Record the function's code range for error traces.
%macro sl_trace 1
    %ifdef APPLICATION
        %ifdef SL_FRAMES
.frame_end:
            section .eh_frame
            times (-($-.fde)) & 7 db 0
.fde_end:
            section .text
        %endif
%%end:
        %ifdef ELF_SHARED
            section sltrace progbits alloc noexec write align=8
        %elifdef PE_APPLICATION
            ; The linker sorts the parts of .rdata by suffix: the driver
            ; places the table's bounds in parts 1 and 3.
            section .rdata$sltrace2 rdata align=8
        %else
            section sltrace progbits alloc noexec nowrite align=8
        %endif
        dq sl_%1, %%end, %%name
        CONST
%%name: db %str(%1), 0
        section .text
    %endif
%endmacro

%macro sl_return 0
    %ifdef APPLICATION
        mov r14,[rbp - ((.slots * 8 + 15) & ~15) - 8]
        mov r15,[rbp - ((.slots * 8 + 15) & ~15) - 16]
    %endif
    leave
    %ifdef SL_FRAMES
%%return:
        section .eh_frame
        db 0x04
        dd %%return - SL_ROW
        db 0x0a,0x0c,7,8,0xc6,0xce,0xcf ; remember, CFA=rsp+8, restore registers
        db 0x41,0x0b                   ; resume body rules beyond ret
        section .text
    %endif
    ret
    %ifdef SL_FRAMES
%%after:
        %xdefine SL_ROW %%after
    %endif
%endmacro

%macro sl_capture 1
    push r14
    push rbp
    lea rdx,[rel %1]
    push rdx
    push r15
    mov r15,rsp
%endmacro
%macro sl_captured 0
    pop r15
    add rsp,24
    call sl_success
%endmacro
