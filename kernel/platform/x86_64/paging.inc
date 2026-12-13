; Four-level 4 KiB mappings. Build a fresh tree without inheriting any
; firmware page tables. Table storage is inside the reserved PE image.
%define NX 63
%define USER_BASE 0x0000008000000000
section .data
bad_mapping: db "fatal: mappings",10,0
section .bss
tables: resb 65 * 4096
root: resq 1
next_table: resq 1
user_root: resq 1
user_pt: resq 1
video_base: resq 1
video_size: resq 1

section .text
extern __ImageBase
mapping_error:
    lea rsi,[bad_mapping]
    jmp fatal

new_table:
    mov rax,[next_table]
    lea rcx,[tables + 64*4096]
    cmp rax,rcx
    ja mapping_error
    add qword [next_table],4096
    mov rdi,rax
    xor eax,eax
    mov ecx,512
    rep stosq
    lea rax,[rdi-4096]
    ret

; Map [r8,r9) with leaf flags r10. Only the lower canonical half is
; accepted, excluding the private PML4 slot used for processes.
map_range:
    and r8,-4096
.page:
    cmp r8,r9
    jae .done
    mov rax,r8
    shr rax,39
    test rax,rax
    jnz mapping_error
    mov rdx,[root]
    mov r11d,39
.walk:
    mov rsi,r8
    mov ecx,r11d
    shr rsi,cl
    and esi,511
    lea rsi,[rdx+rsi*8]
    mov rdx,[rsi]
    test dl,1
    jnz .present
    call new_table
    mov rdx,rax
    or rax,3
    mov [rsi],rax
.present:
    and rdx,-4096
    sub r11d,9
    cmp r11d,12
    ja .walk
    mov eax,r8d
    shr eax,12
    and eax,511
    mov rsi,r8
    or rsi,r10
    mov [rdx+rax*8],rsi
    add r8,4096
    jmp .page
.done:
    ret

; The final firmware map must describe every allocatable page as loader
; data. Never add conventional or firmware pages to the allocator by guess.
verify_arena:
    mov rcx,[desc_size]
    cmp rcx,40
    jb mapping_error
    mov rdx,[map_length]
    cmp rdx,MAP_BYTES
    ja mapping_error
    lea rsi,[memory_map]
    mov rax,[arena]
    test rax,4095
    jnz mapping_error
    lea r8,[rax+ARENA_SIZE]
    cmp r8,rax
    jbe mapping_error
.next:
    cmp rdx,rcx
    jb mapping_error
    cmp dword [rsi],2
    jne .skip
    cmp rax,[rsi+8]
    jb .skip
    mov rdi,[rsi+24]
    shl rdi,12
    add rdi,[rsi+8]
    jc mapping_error
    cmp r8,rdi
    jbe .ok
.skip:
    add rsi,rcx
    sub rdx,rcx
    jmp .next
.ok:
    ret

paging_init:
    call verify_arena
    mov eax,0x80000001
    cpuid
    bt edx,20
    jnc mapping_error
    mov ecx,0xc0000080
    rdmsr
    bts eax,11
    wrmsr
    lea rax,[tables+4095]
    and rax,-4096
    mov [next_table],rax
    call new_table
    mov [root],rax
    lea r12,[__ImageBase]
    mov eax,[r12+0x3c]
    add rax,r12
    movzx r13d,word [rax+6]
    movzx r14d,word [rax+20]
    lea r14,[rax+r14+24]
    mov r8,r12
    lea r9,[r8+4096]
    mov r10,1
    bts r10,NX
    call map_range
.section:
    mov r8d,[r14+12]
    add r8,r12
    mov r9d,[r14+8]
    add r9,r8
    mov r10d,1
    test dword [r14+36],0x20000000
    jnz .map
    bts r10,NX
    test dword [r14+36],0x80000000
    jz .map
    or r10,2
.map:
    call map_range
    add r14,40
    dec r13d
    jnz .section
    mov r8,[arena]
    lea r9,[r8+ARENA_SIZE]
    mov r10d,3
    bts r10,NX
    call map_range
    mov r8,[video_base]
    mov r9,[video_size]
    add r9,r8
    jc mapping_error
    or r10,0x18
    call map_range

    call map_ap

    ; The process tree shares supervisor-only mappings at PML4[0].
    ; Slot 1 has a single leaf table. It is absent in the kernel tree.
    call new_table
    mov [user_root],rax
    mov rdx,[root]
    mov rdx,[rdx]
    mov [rax],rdx
    lea rsi,[rax+8]
    mov ebx,3
.user:
    call new_table
    lea rdx,[rax+7]
    mov [rsi],rdx
    mov rsi,rax
    dec ebx
    jnz .user
    mov [user_pt],rax
    mov rax,cr4
    btr rax,7                          ; invalidate global firmware translations
    mov cr4,rax
    mov rax,[root]
    mov cr3,rax
    mov rax,cr0
    bts rax,16                         ; CR0.WP
    mov cr0,rax
    ret
