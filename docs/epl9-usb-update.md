# E-PL9: USB (OM Workspace) firmware-update handler audit

Offline only. No camera, USB device, network or update package was accessed and
no flash write was attempted. `[V]` = read from the exact decoded main or run in
the bounded native emulator with RAM-only fixtures.

## Exact input

Olympus PEN **E-PL9**, model **1330**; owner-reported displayed version 1.1,
downloaded main build **1101**, 26,214,336 decoded bytes, SHA-256
`8e39c335d54fd8ddea189db82fe708159f43f9995bba42c2cd47dd22b8814267`, analysis
base `0x60400020`.

## Result — 2026-12-22

The E-PL9 main carries the same USB update operation set as PEN-F, registered
per USB mode by the PTP registration block at `0x60faa2e6`:

| USB mode (byte at `0x626f5542`) | Registered `0x91xx` ops |
| --- | --- |
| 0, 5, 6 | `911c 9121 9122 9123 9117 9120 9119 9124 9125` |
| 1 | none (registers `100c 100d`) |
| 4 (MTP) | none (20-op ordinary set, matches the earlier MTP table) |
| 2, 3, 7, 8 | none |

This is a bounded native run of `0x60faa2e6` with the registration helper
`0x60faf168` modeled as a recorder. Mode 4 (MTP) registers no update opcodes,
so the previously observed cardless MTP session is not an updater ingress.

## Handlers `[V]`

| Opcode | Handler | Role |
| --- | --- | --- |
| `911c` | `0x60fb3312` | GetFirmwareUpdateMode; returns response `0x2001` with param 1 |
| `9121` | `0x60fb3ccf` | FirmwareCheck |
| `9122` | `0x60fb3336` | CheckStatus (reads `0x626f720c`, reports 2/3/4) |
| `9123`, `9117` | `0x60fb3e04` | UpdateInitiate |
| `9119` | `0x60fb3c21` | SendObjectSplit |
| `9120` | `0x60fb33c3` | GetVersions |
| `9124` | `0x60fb3b2d` | GetLanguageCode |
| `9125` | `0x60fb3ebd` | SendFirmDataInfo |

The `9122` handler's stock log string still says `GetFirmwareUpdateMode OK`;
the name is a string artifact, the logic reads the check-status word.

## State fields

| Address | Width | Use |
| --- | ---: | --- |
| `0x626f71f8` | u16 | all declared transfer bytes received |
| `0x626f71ec` | u32 | declared total bytes |
| `0x626f71f0` | u32 | transfer buffer pointer |
| `0x626f720c` | u32 | check status: 0 none, 1 ok, 2 fail |
| `0x626f71e2` | u16 | session flag set by UpdateInitiate |

## Native fragment results

`scripts/epl9_usb_update_audit.py` runs the handlers with explicit software
models (no queue exchange, no flash):

| Case | Observed |
| --- | --- |
| `911c` GetFirmwareUpdateMode | response `0x2001`, word16=1 |
| `9123` UpdateInitiate, `0x626f71f8=0` | response `0x2002`, no event posted |
| `9123` UpdateInitiate, `0x626f71f8=1` | response `0x2001`, posts event `0x06000001` |
| `9121` FirmwareCheck, `0x626f71f8=0` | response `0x2002`, status `0x626f720c=2` |
| `9121` FirmwareCheck, `0x626f71f8=1` | response `0x2001`, status `0x626f720c=1`, posts maintenance request `0x77`/`0xffffffff` |

UpdateInitiate requires the transfer-complete flag before it posts the event;
FirmwareCheck requires the same flag and otherwise reports failure. These match
the PEN-F protocol shape (check then commit), and the E-PL9 main already routes
the commit to the shared updater (`0x6100440a` via service callers
`0x6100432d` / `0x6100436e`, already documented in
[installation recovery](epl9-installation-recovery.md)).

## Limits

This does not qualify a live USB session: transport setup, SCSI command framing,
queue delivery, the application task that consumes event `0x06000001`, host-side
same-version refusal by OM Workspace, and physical flash behaviour are all
outside these fragments. No recovery path is established beyond what the main
image can do while running. The SD path remains refused on this body.

Reproduce (with the exact stock file decoded to
`local/epl9-1101-analysis/decoded/00_0100_406e0020.decoded.bin` and the pinned
GNU reader built locally):

```sh
python scripts/epl9_usb_update_audit.py --out local/usb-update-audit
python -m unittest discover -s scripts -p test_epl9_usb_update_audit.py -v
```
