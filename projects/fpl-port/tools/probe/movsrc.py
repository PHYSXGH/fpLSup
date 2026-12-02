"""Find the table the record start takes the movie settings' 3840x2160 from (RAM only).

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 movsrc.py set H ADDR... | undo

Each ADDR is a place in the firmware image holding 3840 followed by 2160 (MOV_CUSTOM_RES.md); `set`
writes H at ADDR+4 for all of them. With movwatch.py running, a take shows whether the settings'
height (0xC3074BAC) comes back as H at record start -- then one of the ADDRs is the source.
"""
import json, os, sys
import putfile as P
from recdiag import rd, flush

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'movsrc.json')


def main():
    if sys.argv[1] == 'undo':
        for a, v in json.load(open(STATE)):
            P.mem_set(a, v)
        flush()
        print('restored')
        return
    h = int(sys.argv[2])
    undo = []
    for s in sys.argv[3:]:
        a = int(s, 16)
        w, old = rd(a, 2)
        if (w, old) != (3840, 2160):
            print(f'skip {a:#x}: {w}x{old}')
            continue
        P.mem_set(a + 4, h)
        undo.append((a + 4, old))
    flush()
    json.dump(undo, open(STATE, 'w'))
    print(f'{len(undo)} heights set to {h}:', [hex(a - 4) for a, _ in undo])


if __name__ == '__main__':
    main()
