# E-PL9: first live USB (OM Workspace) update attempt and runtime result — 2026-12-22

This records the first physical installation of the frozen
`native-source-v1` Gold/Portra candidate on the owner's E-PL9 over the
OM Workspace USB route, and the observed runtime failure. The camera was
returned to a bootable state with the stock OSD; stock restore was staged
afterward and is pending at the time of writing.

No image output was captured. The runtime result below is the owner's
on-camera observation, not a measured pixel or hardware trace.

## Session

- Date/time: **2026-12-22**, America/New_York (EST).
- Host: macOS 27.0.1, arm64.
- OM Workspace **2.5.0.2** (`com.om-digitalsolutions.OMWorkspace`, Team ID
  `G7555NN639`), OM Digital Camera Updater.
- Camera: E-PL9, serial `BJ0A17196`, USB `1972:0302`, **Storage** mode.
- Input identity: E-PL9 stock `OLY_E_133_1101_0000_0000.BIN`, 104,552,480
  bytes, SHA-256
  `aefab05396c43ecba0551b94a5d31f7e52350c18d6f4bf1d02d75761108e6028`;
  candidate
  `Gold-Portra-v3-native-source-candidate.bin`, 52,428,800 bytes, SHA-256
  `10ac83e9beb9dd1bfd12aa6a021135706875d6ea245e58e20ec07fb917229421`.

## Host driver prerequisite

OM Workspace bundles `OMDSCSCSIDriver.kext` (bundle id
`com.om-digitalsolutions.CamBlockCommandsDeviceUP`, version 4.2.0, Team ID
`G7555NN639`). On Apple silicon under **Full Security** macOS blocks the kext;
OM Workspace reports *"The operations of the applications are limited"* and
does not communicate with the camera.

After switching the boot policy to **Reduced Security** with user kext
approval and allowing "OM Digital Solutions Corporation" in Privacy & Security,
the kext loaded (`kmutil showloaded`) and OM Workspace detected the camera over
SCSI block commands. No firmware was written before the kext loaded.

## Online check

OM Workspace's server check reported:

| Device | Current | Newer | File size |
| --- | --- | --- | --- |
| Body E-PL9 | 1.1 | `---` | `---` |

The updater stated the camera was already on the latest firmware. The server
has no newer version than 1.1, and the updater did not offer a same-version
reinstall.

## Local-update ingress

The updater binary contains a local-update mode independent of the server:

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
  it; `1101` routes to the "already latest" page.

With `LocalBin.plist` and the candidate beside it, the updater offered:

| Device | Current | Newer | File size |
| --- | --- | --- | --- |
| Body E-PL9 | 1.1 | 1.2 | 52.43 MB |

The candidate contains two OE blocks: main `0100` at load `0x406e0000` (build
1101) and OSD `0101` at load `0x421e0000`, both with valid checksums.

## Installation attempt

Multiple update attempts were observed between 20:30 and 21:15 EST; the final
attempt ran the SCSI update sequence from 21:13:15 to 21:14:50 (about 74 s).
The camera then dropped off USB ("hardware connection lost" — reboot),
re-enumerated at 21:16:59, and the camera LCD showed its normal **OK**
completion screen.

The displayed firmware version remains **1.1**, as expected: the candidate
keeps build 1101 metadata and the version label is not a byte identity.

## Observed result

- The two ART Picture Mode slots that previously showed stock **Watercolor I /
  II** artwork now show the patched **G200 / P400** cassette badges (text labels
  unchanged). This confirms the OSD component was written.
- **Selecting G200 or P400 does not produce the look.** The camera's display
  repeats a few frames from the setting that was active before selecting
  G200/P400, instead of showing a live updated image. The mode is effectively
  stuck/repeating rather than rendering the recipe.
- No captured JPEG/ORF from the patched mode was obtained.

This is consistent with the project's own unqualified-runtime statements:

- [native-source package report](epl9-native-source-v1-package.md): all six
  processing-site counters, including `60761c9e`, stayed zero after bring-up;
  the qualification route did not exercise recipe processing or TruePic output,
  and camera rendering/switching was left as a later hardware test.
- [reentry controls](epl9-native-source-reentry.md): repeated work on the same
  native job exhausts the declared resource contract rather than completing.

The observation therefore indicates a runtime failure in the patched processing
path on the physical body, not merely a missing icon change. It does not by
itself distinguish a main-component write failure from a patched-code runtime
failure, because no firmware readback was performed.

## Rollback state

`Stock-1101-main-osd-restore.bin` (52,428,800 bytes, SHA-256
`10a7b949d1509ce627cb3c098c0a01a8ae5758fb2ce84b6c887e34b46e349387`) contains
the exact stock main (`8e39c335…4267`) and stock OSD (`ee9a9c3a…cf1e`), both
checksums valid. It was staged beside `LocalBin.plist` under
`LocalUpdate/` for the same USB route after this trial; the rollback update had
not been started at the time of writing.

Recovery is conditional: the same-build restore is accepted by the native
updater fixtures, but physical restoration on this body is untested. The SD
update path remains refused on E-PL9, and no recovery path is established
beyond a running updater.

## Limits

- Single physical body; no statistical or repeated-install claim.
- No readback of installed main/OSD; only the OSD icon change was observed.
- The runtime failure was observed on the camera display, not captured or
  traced.
- The local-update directory is a test mechanism, not a supported OM feature;
  it was removed after the first test and re-staged only for the pending
  rollback.
- This is not an installation-qualified release and provides no camera-ready
  instructions.
