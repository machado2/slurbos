; Dictionaries for the Linux application runtime. The header holds the
; entry count, the slot mask and the slot array. A slot is a hash word
; (zero when empty), the key and the value. Keys are integers (ecx = 0) or
; strings (ecx = 1). Other keys pass rcx pointing at [hash, equality]
; routines generated for the key type. Probing is linear. Inputs: rax dictionary, rdx key,
; r9 value. Routines clobber rax, rcx, rdx, rsi, rdi and r8-r11 only.
global sl_dict_new,sl_dict_find,sl_dict_insert,sl_dict_remove
global sl_dict_keys,sl_dict_clone,sl_hash_text

sl_dict_new:
    mov ecx,16
    call sl_allocate
    mov r8,rax
    mov ecx,8*24
    call sl_allocate
    mov [r8+8],rax
    mov dword [r8+4],7
    mov rax,r8
    ret

; FNV-1a hash of the string in rax, returned in rax.
sl_hash_text:
    mov rdx,rax
    mov r10d,1
    call hash
    mov rax,r11
    ret

; Hash the key in rdx (kind r10) into a nonzero r11.
hash:
    cmp r10,1
    ja .user
    test r10d,r10d
    jnz .text
    mov edx,edx
    mov r11,rdx
    mov rax,0x9E3779B97F4A7C15
    imul r11,rax
    jmp .done
.text:
    mov r11,0xcbf29ce484222325
    mov ecx,[rdx]
    lea rsi,[rdx+4]
.byte:
    test ecx,ecx
    jz .done
    movzx edi,byte [rsi]
    xor r11,rdi
    mov rax,0x100000001b3
    imul r11,rax
    inc rsi
    dec ecx
    jmp .byte
.done:
    bts r11,63
    ret
.user:
    push rdx
    push r8
    push r9
    push r10
    push r10
    mov rax,rdx
    call [r10]
    mov r11,rax
    pop r10
    pop r10
    pop r9
    pop r8
    pop rdx
    jmp .done

; Find key rdx in dictionary r8. Return eax 1 with rdi at its slot, or 0
; with rdi at the empty slot ending the probe. rsi holds the slot index.
probe:
    call hash
    mov ecx,[r8+4]
    mov rsi,r11
.loop:
    and rsi,rcx
    lea rdi,[rsi+rsi*2]
    shl rdi,3
    add rdi,[r8+8]
    mov rax,[rdi]
    test rax,rax
    jz .empty
    cmp rax,r11
    jne .next
    cmp r10,1
    ja .user
    test r10d,r10d
    jnz .text
    cmp rdx,[rdi+8]
    je .found
    jmp .next
.text:
    push rsi
    push rdi
    push rcx
    mov rax,[rdi+8]
    mov ecx,[rax]
    cmp ecx,[rdx]
    jne .compared
    lea rsi,[rax+4]
    lea rdi,[rdx+4]
    repe cmpsb
.compared:
    pop rcx
    pop rdi
    pop rsi
    je .found
.next:
    inc rsi
    jmp .loop
.user:
    push rsi
    push rdi
    push rcx
    push rdx
    push r8
    push r9
    push r10
    push r11
    mov rax,[rdi+8]
    mov r8,rdx
    call [r10+8]
    test eax,eax
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdx
    pop rcx
    pop rdi
    pop rsi
    jnz .found
    jmp .next
.empty:
    xor eax,eax
    ret
.found:
    mov eax,1
    ret

; Return the slot holding key rdx in rax, or zero.
sl_dict_find:
    mov r8,rax
    mov r10,rcx
    call probe
    test eax,eax
    jz .missing
    mov rax,rdi
    ret
.missing:
    xor eax,eax
    ret

; Insert or replace. Return the replaced value in rax with edx 1, or edx 0.
sl_dict_insert:
    mov r8,rax
    mov r10,rcx
    call probe
    test eax,eax
    jz .new
    mov rax,[rdi+16]
    mov [rdi+16],r9
    mov edx,1
    ret
