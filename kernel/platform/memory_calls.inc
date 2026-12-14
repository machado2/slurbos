; Single argument in esi. Ranges use ebx = offset, esi = pages
; and, for Protect, edx = writable. Addresses are user offsets.
%macro memory_call 3
sl_User.%1:
%if %3 = 3
    mov ebx,[rsp+40]
    mov esi,[rsp+24]
    mov edx,[rsp+8]
%elif %3 = 2
    mov ebx,[rsp+24]
    mov esi,[rsp+8]
%else
    mov esi,[rsp+8]
%endif
    mov eax,%2
%ifdef HOST_MEMORY
    jmp host_call
%else
    int 0x80
    ret
%endif
%endmacro
%ifdef USE_Reserve
memory_call Reserve, 15, 1
%endif
%ifdef USE_Commit
memory_call Commit, 16, 2
%endif
%ifdef USE_Decommit
memory_call Decommit, 17, 2
%endif
%ifdef USE_Unmap
memory_call Unmap, 18, 2
%endif
%ifdef USE_Protect
memory_call Protect, 19, 3
%endif
%ifdef USE_Shrink
memory_call Shrink, 20, 1
%endif
%ifdef USE_Shared
memory_call Shared, 21, 1
%endif
%ifdef USE_MapShared
memory_call MapShared, 22, 1
%endif
%ifdef USE_MemoryInfo
memory_call MemoryInfo, 23, 1
%endif
%ifdef USE_Offer
memory_call Offer, 24, 2
%endif
%ifdef USE_Recover
memory_call Recover, 25, 2
%endif
%ifdef USE_Snapshot
memory_call Snapshot, 26, 2
%endif
%ifdef USE_MapFile
memory_call MapFile, 27, 3
%endif
%ifdef USE_Cold
memory_call Cold, 28, 2
%endif
%ifdef USE_MapSharedFile
memory_call MapSharedFile, 34, 3
%endif
%ifdef USE_SyncFile
memory_call SyncFile, 35, 2
%endif
%ifdef USE_FileSize
memory_call FileSize, 36, 1
%endif
