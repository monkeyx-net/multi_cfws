# CLAUDE.md

Builds a multi-boot SD card with 2 to 6 OSes for one device (`--device`; up to one more
than the device's keys: G350 6, RGB30 4, CubeXX 3, R36S 6). `--os` is
required and must name them; there is no "all" default:
the G350 (RK3326; dArkOS, AmberELEC, andr36oid (`android`), Arch R (`archr`), ArkOS, knulli, MustardOS, ROCKNIX; the default), the
RGB30 (RK3566; dArkOS, ArkOS, knulli, ROCKNIX), the RG CubeXX (H700; BaseOS, knulli, MustardOS, ROCKNIX) or the
R36S (RK3326, original boards; AmberELEC, andr36oid (`android`), Arch R (`archr`), dArkOS, knulli, ROCKNIX; `--panel` required). Everything lives in `src/`: `flash-dualboot.py` (Python 3.8+,
standard library only), one JSON file per device (`devices/`), the boot command templates
(`boot/`), its three G350 boot.ini templates, the `multiboot-next` template, the
`multiboot-autoinstall` script, the key picture's font (`keys-font.pgm`) and two test scripts (`plans.py`, `r36s_sfdisk.py`; see Testing).

`flash-dualboot.py` reads top to bottom in the order things happen: settings, choices,
layout, per-OS code, boot script, plan, flash. Per-device data (images, U-Boot source
and boot-mode rules, source partitions, dtbs, key pins, UUIDs, per-OS options) is in
`src/devices/<device>.json`, read by `load_device` into a `Device`; keys starting with `_`
are comments. Never test the device name in code (`device.key == ...`): use a device field
(`table`, `boot`, `os_opts` via `c.device.opt(os, name)`, `os_boot_ini`, `uuids`, ...) or add
one. A new device needs a JSON file and, as the partition order is code, a layout function
in `LAYOUTS` (`layout_g350` / `layout_rgb30` / `layout_cubexx` / `layout_r36s_gpt`), named by its `layout` field.
The ROM partition sizes come from a dry run of the layout function (`Layout` with
`rom_sizes=None`), so it must place the same fixed partitions on both calls. One class per OS
(`AmberELEC`, `DarkOS`, `ArkOS`, `MustardOS`, `Knulli`, `Rocknix`, `BaseOS`, `Android`, `ArchR`) holds its run steps
(`fix_fs`, `prepare`, `verify`) and `tools`; its U-Boot commands are in
`src/boot/<os>.<bootmode>.cmd` (`@BOOTX@`/`@ROOT@`/`@ROOT_PU@`/`@DTB@` placeholders) and the
key-reading blocks in `src/boot/keys.<bootmode>.cmd`. Partition numbers are
`c.n("DRK_BOOT")` etc.

## Documentation: update with every change

Every change to behaviour, CLI, layout, keys, supported OSes/devices, files or test status
must update the docs in the same change, before reporting it as done:

- `README.md`: short overview only (devices, quick start, keys, status). Details go in the wiki.
- `CHANGELOG.md`: an entry under a new version at the top, `## Vx.y.z (date)`: the last
  version plus 0.0.1 unless the user names another (never an "Unreleased" section). If the
  top version is not committed yet, add to it instead. Say what changed for the user and
  whether it was tested on a device. Skip trivial changes (typos, formatting). Never create
  git tags or releases unless asked: the user makes them.
- `wiki/`: the pages the change affects, including `Partition-layouts.md` (diagrams and
  tables, checked against `--plan`), `Files.md` for new files, and `Home.md` + `_Sidebar.md`
  for new pages. Links between pages have no `.md`.
- `CLAUDE.md`: new constraints and what was tested.

`.github/workflows/wiki.yml` mirrors `wiki/` to the GitHub wiki on every push to `main`
(overwriting edits made on the website), so never edit the wiki directly. State in the final
report which docs were updated, or why none needed it.

## Testing without a card

The real run needs root, the images and an SD card (32GB–2TiB; `--plan` assumes ~62.5GB), and it erases the
card. Changes to the layout or boot scripts are tested with `--plan`, which needs no root
and writes nothing:

```sh
python3 -m py_compile src/flash-dualboot.py
python3 src/flash-dualboot.py --plan --os amberelec,mustardos --default mustardos /x
```

Run `--plan` for all 4 combinations (`amberelec,darkos,mustardos`, `amberelec,darkos`,
`amberelec,mustardos`, `darkos,mustardos`) with each possible default. To check that
sfdisk accepts the layout and numbers partitions as the script expects, pipe the
printed sfdisk script into `sfdisk` on a sparse file
(`truncate -s $((122070312*512)) card.img`) and compare `sfdisk -d card.img` with the
printed `Numbers:` line.

For the G350 with ROCKNIX, also run the combinations that include `rocknix`. Cards with
4+ OSes need a bigger card than `--plan`'s default 62.5GB: give a sparse file as the
target (`truncate -s 128G card128`; `blockdev --getsz` reads its size).

For the CubeXX, run `--device cubexx` for `knulli,mustardos`, `knulli,rocknix`,
`mustardos,rocknix`, `knulli,mustardos,rocknix` and every 2-3 OS combination with `baseos`
(15 more plans) with each default (the same sfdisk
check; `knulli,mustardos` output must not change when adding ROCKNIX features). Without root, the env code can be checked against the images
(`env_read`/`env_build`); `fw_printenv -l /tmp -c <config>` reads a
built env (config line `<file> 0x0 0x20000`).

For the RGB30, do the same with `--device rgb30` for `darkos,knulli,rocknix`,
`darkos,knulli`, `darkos,rocknix` and `knulli,rocknix` with each default.

For the R36S, `--device r36s --panel "R36S-V21 2024-12-18 2550"` for every 2-4 of
`amberelec darkos knulli rocknix` with each default (28 plans; the same sfdisk check;
4 OSes on a 128G sparse file). With `android` and `archr` too: every 2-6 of the six, on 128G.

ArkOS (both devices) and knulli on the G350 add many more combinations (G350: every 2–6 of
6 OSes, 223 plans over all three devices with each default; RGB30: every 2–4 of 4).

Two scripts do this (no root; run from any folder; they write a sparse, gitignored `src/card128`;
keep `img/` the same between runs, as it changes the output):

- `python3 src/plans.py OUTDIR` saves the `--plan` output of 266 combinations (all four devices,
  each default). Run it before and after a change and `diff -r` the two folders: only the
  intended lines may change. It leaves out `android`, `archr` and `knulli2`, and doesn't run `sfdisk`.
- `python3 src/r36s_sfdisk.py` feeds every R36S combination (2-6 of the six OSes, each default, 186
  plans) and every G350 one with `android` (2-6 of six, 111 plans) to `sfdisk` on a sparse file and compares the partitions with the listing and the
  `Numbers:` line. It must end with `bad: [] 0`. The other devices have no such script yet:
  check their sfdisk scripts the same way when their layout changes.

G350 changes must not alter the G350 `--plan` output
(apart from the `Device:` and `U-Boot:` lines).

With all three OSes and default dArkOS, the generated boot.ini branches must stay
equivalent to the original layout: dArkOS p6/p7 (`-07`), MustardOS p8/p9 (`-09`),
Vol- AmberELEC, Vol+ MustardOS.

## Constraints that are easy to break (G350)

- **Two boot modes (`c.bootmode`).** Without ROCKNIX (`ini`), U-Boot comes from the
  dArkOS image (sectors 64–32767), even when dArkOS is not installed, and so does
  `logo.bmp`; the shared boot.ini needs the `odroidgoa-uboot-config` header, and U-Boot
  only reads `boot.ini` from p1. With ROCKNIX (`scr-g350`), U-Boot comes from the
  ROCKNIX image, because ROCKNIX's mainline kernel crashes on the Hardkernel U-Boot
  (tested). It runs `boot.scr` from p1 (`boot_cmd_g350`, `boot["scr-g350"]`).
  The `ini` `--plan` output must not change when editing `scr-g350`.
- **`scr-g350` key reading (tested on a G350):** `gpio input` returns success, not the
  pin value, and the volume keys have no pull-up, so `boot.scr` sets the pull-ups
  (`mw.l 0xff140070 0x000f0005`) and reads GPIO2 EXT_PORTA (`0xff260050`, bit 0 Vol+,
  bit 1 Vol-) with `setexpr` (`/` and `%`; a bare `&` breaks hush; `boot/keys.scr-g350.cmd`).
  Vol+ is checked first. dArkOS, AmberELEC and ROCKNIX are tested with ROCKNIX's U-Boot;
  MustardOS is not.
- **AmberELEC must be p1/p2/p3.** Its initramfs is built into `KERNEL` (can't be
  edited). It mounts mmcblk1p3 as ROMs and powers off if that isn't exFAT/ext4.
  AmberELEC boots by filesystem UUID, so its partitions are copied with `dd`, never
  reformatted. Its updates overwrite `boot.ini` on p1 (users restore it from
  `boot.ini.dualboot`).
- **Without AmberELEC, p1 is a 64M FAT32 `BOOTSEL`** that only holds boot.ini and logo.bmp.
- **MBR logical partitions always start at p5**, whatever the number of primaries.
  The order is fixed: knulli (KNULLI, SHARE), dArkOS (EASYROMS, BOOT, ROOTFS), ArkOS
  (ARKBOOT, root, ARKROMS), ROCKNIX (BOOT, STORAGE, GAMES), Arch R, then MustardOS (BOOT,
  ROOTFS, ROMS).
- **knulli (G350) must be p5/p6**: `knulli-part` takes the share as boot partition + 1
  and parses one digit only (`check_knulli_parts`). Vendor 4.4 kernel as a uImage
  (`bootm`); the uImage is loaded at `0x03000000`, not knulli's `0x02000000`, because
  `bootm` copies it to `0x01080000` and mainline U-Boot refuses overlapping copies. Boots
  in `ini` mode (tested), but vibrates from ~3 s after power-on until the knulli logo
  (rumble motor on PWM0, GPIO0_B7, active low; only knulli's `S01pwm` stops it). Tried on
  a G350, none helped: `gpio set 15`; PWM0 at 100% duty via `mw.l` (no change); plus pin
  mux to PWM0, or PWM0 disabled in knulli's dtb (both: constant vibration). Left as is. `scr-g350` untested.
- **ArkOS (both devices)** boots by `root=PARTUUID`; its fstab is rewritten to PARTUUIDs
  (`ArkOS.fstab`) and its BOOT/ROMS are labelled `ARKBOOT`/`ARKROMS`, because dArkOS
  mounts `LABEL=BOOT`/`LABEL=EASYROMS`. The G350 build is the RG351MP image; its dtb drives
  the G350 panel wrong (white/yellow screen, tested), so it boots with dArkOS's
  `rk3326-g350-linux.dtb`, copied from the dArkOS image (`copy_from_darkos_boot`). Boots
  on a G350 with that dtb in `ini` mode (tested); `scr-g350` and the RGB30 are untested.
- **U-Boot `dev:part` numbers are hex** (both U-Boots). MustardOS can be p11–p13, so
  the boot commands use `@BOOTX@` (`hx(n)`), in `src/boot/` and the templates.
- **ROCKNIX on the G350 boots by filesystem UUID** (`uuids` `RNX_BOOT`/`RNX_STOR` in
  `g350.json`, in the `extlinux.conf.dualboot` the script writes on its partition,
  `src/boot/rocknix.extlinux.conf`;
  `sysboot` as in ROCKNIX's own boot.scr), because AmberELEC's ext4 is labelled `STORAGE`
  too. Its STORAGE resize flag is removed and `system.gamesdevice` is seeded, as on the RGB30.
- **MustardOS ROMS must be the last partition**: its factory reset resizes that
  partition to 100%. The `fdisk`/`parted` lines in `reset.sh` are commented out too
  (`MustardOS.prepare`).
- **MustardOS finds its partitions through** `/opt/muos/device/config/storage/{boot,root,rom}/num`
  on its rootfs. The script writes the computed numbers there.
- **Never hard-code partition numbers.** Use the layout roles: `c.n("DRK_ROMS")`,
  `DRK_BOOT DRK_ROOT MUS_BOOT MUS_ROOT MUS_ROM` (and `AMB_*`, `ARK_*`, `KNU_*`, `RNX_*`, `BOOTSEL`);
  `c.part(role)` gives the device path. Per-OS steps live in the OS class (only selected
  OSes run, via `c.oses`); anything else is guarded with `c.sel("<os>")`.
- **Root partitions are passed as `root=PARTUUID=5a3c9e71-NN`**: the disk ID
  `0x5a3c9e71` (`DISKID`) plus the partition number in two-digit hex (`c.partuuid(n)`).
  The disk ID is set in the sfdisk script.
- **Key mapping:** the default OS gets no key. The other OSes, in `Device.all_os` order
  (amberelec, android, archr, arkos, darkos, knulli, mustardos, rocknix), get Vol- (pin 65) and then Vol+ (pin 64)
  (`c.key_os`; Arch R never Vol-, see its section), then the JSON `extra_keys` (`Device.keys`): L1 (GPIO2_A6, pin 70), R1
  (GPIO2_A7, pin 71), L2 (GPIO3_B2, pin 106, "GPIO TOP-LEFT2" in the dtb; read from GPIO3
  EXT_PORTA `0xff270050` bit 10 in `scr-g350`). `extra_keys` may also hold combinations
  (several pins, tested before single keys in `boot_branches`). All
  active low; in `ini` mode `gpio input N` succeeds only while the key is held. The extra
  keys need pull-ups (`mw.l 0xff140070 0xf0005000`, A6/A7 only; `mw.l 0xff140084
  0x00300010`, GPIO3_B2 only) and their reading is
  `src/boot/keys.<bootmode>.extra.cmd`, added only on cards with more than 3 OSes
  (`extra_keys_block`), so 2–3 OS output is unchanged. Extra keys untested on a device.

## Constraints that are easy to break (R36S)

Tested on an R36S (board R36S-V21 2024-12-18 2537, `--panel` 2550): AmberELEC, dArkOS,
knulli and ROCKNIX boot with picture, controls and sound, L1 works (V0.6.8).

- **Original R36S boards only** (dArkOS `dtb/r36s/`): Vol- GPIO2_A1 (65), Vol+ GPIO2_A0 (64),
  as on the G350, so `layout_g350` (`"layout": "g350"`) and `boot_ini_g350` are reused.
  Clones (`dtb/clone/`) read the volume keys through SARADC channel 2 (`rockchip,key`,
  no `gpio input`); soysauce (`dtb/soysauce/`) has them on other pins. Both need their own
  key reading (and a device or `--panel` group of their own) before they can be added.
- **`--panel` (`Device.panels`)**: a folder of `panels.dir` in the dArkOS image's BOOT,
  listed and read without root by `fat_listdir` (FAT32 only). dArkOS gets what its
  `select_device.ps1` does (root `*.dtb` removed, folder files copied; `install_panel`);
  the other OSes in `panels.for` get only their `dtb`; p1 gets the folder's
  `*-uboot.dtb` (other `*-uboot.dtb` removed). The image's root dtb is a clone's
  (G80CA-MB V1.2 Panel 8): never fall back to it. dArkOS's `r36_config.sh` reads
  `/boot/dtb/r36_devices.ini` at boot (LED, gamma, audio): keep `dtb/` on its BOOT.
  The dArkOSRE V21 2550 and 2552 dtbs are identical and work on a V21 2537 board (tested).
- **A board folder's own `boot.ini`** (dArkOSen has one per board; dArkOSRE's `dtb/r36s/`
  have none): read with `fat_read` (`c.panel_ini`). It gives the dtb name (`c.dtb(os)`,
  e.g. `rk3326-r36h-linux.dtb`) and dArkOS's branch and own boot.ini (`panel_boot_ini`:
  `root=` -> PARTUUID, `mmc 1:1` -> its BOOT; only the simple form is accepted). Its
  `logo.bmp`, if any, goes on p1. Not used yet: the JSON still names dArkOSRE.
- **AmberELEC (RG351MP build) has no R36S dtb**: it gets dArkOS's board dtb and
  `extlinux/<dtb>.conf`, a copy of `os_opts.amberelec.extlinux_base` with the FDT line
  changed; `amberelec.ini.cmd` runs `/extlinux/@DTB@.conf` (G350: `dtb.amberelec` =
  `rk3326-rg351mp-linux.dtb`, so its output is unchanged). Its copy gets `model =
  "Anbernic RG351MP"` (`os_opts.amberelec.model`, `fdtput`): its `autostart.sh` sets
  `Playback Path` SPK_HP only for known models (no sound with the board's model, tested;
  the fix is untested). Its other model checks only add `/storage/.config/device` (R3xS).
  Its `volume_sense.sh` reads `/dev/input/by-path/platform-rg351-keys-event` (named after
  the gpio-keys node): `os_opts.amberelec.rename_nodes` renames `/odroidgo3-keys` to
  `rg351-keys` (`fdt_rename_node`, stdlib, struct block only; `__symbols__` updated). Volume
  keys did nothing without it (tested); the fix is untested.
- **U-Boot: always dArkOS's** (RG351 Hardkernel 2017.09, `ini`, tested). Never ROCKNIX's
  own (from its `a` image, same `odroidgoa` family, with overlay support): with it on an
  amberelec,darkos,rocknix card all three OSes stayed black, with no logo (tested). Both
  carry vendor trust (BL3X at sector 24576), so that is not the difference; cause unknown.
- **Trust from ROCKNIX (`trust` in a boot rule, `c.trust`)**: ROCKNIX's mainline kernel fails
  from dArkOS's U-Boot (tested, R36S; the G350 too). dArkOS's BL31 is from 2018 (with
  OP-TEE), ROCKNIX's is rkbin v1.37 (2026). With ROCKNIX, `flash` writes sectors 24576-32767
  from the ROCKNIX image after the U-Boot area (checked for `BL3X`), keeping dArkOS's
  loader and U-Boot. Tested: AmberELEC, dArkOS, knulli and ROCKNIX boot on it.
- **ROCKNIX panel (`os_opts.rocknix.panel_dtb`)**: its R36S dtb drives an ST7703; on the
  V21 board that gave grey corrupted squares, then blank (tested). `panel_description`
  ports ROCKNIX's `importpanel.py` (stdlib, `fdt_parse`; same 167 lines as the original for
  the V21 dtb) from the `--panel` stock dtb; `panel_dtb` writes `compatible =
  "rocknix,generic-dsi"` + `panel_description` into a copy (`fdtput`; same tree as
  `fdtoverlay` with its dtbo), which extlinux.conf.dualboot loads. Tested: picture works.
