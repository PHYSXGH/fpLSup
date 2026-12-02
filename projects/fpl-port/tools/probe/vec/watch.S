.syntax unified
.arm
.text
/* Hardware watchpoint 0 (ARMv7.1 debug, CP14), monitor mode: a store to `wvr` (one word) raises
 * a debug-event data abort, which vecprobe.py's catcher records.  watch_on: OS lock released,
 * DBGDSCR.MDBGen set, WVR0 = wvr, WCR0 = enabled, PL1+PL0, stores, all four bytes.
 * watch_off: WCR0 = 0.  out[0..3] = OSLSR before, DSCRext before, DSCRext after, WCR0 after. */
.global watch_on
watch_on:
    ldr     r2, outp
    mrc     p14, 0, r0, c1, c1, 4       @ DBGOSLSR
    str     r0, [r2]
    mov     r0, #0
    mcr     p14, 0, r0, c1, c0, 4       @ DBGOSLAR = 0: release the OS lock
    isb
    mov     r0, #0                      @ every other debug event off first: their reset
    mcr     p14, 0, r0, c0, c0, 5       @ values are UNKNOWN (an armed garbage BCR parked the
    mcr     p14, 0, r0, c0, c1, 5       @ shell, camera 2026-12-02)
    mcr     p14, 0, r0, c0, c2, 5       @ DBGBCR0..5
    mcr     p14, 0, r0, c0, c3, 5
    mcr     p14, 0, r0, c0, c4, 5
    mcr     p14, 0, r0, c0, c5, 5
    mcr     p14, 0, r0, c0, c0, 7       @ DBGWCR0..3
    mcr     p14, 0, r0, c0, c1, 7
    mcr     p14, 0, r0, c0, c2, 7
    mcr     p14, 0, r0, c0, c3, 7
    mcr     p14, 0, r0, c0, c7, 0       @ DBGVCR: no vector catch
    isb
    ldr     r0, wvr
    bic     r0, r0, #3
    mcr     p14, 0, r0, c0, c0, 6       @ DBGWVR0
    ldr     r0, wcr
    mcr     p14, 0, r0, c0, c0, 7       @ DBGWCR0
    isb
    mrc     p14, 0, r0, c0, c2, 2       @ DBGDSCRext
    str     r0, [r2, #4]
    orr     r0, r0, #0x8000             @ MDBGen last: monitor debug mode
    mcr     p14, 0, r0, c0, c2, 2
    isb
    mrc     p14, 0, r0, c0, c2, 2
    str     r0, [r2, #8]
    mrc     p14, 0, r0, c0, c0, 7
    str     r0, [r2, #12]
    bx      lr
.global watch_off
watch_off:
    mov     r0, #0
    mcr     p14, 0, r0, c0, c0, 7       @ DBGWCR0 = 0
    isb
    bx      lr
.balign 4
.global wvr
wvr:    .word 0
.global wcr
wcr:    .word 0x1F7                     @ E | PAC 0b11 | LSC 0b10 (store) | BAS 0b1111
.global outp
outp:   .word 0
