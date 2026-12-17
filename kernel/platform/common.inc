; The platform is the only provider of native primitives. Register them at
; the implementation site so link checks see the selected object's contract.
%include "profile.inc"
%define ARENA_SIZE (4 * 1024 * 1024)
; Pages beyond the arena come from a separate extension the adapter finds.
; The core sees one run of pages: the arena first, the extension after it.
%include "limits.inc"
%define EXTENSION_MAX (256 * 1024 * 1024 - ARENA_SIZE)
%define ARG1 rsp+8
%define ARG2 rsp+24
%define ARG3 rsp+40
%macro api 2
    META
    db "+Platform.", %str(%1), " ", %str(%2), 10
    section .text
    global sl_Platform.%1
sl_Platform.%1:
%endmacro
META
    db "SLM1 ", TARGET, " stack16 i32 b32 str64 sync Platform", 10
%ifdef COMPILER
    db "-Compiler.Main 0", 10
    %define ENTRY sl_Compiler.Main
%else
    db "-Kernel.KernelMain 0", 10
    %define ENTRY sl_Kernel.KernelMain
%endif
extern ENTRY
global arena, extension, extent

section .data
align 8
; u32 version, bytes, target, console capability bits, u64 base, u32 length, reserved.
boot: dd 1,32,TARGET_ID,3
arena: dq 0
capacity: dd ARENA_SIZE,0
saved_sp: dq 0
extension: dq 0
extent: dd ARENA_SIZE / 4096,0          ; pages in the arena and the extension

api Length,3
    mov rax,[ARG1]
    mov eax,[rax]
    ret

api Byte,31
    mov rdx,[ARG2]
    mov eax,[ARG1]
    cmp eax,[rdx]
    jae invalid
    movzx eax,byte [rdx+rax+4]
    ret

invalid:
    mov eax,-1
    ret

%ifndef COMPILER
; Private kernel metadata, separate from the process-allocatable pool.
section .bss
alignb 16
; Non-allocatable metadata and staging buffers at a separate offset.
%define WORK_BASE 0x50000000
%define WORK_SIZE 0x1600000
work: resb WORK_SIZE
%if TARGET_ID = 3
; Firmware-backed metadata, a 4 KiB slab per 256 frames. The directory
; stores 4 KiB page numbers, covering the supervisor identity window.
slabs: resd IDENTITY_PAGES / 256
cells: resd FRAME_CELLS + 4 * (ARENA_SIZE / 4096)
%else
cells: resd FRAME_CELLS + 4 * ((ARENA_SIZE + EXTENSION_MAX) / 4096)
%endif
global maps
maps: resb SLOTS * MAP_STRIDE

; Resolve a private metadata word. The physical frame number lives in
; word three of each record and is inaccessible through the core API.
section .text
cell_address:
    cmp eax,FRAME_CELLS
    jb .fixed
    test eax,3
    jz .valid
    mov edx,eax
    and edx,3
    cmp edx,3
    je .bad
.valid:
    mov edx,eax
    sub edx,FRAME_CELLS
    shr edx,2
    cmp edx,[extent]
    jae .bad
%if TARGET_ID = 3
    cmp edx,ARENA_SIZE/4096
    jb .fixed
    shr edx,8
    lea rcx,[slabs]
    mov edx,[rcx+rdx*4]
    shl rdx,12
    and eax,1023
    lea rdx,[rdx+rax*4]
    ret
%endif
.fixed:
    lea rdx,[cells]
    lea rdx,[rdx+rax*4]
    ret
.bad:
    add rsp,8
    jmp invalid

api Cell,1
    mov eax,[ARG1]
    call cell_address
    mov eax,[rdx]
    ret
api SetCell,11
    mov eax,[ARG2]
    call cell_address
    mov ecx,[ARG1]
    mov [rdx],ecx
    xor eax,eax
    ret

; Resolve a validated frame index in eax to its native base in rdx.
; Never form a byte address in a Slurb int.
frame_address:
    cmp eax,ARENA_SIZE/4096
    jae .more
    mov edx,eax
    shl rdx,12
    add rdx,[arena]
    ret
.more:
%if TARGET_ID = 3
    lea rdx,[slabs]
    mov ecx,eax
    shr ecx,8
    mov edx,[rdx+rcx*4]
    shl rdx,12
    movzx ecx,al
    shl ecx,4
    mov edx,[rdx+rcx+12]
    shl rdx,12
