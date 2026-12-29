"""Fingerprint every MasterMemory table independent of the LZ4 encoder version."""

import hashlib
import struct

import lz4.block
import msgpack
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

if __package__:
    from .patch_masterdata import DEFAULT_IV, DEFAULT_KEY, read_lz4_ext_header
else:
    from patch_masterdata import DEFAULT_IV, DEFAULT_KEY, read_lz4_ext_header


def table_digest(encrypted):
    key, iv = bytes.fromhex(DEFAULT_KEY), bytes.fromhex(DEFAULT_IV)
    data = unpad(AES.new(key, AES.MODE_CBC, iv).decrypt(encrypted), AES.block_size)
    stream = msgpack.Unpacker(raw=False, strict_map_key=False)
    stream.feed(data)
    toc = next(stream)
    start = stream.tell()
    result = hashlib.sha256()
    end = 0
    for name, (offset, size) in sorted(toc.items(), key=lambda item: item[1][0]):
        if offset != end or offset + size > len(data) - start:
            raise ValueError("Invalid master table range")
        end = offset + size
        table = data[start + offset : start + end]
        entry = msgpack.unpackb(table, raw=True, strict_map_key=False)
        if isinstance(entry, msgpack.ExtType) and entry.code == 99:
            length, block = read_lz4_ext_header(entry.data)
            table = lz4.block.decompress(block, uncompressed_size=length)
        name = name.encode("utf-8")
        result.update(struct.pack("<II", len(name), len(table)))
        result.update(name)
        result.update(table)
    if start + end != len(data):
        raise ValueError("Unexpected trailing master data")
    return result.hexdigest()

# Tables as re[in]comp 1.6.0 (Bunker 2.7.0) and 1.7.0 (Bunker 2.8.0, which closes replaced daily and pass windows) patch them.
BUILDER_SELECTIONS = {'1b54f24904e84fe7c3b88795ede5fb788ef76ca773981f167ee2719b0da3744f': {'choices': {'summons': {'mode': 'all', 'ids': []}, 'record': {'mode': 'all', 'ids': []}, 'variation': {'mode': 'all', 'ids': []}, 'bonus': {'mode': 'all', 'ids': []}, 'shops': {'summons': True, 'record': True}}, 'server': {'summons': {'mode': 'all', 'open': [200003]}}}, '67084386e75b8a14ba1fb86c67ee137d1ed4c1b8f22cb71ce5baaecb7711fd82': {'choices': {'summons': {'mode': 'all', 'ids': []}, 'record': {'mode': 'all', 'ids': []}, 'variation': {'mode': 'all', 'ids': []}, 'bonus': {'mode': 'all', 'ids': []}, 'shops': {'summons': True, 'record': True}}, 'server': {'summons': {'mode': 'all', 'open': [200003]}}}, '5c695c81b2790fbed57ec5cdb07788a43e01588292aa33912cc1b9d7cc575f19': {'choices': {'summons': {'mode': 'all', 'ids': []}, 'record': {'mode': 'all', 'ids': []}, 'variation': {'mode': 'all', 'ids': []}, 'bonus': {'mode': 'all', 'ids': []}, 'shops': {'summons': True, 'record': True}}, 'server': {'summons': {'mode': 'all', 'open': [200003]}}}, 'ae3243b37962b14a63db5a64318aef7e100b8502cf614da10ad2c53982e11a4a': {'choices': {'summons': {'mode': 'all', 'ids': []}, 'record': {'mode': 'all', 'ids': []}, 'variation': {'mode': 'all', 'ids': []}, 'bonus': {'mode': 'all', 'ids': []}, 'shops': {'summons': True, 'record': True}}, 'server': {'summons': {'mode': 'all', 'open': [200003]}}}}

