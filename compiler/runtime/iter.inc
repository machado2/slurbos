; Lazy iterators. An Iterator<T> is a heap object: [0] next and [8] drop
; entries, each taking the object in rax, then [16] the source (an object
; or another iterator), [24] a closure, [32] a method or glue, [40] a mode.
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
    mov rcx,[rax+40]
    mov rax,[rax+16]
    jmp rcx

; Map: [16] the source iterator, [24] fn(T) -> U.
sl_iter_map_next:
    push rax
    push rax
    mov rax,[rax+16]
    call [rax]
    test rax,rax
    jz .done
    mov rdx,[rsp]
    mov rcx,[rdx+24]
    push rcx
    push rcx
    push qword [rax]
    push qword [rax]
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
.done:
    add rsp,16
    ret

; Filter: [16] the source, [24] the predicate. With [40] zero the predicate
; takes a copy of the item; otherwise it borrows the item and a rejected
; item is dropped with the glue at [32].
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
    mov rcx,[rdx+24]
    push rcx
    push rcx
    cmp qword [rdx+40],0
    jne .borrow
    push qword [rax]
    push qword [rax]
    jmp .call
.borrow:
    push rax
    push rax
.call:
    mov rax,[rsp+16]
    call [rax]
    add rsp,32
    pop rcx
    pop rcx
    test eax,eax
    jnz .keep
    mov rdx,[rsp]
    cmp qword [rdx+40],0
    je .again
    mov rax,[rcx]
    call [rdx+32]
    jmp .again
.keep:
    mov rax,rcx
.done:
    add rsp,16
    ret
