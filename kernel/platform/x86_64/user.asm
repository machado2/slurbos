; Flat position-independent application, assembled separately from the
; kernel. ENTRY names the program's entry and SOURCE its compiled module.
; USE_Name includes the stub of each call the module makes, so an image
; carries only what it uses.
; A process sees its image read-only at the bottom of its address space,
; a page holding its message buffer, a stack that ends at STACK and a heap
; that begins there.
bits 64
default rel
%define USER_BASE 0x0000008000000000
%define BUFFER (USER_BASE + 0x20000)
%include "limits.inc"
section .text
%ifndef CALLS_ONLY
%ifdef TOOLKIT
    ; Supply the same process ABI to the guest's linker.
    db 0xe8
entry_rel: dd 0
%define USE_Print
%define USE_ReadKey
%define USE_PutChar
%define USE_TextLength
%define USE_TextByte
%define USE_Sleep
%define USE_SendFor
%define USE_ReceiveFor
%define USE_Yield
%define USE_Ticks
%define USE_ThreadId
%define USE_CpuId
%define USE_Get
%define USE_Set
%define USE_Peek
%define USE_Poke
%define USE_CopyMemory
%define USE_Grow
%define USE_Reserve
%define USE_Commit
%define USE_Decommit
%define USE_Unmap
%define USE_Protect
%define USE_Shrink
%define USE_Shared
%define USE_MapShared
%define USE_MemoryInfo
%define USE_Offer
%define USE_Recover
%define USE_Cold
%define USE_MapFile
%define USE_MapSharedFile
%define USE_SyncFile
%define USE_FileSize
%define USE_Snapshot
%define USE_Screen
%define USE_Present
%define USE_PresentRows
%define USE_Wait
%define USE_Channel
%define USE_Share
%define USE_Close
%define USE_ReadFile
%define USE_ReadAt
%define USE_WriteAt
%define USE_Truncate
%define USE_BeginRead
%define USE_BeginWrite
%define USE_BeginTruncate
%define USE_CopyFile
%define USE_BeginCopy
%define USE_PollFile
%define USE_WaitFile
%define USE_CancelFile
%define USE_Pass
%define USE_TryPass
%define USE_ReplaceFile
%define USE_FileVersion
%define USE_OpenApp
%define USE_DesktopRequest
%define USE_ReadSettings
%define USE_WriteSettings
%define USE_ReadPrivate
%define USE_WritePrivate
%define USE_Send
%define USE_Receive
%else
    call ENTRY
%endif
    mov edi,eax
    xor eax,eax
    int 0x80
    ud2
%endif

; System calls: eax number, ebx handle, rdi address, esi length, edx.
%ifdef USE_Print
sl_Console.Print:
    mov rdi,[rsp+8]
    mov ebx,1
    mov eax,1
    int 0x80
    ret
%endif
%ifdef USE_Send
sl_User.Send:                           ; Send(handle, length)
    mov ebx,[rsp+24]
    mov esi,[rsp+8]
    mov rdi,BUFFER
    mov eax,2
    int 0x80
    ret
%endif
%ifdef USE_Receive
sl_User.Receive:                        ; Receive(handle)
    mov ebx,[rsp+8]
    mov esi,64
    mov rdi,BUFFER
    mov eax,3
    int 0x80
    ret
%endif
%include "waitcalls.inc"
%include "userconsole.inc"
%ifdef USE_Yield
sl_User.Yield:
    mov eax,4
    int 0x80
    ret
%endif
%ifdef USE_ThreadId
sl_User.ThreadId:
    mov eax,37
    int 0x80
    ret
%endif
%ifdef USE_CpuId
sl_User.CpuId:
    mov eax,38
    int 0x80
    ret
%endif
%ifdef USE_Ticks
sl_User.Ticks:
    mov eax,5
    int 0x80
    ret
%endif
%ifdef USE_ReadAt
sl_User.ReadAt:
    mov ebx,[rsp+40]
    mov edx,[rsp+24]
    mov esi,[rsp+8]
    mov rdi,BUFFER
    mov eax,12
    int 0x80
    ret
%endif
%ifdef USE_WriteAt
sl_User.WriteAt:
    mov ebx,[rsp+40]
    mov edx,[rsp+24]
    mov esi,[rsp+8]
    mov rdi,BUFFER
    mov eax,13
    int 0x80
    ret
%endif
%ifdef USE_Truncate
sl_User.Truncate:
    mov ebx,[rsp+24]
    mov edx,[rsp+8]
    mov eax,14
    int 0x80
    ret
