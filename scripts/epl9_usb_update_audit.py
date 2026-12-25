"""Offline E-PL9 USB (OM Workspace) firmware-update handler audit.

Reads the exact E-PL9 1.1/build 1101 decoded main, disassembles the PTP
firmware-update handlers with the pinned GNU reader, and runs bounded native
fragments with RAM-only fixtures and explicit software models. No camera, USB
device, network, update package or modified firmware is touched.

Findings (addresses are analysis addresses, main base 0x60400020):

* PTP registration block at 0x60faa2e6 selects per USB mode:
    mode 0, 5, 6 -> 0x911c 0x9121 0x9122 0x9123 0x9117 0x9120 0x9119 0x9124 0x9125
    mode 1       -> 0x100c 0x100d instead (no 0x91xx)
    mode 4 (MTP) -> no 0x91xx (matches the earlier 20-op MTP table)
* Handlers: 0x911c=0x60fb3312 GetFirmwareUpdateMode (returns 0x2001, param 1)
  0x9121=0x60fb3ccf FirmwareCheck, 0x9122=0x60fb3336 CheckStatus (reads
  0x626f720c and reports 2/3/4; its stock log string still says
  "GetFirmwareUpdateMode OK"), 0x9123/0x9117=0x60fb3e04 UpdateInitiate,
  0x9119=0x60fb3c21 SendObjectSplit, 0x9120=0x60fb33c3 GetVersions,
  0x9124=0x60fb3b2d GetLanguageCode, 0x9125=0x60fb3ebd SendFirmDataInfo.
* USB state: 0x626f71f8 transfer-complete flag, 0x626f71ec total bytes,
  0x626f71f0 buffer pointer, 0x626f720c check status (1 ok, 2 fail).
* UpdateInitiate on an incomplete transfer returns response 0x2002 (no event);
  with the flag set it posts event 0x06000001 and response 0x2001.
* FirmwareCheck reads 0x626f71f8, allocates 0x2c and 0x0c buffers and posts a
  maintenance request; it sets 0x626f720c to 1 on success / 2 on failure.

These are bounded fragment results, not an executed USB session. Acceptance,
flash writes and recovery on hardware remain unqualified.
"""
from mn103_tooling import default_reader, verify_reader
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from epl9_color_audit import MAIN_SHA
from epl9_video_audit import ROOT, BASE, MAIN_NAME, checked_listing, local_output
from mn103_subset import Memory, Region, parse_listing, Fault
from mn103_calls import CallMachine

WINDOWS = {
    'ptp_registration': (0x60faa2e6, 0x60faa7e0),
    'get_firmware_update_mode': (0x60fb3312, 0x60fb3336),
    'check_status': (0x60fb3336, 0x60fb33c3),
    'get_versions': (0x60fb33c3, 0x60fb3b2d),
    'get_language_code': (0x60fb3b2d, 0x60fb3c21),
    'send_object_split': (0x60fb3c21, 0x60fb3ccf),
    'firmware_check': (0x60fb3ccf, 0x60fb3e04),
    'update_initiate': (0x60fb3e04, 0x60fb3ebd),
    'send_firm_data_info': (0x60fb3ebd, 0x60fb3fd6),
}
# Observed update-registration opcodes per USB mode (from the native
# registration block, not from a host-side guess).
MODE_UPDATE_OPS = {
    0: ['0x911c', '0x9121', '0x9122', '0x9123', '0x9117', '0x9120', '0x9119', '0x9124', '0x9125'],
    1: [],
    2: [],
    3: [],
    4: [],
    5: ['0x911c', '0x9121', '0x9122', '0x9123', '0x9117', '0x9120', '0x9119', '0x9124', '0x9125'],
    6: ['0x911c', '0x9121', '0x9122', '0x9123', '0x9117', '0x9120', '0x9119', '0x9124', '0x9125'],
    7: [],
    8: [],
}
HANDLER_OPS = {
    0x911c: 'GetFirmwareUpdateMode', 0x9121: 'FirmwareCheck',
    0x9122: 'CheckStatus', 0x9123: 'UpdateInitiate', 0x9117: 'UpdateInitiate',
    0x9119: 'SendObjectSplit', 0x9120: 'GetVersions',
    0x9124: 'GetLanguageCode', 0x9125: 'SendFirmDataInfo',
}
STACK, SP, A0, A1, RETURN = 0x18000000, 0x18008000, 0x19000000, 0x19001000, 0x1a000000
STATE = 0x626f0000


