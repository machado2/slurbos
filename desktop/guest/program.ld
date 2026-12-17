/* Larger SLX images execute from the top 4 MiB of the process. The
   entry stub copies the small writable prefix into the first Grow. */
SECTIONS
{
  .text 0x807fc00000 :
  {
    KEEP(*(.entry))
    *(.text*) *(.rodata*)
    . = ALIGN(8);
    __start_sltrace = .;
    *(sltrace)
    __stop_sltrace = .;
    payload = .;
  }
  .data 0x8000040000 :
  {
    data_low = .;
    *(.data*)
    data_end = .;
  }
  .bss (NOLOAD) :
  {
    *(.bss*)
    state_end = .;
  }
  /DISCARD/ : { *(.slmeta) *(.note*) *(.eh_frame*) *(.comment) }
}
