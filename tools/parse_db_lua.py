# -*- coding: utf-8 -*-
"""Parse db_lua.bytes / db_lua32 container (Sword of Convallaria).

Format (reverse-engineered 2026-08):
  Header:  u32 magic = 0x3B76 (';v'), u32 = 0x600 (1536, meaning unknown -
           actual record count is larger), u8 section marker 0x00.
  Records: 9 bytes each, starting at offset 9: (u32 blob_offset, u32 record_id,
           u8 flags=0). record_id values are mostly multiples of 256
           (id = key << 8). Multiple records may point at the same blob
           (dedup: 3469 records -> 1236 unique blobs in the first section).
           Record stream ends where the blob area begins (first blob offset).
  Blobs:   u16 LE length + encrypted Lua 5.1 chunk. Decryption is ONLY
           soc_crypto.luaz_read_decrypt (stage 2) - no XOR stage (unlike the
           dblang TextAssets, which need full_decrypt).

Contents: ~7072 tiny Lua chunks defining battle-AI / combat condition
  predicate functions (Battle.ActiveConditionFuncs / CombatDecision:
  isDamageType, isHitMethod, getBuffCount, IsUnit, HasUnitTagByID, ...).
  671 distinct strings total. NO scenario/performance/dialogue/speaker data.

Usage: python parse_db_lua.py [path-to-db_lua.bytes]
Writes:  out/db_lua/db_lua_container.json  (header records + blob index)
         out/db_lua/blobs_strings.json     (per-blob source name + strings)
"""
import struct, sys, os, json, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from soc_crypto import luaz_read_decrypt
from luasoc import parse_chunk

BASE = os.path.dirname(os.path.abspath(__file__))
P = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE, 'out/db_lua/db_lua.bytes')
OUT = os.path.join(BASE, 'out', 'db_lua')
os.makedirs(OUT, exist_ok=True)

data = open(P, 'rb').read()
u32 = lambda o: struct.unpack_from('<I', data, o)[0]
u16 = lambda o: struct.unpack_from('<H', data, o)[0]

BLOB_MAGIC = bytes([0x01, 0x58, 0x46, 0x43, 0x81, 0x05, 0x13, 0xe4])
starts = []
pos = 0
while True:
    i = data.find(BLOB_MAGIC, pos)
    if i < 0:
        break
    starts.append(i - 2)
    pos = i + 1
blobset = set(starts)
first_blob = starts[0]

# header records: stride 9 from byte 9
recs = []
p = 9
while p < first_blob:
    off = u32(p)
    if off in blobset and data[p + 8] == 0:
        recs.append((off, u32(p + 4)))
        p += 9
    else:
        break
print('magic=0x%x hdr_u32=%d records=%d (parse stopped at 0x%x, blob area starts 0x%x)'
      % (u32(0), u32(4), len(recs), p, first_blob))
print('blobs:', len(starts))

def walk(f, acc):
    for c in f.consts:
        if isinstance(c, str):
            acc.append(c)
    for k in f.protos:
        walk(k, acc)


# --- 32-bit chunk support (db_lua32: lua strings use u32 length prefix) ------
from luasoc import Reader, Proto, parse_proto  # noqa: E402


class Reader32(Reader):
    def lua_str(self):
        n = struct.unpack_from('<I', self.d, self.p)[0]; self.p += 4
        if n == 0:
            return None
        real = n - 10
        s = self.d[self.p:self.p + real - 1]
        self.p += real
        return s.decode('utf-8', 'replace')


def parse_chunk_any(data):
    """Try 64-bit string format, fall back to 32-bit."""
    try:
        return parse_chunk(data)
    except Exception:
        assert data[:4] == b'\x1bLua' and data[4] == 0x51
        r = Reader32(data)
        r.p = 12
        return parse_proto(r), r.p


blobs = []
fail = 0
for off in starts:
    ln = u16(off)
    payload = data[off + 2: off + 2 + ln]
    try:
        dec = luaz_read_decrypt(payload)
        proto, end = parse_chunk_any(dec)
        assert end == len(dec)
        strs = []
        walk(proto, strs)
        blobs.append({'off': off, 'len': ln, 'source': proto.source, 'strings': strs})
    except Exception as e:
        fail += 1
        print('blob FAIL @0x%x: %s' % (off, e))
print('blobs parsed ok:', len(blobs), 'failed:', fail)

tag = os.path.splitext(os.path.basename(P))[0]
json.dump({'records': recs, 'blob_offsets': starts},
          open(os.path.join(OUT, tag + '_container.json'), 'w'))
json.dump(blobs, open(os.path.join(OUT, tag + '_blobs_strings.json'), 'w', encoding='utf-8'),
          ensure_ascii=False)

fn = collections.Counter(s for b in blobs for s in b['strings'])
print('distinct strings:', len(fn), ' top:', fn.most_common(10))