class Recorder:
    name = 'recorder'
    abis = {(0xf0, 20)}

    def __init__(self):
        self.rows = []

    def validate(self, m, mask, frame):
        if (mask, frame) not in self.abis:
            raise Fault(f'undeclared recorder ABI {mask:#x}/{frame}')

    def apply(self, m):
        self.rows.append(dict(d0=m.r['d0'] & 0xffff, d1=m.r['d1'], a1=m.r['a1'], a0=m.r['a0']))
        m.r['d0'] = 0
        return {}


class Constant:
    name = 'constant'

    def __init__(self, value, abis):
        self.value = value
        self.abis = set(abis)

    def validate(self, m, mask, frame):
        if (mask, frame) not in self.abis:
            raise Fault(f'undeclared constant ABI {mask:#x}/{frame}')

    def apply(self, m):
        m.r['d0'] = self.value
        return {}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_code(image, reader, out):
    verify_reader(reader)
    code = {}
    listings = {}
    for name, (start, end) in WINDOWS.items():
        listing = subprocess.check_output([
            str(reader.resolve()), str((ROOT / 'local/epl9-1101-analysis/decoded' / MAIN_NAME).resolve()),
            hex(BASE), hex(start - BASE), hex(end - BASE)], text=True)
        checked_listing(listing, image, start, end)
        native = parse_listing(listing, image, BASE)
        if any(code[a] != native[a] for a in code.keys() & native.keys()):
            raise ValueError('conflicting instruction boundaries')
        code.update(native)
        listings[name] = listing
        if out:
            (out / (name + '.tsv')).write_text(listing, encoding='utf-8')
    return code, listings


def make_memory(image, *, extra=()):
    return Memory([
        Region(BASE, image, False, 'main'),
        Region(STACK, bytearray(0x10000), True, 'stack'),
        Region(A0, bytearray(64), True, 'request'),
        Region(A1, bytearray(64), True, 'response'),
        Region(STATE, bytearray(0x8000), True, 'state'),
        *extra,
    ])


def registration_ops(image, code, mode):
    """Run the native PTP registration dispatcher for one USB mode byte."""
    rec = Recorder()
    models = {0x60faf168: rec,
              0x60faf1e9: Constant(1, {(0x20, 8)}),
              0x6040227a: Constant(0, {(0xa0, 40)})}
    memory = make_memory(image)
    memory.write(A0, mode, 1)
    memory.write(0x626f5540, 0, 1)
    m = CallMachine(code, memory, dict(sp=SP, a0=A0), models=models)
    m.enter(0x60faa2e6, RETURN, 0x20, 0)
    stop = m.run(0x60faa2e6, stops=[RETURN, 0x60faa7d8, 0x60faa68c, 0x60faa691])
    ops = [f'0x{row["d0"]:04x}' for row in rec.rows]
    return ops, stop


def get_mode(image, code):
    native = {a: v for a, v in code.items() if 0x60fb3312 <= a < 0x60fb3336}
    memory = make_memory(image)
    models = {0x604021b2: Constant(0, {(0x20, 20)})}
    m = CallMachine(native, memory, dict(sp=SP, a1=A1), models=models)
    m.enter(0x60fb3312, RETURN, 0x20, 0)
    stop = m.run(0x60fb3312, stops=[RETURN])
    return dict(opcode=hex(memory.read(A1, 2)), word12=hex(memory.read(A1 + 12, 4)),
                word16=hex(memory.read(A1 + 16, 4)), stop=hex(stop['pc']))


