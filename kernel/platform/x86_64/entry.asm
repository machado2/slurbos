; PE32+ UEFI entry. Only the loader calls firmware. No OS runtime or CRT.
%define TARGET_ID 3
%include "common.inc"
extern sl_Devices.Key, sl_Devices.Display, sl_Devices.HideCursor, sl_Devices.Interrupted
extern sl_Devices.Redraw, sl_Devices.TakeKey
META
    db "-Devices.Key 0",10,"-Devices.Display 1",10,"-Devices.HideCursor 0",10
    db "-Devices.Interrupted 0",10,"-Devices.Redraw 0",10,"-Devices.TakeKey 0",10

%define PAGE_COUNT (ARENA_SIZE / 4096)
%define MAP_BYTES (256 * 1024)
section .data
gop_id: dd 0x9042a9de
        dw 0x23dc,0x4a38
        db 0x96,0xfb,0x7a,0xde,0xd0,0x80,0x51,0x6a
align 8
gdt:    dq 0,0x00af9a000000ffff,0x00cf92000000ffff
        dq 0x00cff2000000ffff,0x00affa000000ffff
tss_descriptor: dq 0,0
tss_ap_descriptor: times WORKERS dq 0,0
gdtr:   dw 55+16*WORKERS
        dq gdt
idtr:   dw 4095
        dq idt
loader: db "SlurbOS loader: UEFI",10,0
handoff: db "ExitBootServices OK",10,0
bad_pages: db "fatal: AllocatePages",10,0
bad_gop: db "fatal: framebuffer",10,0
bad_map: db "fatal: GetMemoryMap",10,0
bad_exit: db "fatal: ExitBootServices",10,0
bad_cpu: db "fatal: CPU exception",10,0
bad_math: db "fatal: arithmetic or bounds",10,0
align 4
wall_ticks: dd -1                      ; hundredths of a second since midnight
wall_local: dd 0                       ; nonzero if firmware omitted the zone
bad_keys: db "fatal: keyboard controller",10,0

section .bss
alignb 16
clock_sample: resb 16
image_handle: resq 1
services: resq 1
runtime: resq 1
gop: resq 1
frame: resq 1
stride: resd 1
pixel_width: resd 1
pixel_height: resd 1
cell_bits: resd 1
accent: resd 1
fb_width: resd 1
fb_height: resd 1
fb_rgb: resb 1                          ; red in the first byte
screen_on: resb 1                       ; a process owns the screen
alignb 8
screen_base: resq 1
map_length: resq 1
map_key: resq 1
desc_size: resq 1
desc_version: resd 1
attempts: resd 1
alignb 16
idt: resb 4096
memory_map: resb MAP_BYTES
stack: resb 128 * 1024
stack_end:

section .text
global efi_main
efi_main:
    cld
    and rsp,-16
    sub rsp,48
    mov [image_handle],rcx
    mov rax,[rdx+96]
    mov [services],rax
    mov rax,[rdx+88]                    ; RuntimeServices
    mov [runtime],rax
    ; Read the firmware clock once while the loader still owns the map.
    ; EFI_TIME defines UTC = local time + TimeZone (UEFI 2.10, 8.3.1).
    test rax,rax
    jz .clock_done
    mov rax,[rax+24]                    ; GetTime
    test rax,rax
    jz .clock_done
    lea rcx,[clock_sample]
    xor edx,edx
    call rax
    test rax,rax
    jnz .clock_done
    movzx eax,byte [clock_sample+4]
    movzx ecx,byte [clock_sample+5]
    movzx edx,byte [clock_sample+6]
    cmp eax,23
    ja .clock_done
    cmp ecx,59
    ja .clock_done
    cmp edx,59
    ja .clock_done
    imul eax,eax,60
    add eax,ecx
    movsx ecx,word [clock_sample+12]
    cmp ecx,2047
    jne .known_zone
    mov dword [wall_local],86400        ; preserve local time, mark unspecified
    xor ecx,ecx
.known_zone:
    cmp ecx,-1440
    jl .clock_done
    cmp ecx,1440
    jg .clock_done
    add eax,ecx
    jns .positive
    add eax,1440
.positive:
    cmp eax,1440
    jl .within_day
    sub eax,1440
.within_day:
    imul eax,eax,60
    add eax,edx
    imul eax,eax,100
    mov [wall_ticks],eax