- **ROCKNIX (`a` build)** boots with `rocknix.ini.cmd` (sysboot, as its boot.scr,
  plus `fdt_addr_r`) and `extlinux.conf.dualboot` (`Rocknix.uses_extlinux`), by filesystem
  UUID (`uuids`). No `FDTOVERLAYS`: dArkOS's U-Boot lacks `CONFIG_OF_LIBFDT_OVERLAY`
  (`os_opts.rocknix.overlay` adds the line if a U-Boot ever can). ROCKNIX can build a
  `mipi-panel.dtbo` from a stock dtb (`/usr/libexec/generic-dsi/rocknix_dtbo.py`, needs
  the `fdt` package; only run by its "Generic EE clone" quirk). Its quirks key on the dtb
  model (`Game Console R36S`); `uboot.hwid_adc` is not passed (unused in its userspace).
  On the G350 the `b` build's kernel did not start from dArkOS's U-Boot.
- **knulli (R36S, `knulli-rk3326-r36s-*.img`)**: p5/p6 as on the G350 (`knulli.ini.cmd`,
  `bootm`), with the `--panel` dtb (`panels.for`, copied by `install_panel` in
  `Knulli.prepare`), not its own "R35S/R36S fix by lxc" `boot/rk3326-rg351mp-linux.dtb`.
  A 4th OS gets L1 (pin 70, as on the G350; `extra_key_source` fills `@KEY_DTB@` in
  `keys.ini.extra.cmd`). Both tested (knulli: picture, controls, sound).