# Full region preset with the earlier Record editions and home 539.
BUILDER_SELECTIONS['4a77afcdb6fd0c59a0fcf08d091359dd7483cfaf2099373a320fe290e1beec9e'] = {'choices': {'summons': {'mode': 'all', 'ids': []}, 'record': {'mode': 'all', 'ids': []}, 'variation': {'mode': 'all', 'ids': []}, 'bonus': {'mode': 'all', 'ids': []}, 'shops': {'summons': True, 'record': True}}, 'server': {'summons': {'mode': 'all', 'open': [200003]}}}
BUILDER_SELECTIONS['00f00bd0f119d0c91ce7c9b34a57856f16b68912ead0f7b864e566623b0bbce8'] = {'choices': {'summons': {'mode': 'all', 'ids': []}, 'record': {'mode': 'all', 'ids': []}, 'variation': {'mode': 'all', 'ids': []}, 'bonus': {'mode': 'all', 'ids': []}, 'shops': {'summons': True, 'record': True}}, 'server': {'summons': {'mode': 'all', 'open': [200003]}}}

# Global Full with both Cage editions. Keep the old selection for existing saves.
BUILDER_SELECTIONS['9045d023113d7ba9d1430c9875c9f03714b21d5a231abcb59f1218b7024eea26'] = BUILDER_SELECTIONS['4a77afcdb6fd0c59a0fcf08d091359dd7483cfaf2099373a320fe290e1beec9e']

# Everything Open with the regional premium shops. Preserve older builder IDs.
BUILDER_SELECTIONS['834e715f7966167344a936d0ee5f44f1e64528aad9408d31bc25d149725efccb'] = BUILDER_SELECTIONS['9045d023113d7ba9d1430c9875c9f03714b21d5a231abcb59f1218b7024eea26']
BUILDER_SELECTIONS['614a60188410b7d665d659d8d8b22fee351bc57892505ad8e91cd6e1cc7926ad'] = BUILDER_SELECTIONS['00f00bd0f119d0c91ce7c9b34a57856f16b68912ead0f7b864e566623b0bbce8']

# Event chapters keep the original SortOrder, which names their story texts and Library art.
BUILDER_SELECTIONS['41fb80116754356b53871f3b9ccb6485d2dd10d2d601935d3b898fb83d358e01'] = BUILDER_SELECTIONS['834e715f7966167344a936d0ee5f44f1e64528aad9408d31bc25d149725efccb']
BUILDER_SELECTIONS['b73b6647d850624c3d27d6b48380b5965222aca6679f990815f4d6f43d8a4090'] = BUILDER_SELECTIONS['614a60188410b7d665d659d8d8b22fee351bc57892505ad8e91cd6e1cc7926ad']

# Global defaults leave Japan's original Cage and its exchange closed.
BUILDER_SELECTIONS['342a4863fc8620913c5fc6454a6cfebbf12a10fa9a43d14cde10f18a472e63fb'] = BUILDER_SELECTIONS['41fb80116754356b53871f3b9ccb6485d2dd10d2d601935d3b898fb83d358e01']

# Latest regional editions and their full Variation tiers. Keep existing installs recognised.
BUILDER_SELECTIONS['1ab6a7373aa55931bd12c4abdfc99fbe253b74ae26e048a31ce6fd08e70fb10b'] = BUILDER_SELECTIONS['342a4863fc8620913c5fc6454a6cfebbf12a10fa9a43d14cde10f18a472e63fb']
BUILDER_SELECTIONS['7f8bcf0b71c840f43a624bb573a974e98f2852673cc4daaf4862a9560303a15d'] = BUILDER_SELECTIONS['b73b6647d850624c3d27d6b48380b5965222aca6679f990815f4d6f43d8a4090']

# One default run per title across chapters, Bonus quests and premium summons.
BUILDER_SELECTIONS['7d3b97d617b94c4c05f1c1a439f7b9b5ab83bbc3d628f3b1b495b55797ccc506'] = BUILDER_SELECTIONS['1ab6a7373aa55931bd12c4abdfc99fbe253b74ae26e048a31ce6fd08e70fb10b']
BUILDER_SELECTIONS['0cc7257b0ce22238766fa12ffc565cc66c50ed3c841eeb4b1f1de0f86368337d'] = BUILDER_SELECTIONS['7f8bcf0b71c840f43a624bb573a974e98f2852673cc4daaf4862a9560303a15d']
