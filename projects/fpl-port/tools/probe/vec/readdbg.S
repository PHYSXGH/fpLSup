.syntax unified
.arm
.text
/* Read-only: the CPU's debug identification (ARMv7 baseline CP14 interface, PL1).
 * scratch[0] DBGDIDR, [1] DBGDRAR (debug ROM table), [2] DBGDSAR (this core's debug block,
 * offset from the ROM table), [3] DBGDSCRint, [4] MPIDR. */
.global readdbg
readdbg:
    ldr     r1, scratch
    mrc     p14, 0, r0, c0, c0, 0       @ DBGDIDR
    str     r0, [r1]
    mrc     p14, 0, r0, c1, c0, 0       @ DBGDRAR
    str     r0, [r1, #4]
    mrc     p14, 0, r0, c2, c0, 0       @ DBGDSAR
    str     r0, [r1, #8]
    mrc     p14, 0, r0, c0, c1, 0       @ DBGDSCRint
    str     r0, [r1, #12]
    mrc     p15, 0, r0, c0, c0, 5       @ MPIDR
    str     r0, [r1, #16]
    bx      lr
.balign 4
.global scratch
scratch:
    .word   0