%endif
%ifdef USE_ReadFile
sl_User.ReadFile:                       ; ReadFile(handle)
    mov ebx,[rsp+8]
    mov esi,127
    mov rdi,BUFFER
    mov eax,6
    int 0x80
    ret
%endif
%include "memory_calls.inc"
%include "screencalls.inc"
%ifdef USE_Grow
sl_User.Grow:                           ; Grow(pages)
    mov esi,[rsp+8]
    mov eax,7
    int 0x80
    ret
%endif
%ifdef USE_Channel
sl_User.Channel:
    mov eax,8
    int 0x80
    ret
%endif
%ifdef USE_Share
sl_User.Share:                          ; Share(handle, rights)
    mov ebx,[rsp+24]
    mov esi,[rsp+8]
    mov eax,9
    int 0x80
    ret
%endif
%ifdef USE_Close
sl_User.Close:                          ; Close(handle)
    mov ebx,[rsp+8]
    mov eax,10
    int 0x80
    ret
%endif
%ifdef USE_Pass
sl_User.Pass:                           ; Pass(handle, length, moved handle)
    mov ebx,[rsp+40]
    mov esi,[rsp+24]
    mov edx,[rsp+8]
    mov rdi,BUFFER
    mov eax,11
    int 0x80
    ret
%endif
sl_Platform.Abort:
sl_Channel.Terminate:
    ud2
%ifdef USE_Get
sl_Channel.Get:
    cmp dword [rsp+8],516
    jae sl_Platform.Abort
sl_User.Get:                            ; Get(index)
    mov eax,[rsp+8]
    cmp eax,4096
    jae sl_Platform.Abort
    mov rdx,BUFFER
    movzx eax,byte [rdx+rax]
    ret
%endif
%ifdef USE_Set
sl_User.Set:                            ; Set(index, value)
    mov eax,[rsp+24]
    cmp eax,4096
    jae sl_Platform.Abort
    mov rdx,BUFFER
    mov ecx,[rsp+8]
    mov [rdx+rax],cl
    xor eax,eax
    ret
%endif
; The process's own memory by address. An address it does not have ends it.
%ifdef USE_Peek
sl_User.Peek:                           ; Peek(address)
    mov eax,[rsp+8]
    cmp eax,SPACE
    jae sl_Platform.Abort
    mov rdx,USER_BASE
    movzx eax,byte [rdx+rax]
    ret
%endif
%ifdef USE_Poke
sl_User.Poke:                           ; Poke(address, value)
    mov eax,[rsp+24]
    cmp eax,SPACE
    jae sl_Platform.Abort
    mov rdx,USER_BASE
    mov ecx,[rsp+8]
    mov [rdx+rax],cl
    xor eax,eax
    ret
%endif
; Copy length bytes between two ranges of the process's own memory that
; do not overlap. A range it does not have ends it.
%ifdef USE_CopyMemory
sl_User.CopyMemory:                     ; CopyMemory(to, from, length)
    mov eax,[rsp+40]
    mov edx,[rsp+24]
    mov ecx,[rsp+8]
    test ecx,ecx
    js sl_Platform.Abort
    mov r10d,SPACE
    lea r8,[rax+rcx]
    cmp r8,r10
    ja sl_Platform.Abort
    lea r9,[rdx+rcx]
    cmp r9,r10
    ja sl_Platform.Abort
    cmp rax,r9                          ; to < from + length
    jae .apart
    cmp rdx,r8                          ; from < to + length
    jb sl_Platform.Abort
.apart:
    mov rdi,USER_BASE
    lea rsi,[rdi+rdx]
    add rdi,rax
    rep movsb
    xor eax,eax
    ret
