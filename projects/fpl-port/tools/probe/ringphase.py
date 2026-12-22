"""How far apart the encoder's and the preview's writers are in this take (read only):  ... ringphase.py [SECS]

Ring positions, found by what cycles in a take (camera 2026-12-22): encoder 0x301832E8 (0..5), preview 0x301835E8
(0..2 with core r42+); bits 4:0 the buffer now, 12:8 the one before.  (0x301821E8 / 0x301833E8 are other
units': 0 all the time / a ring of two.)  Reads encoder, preview, LCD index, encoder; a sample counts when the
two encoder reads agree.  d = (encoder - preview) mod 3.
"""
import collections, sys, time
from recdiag import rd

secs = float(sys.argv[1]) if len(sys.argv) > 1 else 10
t0, n, rows = time.time(), 0, []
while time.time() - t0 < secs:
    a, b, s, c = (rd(x)[0] for x in (0x301832E8, 0x301835E8, 0x30192024, 0x301832E8))
    n += 1
    if a == c:
        rows.append((a, b, s >> 24 & 31))
cnt = lambda f: dict(collections.Counter(map(f, rows)).most_common(8))    # noqa: E731
print(f'{len(rows)} steady of {n}; rings: dev0 {rd(0x30220074)[0]:#x} dev3 {rd(0x30220210)[0]:#x}')
print('encoder reg', cnt(lambda r: hex(r[0])))
print('preview reg', cnt(lambda r: hex(r[1])))
print('d = encoder - preview, mod 3:', cnt(lambda r: ((r[0] & 31) - (r[1] & 31)) % 3))
print('LCD index - encoder, mod 6:', cnt(lambda r: (r[2] - (r[0] & 31)) % 6))
