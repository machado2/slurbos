; The platform is the only provider of native primitives. Register them at
; the implementation site so link checks see the selected object's contract.
%include "profile.inc"
%define ARENA_SIZE (4 * 1024 * 1024)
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

section .data
align 8
; u32 version, bytes, target, console capability bits, u64 base, u32 length, reserved.
boot: dd 1,32,TARGET_ID,3
arena: dq 0
capacity: dd ARENA_SIZE,0
saved_sp: dq 0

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
    cmp eax,[capacity]
    jae invalid
    mov rdx,[arena]
    movzx eax,byte [rdx+rax]
    ret

api Put,11
    mov eax,[ARG2]
    cmp eax,[capacity]
    jae invalid
    mov ecx,[ARG1]
    cmp ecx,255
    ja invalid
    mov rdx,[arena]
    mov [rdx+rax],cl
    xor eax,eax
    ret

%include "services.inc"
%endif