.clock_done:
    mov rcx,[runtime]
    call machine_key
    call boot_origin
    call serial_init
    lea rsi,[loader]
    call log
    xor ecx,ecx                         ; AllocateAnyPages
    mov edx,2                           ; EfiLoaderData
    mov r8d,PAGE_COUNT
    lea r9,[arena]
    mov rax,[services]
    call [rax+40]
    lea rsi,[bad_pages]
    test rax,rax
    jnz fatal
    mov rdi,[arena]
    mov ecx,ARENA_SIZE / 8
    rep stosq

    lea rcx,[gop_id]
    xor edx,edx
    lea r8,[gop]
    mov rax,[services]
    call [rax+320]                      ; LocateProtocol(GraphicsOutput)
    lea rsi,[bad_gop]
    test rax,rax
    jnz fatal
    mov rdx,[gop]
    mov rdx,[rdx+24]                    ; EFI_GRAPHICS_OUTPUT_PROTOCOL_MODE
    mov r8,[rdx+8]                      ; mode information
    cmp dword [r8+12],1                 ; 32-bit RGB or BGR
    ja fatal
    mov eax,[r8+32]                     ; pixels per scan line
    cmp eax,[r8+4]
    jb fatal
    cmp eax,16384
    ja fatal
    cmp dword [r8+4],640
    jb fatal
    mov ecx,[r8+8]
    cmp ecx,400
    jb fatal
    cmp ecx,16384
    ja fatal
    shl eax,2
    mov [stride],eax
    imul rax,rcx
    cmp rax,[rdx+32]
    ja fatal
    mov rdi,[rdx+24]
    test rdi,rdi
    jz fatal
    mov [frame],rdi
    mov [video_base],rdi
    mov [video_size],rax
    mov r9d,[r8+4]
    mov [fb_width],r9d
    mov [fb_height],ecx
    cmp dword [r8+12],0
    sete byte [fb_rgb]
    mov dword [accent],0x0066edd0
    cmp dword [r8+12],1
    je .bgr
    mov dword [accent],0x00d0ed66
.bgr:
    mov dword [pixel_width],1
    mov dword [pixel_height],2
    mov dword [cell_bits],8
    cmp dword [r8+4],960
    jb .layout
    cmp ecx,600
    jb .layout
    mov dword [pixel_width],2
    mov dword [pixel_height],3
    mov dword [cell_bits],6
    cmp dword [r8+4],1280
    jb .layout
    cmp ecx,800
    jb .layout
    mov dword [pixel_height],4
    mov dword [cell_bits],8
.layout:
    imul edx,[pixel_height],200
    sub ecx,edx
    shr ecx,1
    imul ecx,[stride]
    add [frame],rcx
    imul edx,[cell_bits],80
    imul edx,[pixel_width]
    mov ecx,[r8+4]
    sub ecx,edx
    shr ecx,1
    shl ecx,2
    add [frame],rcx
    mov rcx,rax
    shr rcx,2
    mov eax,0x00131613
    rep stosd

    call reserve_ap
    call final_map
    test eax,eax
    jz .takeover
    lea rsi,[bad_map]
    cmp eax,1
    je fatal
    lea rsi,[bad_exit]
    jmp fatal
.takeover:
    cli
    cld
    lea rsp,[stack_end]
    lgdt [gdtr]
    push 8
    lea rax,[.long]
    push rax
    retfq
.long:
    mov ax,16
    mov ds,ax
    mov es,ax
    mov ss,ax
    call traps_init
    call paging_init
    lea rsi,[handoff]
    call log
    call keyboard_init
    call disk_init
    call timer_init
    call start_ap
    call ENTRY
    call stop_ap
    call sl_Devices.HideCursor
halt:
    cli
    hlt
    jmp halt

api Abort,0
    lea rsi,[bad_math]
fatal:
    cli
    call log
    jmp halt

; Bounded COM1 output, including when the VM has no UART attached.
serial_init:
    mov dx,0x3f9
    xor al,al
    out dx,al
    mov dx,0x3fb
    mov al,0x80
    out dx,al
    mov dx,0x3f8
    mov al,1
    out dx,al
    inc dx
    xor al,al
    out dx,al
    mov dx,0x3fb
    mov al,3
    out dx,al
    inc dx
    mov al,3
    out dx,al
    ret