%else
    mov edx,eax
    sub edx,ARENA_SIZE/4096
    shl rdx,12
    add rdx,[extension]
%endif
    ret

api FrameRead,11
    mov eax,[ARG2]
    cmp eax,16
    jb invalid
    cmp eax,[extent]
    jae invalid
    call frame_address
    mov ecx,[ARG1]
    cmp ecx,4096
    jae invalid
    movzx eax,byte [rdx+rcx]
    ret
api FrameWrite,111
    mov eax,[ARG3]
    cmp eax,16
    jb invalid
    cmp eax,[extent]
    jae invalid
    call frame_address
    mov ecx,[ARG2]
    cmp ecx,4096
    jae invalid
    mov eax,[ARG1]
    cmp eax,255
    ja invalid
    mov [rdx+rcx],al
    xor eax,eax
    ret

api Slots,0
    ; One slot per 2 MiB of managed RAM, with a minimum for small guests.
    mov eax,[extent]
    shr eax,9
    mov edx,32
    cmp eax,edx
    cmovb eax,edx
    mov edx,SLOTS
    cmp eax,edx
    cmova eax,edx
    ret
api VirtualPages,0
    mov eax,SPACE/4096
    ret

; Return a pointer to the slot's shadow pointer in r8, and the
; intra-span page index in r9. eax = slot, ecx = virtual page.
span_address:
    cmp eax,SLOTS
    jae .bad
    cmp ecx,SPACE/4096
    jae .bad
    imul eax,MAP_STRIDE
    mov r9d,ecx
    and r9d,511
    shr ecx,9
    lea r8,[maps]
    add r8,rax
    lea r8,[r8+rcx*8]
    ret
.bad:
    add rsp,8
    jmp invalid

api Mapping,11
    mov eax,[ARG2]
    mov ecx,[ARG1]
    call span_address
    mov rdx,[r8]
    xor eax,eax
    test rdx,rdx
    jz .empty
    mov eax,[rdx+r9*4]
.empty:
    ret

api Span,11
    mov eax,[ARG2]
    mov ecx,[ARG1]
    call span_address
    mov rdx,[r8]
    xor eax,eax
    test rdx,rdx
    jz .empty
    mov eax,[rdx+2048]
.empty:
    ret

; A span's shadow has 512 frame indices, a 24-byte header, then
; one byte per page (low 2 bits hardware mode, high 6 software state).
; Bytes 3072..4095 hold a 16-bit backing object index per page.
; Nonresident reservations keep the span alive without mapping a frame.
api PageMode,11
    mov eax,[ARG2]
    mov ecx,[ARG1]
    call span_address
    mov rdx,[r8]
    xor eax,eax
    test rdx,rdx
    jz .done
    movzx eax,byte [rdx+r9+2072]
    and eax,3
.done:
    ret

api PageTag,11
    mov eax,[ARG2]
    mov ecx,[ARG1]
    call span_address
    mov rdx,[r8]
    xor eax,eax
    test rdx,rdx
    jz .done
    movzx eax,byte [rdx+r9+2072]
    shr eax,2
.done:
    ret

; Accessed bits are sampled only on stopped slots. Resume reloads CR3.
api Young,11
    mov eax,[ARG2]
    mov ecx,[ARG1]
    call span_address
    mov rdx,[r8]
    xor eax,eax
    test rdx,rdx
    jz .done
%if TARGET_ID = 3
    mov rdx,[rdx+2064]
    btr qword [rdx+r9*8],5
    setc al
%else
    ; Hosted twins use 512 bits at 2584..2647. A byte per page
    ; would overlap the backing indices at 3072.
    btr dword [rdx+2584],r9d
    setc al
%endif
.done:
    ret

api TagPage,111
    mov eax,[ARG3]
    mov ecx,[ARG2]
    call span_address
    mov rdx,[r8]
    test rdx,rdx
    jz invalid
    mov ecx,[ARG1]
    cmp ecx,63
    ja invalid
    test byte [rdx+r9+2072],0xfc
    je .new
    dec dword [rdx+2060]
.new:
    and byte [rdx+r9+2072],3
    shl ecx,2
    or [rdx+r9+2072],cl
    test ecx,ecx
    jz .done
    inc dword [rdx+2060]
.done:
    xor eax,eax
    ret

