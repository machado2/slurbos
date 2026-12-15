; Lazy iterators. An Iterator<T> is a heap object: [0] next and [8] drop
; entries, each taking the object in rax, then [16] the source (an object
; or another iterator), [24] a closure, [32] a method or glue, [40] a mode,
; [48] a routine that reads an item out of its cell.
; Next returns an option: zero for None, else a cell holding the item.
global sl_iter_class_next,sl_iter_class_drop,sl_iter_map_next,sl_iter_map_drop,sl_iter_filter_next

; A class with a Next method: [16] the object, [32] its Next, [40] its glue.
sl_iter_class_next:
    mov rcx,[rax+32]
    mov rax,[rax+16]
    push rax
    push rax
    call rcx
    add rsp,16
    ret

sl_iter_class_drop:
    push rax
    push rax
    mov rcx,[rax+40]
    mov rax,[rax+16]
    call rcx
    pop rax
    pop rax
    jmp sl_free

; Map: [16] the source iterator, [24] fn(T) -> U, [48] a routine that takes
; the item out of the cell in rax and gives the cell up.
sl_iter_map_next:
    push rax
    push rax
    mov rax,[rax+16]
    call [rax]
    test rax,rax
    jz .done
    mov rdx,[rsp]
    call [rdx+48]
    mov rdx,[rsp]
    mov rcx,[rdx+24]
    push rcx
    push rcx
    push rax
    push rax
    mov rax,[rsp+16]
    call [rax]
    add rsp,32
    call sl_success
.done:
    add rsp,16
    ret

; Map and Filter own their source and closure.
sl_iter_map_drop:
    push rax
    push rax
    mov rax,[rax+16]
    test rax,rax
    jz .closure
    call [rax+8]
.closure:
    mov rax,[rsp]
    mov rax,[rax+24]
    test rax,rax
    jz .done
    call [rax+8]
    mov rax,[rsp]
    mov rax,[rax+24]
    call sl_free
.done:
    pop rax
    pop rax
    jmp sl_free

; Filter: [16] the source, [24] the predicate, [32] the glue of an item's
; cell (a specialized descriptor for mode 2). With [40] set the predicate
; borrows the item, otherwise it takes a
; copy that the routine at [48] reads out of the cell in rax. A rejected
; item goes with its cell.
sl_iter_filter_next:
    push rax
    push rax
.again:
    mov rax,[rsp]
    mov rax,[rax+16]
    call [rax]
    test rax,rax
    jz .done
    push rax
    push rax
    mov rdx,[rsp+16]
    cmp qword [rdx+40],0
    jne .lend
    call [rdx+48]
.lend:
    ; Keep ownership of the option until the predicate accepts the item.
    mov rdx,[rsp+16]
    mov rcx,[rdx+24]
    push r14
    push rbp
    lea rdx,[rel .failed]
    push rdx
    push r15
    mov r15,rsp
    push rcx
    push rcx
    push rax
    push rax
    mov rax,[rsp+16]
    call [rax]
    add rsp,32
    pop r15
    add rsp,24
    pop rcx
    pop rcx
    test eax,eax
    jnz .keep
    mov rdx,[rsp]
    mov rax,rcx
    call .discard
    jmp .again
.failed:
    mov rdx,[rsp+16]
    push rax
    push rax
    mov rax,[rsp+16]
    call .discard
    pop rax
    pop rax
    jmp sl_rethrow
.keep:
    mov rax,rcx
.done:
    add rsp,16
    ret
.discard:
    cmp qword [rdx+40],2
    jne .plain
    mov rcx,[rdx+32]
    lea rdx,[rcx-8]
    jmp [rcx]
.plain:
    jmp [rdx+32]
