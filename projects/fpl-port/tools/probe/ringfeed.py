"""UHDC 48-59.94 take, core r41's live view (unit 3 on the preview): the preview ring at 3 buffers instead of 4
(registers only).

    ... python3 ringfeed.py show | apply PHASE | undo          PHASE 0..2

The LCD (kind C) picks its slot with dev0's counter: ring of 4 in live view, 6 in a take (0x30220074 = 5, the
encoder's).  The preview writer dev3 has a ring of 4 (0x30220210 = 3): against 6 the two drift apart and come
back every 12 frames -- the picture steps back and forth.  With 3 they keep a constant distance; PHASE shifts
the slots by that distance.  `undo` before stopping the take.
"""
import json, os, sys, time
import putfile as P
from recdiag import rd, flush

STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ringfeed.json')
CFG3, CFG0, KINDS = 0x30220210, 0x30220074, 0x301902C0
SLOTS = [0x30190190, 0x30190194, 0x30190198, 0x3019019C, 0x30191100, 0x30191104]


def show():
    print(f'kinds {rd(KINDS)[0]:#x} dev0 cfg {rd(CFG0)[0]:#x} dev3 cfg {rd(CFG3)[0]:#x} slots',
          [hex(rd(a)[0]) for a in SLOTS])


def main():
    if sys.argv[1] == 'show':
        return show()
    if sys.argv[1] == 'undo':
        for a, v in json.load(open(STATE)):
            P.mem_set(a, v)
        os.remove(STATE)
        flush()
        return show()
    phase = int(sys.argv[2]) % 3
    bufs = rd(0x30220240, 4)
    if rd(KINDS)[0] >> 16 & 15 != 0xC or rd(CFG0)[0] & 31 != 5 or rd(SLOTS[0])[0] not in bufs:
        raise SystemExit('not a UHDC high-rate take with the core showing the preview')
    if not os.path.exists(STATE):
        json.dump([[a, rd(a)[0]] for a in [CFG3] + SLOTS], open(STATE, 'w'))
    c = rd(CFG3)[0]
    if c & 31 != 2:
        P.mem_set(CFG3, c & ~31 | 2)
    for k, a in enumerate(SLOTS):
        P.mem_set(a, bufs[(k + phase) % 3])
    flush()
    show()


if __name__ == '__main__':
    main()