.new:
    mov [rdi],r11
    mov [rdi+8],rdx
    mov [rdi+16],r9
    inc dword [r8]
    mov eax,[r8]
    shl eax,2
    mov ecx,[r8+4]
    inc ecx
    lea ecx,[rcx+rcx*2]
    cmp eax,ecx
    jbe .done
    call grow
.done:
    xor eax,eax
    xor edx,edx
    ret

; Double the slot array of r8 and rehash every entry.
grow:
    mov ecx,[r8+4]
    inc ecx
    mov rsi,[r8+8]
    mov r10d,ecx
    shl ecx,1
    lea eax,[rcx-1]
    mov [r8+4],eax
    lea rcx,[rcx+rcx*2]
    shl rcx,3
    push rsi                        ; the old array, released at the end
    call sl_allocate
    mov rsi,[rsp]
    mov [r8+8],rax
.each:
    test r10d,r10d
    jz .done
    mov r11,[rsi]
    test r11,r11
    jz .skip
    mov ecx,[r8+4]
    mov rdx,r11
.probe:
    and rdx,rcx
    lea rdi,[rdx+rdx*2]
    shl rdi,3
    add rdi,[r8+8]
    cmp qword [rdi],0
    je .put
    inc rdx
    jmp .probe
.put:
    mov [rdi],r11
    mov rax,[rsi+8]
    mov [rdi+8],rax
    mov rax,[rsi+16]
    mov [rdi+16],rax
.skip:
    add rsi,24
    dec r10d
    jmp .each
.done:
    pop rax
    jmp sl_free

; Remove key rdx. Return its value in rax and the stored key in rcx with
; edx 1, or edx 0. The rest of the probe cluster is reinserted so lookups
; never stop early.
sl_dict_remove:
    mov r8,rax
    mov r10,rcx
    call probe
    test eax,eax
    jz .missing
    push qword [rdi+8]
    mov r9,[rdi+16]
    dec dword [r8]
    mov ecx,[r8+4]
    and rsi,rcx
    mov qword [rdi],0
    mov rdx,rsi
.next:
    inc rdx
    and rdx,rcx
    lea rdi,[rdx+rdx*2]
    shl rdi,3
    add rdi,[r8+8]
    mov r11,[rdi]
    test r11,r11
    jz .finish
    mov qword [rdi],0
    mov rax,r11
.probe:
    and rax,rcx
    lea rsi,[rax+rax*2]
    shl rsi,3
    add rsi,[r8+8]
    cmp qword [rsi],0
    je .put
    inc rax
    jmp .probe
.put:
    mov [rsi],r11
    mov r10,[rdi+8]
    mov [rsi+8],r10
    mov r10,[rdi+16]
    mov [rsi+16],r10
    jmp .next
.finish:
    pop rcx
    mov rax,r9
    mov edx,1
    ret
.missing:
    xor eax,eax
    xor edx,edx
    ret

; Return a new vector of the keys in slot order.
sl_dict_keys:
    mov r8,rax
    mov ecx,24
    call sl_allocate
    mov r9,rax
    mov edx,[r8]
    mov [r9+8],edx
    lea ecx,[rdx*8]
    call sl_allocate
    mov [r9+16],rax
    mov rdi,rax
    mov rsi,[r8+8]
    mov ecx,[r8+4]
    inc ecx
.each:
    test ecx,ecx
    jz .done
    cmp qword [rsi],0
    je .skip
    mov rax,[rsi+8]
    mov [rdi],rax
    add rdi,8
    inc dword [r9]
.skip:
    add rsi,24
    dec ecx
    jmp .each
.done:
    mov rax,r9
    ret

; Copy the header and slots. Values that need a deep clone are replaced
; by the caller.
sl_dict_clone:
    mov rsi,rax
    mov ecx,16
    call sl_allocate
    mov r8,rax
    mov edx,[rsi]
    mov [r8],edx
    mov edx,[rsi+4]
    mov [r8+4],edx
    lea ecx,[rdx+1]
    lea rcx,[rcx+rcx*2]
    shl rcx,3
    push rcx
    call sl_allocate
    pop rcx
    mov [r8+8],rax
    mov rdi,rax
    mov rsi,[rsi+8]
    shr rcx,3
    rep movsq
    mov rax,r8
    ret