%endif
%ifdef TOOLKIT
imports:
    db "User.Screen,0",0
    dd sl_User.Screen-$$
    db "User.Present,11111",0
    dd sl_User.Present-$$
    db "User.PresentRows,111111",0
    dd sl_User.PresentRows-$$
    db "User.Wait,1",0
    dd sl_User.Wait-$$
    db "Console.Print,3",0
    dd sl_Console.Print-$$
    db "User.ReadKey,0",0
    dd sl_User.ReadKey-$$
    db "User.PutChar,1",0
    dd sl_User.PutChar-$$
    db "User.TextLength,3",0
    dd sl_User.TextLength-$$
    db "User.TextByte,31",0
    dd sl_User.TextByte-$$
    db "User.Sleep,1",0
    dd sl_User.Sleep-$$
    db "User.SendFor,111",0
    dd sl_User.SendFor-$$
    db "User.ReceiveFor,11",0
    dd sl_User.ReceiveFor-$$
    db "User.Yield,0",0
    dd sl_User.Yield-$$
    db "User.ThreadId,0",0
    dd sl_User.ThreadId-$$
    db "User.CpuId,0",0
    dd sl_User.CpuId-$$
    db "User.Ticks,0",0
    dd sl_User.Ticks-$$
    db "User.Get,1",0
    dd sl_User.Get-$$
    db "User.Set,11",0
    dd sl_User.Set-$$
    db "User.Peek,1",0
    dd sl_User.Peek-$$
    db "User.Poke,11",0
    dd sl_User.Poke-$$
    db "User.CopyMemory,111",0
    dd sl_User.CopyMemory-$$
    db "User.Reserve,1",0
    dd sl_User.Reserve-$$
    db "User.Commit,11",0
    dd sl_User.Commit-$$
    db "User.Decommit,11",0
    dd sl_User.Decommit-$$
    db "User.Unmap,11",0
    dd sl_User.Unmap-$$
    db "User.Protect,111",0
    dd sl_User.Protect-$$
    db "User.Shrink,1",0
    dd sl_User.Shrink-$$
    db "User.Shared,1",0
    dd sl_User.Shared-$$
    db "User.MapShared,1",0
    dd sl_User.MapShared-$$
    db "User.MemoryInfo,1",0
    dd sl_User.MemoryInfo-$$
    db "User.Offer,11",0
    dd sl_User.Offer-$$
    db "User.Recover,11",0
    dd sl_User.Recover-$$
    db "User.Cold,11",0
    dd sl_User.Cold-$$
    db "User.MapFile,111",0
    dd sl_User.MapFile-$$
    db "User.MapSharedFile,111",0
    dd sl_User.MapSharedFile-$$
    db "User.SyncFile,11",0
    dd sl_User.SyncFile-$$
    db "User.FileSize,1",0
    dd sl_User.FileSize-$$
    db "User.Snapshot,11",0
    dd sl_User.Snapshot-$$
    db "User.Grow,1",0
    dd sl_User.Grow-$$
    db "User.Channel,0",0
    dd sl_User.Channel-$$
    db "User.Share,11",0
    dd sl_User.Share-$$
    db "User.Close,1",0
    dd sl_User.Close-$$
    db "User.ReadAt,111",0
    dd sl_User.ReadAt-$$
    db "User.WriteAt,111",0
    dd sl_User.WriteAt-$$
    db "User.Truncate,11",0
    dd sl_User.Truncate-$$
    db "User.BeginRead,111",0
    dd sl_User.BeginRead-$$
    db "User.CopyFile,11",0
    dd sl_User.CopyFile-$$
    db "User.BeginCopy,11",0
    dd sl_User.BeginCopy-$$
    db "User.BeginWrite,111",0
    dd sl_User.BeginWrite-$$
    db "User.BeginTruncate,11",0
    dd sl_User.BeginTruncate-$$
    db "User.PollFile,1",0
    dd sl_User.PollFile-$$
    db "User.WaitFile,1",0
    dd sl_User.WaitFile-$$
    db "User.CancelFile,1",0
    dd sl_User.CancelFile-$$
    db "User.ReadFile,1",0
    dd sl_User.ReadFile-$$
    db "User.Pass,111",0
    dd sl_User.Pass-$$
    db "User.ReplaceFile,1111",0
    dd sl_User.ReplaceFile-$$
    db "User.FileVersion,1",0
    dd sl_User.FileVersion-$$
    db "User.ReadSettings,1",0
    dd sl_User.ReadSettings-$$
    db "User.WriteSettings,11",0
    dd sl_User.WriteSettings-$$
    db "User.ReadPrivate,11",0
    dd sl_User.ReadPrivate-$$
    db "User.WritePrivate,111",0
    dd sl_User.WritePrivate-$$
    db "User.DesktopRequest,1",0
    dd sl_User.DesktopRequest-$$
    db "User.OpenApp,1",0
    dd sl_User.OpenApp-$$
    db "User.TryPass,111",0
    dd sl_User.TryPass-$$
    db "User.Send,11",0
    dd sl_User.Send-$$
    db "User.Receive,1",0
    dd sl_User.Receive-$$
    db 0
    dd imports-$$, entry_rel-$$
%elifndef CALLS_ONLY
%include SOURCE
%endif
