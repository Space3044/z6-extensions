SECTIONS{ .text 0x003a0080 : { *(.text.hook) *(.text*) *(.rodata*) }
 /DISCARD/ : { *(.ARM*) *(.note*) *(.llvm*) *(.comment) *(.data*) *(.bss*) } }
