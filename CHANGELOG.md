# Changelog

Newest first. Not every version has a git tag; those before V0.6.1 were numbered
afterwards. Trivial commits (link fixes, formatting, notes only) are left out. Test
results are as of each commit.

## V0.6.18 (2026-12-29)

- **G350: Android ([andr36oid](https://github.com/andr36oid)) as `--os android`**, together with dArkOS, AmberELEC, Arch R,
  knulli and ROCKNIX (2 to 6 OSes; not with ArkOS, MustardOS or `knulli2`: the script says so). As on the
  R36S the card is GPT and Android's apps are installed by hand. **Tested on a G350: a card with `android,darkos`
  works**, and of `android,archr,rocknix` Android and ROCKNIX start (with dArkOS's U-Boot and a newer BL31, as on
  the R36S). **Arch R doesn't start there yet**: blank screen. Controls, sound and Wi-Fi were not
  checked one by one; AmberELEC and knulli are untested on such a card. andr36oid's users report that the
  Fn button doesn't work on a G350 with its 2026-12-24 release.
- **G350: the key picture (V0.6.17) doesn't show** on a card without AmberELEC: the screen stays blank until the OS
  starts. Not solved: with dArkOS's `rg351mp-uboot.dtb` added to the first partition, nothing on the card started
  (removing it fixed that).
- The banner shows Arch R and andr36oid too.

## V0.6.17 (2026-12-28)

- **Key picture at power-on** (R36S, and G350 without Arch R or ROCKNIX): instead of the dArkOS logo, the card
  shows which button starts which OS, made for the card's own `--os` and `--default`. The dArkOS logo stays
  on the first partition as `logo-original.bmp`.
- **`--wait SECONDS`** (1 to 30, off by default) pauses before the buttons are read, so there is time to
  choose from the picture. Every start takes that much longer.
- Neither is tested on a device yet.

## V0.6.16 (2026-12-28)

- **G350 and R36S: any ROCKNIX release works now.** ROCKNIX boots by filesystem UUID and each release has new
  ones, but the script used those of one release: with another image it stopped at the very end with
  `ROCKNIX boot UUID changed`, leaving a card on which ROCKNIX doesn't boot (build it again). It now
  reads the UUIDs from the image; `--plan` shows a `NOTE:` when they differ from the JSON. The same
  goes for AmberELEC. Tested on a G350 with `archr,darkos,rocknix` and ROCKNIX's 20261001 image:
  ROCKNIX starts (Vol+), and so does Arch R (no key).
- **dArkOS doesn't start from every SD card** (G350): on a 233GB card its screen stayed blank, while Arch R
  and ROCKNIX started from that same card; it starts from a 128GB one. Its kernel started, but
  didn't get as far as its root partition. If this happens, try another card.
- `--plan` no longer warns that Arch R is untested on a G350.

## V0.6.15 (2026-12-27)

- **Arch R never gets the Vol- key now** (G350 and R36S). While Vol- is held it shows "Exporting storage
  as USB MSC" instead of starting (tested on a G350). It swaps keys with the next OS, or gets Vol+
  when it is the only other OS: `--os archr,darkos` is now no key = dArkOS, Vol+ = Arch R. Arch R
  on Vol+ is not tested on a device yet. Cards without Arch R are unchanged.
- **G350, Arch R: such cards always use ROCKNIX's U-Boot**, so the ROCKNIX `b` image is needed in `img/`
  even without `rocknix` in `--os`. Tested on a G350 with `archr,darkos`: both start.

## V0.6.14 (2026-12-27)

- **G350: Arch R (ArcherOS 3.3.1), `--os archr`**, next to any of the others. **Not tested on a
  device.** Use the `clone` image: the `original` one, for the R36S, has no G350 dtb. Such cards
  use ROCKNIX's U-Boot with ROCKNIX on the card, else Arch R's own, from which no OS has been
  started yet. A card still takes up to 6 OSes. Details: wiki, G350.

## V0.6.13 (2026-12-27)

- **R36S, Android: the bundled apps' ZIP** (`andr36oid-*-apps.zip`, same release as the image) in
  `img/` is used now: its `.apk` files go to `andr36oid-apps/` on `ANDROMS`, to install by hand
  in Android. Without the ZIP there is no RetroArch or any other emulator, which the docs did not
  say. `--plan` shows it (`Apps:`). Tested with the real ZIP, not on a device.

## V0.6.12 (2026-12-27)

- **R36S: Arch R (ArcherOS 3.3.1), `--os archr`**, next to any of the others, Android
  included. **Not tested on a device.** Use the `original` image. `--panel` picks its panel as
  for ROCKNIX. Its first-boot resize and its tool that moves the ROMs to a new partition are
  turned off, as they would change the shared card. Details: wiki, R36S.
- An R36S card now takes up to 6 OSes (5 without Android); the 6th boots with L2 (untested).
- `--backup` tells Arch R's settings from ROCKNIX's by the partition before them.

## V0.6.11 (2026-12-27)

- **R36S: andr36oid (Android 11), `--os android`.** 2-5 OSes per R36S card now: Android next
  to any of AmberELEC, dArkOS, knulli and ROCKNIX. A 5th OS boots with R1. Cards with it
  use a GPT table and another partition order (all five need a 128GB card); cards without it
  are unchanged. The Android dtb is chosen from `--panel`. **Not tested on a device**, and
  neither is any R36S OS on a GPT card. Its bundled apps are not installed, and it must not
  be updated from its own updater. Details: wiki, R36S.
- `src/boot.ini.darkos` takes the root PARTUUID from the layout (same output on MBR cards).

## V0.6.10 (2026-12-11)

- **AmberELEC volume keys on the R36S:** they did nothing, because AmberELEC reads them from
  `/dev/input/by-path/platform-rg351-keys-event`, which is named after the key node in the
  dtb, and the R36S board dtb calls that node `odroidgo3-keys`. AmberELEC's copy of the
  board dtb now has it renamed to `rg351-keys` (same keys and pins). Not yet tested on a
  device. `--plan` output is unchanged.

## V0.6.9 (2026-12-11)

- **R36S tested on a device** (board R36S-V21 2024-12-18 2537): knulli and ROCKNIX boot,
  with picture (so ROCKNIX's panel dtb works), controls and sound, and AmberELEC, dArkOS
  and knulli boot on ROCKNIX's trust image. `--plan` no longer warns about these.
- **Wi-Fi on the R36S** (built-in RTL8188EUS) connects in dArkOS and AmberELEC only.
  knulli and ROCKNIX list networks but don't connect. That's their drivers (staging
  `r8188eu`, mainline `rtl8xxxu`), not the multi-boot card: see the R36S wiki page.
- **L1** picks the 4th OS on an R36S card (tested).
- **AmberELEC sound on the R36S:** it had none, because AmberELEC only turns its speaker
  path on for the dtb models it knows. Its copy of the board dtb now has the model
  `Anbernic RG351MP` (the audio hardware nodes are identical). Not yet tested on a
  device. On a card built with an older version,
  `amixer cset name='Playback Path' SPK_HP` turns the sound on until the next reboot.

## V0.6.8 (2026-12-11)

- **knulli on the R36S** (`--os` now `amberelec darkos knulli rocknix`, 2-4 per card), from
  `knulli-rk3326-r36s-*.img`. As on the G350 it is p5/p6 (KNULLI, SHARE) and boots its vendor
  kernel with `bootm` from dArkOS's U-Boot, with the `--panel` board's dtb (copied onto its
  boot partition) instead of the "R35S/R36S fix" dtb it ships.
- **L1** picks the 4th OS on an R36S card (GPIO2_A6, pin 70, the same pin as on the G350).
- Not tested on a device: knulli on the R36S, the L1 key. G350, RGB30 and CubeXX `--plan`
  output and that of the existing R36S combinations are unchanged.

## V0.6.7 (2026-12-10)

- **R36S** (`--device r36s`): dArkOS (dArkOSRE R36), AmberELEC (the RG351MP build) and
  ROCKNIX (the RK3326 `a` build), 2-3 per card, Vol-/Vol+ as on the G350. Original R36S
  boards only: clones and soysauce boards read their volume keys differently.
- **`--panel NAME`** (required on the R36S): the board, one of the `dtb/r36s/` folders in
  the dArkOS image; `--plan` lists them. dArkOS gets that folder's dtbs, as its own dtb
  selector would copy them; AmberELEC boots with the same dtb; p1 gets its U-Boot dtb.
- Every R36S card uses dArkOS's U-Boot. With ROCKNIX's own U-Boot all three OSes stayed
  black (tested), so it is not used. ROCKNIX does not start from dArkOS's U-Boot with its
  2018 trusted firmware (tested), so with ROCKNIX on the card the trusted firmware (BL31)
  comes from the ROCKNIX image (tested: dArkOS and AmberELEC still boot, ROCKNIX's kernel
  starts).
- ROCKNIX on the R36S gets the `--panel` board's display: the script converts the board's dtb
  as ROCKNIX's `importpanel.py` does and writes it into a copy of ROCKNIX's dtb, since dArkOS's
  U-Boot cannot apply ROCKNIX's panel overlay. Without it the screen showed corrupted
  squares (tested). Untested with it.
- `fdtput`/`fdtget` (`device-tree-compiler`) are listed in the tool requirements; ROCKNIX on
  the CubeXX already needed them.
- Tested on an R36S (R36S-V21 2024-12-18 2537 board, `--panel "R36S-V21 2024-12-18 2550"`,
  whose dtb is the same as 2552's): AmberELEC + dArkOS boot. ROCKNIX untested with its panel. G350, RGB30
  and CubeXX `--plan` output is unchanged.

## V0.6.6 (2026-12-06)

- **Files for a port on every OS** (`multiboot-autoinstall -p PORT/DIR FILE|FOLDER ...`):
  copies files (overwritten) and folders (merged, other files kept) into `PORT/DIR` in the
  ports folder of each OS where the port is installed; the others are skipped and listed.
  `autoinstall.json` is now format 2 (a `kind` per target, with the ports folders): cards
  built with V0.6.5 need rebuilding for the new script. Tested on a card image in a Linux
  container, not on a device.

## V0.6.5 (2026-12-06)

- **PortMaster autoinstall on every OS** (`multiboot-autoinstall`): every card now has
  this script and the card's `autoinstall.json` on each OS. `multiboot-autoinstall FILE.zip`
  copies port zips into the PortMaster `autoinstall` folder of each OS that has PortMaster
  (the others are skipped and listed). It runs from any OS on the card or from a PC
  (`src/autoinstall.json.generated`, `-d /dev/sdX`). `--plan` shows where it goes. All
  devices. Tested on a card image in a Linux container, not on a device.

## V0.6.4 (2026-12-01)

- **BaseOS on the RG CubeXX** (`baseos`, 1.5.4): a minimal OS that starts a frontend
  (NextUI, spruceOS or Slot) from its partition. Its boot loader installer, updates and
  storage expansion are removed, as they would damage the other OSes. Still 2-3 OSes per
  card, now of four. Tested on a CubeXX without a frontend (knulli + MustardOS + BaseOS).
- **Frontends for BaseOS** (`--frontend nextui|spruceos|slot`): downloads the latest release
  of one, checks its SHA-256 and installs it on BaseOS's partition. Only valid with `baseos`
  in `--os`. Download and unpacking are tested for all three; not tested on a device.

## V0.6.3 (2026-11-30)

- **PortMaster on AmberELEC** (`--pmamber`): downloads the latest PortMaster release and
  installs it in AmberELEC's `roms/ports`. Only valid with `amberelec` in `--os`. The
  download and install steps are tested; PortMaster on a device is not.

## V0.6.2 (2026-11-30)

- **Two knulli versions on one card** (`71cd800`; `knulli2`, G350 and RGB30): a second knulli with
  its own ROMs, saves and settings. Not tested on a device.
- **Automatic wiki** (`71cd800`; `.github/workflows/wiki.yml`): pushes to `main` publish `wiki/` to the
  GitHub wiki.

## V0.6.1 (2026-11-30)

- **Wiki and changelog** (`27f5ce0`): the README is now a short overview; the details and
  the partition diagrams moved to `wiki/`. Added this changelog.
- **Readable partition diagrams** (`ca62421`): each diagram is now two columns, with the
  partitions in tables, so `docs/partition-layouts.md` works on small screens.

## V0.6.0 (2026-11-28)

- **Partition diagrams** (`d1da3ea`): added `docs/partition-layouts.md`, showing each
  device's full card and which key boots what.
- **Settings backup and restore** (`08577eb`): `--backup DIR` saves each OS's system and
  Wi-Fi settings (not saves or ROMs) and `--restore DIR` puts them on a rebuilt card. Not
  yet run on a real card. On the G350, the sixth OS moves from L1+R1 to **L2**.

## V0.5.0 (2026-11-27)

- **Up to 6 OSes per card** (`6c4fe64`): extra keys (L1, R1, L1+R1) allow 6 OSes on the G350
  and 4 on the RGB30 (L1); the new keys are untested. The script now checks, before erasing
  the card, that the kernel can mount the needed filesystems. Fixed a crash when preparing
  dArkOS or ArkOS (wrong `boot.ini` path since `ac3c56b`).
- **New image releases without edits** (`77d7306`): images are found by pattern (newest file
  wins) and partition positions are read from the image itself.

## V0.4.0 (2026-11-25)

- **ROCKNIX on the RG CubeXX** (`4bb8f13`): the vendor U-Boot starts ROCKNIX's mainline
  kernel, so a card can hold knulli, MustardOS and ROCKNIX. Tested on Vol+. ROCKNIX updates
  are disabled on these cards.
- **RG CubeXX fixes** (`92dd3a9`, `ca1bf6b`): MustardOS uses knulli's device tree with the
  input device renamed, which makes its controls work. Sectors before U-Boot are zeroed,
  because a leftover boot loader there gave a black screen. knulli + MustardOS tested with
  either default.
- **RG CubeXX support** (`ae35b6a`): knulli + MustardOS cards, with the OS choice in the
  vendor U-Boot's environment and a 16-entry GPT that the boot firmware doesn't overwrite.

## V0.3.0 (2026-11-24)

- **Device data in JSON** (`ac3c56b`): per-device values moved to `src/devices/` and boot
  commands to `src/boot/`, so a new device needs a JSON file and a layout function.

## V0.2.1 (2026-11-17)

- **Newer dArkOS images** (`49ad2bf`): updated the image names. On the RGB30, kernel
  messages no longer cover dArkOS's welcome text.

## V0.2.0 (2026-11-11)

- **Untested warnings per boot mode** (`0c8980e`): `--plan` warns about the boot mode an OS
  is untested in. ArkOS confirmed booting on a G350 with dArkOS's U-Boot.
- **knulli rumble on the G350** (`691c958`): recorded the fixes tried for the vibration at
  boot. None worked, so it is a known issue.
- **ArkOS, and knulli on the G350** (`47361bf`): ArkOS added on the G350 and RGB30. On the
  G350 it uses dArkOS's dtb, because its own drives the panel wrong.
- **Any card from 32GB to 2TiB** (`04f172d`): replaces the fixed ~62.5GB size. The target
  must be a removable disk or SD slot. The Python script replaces the bash one as the
  documented tool.
- **`multiboot-next`** (`90763e5`): pick the OS for the next boot only, from a running OS
  (RGB30, and G350 with ROCKNIX). Not tested on a device.
- **Python port** (`7ce6546`): added `flash-dualboot.py`, with the same options and `--plan`
  output as the bash script.

## V0.1.0 (2026-11-10)

- **RGB30 support, and ROCKNIX on the G350** (`5b33c29`): `--device rgb30` builds dArkOS,
  knulli and ROCKNIX cards. G350 cards with ROCKNIX use ROCKNIX's U-Boot, because its
  kernel crashes on the dArkOS one.
- **MustardOS on the G350** (`4177c8a`): any 2 or 3 of AmberELEC, dArkOS and MustardOS, with
  `--os`, `--default` and `--plan`. Sources moved to `src/`.
- **exFAT format fix** (`f96aab9`): ROM partitions are wiped first, because `mkfs.exfat`
  refused those with old signatures.
- **Separate ROM partitions** (`2ea6828`): AmberELEC and dArkOS no longer share one.
- **First version** (`d7af15c`): a dArkOS + AmberELEC card for the G350; hold Vol- for
  AmberELEC.
