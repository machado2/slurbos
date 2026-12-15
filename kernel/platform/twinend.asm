; Linked right after the last hosted twin: the end of the code that only
; hosted processes run. See twin_text_begin in hostproc.asm.
bits 64
default rel
%include "profile.inc"
META
    db "SLM1 ", TARGET, " stack16 i32 b32 str64 sync Platform", 10
section .text
global twin_text_end
twin_text_end:
