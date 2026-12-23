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

## Live USB session — 2026-12-22 (macOS, OM Workspace 2.5.0.2)

First live qualification of the USB path on this body. Camera: E-PL9 serial
`BJ0A17196`, USB `1972:0302`, **Storage** mode.

### Host driver prerequisite

OM Workspace bundles `OMDSCSCSIDriver.kext` (bundle id
`com.om-digitalsolutions.CamBlockCommandsDeviceUP`, 4.2.0, Team ID `G7555NN639`).
On Apple silicon under Full Security macOS blocks it, and OM Workspace reports
*"The operations of the applications are limited"*. After setting the boot
policy to Reduced Security with user kext approval and allowing the developer in
Privacy & Security, the kext loads (`kmutil showloaded`) and the camera is
detected over SCSI block commands.

### Online check

OM Workspace's server check returned **Body E-PL9 — current 1.1 — newer `---`**
("already using the latest firmware"). The server has no newer firmware than
1.1, and the updater does not offer a same-version reinstall.

### Local-update ingress (discovered by disassembly of the updater binary)

The updater has a local-update mode independent of the server:

- `shouldUseLocalUpdate` reads
  `/Library/Application Support/OMDigitalSolutions/LocalUpdate/LocalBin.plist`
  and returns true when its `NAME` equals the connected camera's `modelName`
  (`E-PL9`).
- `pageWillOpenCheckVersionWithLocalUpdate` synthesizes the same response
  dictionary the server path uses. Plist keys: `NAME`, `FILENAME`, `SIZE`,
  `DATE`, `VERSION`, `INFOURL`, `LICENSE`, `comment`. `FILENAME` is resolved
  relative to the directory containing the plist; `maker_code`/`hardware_kind`/
  `model_id` are derived from the camera's `productID`, not the plist.
- Version comparison (`newFirmwareOnServer`) compares the first two characters
  of the camera's `deviceFullVersion` against `VERSION`. The candidate keeps
  build 1101 metadata, so `VERSION` was set to `1200` to make the updater offer
  it (`1101` routes to the "already latest" page).

### Result

With the frozen `Gold-Portra-v3-native-source-candidate.bin`
(SHA-256 `10ac83e9…229421`) placed beside `LocalBin.plist`, the updater offered
**Body E-PL9 — current 1.1 — newer 1.2 — 52.43 MB**. Confirming Update ran the
SCSI update sequence for ~74 s; the camera then dropped off USB (hardware
connection lost — reboot), re-enumerated after ~2 min, and the camera LCD showed
its normal OK completion screen.

After the camera rebooted, the two ART Picture Mode slots that previously showed
the stock **Watercolor I / II** artwork show the patched **G200 / P400** cassette
badges (text labels unchanged). That confirms the OSD component was written.

The displayed firmware version remains **1.1**, as expected: the candidate keeps
build 1101 metadata and the version label is not a byte identity.

### Remaining limits

- Main-component write (the Gold/Portra look itself) is not confirmed by a
  captured image; only the OSD icon change was observed.
- A success indication does not prove both components were physically written
  (see the OSD-3105/main-0 note in
  [the package report](epl9-native-source-v1-package.md)).
- No recovery path is established beyond what the main image can do while
  running; `Stock-1101-main-osd-restore.bin` is a file, not a demonstrated
  rescue. The SD path remains refused on this body.
- The `LocalUpdate` directory was removed after the test; the updater only
  offers a local file while that plist is present.

## Limits of the offline audit

The native fragments above do not themselves qualify a live USB session:
transport setup, SCSI command framing, queue delivery, the application task
that consumes event `0x06000001`, host-side same-version refusal by OM
Workspace, and physical flash behaviour are all outside these fragments. The
live session section records what was later observed on the physical body. No
recovery path is established beyond what the main image can do while running.
The SD path remains refused on this body.

Reproduce (with the exact stock file decoded to
`local/epl9-1101-analysis/decoded/00_0100_406e0020.decoded.bin` and the pinned
GNU reader built locally):

```sh
python scripts/epl9_usb_update_audit.py --out local/usb-update-audit
python -m unittest discover -s scripts -p test_epl9_usb_update_audit.py -v
```
