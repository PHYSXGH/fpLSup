.syntax unified
.arm
.text
/* watch.S in separate steps (each its own echo call) to find which debug access traps.
 * Results to out[]: s1 OSLSR, s5 DSCRext before/after. */
.global s1_oslsr
s1_oslsr:
    ldr     r2, outp
    mrc     p14, 0, r0, c1, c1, 4       @ DBGOSLSR
    str     r0, [r2]
    bx      lr
.global s2_oslar
s2_oslar:
    mov     r0, #0
    mcr     p14, 0, r0, c1, c0, 4       @ DBGOSLAR = 0
    isb
    bx      lr
.global s3_clear
s3_clear:
    mov     r0, #0
    mcr     p14, 0, r0, c0, c0, 5
    mcr     p14, 0, r0, c0, c1, 5
    mcr     p14, 0, r0, c0, c2, 5
    mcr     p14, 0, r0, c0, c3, 5
    mcr     p14, 0, r0, c0, c4, 5
    mcr     p14, 0, r0, c0, c5, 5
    mcr     p14, 0, r0, c0, c0, 7
    mcr     p14, 0, r0, c0, c1, 7
    mcr     p14, 0, r0, c0, c2, 7
    mcr     p14, 0, r0, c0, c3, 7
    mcr     p14, 0, r0, c0, c7, 0
    isb
    bx      lr
.global s4_arm
s4_arm:
    ldr     r0, wvr
    bic     r0, r0, #3
    mcr     p14, 0, r0, c0, c0, 6       @ DBGWVR0
    ldr     r0, wcr
    mcr     p14, 0, r0, c0, c0, 7       @ DBGWCR0
    isb
    bx      lr
.global s5_mdbg
s5_mdbg:
    ldr     r2, outp
    mrc     p14, 0, r0, c0, c2, 2       @ DBGDSCRext
    str     r0, [r2, #4]
    orr     r0, r0, #0x8000
    mcr     p14, 0, r0, c0, c2, 2
    isb
    mrc     p14, 0, r0, c0, c2, 2
    str     r0, [r2, #8]
    bx      lr
.global s0_off
s0_off:
    mov     r0, #0
    mcr     p14, 0, r0, c0, c0, 7
    isb
    bx      lr
.balign 4
.global wvr
wvr:    .word 0
.global wcr
wcr:    .word 0x1F7
.global outp
outp:   .word 0
