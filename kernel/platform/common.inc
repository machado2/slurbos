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
%define WORK_SIZE 0x500000
work: resb WORK_SIZE
cells: resd 3 * MAX_PAGES + 512
global maps
maps: resb SLOTS * MAP_STRIDE
%if TARGET_ID = 3
physical: resq MAX_PAGES
%endif

api Cell,1
    mov eax,[ARG1]
    cmp eax,3 * MAX_PAGES + 512
    jae invalid
    lea rdx,[cells]
    mov eax,[rdx+rax*4]
    ret
api SetCell,11
    mov eax,[ARG2]
    cmp eax,3 * MAX_PAGES + 512
    jae invalid
    lea rdx,[cells]
    mov ecx,[ARG1]
    mov [rdx+rax*4],ecx
    xor eax,eax
    ret

api Mapping,11
    mov eax,[ARG2]
    cmp eax,SLOTS
    jae invalid
    imul eax,MAP_STRIDE
    mov ecx,[ARG1]
    cmp ecx,SPACE/4096
    jae invalid
    lea rdx,[maps]
    add rdx,rax
    mov eax,[rdx+rcx*4]
    ret

; The address of byte eax of the arena or its extension in rdx. An offset
; outside both returns the invalid result from the caller. Keeps all else.
locate:
    cmp eax,ARENA_SIZE
    jae .beyond
    mov rdx,[arena]
    add rdx,rax
    ret
.beyond:
    cmp eax,WORK_BASE
    jb .pool
    cmp eax,WORK_BASE+WORK_SIZE
    jae .outside
    lea rdx,[work]
    lea rdx,[rdx+rax-WORK_BASE]
    ret
.pool:
    mov edx,[extent]
    shl rdx,12
    cmp rax,rdx
    jae .outside
%if TARGET_ID = 3
    push rax
    lea rdx,[physical]
    shr eax,12
    mov rdx,[rdx+rax*8]
    mov eax,[rsp]
    and eax,4095
    add rdx,rax
    pop rax
%else
    mov rdx,[extension]
    lea rdx,[rdx+rax-ARENA_SIZE]
%endif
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
    cmp eax,4
    ja invalid
    je .size
    lea rdx,[boot]
    mov eax,[rdx+rax*4]
    ret
.size:
    mov eax,[capacity]
    ret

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