; Bind(slot, virtual page, shadow frame, hardware leaf frame).
; Frame numbers and occupancy follow the 512 entries in the shadow.
api Bind,1111
    mov eax,[rsp+56]
    mov ecx,[ARG3]
    call span_address
    mov eax,[ARG2]
    xor r10d,r10d
    xor r11d,r11d
    test eax,eax
    jz .remove
    cmp qword [r8],0
    jne invalid
    cmp eax,16
    jb invalid
    cmp eax,[extent]
    jae invalid
    call frame_address
    mov r10,rdx
%if TARGET_ID = 3
    mov eax,[ARG1]
    cmp eax,16
    jb invalid
    cmp eax,[extent]
    jae invalid
    cmp eax,[ARG2]
    je invalid
    call frame_address
    mov r11,rdx
%endif
    mov ecx,[ARG2]
    mov [r10+2048],ecx
    mov ecx,[ARG1]
    mov [r10+2052],ecx
    mov [r10+2064],r11
%if TARGET_ID = 3
    or r11,7
%endif
    jmp .publish
.remove:
    mov rdx,[r8]
    test rdx,rdx
    jz invalid
    cmp qword [rdx+2056],0
    jne invalid
.publish:
%if TARGET_ID = 3
    ; The directory has the same slot and span stride as maps.
    lea rax,[maps]
    mov rdx,r8
    sub rdx,rax
    lea rax,[slot_pt]
    mov [rax+rdx],r11
%endif
    mov [r8],r10
    xor eax,eax
    ret

; Map(slot, virtual page, pool frame, mode). 0 absent, 1 RX, 2 RW, 3 R.
; Mappings change only for stopped slots. Every entry reloads CR3.
api Map,1111
    mov eax,[rsp+56]
    mov ecx,[ARG3]
    call span_address
    mov r8,[r8]
    test r8,r8
    jz invalid
    mov ecx,[ARG1]
    xor r10d,r10d
    test ecx,ecx
    jnz .add
    cmp dword [r8+r9*4],0
    je invalid
    mov dword [r8+r9*4],0
    dec dword [r8+2056]
    jmp .store
.add:
    cmp ecx,3
    ja invalid
    cmp dword [r8+r9*4],0
    jne invalid
    mov eax,[ARG2]
    cmp eax,16
    jb invalid
    cmp eax,[extent]
    jae invalid
    mov [r8+r9*4],eax
    inc dword [r8+2056]
%if TARGET_ID = 3
    call frame_address
    lea r10,[rdx+5]
    cmp dword [ARG1],1
    je .store
    bts r10,63
    cmp dword [ARG1],2
    jne .store
    or r10,2
%endif
.store:
    mov ecx,[ARG1]
    and byte [r8+r9+2072],0xfc
    or [r8+r9+2072],cl
%if TARGET_ID = 3
    mov rdx,[r8+2064]
    mov [rdx+r9*8],r10
%endif
    xor eax,eax
    ret

; The address of byte eax of the arena or private workspace in rdx. An offset
; outside both returns the invalid result from the caller. Keeps all else.
locate:
    cmp eax,ARENA_SIZE
    jae .beyond
    mov rdx,[arena]
    add rdx,rax
    ret
.beyond:
    cmp eax,WORK_BASE
    jb .outside
    cmp eax,WORK_BASE+WORK_SIZE
    jae .outside
    lea rdx,[work]
    lea rdx,[rdx+rax-WORK_BASE]
    ret
.outside:
    add rsp,8
    jmp invalid

api Extent,0
    mov eax,[extent]
    ret

api Info,1
    ; Never expose a native pointer, even for an invalid field number.
    cmp qword [arena],0
    je invalid
    mov eax,[ARG1]
    cmp eax,5
    je .clock
    cmp eax,4
    ja invalid
    je .size
    lea rdx,[boot]
    mov eax,[rdx+rax*4]
    ret
.size:
    mov eax,[capacity]
    ret
.clock:
%if TARGET_ID = 3
    mov eax,[wall_ticks]
    test eax,eax
    js .unavailable
    xor edx,edx
    mov ecx,100
    div ecx
    add eax,[wall_local]
    ret
.unavailable:
%endif
    mov eax,-1
    ret

api Speaker,11
%if TARGET_ID = 3
    jmp speaker_request
%else
    mov eax,-1
    ret
%endif

api Fetch,1
    mov eax,[ARG1]
    call locate
    movzx eax,byte [rdx]
    ret

api Put,11
    mov eax,[ARG2]
    call locate
    mov ecx,[ARG1]
    cmp ecx,255
    ja invalid
    mov [rdx],cl
    xor eax,eax
    ret

%include "services.inc"
%endif