- **Wi-Fi is not the card's to fix**: the built-in RTL8188EUS (`0bda:8179`) sits on the
  internal USB (dwc2), not in the dtb, so dtb/boot changes can't affect it. It connects in
  dArkOS and AmberELEC (Realtek vendor `8188eu` v5.2.2.3). knulli (staging `r8188eu`,
  4.4.189) and ROCKNIX (`rtl8xxxu`, 7.1.2) list networks but don't connect (tested); both
  images ship no other driver for it. A module from another OS's kernel won't load.
- dArkOS R36's initramfs honours `root=` (`scripts/local` `dev_id="$1"`), so
  `root=PARTUUID` as on the G350.

## Constraints that are easy to break (R36S with andr36oid)

Nothing here is tested on a device, nor is any R36S OS on GPT. Facts are from andr36oid's
sources (`android_device_gameconsole_common`/`_r36s`) and its 2026-12-24 image.

- **`variants` (device JSON)**: fields replaced when that OS is selected (`Choices`); `android`
  sets `table` gpt and `layout` r36s-gpt. Cards without it must keep the same `--plan` output.
- **`layout_r36s_gpt`: fixed numbers, physical order differs, holes allowed** (`Layout.gpt(num=)`,
  sfdisk `pN : start=`). p2 must stay unused: `andr36oid-firstresize.sh` repartitions the card,
  and exits at once without a p2 on the disk of `by-name/system`. p3 AmberELEC roms, p4/p5
  knulli, p7 Android's games (fstab `voldmanaged=sdcard1:7`, `andr36oid-easyroms.sh`).