log:
    lodsb
    test al,al
    jz .done
    call serial
    jmp log
.done:
    ret
serial:
    mov ah,al
    mov dx,0x3fd
    mov ecx,65536
.wait:
    in al,dx
    test al,0x20
    jnz .send
    pause
    loop .wait
    ret
.send:
    mov al,ah
    mov dx,0x3f8
    out dx,al
    ret

api Write,1
    cmp byte [quiet],0
    jne .quiet
    mov eax,[ARG1]
    call serial
    jmp sl_Devices.Display
.quiet:
    xor eax,eax
    ret
api Read,0
    jmp sl_Devices.Key
api Interrupted,0
    jmp sl_Devices.Interrupted

%include "x86_64/keyring.inc"
%include "x86_64/mouse.inc"

; i8042. Quiesce both ports, select translation, enable IRQ1 on the
; first port and IRQ12 on the second, and enable scanning and the mouse's
; reports. Each operation has a finite timeout, and a missing mouse
; leaves only the keyboard.
kbd_ready:
    mov ecx,100000
.wait:
    in al,0x64
    test al,2
    jz .done
    pause
    loop .wait
    lea rsi,[bad_keys]
    jmp fatal
.done:
    ret
keyboard_init:
    call kbd_ready
    mov al,0xad
    out 0x64,al
    call kbd_ready
    mov al,0xa7
    out 0x64,al
    call kbd_ready
    mov ecx,64
.drain:
    in al,0x64
    test al,1
    jz .setup
    in al,0x60
    loop .drain
.setup:
    mov al,0x60
    out 0x64,al
    call kbd_ready
    mov al,0x47
    out 0x60,al
    call kbd_ready
    mov al,0xae
    out 0x64,al
    call kbd_ready
    mov al,0xa8
    out 0x64,al
    mov al,0xf6                         ; defaults: 100 reports a second
    call mouse_command
    mov al,0xf4                         ; report
    call mouse_command
    call absolute_init
    call kbd_ready
    mov al,0xf4
    out 0x60,al
    ret

; Send AL to the mouse and take its acknowledgement before interrupts
; are on, so that it never reaches the packet decoder.
mouse_command:
    mov ah,al
    call kbd_ready
    mov al,0xd4
    out 0x64,al
    call kbd_ready
    mov al,ah
    out 0x60,al
    mov ecx,1000000
.answer:
    in al,0x64
    test al,1
    jnz .take
    pause
    loop .answer
    ret
.take:
    in al,0x60
    shl dword [mouse_answers],8
    mov [mouse_answers],al
    ret

; Preserve every interrupted register. Nothing here calls the console
; or accesses a user mapping. A bounded drain also handles controllers
; that coalesce multiple bytes behind a single interrupt.
keyboard_irq:
    push rax
    push rcx
    push rdx
    push r8
    call keyboard_drain
    mov al,0x20
    out 0x20,al
    pop r8
    pop rdx
    pop rcx
    pop rax
    iretq

mouse_irq:
    push rax
    push rcx
    push rdx
    push r8
    call keyboard_drain
    mov al,0x20
    out 0xa0,al
    out 0x20,al
    pop r8
    pop rdx
    pop rcx
    pop rax
    iretq

keyboard_drain:
    mov ecx,64
.next:
    in al,0x64
    test al,1
    jz .done
    mov ah,al
    in al,0x60
    test ah,0xc0                        ; timeout or parity error
    jnz .skip
    test ah,0x20
    jnz .mouse
    call key_push
    jmp .skip
.mouse:
    call mouse_push
.skip:
    loop .next
.done:
    ret

api Scan,0
.wait:
    cli
    call key_pop
    test eax,eax
    jns .got
    ; Recover an edge lost during PIC initialization. The timer also
    ; wakes a guest whose keyboard never asserts its interrupt line.
    call keyboard_drain
    call key_pop
    test eax,eax
    jns .got
    sti
    hlt
    jmp .wait
.got:
    sti
    ret

; A scan code if one has arrived, or -1 at once. The scheduler asks on
; every pass. Read the controller itself at most once per tick: its
; interrupt normally delivers every byte.
section .bss
alignb 4
poll_tick: resd 1
api Poll,0
    cli
    call key_pop
    test eax,eax
    jns .got
    mov ecx,[ticks]
    cmp ecx,[poll_tick]
    je .got
    mov [poll_tick],ecx
    call keyboard_drain
    call key_pop
