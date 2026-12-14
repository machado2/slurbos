%define SLOTS 1024
%define WORKERS 7
%define SPACE (2048 * 1024 * 1024)
%define MAP_STRIDE (SPACE / 0x200000 * 8)
%define FRAME_CELLS 4096
; One low canonical PML4 slot holds supervisor identity mappings.
%define IDENTITY_PAGES (1 << 27)