- **GPT names Android looks up** (`BOOT system vendor metadata misc cache userdata EASYROMS uboot
  trust idbloader AUTOAPK LINUX`) must not be used by another OS's partition; labels are
  separate: dArkOS mounts `LABEL=ROOTFS/BOOT/EASYROMS`, so Android's are `ANDBOOT`/`ANDROMS`.
  No `uboot`/`trust`/`idbloader` partitions, so its tools find no bootloader to write.
- Checked without a device: all 47 R36S plans with `android` (every combination and default, 128GB
  sparse file) against `sfdisk` and `sgdisk -v`; and `andr36oid-firstresize.sh` from its source
  run in a mock device tree: without a p2 it exits 0 and runs no command (with one, it refuses
  the layout). Repeat both when the layout or the andr36oid image changes.
- userdata is only blanked (first MiB); Android formats it (fstab `formattable`).
- `android.ini.cmd` follows its `boot.ini-android` without recovery, tweaks and eMMC. dArkOS's
  U-Boot is 2017.09 as andr36oid's older one; whether it has `unzip` and reads GPT is not
  checked, hence the unpacked `Image` as a fallback. Keep 0x08400000 (OP-TEE) free.
- **Apps ZIP (`os_opts.android.apps`)**: optional, matched to the image by release name
  (`android_apps_zip`), checked in `preflight`, top-level `.apk` files copied to `AND_APPS_DIR` on
  ANDROMS for installing by hand. Its own installer (`gcsetup`, `SetupAppsActivity`) reads
  `/mnt/andr36oid-apps`, which `andr36oid-firstresize.sh` mounts from p13 `AUTOAPK`; without a p2 it
  exits before that. Don't add an `AUTOAPK` partition without solving the mount. Checked with the
  real ZIP (29 files), not on a device.
- `os_opts.android.profiles`: `--panel` folder -> its profile, by equal `panel-init-sequence`.
- p1 is `BOOTSEL` even with AmberELEC (`c.amb_p1`): AMB_BOOT is p14.

## Constraints that are easy to break (R36S with Arch R)

Not tested on a device. Facts are from its sources (`projects/ArchR`) and the 3.3.1
(2026-12-19) `original` image, whose initramfs `init` was compared with the source.

