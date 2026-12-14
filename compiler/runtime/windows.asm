; Windows application adapter: the runtime of linux.asm over the system
; layer of kernel32.inc. It links into an executable, or into the runtime
; library that an executable and the Slurb libraries it loads share.
%define WINDOWS
%include "linux.asm"