.got:
    sti
    ret

; Input() is the next pointer event, then the next key typed, or -1.
api Input,0
    cli
    call pointer_pop
    sti
    test eax,eax
    js sl_Devices.TakeKey
    ret

; Glyph(x,y,ascii). Centered 80x25 terminal, 8x16, 12x24 or 16x32 cells.
api Glyph,111
    cmp byte [screen_on],0              ; the console waits behind the screen
    jne .hidden
    mov eax,[ARG3]
    cmp eax,80
    jae invalid
    mov edx,[ARG2]
    cmp edx,25
    jae invalid
    mov r8d,[pixel_width]
    imul eax,[cell_bits]
    imul eax,r8d
    shl eax,2
    imul edx,[pixel_height]
    shl edx,3
    imul edx,[stride]
    add eax,edx
    add rax,[frame]
    mov rdi,rax
    mov eax,[ARG1]
    mov r13d,0x00eeeeee
    cmp eax,62
    cmove r13d,[accent]
    cmp eax,95
    cmove r13d,[accent]
    sub eax,32
    cmp eax,94
    jbe .valid
    xor eax,eax
.valid:
    lea rsi,[font]
    lea rsi,[rsi+rax*8]
    mov r9d,8
.row:
    lodsb
    mov r10b,al
    mov r11d,[pixel_height]
.repeat:
    mov rdx,rdi
    mov bl,r10b
    mov r12d,[cell_bits]
    cmp r12d,6
    jne .pixel
    shl bl,1
.pixel:
    mov eax,0x00131613
    shl bl,1
    jnc .blank
    mov eax,r13d
.blank:
    mov ecx,r8d
    rep stosd
    dec r12d
    jnz .pixel
    mov edi,[stride]
    add rdi,rdx
    dec r11d
    jnz .repeat
    dec r9d
    jnz .row
.hidden:
    xor eax,eax
    ret

%include "screen.inc"
section .text
; The screen is the centre SCREEN_WIDTH by SCREEN_HEIGHT pixels of the
; framebuffer. While a process owns it the console keeps its cells but
; draws nothing, and redraws them all when the screen closes.
screen_device_open:
    cmp dword [fb_width],SCREEN_WIDTH
    jb .none
    cmp dword [fb_height],SCREEN_HEIGHT
    jb .none
    mov eax,[fb_height]
    sub eax,SCREEN_HEIGHT
    shr eax,1
    mov ecx,[stride]
    imul rax,rcx
    mov ecx,[fb_width]
    sub ecx,SCREEN_WIDTH
    shr ecx,1
    shl ecx,2
    add rax,rcx
    add rax,[video_base]
    mov [screen_base],rax
    mov byte [screen_on],1
    xor eax,eax
    call fill_video
    xor eax,eax
    ret
.none:
    mov eax,-1
    ret
fill_video:
    mov rdi,[video_base]
    mov rcx,[video_size]
    shr rcx,2
    rep stosd
    ret
; The framebuffer address of surface offset edi.
screen_address:
    mov eax,edi
    shr eax,12                          ; a surface row is 4096 bytes
    and edi,4095
    mov edx,[stride]
    imul rax,rdx
    add rax,[screen_base]
    add rdi,rax
    ret
screen_device_copy:
    call screen_address
    shr ecx,2
    cmp byte [fb_rgb],0
    jne .swap
    rep movsd
    ret
.swap:
    lodsd
    bswap eax
    shr eax,8
    stosd
    dec ecx
    jnz .swap
    ret
screen_device_show:
    ret
screen_device_pixel:
    mov edi,eax
    shl edi,2
    call screen_address
    mov eax,[rdi]
    cmp byte [fb_rgb],0
    je .done
    bswap eax
    shr eax,8
.done:
    ret
screen_device_close:
    sub rsp,8
    mov eax,0x00131613
    call fill_video
    mov byte [screen_on],0
    call sl_Devices.Redraw
    add rsp,8
    ret

section .rdata
font:
%include "font.inc"
%include "handoff.inc"
%include "identity.inc"
%include "origin.inc"

%include "paging.inc"
%include "speaker.inc"
%include "traps.inc"
%include "partition.inc"
%include "ata.inc"
%include "smp.inc"
%include "power.inc"
