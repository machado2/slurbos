; Four-level 4 KiB mappings. Build a fresh tree without inheriting any
; firmware page tables. Table storage is inside the reserved PE image.
%define NX 63
%define USER_BASE 0x0000008000000000
section .data
bad_mapping: db "fatal: mappings",10,0
section .bss
; Conventional RAM uses large leaves except at fragmented boundaries.
%define TABLE_COUNT 1536
tables: resb (TABLE_COUNT + 1) * 4096
root: resq 1
next_table: resq 1
; Each processor enters processes through a tree of its own, whose one
; PDPT entry names the directory of the process it runs.
user_root: resq 1
user_pd: resq 1
user_root_ap: resq WORKERS
user_pd_ap: resq WORKERS
video_base: resq 1
video_size: resq 1

section .text
extern __ImageBase
mapping_error:
    lea rsi,[bad_mapping]
    jmp fatal

new_table:
    mov rax,[next_table]
    lea rcx,[tables + TABLE_COUNT*4096]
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
    ; For an aligned interior of a conventional run, map a full
    ; 2 MiB leaf. Never widen a partial range or an existing table.
    cmp r11d,21
    jne .ordinary
    test r10b,0x80
    jz .ordinary
    test r8d,0x1fffff
    jnz .ordinary
    lea rax,[r8+0x200000]
    cmp rax,r9
    ja .ordinary
    test byte [rsi],1
    jnz .ordinary
    or r8,r10
    mov [rsi],r8
    mov r8,rax
    jmp .page
.ordinary:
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
    btr rsi,7                          ; 4 KiB leaf, default PAT
    mov [rdx+rax*8],rsi
    add r8,4096
    jmp .page
.done:
    ret

; The final firmware map must describe every allocatable page as loader
; data. Never add conventional or firmware pages to the allocator by guess.
; Ram(field): physical memory in the map the firmware returned at exit.
; 0 free MiB, 1 free map entries, 2 the largest entry in MiB. Free means
; conventional memory and what boot services released. The loader's own
; entries hold the kernel image and the arena. Addresses stay private.
api Ram,1
    lea rsi,[memory_map]
    mov rcx,[map_length]
    add rcx,rsi
    cmp qword [desc_size],40
    jb invalid
    xor r8d,r8d
    xor r9d,r9d
    xor r10d,r10d
.next:
    lea rax,[rsi+40]
    cmp rax,rcx
    ja .done
    mov eax,[rsi]
    cmp eax,7                           ; conventional
    je .free
    cmp eax,3                           ; boot services code
    je .free
    cmp eax,4                           ; boot services data
    jne .skip
.free:
    mov rax,[rsi+24]
    add r8,rax
    inc r9d
    cmp rax,r10
    cmova r10,rax
.skip:
    add rsi,[desc_size]
    jmp .next
.done:
    mov eax,[ARG1]
    cmp eax,2
    ja invalid
    je .largest
    cmp eax,1
    je .entries
    mov rax,r8
    shr rax,8                           ; 4 KiB pages to MiB
    jmp .clamp
.largest:
    mov rax,r10
    shr rax,8
.clamp:
    mov edx,0x7fffffff
    cmp rax,rdx
    cmova rax,rdx
    ret
.entries:
    mov eax,r9d
    ret

; Enumerate whole conventional pages above 1 MiB in the final EFI map.
; Densely numbered physical frames allow a process to span any number
; of discontiguous runs. Never reclaim loader, runtime or device ranges.
claim_extension:
    lea r12,[memory_map]
    mov r13,[map_length]
    add r13,r12
    lea r14,[slabs]
    xor r15d,r15d
.next:
    lea rax,[r12+40]
    cmp rax,r13
    ja .done
    cmp dword [r12],7
    jne .skip
    mov r8,[r12+8]
    test r8,4095
    jnz mapping_error
    mov r9,[r12+24]
    mov rax,r9
    shr rax,27
    jnz .skip
    shl r9,12
    add r9,r8
    jc mapping_error
    mov rax,USER_BASE
    cmp r9,rax
    cmova r9,rax
    mov eax,0x100000
    cmp r8,rax
    cmovb r8,rax
    cmp r8,r9
    jae .skip
    ; After ExitBootServices the firmware identity map is still live.
    ; Carve out each slab before admitting any frame that it describes.
    ; A partial slab continues across descriptors, even one-page runs.
    mov eax,[extent]
    mov rdx,r8
.page:
    cmp eax,IDENTITY_PAGES
    jae .mapped
    test al,al
    jnz .frame
    mov ecx,eax
    shr ecx,8
    cmp dword [r14+rcx*4],0
    jne .frame
    mov r15,rdx
    mov rsi,rdx
    shr rsi,12
    mov [r14+rcx*4],esi
    mov rdi,rdx
    mov ecx,512
    push rax
    xor eax,eax
    rep stosq
    pop rax
    jmp .advance
.frame:
    mov rsi,rdx
    shr rsi,12
    movzx ecx,al
    shl ecx,4
    mov [r15+rcx+12],esi
    inc eax
.advance:
    add rdx,4096
    cmp rdx,r9
    jb .page
.mapped:
    mov [extent],eax
    mov r10d,0x83
    bts r10,NX
    call map_range
.skip:
    add r12,[desc_size]
    jmp .next
.done:
    ret

; A process tree: supervisor mappings shared at PML4[0] and one directory
; at slot 1, absent from the kernel tree. Returns the root in rax and the
; PDPT in rdx.
user_tree:
    call new_table
    mov r12,rax
    mov rdx,[root]
    mov rdx,[rdx]
    mov [rax],rdx
    call new_table
    lea rdx,[rax+7]
    mov [r12+8],rdx
    mov rdx,rax
    mov rax,r12
    ret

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
    call claim_extension
.video:
    mov r8,[video_base]
    mov r9,[video_size]
    add r9,r8
    jc mapping_error
    mov r10d,0x1b
    bts r10,NX
    call map_range

    call map_ap

    call user_tree
    mov [user_root],rax
    mov [user_pd],rdx
%assign ap 0
%rep WORKERS
    call user_tree
    mov [user_root_ap + 8*ap],rax
    mov [user_pd_ap + 8*ap],rdx
%assign ap ap+1
%endrep
    mov rax,cr4
    btr rax,7                          ; invalidate global firmware translations
    mov cr4,rax
    mov rax,[root]
    mov cr3,rax
    mov rax,cr0
    bts rax,16                         ; CR0.WP
    mov cr0,rax
    ret