def update_initiate(image, code, *, transferred):
    native = {a: v for a, v in code.items() if 0x60fb3e04 <= a < 0x60fb3ebd}
    calls = []

    class Ret:
        name = 'ret'

        def __init__(self, target, value):
            self.target = target
            self.value = value
            self.abis = {(0x30, 28), (0xf0, 64), (0x00, 4), (0x00, 8)}

        def validate(self, m, mask, frame):
            pass

        def apply(self, m):
            calls.append(dict(target=hex(self.target), d0=hex(m.r['d0']), d1=hex(m.r['d1']),
                              a0=hex(m.r['a0']), a1=hex(m.r['a1'])))
            m.r['d0'] = self.value
            return {}

    models = {0x604021b2: Ret(0x604021b2, 0), 0x6069bc67: Ret(0x6069bc67, 17),
              0x6043e702: Ret(0x6043e702, 0), 0x6043e50c: Ret(0x6043e50c, 3),
              0x6043ec06: Ret(0x6043ec06, 0), 0x60422bfc: Ret(0x60422bfc, 0),
              0x60faf2c1: Ret(0x60faf2c1, 0)}
    memory = make_memory(image)
    memory.write(0x626f71f8, 1 if transferred else 0, 2)
    m = CallMachine(native, memory, dict(sp=SP, a1=A1), models=models)
    m.enter(0x60fb3e04, RETURN, 0xf0, 0)
    stop = m.run(0x60fb3e04, stops=[RETURN])
    return dict(transferred=transferred, stop=hex(stop['pc']), response=hex(memory.read(A1, 2)),
                word16=hex(memory.read(A1 + 16, 4)), word20=hex(memory.read(A1 + 20, 4)),
                calls=calls)


def firmware_check(image, code, *, transferred):
    native = {a: v for a, v in code.items() if 0x60fb3ccf <= a < 0x60fb3e04}
    calls = []

    class Ret:
        name = 'ret'

        def __init__(self, target, value):
            self.target = target
            self.value = value
            self.abis = {(0x20, 20), (0x20, 16), (0x20, 4), (0x10, 28)}

        def validate(self, m, mask, frame):
            pass

        def apply(self, m):
            calls.append(dict(target=hex(self.target), d0=hex(m.r['d0']), d1=hex(m.r['d1'])))
            m.r['d0'] = self.value
            return {}

    models = {0x604021b2: Ret(0x604021b2, 0), 0x6044548a: Ret(0x6044548a, 0),
              0x60402373: Ret(0x60402373, 0x1000), 0x604314e5: Ret(0x604314e5, 0)}
    memory = make_memory(image)
    memory.write(0x626f71f8, 1 if transferred else 0, 2)
    m = CallMachine(native, memory, dict(sp=SP, a1=A1), models=models)
    m.enter(0x60fb3ccf, RETURN, 0xe0, 0)
    stop = m.run(0x60fb3ccf, stops=[RETURN])
    return dict(transferred=transferred, stop=hex(stop['pc']), response=hex(memory.read(A1, 2)),
                status=hex(memory.read(0x626f720c, 4)), calls=calls)


def run(out, image_path=None, reader=None):
    out = local_output(out)
    reader = reader or default_reader()
    image = (image_path or (ROOT / 'local/epl9-1101-analysis/decoded' / MAIN_NAME)).read_bytes()
    if len(image) != 26214336 or sha(image) != MAIN_SHA:
        raise ValueError('requires the exact E-PL9 1.1/build 1101 decoded main')
    out.mkdir(parents=True)
    code, listings = load_code(image, reader, out)
    rows = []
    for mode, expected in MODE_UPDATE_OPS.items():
        ops, stop = registration_ops(image, code, mode)
        observed = [o for o in ops if o.startswith('0x91')]
        if observed != expected:
            raise ValueError(f'registration ops changed for mode {mode}: {observed} != {expected}')
        rows.append(dict(mode=mode, total=len(ops), update_ops=observed, stop=hex(stop['pc'])))
    result = dict(model='E-PL9 / IM008 / 1330', build='1101', main_sha256=sha(image),
                  registration=rows, mode_ops=MODE_UPDATE_OPS, handler_names=HANDLER_OPS,
                  get_firmware_update_mode=get_mode(image, code),
                  update_initiate=[update_initiate(image, code, transferred=t) for t in (0, 1)],
                  firmware_check=[firmware_check(image, code, transferred=t) for t in (0, 1)],
                  physical_usb_session_executed=False, flash_written=False,
                  camera_accessed=False)
    (out / 'usb-update-audit.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(modes=len(rows), get_mode=result['get_firmware_update_mode'],
                          initiate=result['update_initiate'],
                          check=result['firmware_check']), indent=2))
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--image', type=Path)
    ap.add_argument('--reader', type=Path, default=default_reader())
    args = ap.parse_args()
    run(args.out, args.image, args.reader)


if __name__ == '__main__':
    main()