- **Its initramfs mounts the roms only when STORAGE is p3 and they are p4.** The hook
  `/mount-storage.sh` on its FAT (`src/boot/archr.mount-storage.sh`, sourced by `init`
  `mount_storage`, after the root is mounted) mounts STORAGE, redefines `mount_roms` with the
  card's number and `update_bootloader` as a no-op, and on every start stubs
  `archr-roms-migrate` (`resizepart 3`, new p4: would hit AmberELEC's roms) and `update.sh`
  (writes U-Boot at 32K). Recheck `init` for the hook on a new release.
- `.please_resize_me` must go (`grow_storage`): its fs-resize repartitions the card.
- Boots by label, not UUID (its FAT UUID is the build date): STORAGE is relabelled
  `ARCHR_STORAGE`; `ARCHR_ROMS` is the label its tools expect.
- Updates are pacman; `archr-flash-sync` writes only `KERNEL` and `dtbs/<known names>` on the FAT,
  so the `-panel.dtb` copy stays as it was. Its old image updater needs `/flash/SYSTEM` (absent).
- Panel: `panel_dtb` as for ROCKNIX. Its `archr_dtbo.py` also turns the joystick into a 4-channel
  one when the stock dtb's compatible lacks `odroidgo3`; dArkOSRE's `dtb/r36s/` dtbs all have the
  amux joystick, like its R36S dtb, so don't copy that part.
- Backup marker is ROCKNIX's too: `prev_label="ARCHR_ROOT"` wins (`settings_on_card`), so STORAGE
  must be numbered right after the root.
- Checked: 111 plans (every combination and default) against `sfdisk`; `fix_fs`/`prepare` on the
  image's partitions; the hook's stubs in `dash` (its mounts were not run).

## Constraints that are easy to break (G350 with Arch R)

Partly tested (see the tries below). Checked on the 3.3.1 (2026-12-19) `clone` image:

- **`clone` image only**: the R36S's `original` one has `extlinux.conf.g350` but no
  `rk3326-batlexp-g350.dtb`. `KERNEL` (initramfs built in) is the same file in both, so the R36S
  section's facts about `mount-storage.sh`, labels and `.please_resize_me` hold here too.
- **Boot rule**: `rocknix` and `archr` both give `scr-g350` with ROCKNIX's U-Boot, so its `b` image is
  needed even without `rocknix`. dArkOS boots from it on an `archr,darkos` card and so does
  Arch R (tested, 1 Nov 2026 build). Never confirmed to boot: Arch R's own U-Boot (see the tries below).
- **Arch R must never be on Vol-** (`OS.no_volminus`, both devices): its `init` runs `recovery_mode` (Vol-
  held, evtest key 114) before it mounts anything, so no file on the card can stop it ("Exporting
  storage as USB MSC", Vol+ reboots; tested). `Choices` swaps it with the next OS in `key_os`, or
  drops Vol- when it is the only one with a key; use `c.key_pairs`, not `zip(d.keys, c.key_os)`. A
  10 s wait for Vol-'s release in `boot.scr` did not help on the device (why is not known).
- `archr.scr-g350.cmd` is as its own `boot.scr`. Its dtb has the panel in it: no `panel_dtb`, so no
  `fdtput`; `uboot.hwid_adc` is not passed (only its `update.sh`, stubbed, reads it).
- **G350 tries (2026-12-27/28)**: `archr,darkos,rocknix` on a 233GB card (SD name `USD00`, manfid 0xad): Arch R
  (no key) and ROCKNIX (Vol+, 20261001 `b` image) start, dArkOS (Vol-) stays blank; dArkOS works on a
  128GB card (also with `archr,darkos`). On the 233GB card: `Image`/`uInitrd`/dtb equal to the
  image's, root never written (empty `wtmp`, no journal), and with `console=tty0 ignore_loglevel` its 4.4
  kernel loops on `mmc_host mmc1: Bus speed` 400/300/200/100kHz (card identification) past 131 s.
  Removing `sd-uhs-sdr50`/`sd-uhs-sdr104` from its dtb: no change. Not known: whether `mmc1` is
  the boot slot (the dtb has no mmc aliases) and why it fails. So a blank dArkOS there is not a
  layout or boot script bug: try another card first. The earlier no-boot tries on a 233GB card say
  nothing about Arch R's U-Boot. Pressing Vol- too late starts Arch R into USB recovery. Still to
  test: Arch R on Vol+, controls, sound, Wi-Fi, and `/storage/roms` on `ARCHR_ROMS`.
- Checked: 381 plans (every 2-6 of the 8 `--os` names with `archr`, each default, 128GB) against
  `sfdisk`; `fix_fs` on the image's STORAGE; `prepare` with folders instead of mounts.

## Constraints that are easy to break (G350 with andr36oid)

**Tested on a G350 (2026-12-29): an `android,darkos` card works** (as reported; controls, sound and Wi-Fi not checked
one by one), so dArkOS's U-Boot reads boot.ini from a GPT card and starts Android. Everything else is untested. The R36S
andr36oid section holds here too (same image, layout and `android.ini.cmd`):

- `variants.android` in `g350.json`: GPT, `r36s-gpt`, its own `boot` rules and **`oses`**: the only OSes it may be
  combined with (`Choices` refuses others): `layout_r36s_gpt` has no ArkOS, MustardOS or knulli2 (they would be
  silently missing).
- **`ini` mode also with ROCKNIX and Arch R** (`rocknix.ini.cmd`, `archr.ini.cmd`): dArkOS's U-Boot with another BL31
  (`trust`). Arch R's clone image has the 2026 one of ROCKNIX's `a` image (same bytes in sectors 24576-32767), with which
  ROCKNIX starts on the R36S; ROCKNIX's 20261101 `b` image has a 2023 one, used only without Arch R (untested).
  Tested on a G350 (2026-12-29, `android,archr,rocknix`, 57GB card, Arch R's BL31): Android and ROCKNIX start.
- `os_opts.android.profile` = `Devices/G350` (`c.android_profile`; the R36S has `profiles` per `--panel`). Its
  `boot.ini-android` equals the root (R36S) one but for a space (2026-12-24 image): recheck on a new release.
- Its dtb lacks the Fn button's pin in `btn-pins` (`3 0x15 0 0xab`, clone_issue_tracker#31: a user's fix); not patched.
- **Arch R fails there: blank screen, stays on** (it starts from ROCKNIX's U-Boot). Cause unknown. Ruled out by reading:
  GPT support in its kernel, load addresses and sizes, FAT type, dtb psci/idle nodes. That card had no
  `rg351mp-uboot.dtb` on p1 (next point); whether that matters to its 6.12 kernel is not known.
- **Never put `rg351mp-uboot.dtb` on a G350's p1 (BOOTSEL)**: added there under the names `rg351mp`/`rg351p`/`rg351v-uboot.dtb`,
  nothing on the card started any more (tested 2026-12-29; removing them fixed it); without them Android and ROCKNIX start, but with no logo or
  key picture. dArkOS's U-Boot runs `fatload mmc 1:1 ${fdt_addr_r} ${dtb_uboot}` (name by ADC ID, `hwrev`; unknown:
  `rg351p`) and uses it as its own device tree. Its source stops the boot when no dtb is found, so why the card boots
  without one is not known.

## R36S device tests still to do (andr36oid, Arch R)

Neither has run on an R36S. The test board is an R36S-V21 2024-12-18 2537, `--panel
"R36S-V21 2024-12-18 2550"`. Images: Arch R's `original` one from its
[v3.3.1](https://github.com/archr-linux/Arch-R/releases/tag/v3.3.1) (not `-clone`), andr36oid's
image and its `-apps.zip` (left zipped) from [its releases](https://github.com/andr36oid/releases/releases).

1. `--plan`: `Images:` must show full names, not `*`; with `android`, `Apps:` must name the ZIP.
2. `--os archr,darkos` (MBR, as the cards tested on this board): picture, controls, sound, Wi-Fi, and
   `/storage/roms` must be the `ARCHR_ROMS` partition.
3. `--os android,darkos` (GPT, the bigger unknown): both boot; then install `RetroArch.apk` from
   `andr36oid-apps` in Android's file manager.
4. On each card, `sudo sfdisk -d` right after building and after each OS's first boot must be
   identical. If not, stop using the card and find out which OS changed it before building another.
5. Then larger cards, the R1 and L2 keys, and AmberELEC's sound and volume keys (V0.6.9, V0.6.10).

If something fails (leads to check, not findings):

- **Android card: nothing on screen, dArkOS doesn't start either**: dArkOS's U-Boot may not read
  `boot.ini` from a GPT card.
- **Only Android fails**: that U-Boot may lack `unzip` (`android.ini.cmd` falls back to the unpacked
  `Image`); then the panel's andr36oid profile (`Android:` in `--plan`), marked experimental
  for V21 boards.
- **Arch R doesn't start**: without ROCKNIX on the card the BL31 (`Trust:`) is Arch R's own, untested;
  with ROCKNIX it is ROCKNIX's, tested on this board. Adding `rocknix` separates the two.
- **Arch R boots without games**: `mount-storage.sh` on its FAT (`src/boot/archr.mount-storage.sh`).
- **Arch R opens USB recovery**: its `init` sees Vol- held, although Arch R is never on that key.

After a device test, update the status in `README.md`, `CHANGELOG.md`, `wiki/R36S.md`, this file and
`untested` in `src/devices/r36s.json` (the `android` variant has its own list).

## Constraints that are easy to break (RGB30)

Tested on an RGB30 with all three OSes (with dArkOS root on p9 and a patched initramfs;
the GPT layout below then replaced that).

- **GPT, not MBR** (`layout_rgb30`, `Layout.gpt`). `c.partuuid(n)` gives fixed GUIDs
  `5a3c9e71-0000-4000-8000-0000000000NN`. Partitions end before the backup GPT (`end`
  in `make_layout`).
- **dArkOS must be p3/p4/p5** (BOOT, ROOTFS, EASYROMS): its initramfs hard-codes
  `/dev/mmcblk1p4` and ignores `root=`; its fstab.exfat is copied unchanged.
  `uInitrd` is a plain gzip initramfs: `booti` needs `addr:${filesize}`.
  Its bootargs use `loglevel=0`, not its `extlinux.conf`'s `loglevel=5`: kernel
  warnings on tty1 showed instead of its splash. dArkOS has no graphical splash: its
  Rockchip U-Boot draws `logo.bmp` and hands it to the vendor DRM, then
  `welcome-message.service` (`boot_text.sh`) prints "Welcome to dArkOS" on tty1.
  knulli's U-Boot draws no logo (not fixable here), so the screen stays blank until
  that text. Its `firstboot.sh` only runs `expandtoexfat.sh` (nothing for
  console or splash).
- **knulli must be p1/p2**: `knulli-part` takes the share as boot partition + 1 and
  only parses one digit. Its `autoresize` in `knulli-boot.conf` is set to false.
- **U-Boot always comes from the knulli image** (mainline 2024.07, Rockchip BL31),
  even when knulli is not installed. It runs `bootflow scan` and boots `boot.scr` from
  `BOOTSEL` (`c.n("BOOTSEL")`), the only partition with `LegacyBIOSBootable`; never put
  `extlinux.conf` on it.
- **Keys:** that U-Boot has no `gpio` or `setexpr`. `boot.scr` (`boot/keys.scr-rgb30.cmd`) sets the
  pull-ups with `mw.l` (SYS_GRF `0xfdc600a0`/`0xfdc600a4`), copies GPIO3 EXT_PORT
  (`0xfe760070`) to RAM with `cp.l` and compares bytes with `itest.b` (Vol+ = byte 0 <
  0x80, Vol- = byte 1 == 0xfe/0x7e). Keys: `all_os` order arkos, darkos, knulli, rocknix.
  A 4th OS gets L1 (GPIO3_B1, byte 1 == 0xfd/0x7d; `keys.scr-rgb30.extra.cmd`, untested).
- **ArkOS (RGB30)**: its initramfs hard-codes `/dev/mmcblk1p4` like dArkOS's. dArkOS
  keeps p3/p4/p5; ArkOS's `uInitrd` is patched instead (`ArkOS.patch_initrd`: the
  `local dev_id=` line in `scripts/local` back to `"$1"`, same length, regzipped), so it
  goes after the other OSes (or fills p2 with dArkOS only).
- **U-Boot `dev:part` numbers are hex**: the `boot["scr-rgb30"]` commands use `@BOOTX@`.
  `${devtype} ${devnum}` are set by U-Boot's script bootmeth.
- **ROCKNIX needs `system.gamesdevice`** in `/storage/.config/system/configs/system.cfg`.
  Otherwise its `automount` mounts another OS's partition as its games card. The whole
  `/usr/config` is seeded first, because `chksysconfig` rsyncs it over `system.cfg`
  while `retroarch.cfg` is missing. Its STORAGE resize flag is removed (`grow_storage`).
- Partition roles: `KNU_BOOT KNU_SHARE RNX_BOOT RNX_STOR RNX_ROMS BOOTSEL` plus the
  shared `DRK_*` and `ARK_*`.

## Constraints that are easy to break (CubeXX)

- **Vendor U-Boot (`env-h700`), from the knulli image** (sectors 512–73727: boot0 at 512,
  the boot package at 32800). After DRAM training the firmware writes boot0 to sector 16,
  which destroyed a standard GPT's entry array (sectors 2–33; nothing booted), so the GPT
  has 16 entries (`gpt_entries`, sfdisk `table-length: 16`, sectors 2–5; at most 56 end
  before sector 16; MustardOS's image has 8). The boot ROM tries sector 16 before 512, so
  `flash` zeroes from the end of the table (`table_end`) to U-Boot: a stale ROCKNIX SPL
  there gave a black screen (tested). Tested with either default: the GPT survives, the
  env is read, both OSes boot (`boot_knulli`, `boot`). It finds partitions
  by **GPT name** and replaces `bootcmd` with `run setargs_mmc boot_normal` itself, so the
  multi-boot is a new `boot_normal` (+ `mb_keys`, `mb_<os>`) in the shared `env`
  partition: the uboot_os image's env (`env_src`, `env_size` = 0x20000, CRC32, no
  redundant copy) with the generated variables added (`env_set_vars`). No boot script,
  no `multiboot-next` (`c.scr` is false). Templates are `src/boot/<os>.env-h700.cmd`,
  joined into one line with `; ` (`env_line`).
- **Simple command parser, no hush** (tested: `if`/`then`/`fi` are unknown commands and
  skipped; a failing command doesn't stop the `;` list). No conditionals: `mb_keys` leaves
  `mb_up`/`mb_dn` (1 = released) and `boot_normal` runs `mb_sel${mb_up}${mb_dn}`, then
  the default OS as a fallback. Keys: PE1 = Vol+, PE2 = Vol-, active low; `keys.env-h700.cmd`
  sets PE_CFG0/PE_PULL0 with `setexpr` arithmetic (`/ * + %` only). Tested: no key and Vol- both pick the right OS.
- **`fatload`/`fatwrite mmc 0:N` don't work** (tested: no file written); `sunxi_flash
  read <addr> <partname>` does. Data U-Boot must read goes in a raw, named partition.
- **Partitions the ramdisks hard-code**: knulli `/dev/mmcblk0p3` (KNULLI) with SHARE =
  p4; MustardOS `/dev/mmcblk0p5` (ROOTFS). MustardOS ROMS last. `layout_cubexx` checks this;
  without knulli, ROCKNIX's FAT/STORAGE fill p3/p4, so MustardOS ROOTFS stays p5. U-Boot
  and env always come from the knulli image.
- **Android boot images** (`KNU_ABOOT`, `MUS_ABOOT`, the extra entries in each OS's
  `copied`): the default OS's is named `boot`, the other `boot_<os>` (`aboot_name`).
  The default OS's FAT partition is named `boot-resource` (U-Boot's `bootlogo.bmp`); with
  ROCKNIX as default, knulli's (else MustardOS's), as ROCKNIX's FAT has no bootlogo.
- **knulli and MustardOS use knulli's U-Boot dtb.** `bootm` always passes U-Boot's control
  dtb (`fdt addr` to another dtb is ignored, tested; `fdt addr -c` would skip the startup
  fixups). MustardOS's `muinput` needs the input device name `muOS-Input-Source`, so its
  branch renames `/soc@03000000/gpio_keys` with `fdt set` (no `fdt addr`, no resize;
  tested: controls work). Fallback if that ever fails: `MUOS_INPUT_SOURCE_NAME` on
  muinput's line in MustardOS's `module.sh`.
- **ROCKNIX (tested on Vol+ of a 3-OS card, default knulli: interface, controls, sound,
  Wi-Fi, reboot, power-off; untested: suspend, default/Vol- ROCKNIX, 2-OS cards)**: its mainline U-Boot can't start Android boot images,
  so the vendor U-Boot starts its mainline kernel (`os_opts.rocknix`, `Rocknix.write_vendor_boot`):
  - `KERNEL` (arm64 Image, text_offset 0, initramfs built in) goes in an Android v0 image
    built by `android_boot_image` (same bytes as mkbootimg; kernel_addr 0x40200000,
    2 MB-aligned; no ramdisk; empty cmdline: the vendor bootm appends the header cmdline
    to `bootargs`, which the branch sets). The vendor bootm takes at most 32 MB of kernel
    (`max_kernel`, CONFIG_SYS_BOOTM_LEN); the 20261101 KERNEL is 32135176 bytes.
  - Its CubeXX dtb goes raw in `dtb_rocknix` (`RNX_DTB`, 1M, read whole to 0x43000000,
    below the 0x44000000 bootm copies the dtb to), fixed by `fix_dtb` (fdtput): `/memory`
    added, the vendor BL31 (0x48000000, 16M, knulli package 'monitor') reserved no-map, and
    vdd-dram's min/max removed and the regulator renamed (vendor boot0 set the DRAM voltage;
    ROCKNIX's update.sh writes its own U-Boot at sector 16 when it finds vdd-dram at
    1.1/1.2 V). The DDR3 overlay is not applied.
  - `mb_rocknix` reads both, sets bootargs (boot by LABEL: no clash with KNULLI, SHARE,
    BOOT, ROOTFS), then `fdt addr` + `fdt addr -c` to ROCKNIX's dtb (bootm writes initrd
    props to working_fdt, then passes gd->fdt_blob, copied gd->fdt_size bytes), `bootm`,
    and if that returns, both back to `${fdtcontroladdr}` for the fallback OS. Tested: the
    kernel boots (LED heartbeat via fdt set on led-1) and `fdt addr -c` + bootm works.
  - **`fdt resize 1000`** after `fdt addr 43000000`: without free space in the dtb, bootm's
    fixups fail and this U-Boot stops ("FDT creation failed! hanging...", tested twice:
    the kernel never ran).
  - **Display engine reset** (`mw.l 0300160c 1`, CCU DE_BGR_REG reset low, before bootm):
    the vendor U-Boot leaves DE33 running its logo setup, which overrides the mainline
    driver (DRM reported the panel active, backlight on, Sway running, screen still showed
    the logo; tested). With the reset ROCKNIX's interface appears. Released again
    (`10001`) if bootm returns.
  - `updates.enabled=0` (updates replace KERNEL/SYSTEM but not the boot image, and
    update.sh writes ROCKNIX's U-Boot). `install_next` only with `c.scr`. ROCKNIX's
    initramfs enters USB recovery if Vol- is still held.

- **BaseOS (`BaseOS`, 1.5.4; tested on a CubeXX without a frontend, on a
  knulli + MustardOS + BaseOS card; not yet: frontends (so controls, sound, Wi-Fi), other
  combinations)**. Made to own the card:
  - `baseos-boot-migrate` writes its boot loader to sector 16, the boot package and p4
    (SHARE here); `native-health` writes sector 16; `baseos-update`/`gptslot` flip GPT entry 5;
    `expand-storage`/`gptgrow` grow and format p7. All in `REMOVED` (callers test `-x`/`-e`).
    Never put them back on a shared card.
  - `patch_root` rewrites `mmcblk0p5/p6/p7` in its scripts to `BAS_ROOT/BAS_DATA/BAS_ROMS`
    (in one pass, as old and new numbers overlap) and dies on any other `mmcblk0` use
    or one in a binary; `verify` scans again. No ramdisk, so `root=` picks the root.
  - Its kernel is gzip (only BaseOS's U-Boot gunzips): `boot_image` unpacks it (SHA-256
    equals `BOOT_KERNEL_SHA256` in its manifest) into an uncompressed, ramdisk-less image.
  - knulli's control dtb, differing from BaseOS's in: `gpio_keys` label (`fdt set ...
    ANBERNIC-keys`), LCD timing, OPPs, USB `late` status, model.
  - Its p2 FAT claims 128M on a 32M partition: never mount it (`BAS_RES`, only there when
    it is `boot-resource`). BASEOS stays FAT32 (its scripts mount vfat first).
  - 4 OSes would need a third key and more than 16 GPT entries.

## One-shot next boot (`multiboot-next`)

- Only in the `boot.scr` modes (`scr-g350`, `scr-rgb30`); `ini` mode is unchanged until
  the Hardkernel U-Boot is shown to have `fatwrite` and `env import`.
- `src/multiboot-next` is a POSIX sh template (`@OSES@ @PARTUUID@ @PARTNUM@ @DISKID_AT@
  @DISKID_HEX@ @DEVICE@`), filled by `next_helper` and installed by `install_next` at
  `next_path(os)` (`NEXT_PATHS`). It writes `next=<os>` to `nextboot.txt` on `BOOTSEL`.
- `boot.cmd` (`next_block`): after the keys are read, it loads the file with
  `env import -t ... next`, clears it with `fatwrite` (6 bytes `next=\n`, only when it held a
  request), and the branches (`boot_branches`) test `${next}` after the key branches, so a
  held key wins.
- Not yet tested on a device.

## Settings backup (`--backup`, `--restore`)

- Each OS class's `settings` (`Settings`: role, fstype, marker, paths with globs,
  fnmatch `exclude`) lists its system and Wi-Fi settings, chosen from each image's own
  backup scripts and first-boot code. `--backup DIR` finds the partitions **by fstype +
  marker, not by number** (`settings_on_card`; markers must stay unique per fstype),
  mounts them read-only (`RO_OPTIONS`: ext4 `noload`) and writes `DIR/<os>.tar.gz` with
  entries `<role>/<path>` (0600/0700, chowned to `SUDO_UID`).
- `--restore DIR` runs in `flash` after every `prepare` (ROCKNIX's `/usr/config` seeding
  would overwrite a restored system.cfg), then `after_restore` re-applies card-specific
  values: ROCKNIX `fix_system_cfg`; knulli copies its wifi/boot keys into
  `knulli-boot.conf` (S08connman reads that before /userdata is mounted); MustardOS
  writes `wifi.conf` on ROMS from `config/network` (its first boot imports it, then
  formats ROMS). Never back up what the script writes or what marks first boot: fstab,
  boot.ini, MustardOS `config/boot` (`factory_reset=1`) and `device/config`, `.configured`,
  machine ids, version stamps.
- `restore` checks entries itself (role prefix, no `..`, nothing through a symlink in the
  archive or on the card) and extracts with `filter="fully_trusted"`: the safe filters
  refuse absolute symlinks such as dArkOS's `/etc/localtime`. Owners are kept
  (`numeric_owner`; the archive is from the same OS, ArkOS `ark` is 1002, dArkOS 1000).
- Not yet run on a card.

## Second copy of an OS (`copies`, `knulli2`)

- `copies` in the device JSON (G350, RGB30): `{"knulli2": "knulli"}`. `load_device` gives the
  copy the original's `src`, `dtb` and `os_opts` and the next newest image matching the
  original's pattern (the same image if there is only one; an `images` entry pins one).
  `Choices` requires the original. A bad copy image must not stop builds without the copy.
- `Knulli2` subclasses `Knulli` (roles `KNU2_*`, labels `KNULLI2`/`SHARE2`, own exFAT share,
  `boot_key` = knulli's `.cmd` files with `@LABEL@`). The ramdisk finds /boot by `label=`;
  everything later uses the mounted /boot (checked in both 20260510 images). The FAT is
  relabelled in `fix_fs`; its UUID stays the same as knulli's.
- One-digit rule as for knulli: p7/p8 on the G350; on the RGB30 right after BOOTSEL (p4/p5,
  p7/p8 with dArkOS). Not on the CubeXX: its ramdisk hard-codes p3.
- Backup tells the copies apart by the label of the partition before SHARE
  (`Settings.prev_label`). Untested on a device.

## PortMaster (`--pmamber`)

- `Choices` requires `amberelec`. `download_portmaster` runs at the end of `preflight`
  (before erasing; `--plan` uses no network): `releases/latest` from the GitHub API, the
  `PortMaster.zip` asset checked against its `digest`, then `check_portmaster` (only plain
  files under `PortMaster/`). `AmberELEC.prepare` unpacks it to `ports/` on `AMB_ROMS` and
  moves `PortMaster.sh` up, as PortMaster's installer does there (checked in its
  2026.11.17 `installer.sh`; AmberELEC's `/roms` is `/storage/roms`, `/portmaster` points
  to `/roms/ports/PortMaster`; its `autostart.sh` copies its own ports to `homebrew`).
- Not tested on a device.

## PortMaster autoinstall (`multiboot-autoinstall`)

- `src/multiboot-autoinstall` is a static POSIX sh script (not a template; runs under bash and
  busybox sh, `shellcheck -s sh` clean). Every card gets it plus `autoinstall.json`
  (`autoinstall_json`) beside it on each OS (`AUTOINSTALL_HOME`, `install_autoinstall`, run in
  `flash` after `--restore`), and `src/autoinstall.json.generated` (gitignored) for PC use.
  All boot modes and devices.
- Each OS class's `portmaster` lists `(role, fstype, label, folder)` candidates, tried in
  order; the first existing folder gets the zip in `autoinstall/` (PortMaster's launcher reads
  `$controlfolder/autoinstall`). Paths are from PortMaster-GUI's `installer.sh`,
  `harbourmaster/config.py` and `utils/pm_launch.txt`. ROCKNIX's and BaseOS's are unverified
  on a card. An empty label is not checked (MustardOS formats ROMS on first boot).
- `-p PORT/DIR` uses the `ports` candidates (each OS class's `ports`, the ports folder:
  harbourmaster's `ports_dir`): copies only where `PORT` exists, creates `DIR`, overwrites
  files (via `.part`) and merges folders (`cp -R src/.`). JSON format 2: every target has
  `kind` (`portmaster`/`ports`) as its first key; the script accepts format 2 only.
- The script parses the JSON with `sed`: keep one target per line, the key order and no
  quotes/commas in values (`autoinstall_json` checks folder names). It finds the card by
  disk ID (MBR offset 440, GPT 568), checks each partition's blkid TYPE/LABEL, uses an
  existing mount (the running OS's; remounted rw, then ro again), skips folders reached
  through a symlink and copies via a `.part` name.
- Tested in a container on a sparse G350 image (loop devices, exFAT via FUSE, ext4, btrfs)
  and the flash-side install with `install_autoinstall`; `-p` on a sparse RGB30 image. Not
  tested on a device.

## BaseOS frontends (`--frontend`)

- `FRONTENDS` (nextui, spruceos, slot); `Choices` requires `baseos`. `download_frontend` runs last
  in `preflight` (`--plan` uses no network): the repo's `releases/latest`, the asset
  matching the regex, kept in `IMGDIR` and reused when its SHA-256 equals GitHub's `digest`.
  `frontend_files` checks every entry (no links, `..`, FAT-illegal names; the marker file
  BaseOS looks for). zip by Python, 7z by `7z`/`7zz`/`7za`, onto BASEOS in `BaseOS.prepare`.
- BASEOS is mounted `quiet,utf8`: 7z sets modes (FAT has none), and names are not all ASCII.
- Slot's `System/bootlogo.bmp` is skipped: its launcher installs it on the partition named
  `boot-resource` (the default OS's). NextUI's and spruceOS's boot logo apps use p2.
- `min_size` is checked in `make_layout` (spruceOS unpacks to 3.3G and more on first boot).
- Real releases tested (NextUI 6.15.0, spruceOS 4.6.0, Slot 1.16.0): download, checks,
  unpacking, fit on FAT32. Not tested on a device.

## Boot scripts

- The shared p1 boot.ini / boot.cmd is generated (`boot_config`: `boot_ini_g350`,
  `boot_cmd_g350`, `boot_cmd_rgb30`, with `boot_branches` filling in each OS's
  `boot[c.bootmode]`). Nothing is stored in the repo; each run writes a copy to
  `src/boot.ini.generated` or `src/boot.cmd.generated` (gitignored).
- `src/boot.ini.darkos`, `src/boot.ini.arkos` and `src/boot.ini.mustardos` are templates with `@BOOT@`, `@BOOTX@` (hex), `@ROOT@`
  and `@ROOT2@` (hex, two digits), filled in by `render`. They go on each OS's own
  BOOT partition; U-Boot never reads them.
- If you change boot commands, change them in `src/boot/<os>.<bootmode>.cmd` (every boot
  mode it has) **and** in the matching template.
- Hardware debugging without a serial console: in a test boot.scr, `env export -t <addr>
  <vars>` then `fatwrite ${devtype} ${devnum}:1 <addr> log.txt ${filesize}` writes
  variables to p1 (works on the mainline U-Boots; `env export` failed on the Hardkernel
  one). Use addresses inside RAM (both devices have 1GB).

## Key picture (`logo.bmp`, `--wait`)

- `ini` mode only (dArkOS's U-Boot loads `logo.bmp` from p1): `install_key_logo` copies the dArkOS one to
  `logo-original.bmp` and writes `key_logo` (stdlib, 24-bit bottom-up BMP) in the same size
  (G350 640x480, R36S 640x479), from `c.key_pairs`. Too small a logo (under 480x320) or no BMP: the
  dArkOS logo stays; it must not die there, as the card is already erased.
- `src/keys-font.pgm`: ASCII 32-126, one 16x32 grey cell under the other, all on one baseline
  (ImageMagick, Liberation Mono Bold 26, baseline at y 24).
- `--wait N` puts `sleep N` in `boot.ini` before the key reading; `Choices` refuses it in other modes.
- ROCKNIX's U-Boot (`scr-g350`) has `lcdputs` and a `boot.bmp` string; whether they work on the G350's
  screen is not known. The CubeXX uses `bootlogo.bmp` (format not checked).
- Not shown on a G350 card with BOOTSEL (V0.6.17, tested; see the andr36oid section). Not tested on a device: the picture on an R36S, its
  timing against the key reading, and `--wait`.

## Image-specific values

Image file names (`images`) may contain `*`: `resolve_image` uses the newest matching
file in `img/` (by mtime); a plain name pins one file. `--plan` prints the chosen files
(`Images:`). The source partitions (`src`, `["pN", start, size, note]`) name partition N
of the image; `load_src` reads start/size from the image's MBR/GPT (`image_partitions`)
when the image exists and uses those, printing a `NOTE:` in `--plan` when they differ
from the JSON values (the fallback when the image is missing; for the RGB30 dArkOS image
they are its p3/p4). So a new release usually needs no JSON change. Still tied to a
release: the dtb paths (`dtb`), `env_src` (CubeXX) and `os_opts` values. The filesystem UUIDs
(`uuids`: `AMB_*`, `RNX_*`) used in the boot commands and the verification step are read from
the image too (`load_uuids`, `image_uuid`: FAT32 and ext4 only, role -> `src` entry through the
class's `copied` order), with a `NOTE:`; the JSON values are the fallback (every ROCKNIX release
has new ones). Tested on a G350 (ROCKNIX 20261001). Images
are read from `img/` at the repo root by default (git-ignored except `img/.gitkeep`;
override with `IMGDIR=`).
