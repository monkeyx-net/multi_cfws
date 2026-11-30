# multi_cfws — multi-boot SD cards for the G350 (RK3326), RGB30 (RK3566) and RG CubeXX (H700)

A single script that builds a multi-boot SD card with 2 or 3 of the stock images
for one device (3 at most: no key, Vol- and Vol+):

| Device                                                                                      | OSes you can pick (`--os`)                        | Image that is **always** needed                                                       |
| ------------------------------------------------------------------------------------------- | ------------------------------------------------- | ------------------------------------------------------------------------------------- |
| **G350** (`--device g350`, the default)                                                     | `amberelec arkos darkos knulli mustardos rocknix` | **dArkOS G350**, even without `darkos` in `--os`. With `rocknix`: **ROCKNIX** instead |
| **RGB30** (`--device rgb30`, see [RGB30](#rgb30))                                           | `arkos darkos knulli rocknix`                     | **knulli**, even without `knulli` in `--os`                                           |
| **RG CubeXX** (`--device cubexx`, see [RG CubeXX](#rg-cubexx-h700); ROCKNIX tested on Vol+) | `knulli mustardos rocknix`                        | **knulli**, even without `knulli` in `--os`                                           |

The card's U-Boot is copied from that image. It must be in `img/` even if you don't
install that OS. The script stops before touching the card if it is missing, and
`--plan` prints which image it uses.

G350 images:

- `dArkOS_G350_trixie_11142026.img`
- `AmberELEC-RG351MP.aarch64-prerelease-20261019_1835.img`
- `MustardOS_RK-G350-V_2606.0_ANDROMEDA-db2a3bd0.img`
- `ROCKNIX-RK3326.aarch64-20261101-b.img` (see [ROCKNIX on the G350](#rocknix-on-the-g350))
- `ArkOS_RG351MP_v2.0_12242024.img` (see [ArkOS](#arkos-g350-and-rgb30))
- `knulli-rk3326-g350-scarab-20260510.img` (see [knulli on the G350](#knulli-on-the-g350);
  unpack the `.img.gz` first: `gunzip -k`)

Put the images in `img/` at the repo root (git-ignored; set `IMGDIR` to use
another folder). **Always needed on the G350: the dArkOS G350 image**, even when
dArkOS is not installed. The card's U-Boot (and `logo.bmp`) come from it.

**New image releases:** just put the new `.img` in `img/`. Each device's JSON names
its images with a `*` for the date or version (e.g. `dArkOS_G350_*.img`), and the
script uses the newest matching file (by file date). `--plan` shows which files it
picked (`Images:`). The script reads the partitions to copy from each image's own
partition table, so a new release with different partition sizes still works; `--plan`
shows a `NOTE:` line when they differ from the JSON. Older images can stay in `img/`;
to use one, delete or move the newer one, or write its exact file name in the JSON.
Things a new release could still break (paths inside the image, such as dtb names, and
the filesystem UUIDs AmberELEC and ROCKNIX boot with on the G350) are checked during
the real run, which stops with an error rather than build a card that won't boot.

Hold a key at power-on to pick the OS. With `--os amberelec,darkos,mustardos`
and the default settings:

| Key  | OS        |
| ---- | --------- |
| none | dArkOS    |
| Vol- | AmberELEC |
| Vol+ | MustardOS |

In general, the `--default` OS boots with no key held. The other selected OSes,
in the fixed order AmberELEC, ArkOS, dArkOS, knulli, MustardOS, ROCKNIX, get Vol- and
then Vol+, and on cards with more OSes the next keys:

| Device | OSes per card | Keys after Vol-/Vol+ |
| ------ | ------------- | -------------------- |
| G350   | 2–6           | L1, R1, then L2      |
| RGB30  | 2–4           | L1                   |
| CubeXX | 2–3           | none                 |

So all 6 G350 images fit on one card, and all 4 RGB30 images. The script prints the
mapping before it asks for confirmation. More OSes need a bigger card: each OS's ROM
partition must be at least 2G, and the script says how big the card must be if it is too
small (all 6 on the G350 need about 68G, so a 128G card). **Untested on a device:** the
L1/R1 keys (the volume keys are tested). Their pull-ups are set the same way as the
volume keys' in the boot script.

### Booting another OS once (`multiboot-next`)

On the RGB30, and on the G350 with ROCKNIX, a script running in one OS can pick the
OS for the next boot only, without a key:

```sh
multiboot-next rocknix && reboot      # boots ROCKNIX once, then back to normal
multiboot-next --show                 # pending request (prints nothing if none)
multiboot-next --clear                # cancel it
```

It needs root and does not reboot by itself. The OS names are the `--os` names. The
script installs it on every OS of the card, here (`--plan` prints the list too):

| OS                       | Path                                                                          |
| ------------------------ | ----------------------------------------------------------------------------- |
| ArkOS, dArkOS, MustardOS | `/usr/local/bin/multiboot-next`                                               |
| AmberELEC, ROCKNIX       | `/storage/bin/multiboot-next`                                                 |
| knulli                   | `/userdata/multiboot-next` (exFAT: run it with `sh /userdata/multiboot-next`) |

How it works: it writes `next=<os>` (one line, LF) to `nextboot.txt` on the partition
holding `boot.scr` (p1 on the G350, `BOOTSEL` on the RGB30), which it finds by its fixed
PARTUUID (or by the disk ID when `/dev/disk/by-partuuid` is missing). If that partition is
mounted read-only, as AmberELEC's `/flash` is, it is remounted read-write for the write
and back to read-only. Your own tools can write the file directly instead. At power-on,
`boot.scr` loads the file, overwrites it with `next=` (so the request is used once) and
boots that OS. A held volume key still wins, and an empty, missing or unknown value
gives the normal boot.

Not available yet on the G350 without ROCKNIX: its old U-Boot (`boot.ini`) may lack
`fatwrite`, which clearing the request needs. That still has to be tested on a device.
This feature has not been tested on a device yet either.

## How it works (G350)

The card uses dArkOS's Hardkernel `odroidgoa` U-Boot. It always runs `boot.ini`
from the first partition, so one shared `boot.ini` reads the volume keys
(Vol- = GPIO2_A1 = pin 65, Vol+ = GPIO2_A0 = pin 64, both active low) and picks the OS.
The script generates this `boot.ini` for the chosen OSes and default, and keeps a
copy as `src/boot.ini.generated`.

Layout with AmberELEC, dArkOS and MustardOS:

| #   | Size         | Contents                                                                     |
| --- | ------------ | ---------------------------------------------------------------------------- |
| raw | 16M          | U-Boot (sectors 64–32767, taken from the dArkOS G350 image)                  |
| p1  | 2G           | FAT32 `AMBRELC`: AmberELEC KERNEL/SYSTEM + shared `boot.ini`                 |
| p2  | 8G           | ext4 `STORAGE`: AmberELEC `/storage`                                         |
| p3  | 9G           | exFAT `GAMES`: AmberELEC ROMs (`/storage/roms`)                              |
| p4  |              | extended                                                                     |
| p5  | 9G           | exFAT `EASYROMS`: dArkOS ROMs (`/roms`)                                      |
| p6  | 100M         | FAT `BOOT`: dArkOS `/boot`                                                   |
| p7  | 12G          | btrfs `ROOTFS`: dArkOS root (`root=PARTUUID=5a3c9e71-07`)                    |
| p8  | 512M         | FAT `BOOT`: MustardOS kernel + dtbs (`/mnt/boot`)                            |
| p9  | 8G           | ext4 `ROOTFS`: MustardOS root (`root=PARTUUID=5a3c9e71-09`)                  |
| p10 | rest (~9.2G) | exFAT `ROMS`: MustardOS ROMs (`/mnt/mmc`). **Must stay the last partition.** |

The space left after the system partitions is split equally between the ROM
partitions of the selected OSes. With only two OSes the numbering shifts:

- Without AmberELEC, p1 is a 64M FAT32 `BOOTSEL` partition that only holds
  `boot.ini` and `logo.bmp` (no OS update ever writes to it), and p2 is the extended
  partition. p3/p4 do not exist.
- Logical partitions always start at p5 and are handed out in order: knulli
  (KNULLI, SHARE), dArkOS (EASYROMS, BOOT, ROOTFS), ArkOS (ARKBOOT, root, ARKROMS),
  ROCKNIX (ROCKNIX, STORAGE, GAMES), then MustardOS (BOOT, ROOTFS, ROMS), so MustardOS
  ROMS stays last and knulli is always p5/p6. E.g. with AmberELEC + MustardOS,
  MustardOS uses p5/p6/p7.
- AmberELEC, when selected, always stays on p1/p2/p3.

`--plan` shows the exact layout for a given combination.

Each OS has its own ROMs partition:

- AmberELEC's initramfs (built into `KERNEL`, so it can't be edited) mounts the
  first existing device from `mmcblk1p3 mmcblk1p1 mmcblk1 mmcblk0p3` at
  `/storage/roms`, and **powers off** if it is not exFAT/ext4. So p3 has to be
  AmberELEC's `GAMES`. It is left empty: AmberELEC creates its system folders
  on boot (`tmpfiles.d/amberelec-dirs.conf`).
- dArkOS mounts `LABEL=EASYROMS`, so its ROMs can live in a logical partition.
- MustardOS reads its partition numbers from config files (see below), so it can
  use any logical partitions.

The script also does the first-boot work of the systems ahead of time and disables
the first-boot steps that would otherwise repartition the card:

- AmberELEC: grows STORAGE, deletes `/.please_resize_me`
- dArkOS: formats EASYROMS, extracts `roms.tar` and the themes into it, installs
  `fstab.exfat` as `/etc/fstab`, and disables `firstboot.service` /
  `expandtoexfat.sh`
- MustardOS: see below. Its own first-boot installer still runs (it reformats its ROMS
  partition as `MustardOS`, fills it and reboots), but it no longer touches the partition table.

Filesystem UUIDs are kept, because AmberELEC boots by UUID.

### ROCKNIX on the G350

**Tested on a G350** with dArkOS + AmberELEC + ROCKNIX: all three boot, and the keys
pick the right one.

The `b` build of ROCKNIX for RK3326 has a mainline 7.1 kernel. It crashes (black
flash, then a reboot) when started from dArkOS's Hardkernel U-Boot. So **when ROCKNIX
is selected, the card uses ROCKNIX's own mainline U-Boot (2025.10)** instead, and the
dArkOS image is then only needed if dArkOS is installed. That U-Boot also boots dArkOS
and AmberELEC (tested). MustardOS has not been tested with it; `--plan` warns.

ROCKNIX's U-Boot does not read `boot.ini`. It runs `boot.scr` from p1 (only the script
boot method is enabled, so AmberELEC's `extlinux.conf` on p1 is ignored). The script
generates `boot.cmd`, compiles it with `mkimage`, and keeps a copy as
`src/boot.cmd.generated`. Two things differ from `boot.ini`:

- **Keys.** In this U-Boot `gpio input` returns "success" instead of the pin value, and
  nothing enables the pull-ups of the volume keys, so they always read 0. `boot.scr`
  enables the pull-ups itself (`mw.l 0xff140070 0x000f0005`: PX30 GRF GPIO2A pull
  register, A0/A1 = pull-up) and reads GPIO2's input register (`0xff260050`;
  bit 0 = Vol+, bit 1 = Vol-) with `setexpr`. If both read as pressed, Vol+ wins: a
  press at an angle can pull Vol- low too.
- **ROCKNIX boots like its own `boot.scr`**: `sysboot` with kernel at `0x09000000` and
  `/extlinux/extlinux.conf.dualboot` on the ROCKNIX partition, which the script writes
  (`KERNEL`, `rk3326-batlexp-g350.dtb` from its `extlinux.conf.g350`, no panel overlay).

- AmberELEC's ext4 is also labelled `STORAGE`, so ROCKNIX is passed filesystem
  UUIDs instead of labels: `boot=UUID=0111-5938 disk=UUID=b4434352-…`. Its partitions
  are copied with `dd`, so the UUIDs stay the same.
- As on the RGB30: STORAGE is grown to 8G and `/.please_resize_me` deleted (its
  first boot would `parted resizepart` STORAGE to 100%), `/storage/.config` is
  seeded, and `system.gamesdevice` points at ROCKNIX's own `GAMES` partition so
  that `automount` does not take another OS's partition.
- With dArkOS + ROCKNIX + MustardOS, MustardOS moves to p11–p13. U-Boot reads
  partition numbers as hex, so `boot.scr` says `${devnum}:b` for p11.
- AmberELEC's own `boot.ini` stays on p1 (unused); its updates rewriting it don't matter
  with this U-Boot.
- To go back to the dArkOS U-Boot, write sectors 64–32767 from the dArkOS image; the
  card would then need a `boot.ini` again (re-run the script without ROCKNIX).

### knulli on the G350

**Boots on a G350** (with ArkOS + dArkOS, dArkOS's U-Boot). Not tested with the ROCKNIX
U-Boot.

The G350 knulli image has a vendor 4.4 kernel and boots from a Hardkernel-style
`boot.ini`, like dArkOS: `boot/linux` (a uImage, started with `bootm`), `boot/uInitrd`
and `boot/rk3326-batlexp-linux.dtb`, with `label=KNULLI`. The shared boot script uses
the same files and bootargs, but loads the uImage at `0x03000000` and the initrd at
`0x06000000` instead of `0x02000000`/`0x04000000`: `bootm` copies the kernel to its load
address `0x01080000`, which would overlap the uImage at `0x02000000` (mainline U-Boot
refuses that).

**Known issue, rumble at boot:** the device vibrates from about 3 seconds after
power-on until the knulli logo, when knulli's `S01pwm` switches the rumble motor (PWM0,
pin GPIO0_B7) off. dArkOS's dtb gives that PWM to its joypad driver, which stops the motor
early; knulli's kernel has no rumble support in its joypad driver. Tried on a G350, none
of which helped: `gpio set 15` in `boot.ini`; starting PWM0 at 100% duty with `mw.l`; the
same plus switching the pin to PWM0 (vibration that never stopped); PWM0 disabled in
knulli's dtb (vibration that never stopped).

As on the RGB30, knulli takes the _next_ partition as `/userdata`, single digit only,
so it is always the first logical pair, **p5/p6**. The image's 512M ext4 data partition
is not copied: the script creates an exFAT `SHARE` and sets `autoresize=false` in
`knulli-boot.conf`.

## ArkOS (G350 and RGB30)

**Not tested on a device yet** (`--plan` warns). ArkOS is dArkOS's parent and works the
same way; the script does its first-boot work the same way too (`roms.tar` and the themes
into its ROMs partition, `/etc/fstab`, `firstboot.service` disabled).

- **G350:** the `RG351MP` image (the G350 has no ArkOS image of its own). Vendor 4.4.189
  kernel, booted like its own `boot.ini` but with `root=PARTUUID=…` and **dArkOS's
  `rk3326-g350-linux.dtb`**, which the script copies from the dArkOS image onto ArkOS's
  BOOT (so the dArkOS image is needed with ArkOS). ArkOS's own `rk3326-rg351mp-linux.dtb`
  is for a different panel: on a G350 it gave a white, then yellow screen with a black
  border on the left, and ArkOS did not come up. dArkOS's kernel is built from the same
  4.4.189 tree, and its dtb uses no driver that ArkOS's kernel lacks.
- **RGB30:** its initramfs hard-codes `/dev/mmcblk1p4` as root, like dArkOS's. Since
  dArkOS keeps p3/p4/p5, the script patches ArkOS's `uInitrd` instead (one line in
  `scripts/local`: `local dev_id="/dev/mmcblk1p4"` back to the stock `"$1"`; the
  original is kept as `uInitrd.orig`), so it follows `root=PARTUUID=…` from any partition.
  It also applies the two `retroarch.cfg` fixes from its `firstboot.sh`.
- Its fstab (`/dev/mmcblk0pN` on the G350, `mmcblk1pN` on the RGB30) is rewritten
  to `PARTUUID=` for `/`, `/boot` and `/roms`.
- Its BOOT and ROMs partitions are labelled **`ARKBOOT`** and **`ARKROMS`** (instead of
  `BOOT`/`EASYROMS`), because dArkOS mounts `LABEL=BOOT` and `LABEL=EASYROMS`. Nothing in
  ArkOS uses these labels.
- Its root is grown to 12G (its own first boot grows it to about 11GB).
- ArkOS's optional "Switch to main SD for Roms" tool mounts a hard-coded partition
  (`mmcblk0p3` / `mmcblk1p5`), which is another OS's partition on this card. Don't use it.

### MustardOS changes

Partition numbers below are for the all-three layout (p8/p9/p10); with
AmberELEC + MustardOS only they are p5/p6/p7.

- MustardOS boots without an initrd. The shared `boot.ini` loads `Image` and
  `rk3326-batlexp-linux.dtb` from `mmc 1:8` and passes `root=PARTUUID=5a3c9e71-09`.
  That dtb has the same panel init as dArkOS's `rk3326-g350-linux.dtb`.
  (MustardOS's own boot.ini picks `…-linux.dtb` or `…-linux1.dtb` from `hwrev`.)
- Partition numbers live in `/opt/muos/device/config/storage/{boot,root,rom}/num`
  on the MustardOS root. The script sets them to the MustardOS partition numbers
  (`8`, `9`, `10` with all three; originally `1`, `2`, `3`).
- `/opt/muos/script/system/reset.sh` (first boot and factory reset) runs
  `fdisk … w`, `parted resizepart <rom> 100%` and `parted set` on the whole card.
  The script comments those lines out (`: # …`). MustardOS ROMS is also the last partition,
  so a resize to 100% would do nothing anyway.
- MustardOS BOOT gets `boot.ini.mustardos` (rendered for its partitions) as `boot.ini` for reference (the original is kept
  as `boot.ini.orig`). U-Boot never reads it.
- MustardOS's integrity check (`tegridy.sh`) only writes a report. It will list the
  edited files and the dArkOS U-Boot as "differs"; that is expected.
- A MustardOS factory reset from its menu reformats its ROMS partition only.
- MustardOS's "prepare storage" tool repartitions the device you pick, but it
  refuses the system card (mmcblk0).

## RGB30

RGB30 images (also in `img/`):

- `dArkOS_RGB30_trixie_11092026.img`
- `ArkOS_RGB30_v2.0_02092025.img` (see [ArkOS](#arkos-g350-and-rgb30))
- `knulli-rk3568-powkiddy-rgb30-scarab-20260510.img`
- `ROCKNIX-RK3566.aarch64-20261101-Generic.img`

**Always needed on the RGB30: the knulli image**, even when knulli is not installed.
The card's U-Boot comes from it.

**Tested on an RGB30** with dArkOS + knulli + ROCKNIX: all three boot and the keys pick
the right one. The GPT layout below is the final design; the hardware test used the
same boot commands with dArkOS's root on p9 and a patched initramfs (see dArkOS below),
so check the first dArkOS boot on a freshly built card.

With `--device rgb30 --os darkos,knulli,rocknix` and the default settings:

| Key  | OS      |
| ---- | ------- |
| none | dArkOS  |
| Vol- | knulli  |
| Vol+ | ROCKNIX |

Keys are handed out as on the G350, in the fixed order ArkOS, dArkOS, knulli, ROCKNIX.

### How it works (RGB30)

The three images use three different U-Boots (dArkOS: Rockchip 2017.09, knulli:
mainline 2024.07 with Rockchip's BL31, ROCKNIX: mainline 2026.01 with upstream
TF-A). The card uses knulli's: it runs a boot script and boots all three kernels
(dArkOS's vendor 5.10, knulli's vendor 4.19, ROCKNIX's mainline).

That U-Boot runs `bootflow scan` and finds `boot.scr` on `BOOTSEL`, the only partition
marked bootable (GPT attribute `LegacyBIOSBootable`). `boot.scr` loads the chosen OS's
kernel, dtb and initrd directly, with the bootargs from that OS's `extlinux.conf`
(except dArkOS's `loglevel=5`, which becomes `loglevel=0` so kernel messages don't
cover its "Welcome to dArkOS" text on tty1; knulli's U-Boot doesn't draw dArkOS's
`logo.bmp`, so the screen stays blank until that text appears). Its source is kept on `BOOTSEL` as `boot.cmd` and in
`src/boot.cmd.generated`.

**Keys.** knulli's U-Boot was built without the `gpio` and `setexpr` commands, and
nothing enables the pull-ups of the volume keys (Vol+ = GPIO3_A7, Vol- = GPIO3_B0,
active low, `bias-pull-up` in the dtb). So `boot.scr`:

1. enables the pull-ups: `mw.l 0xfdc600a0 0xc0004000` (A7) and
   `mw.l 0xfdc600a4 0xffff5555` (B0–B7), RK3568 SYS_GRF GPIO3A_P/GPIO3B_P, `01` = pull-up,
   upper 16 bits = write mask;
2. copies GPIO3's input register (`0xfe760070`) to RAM with `cp.l`;
3. compares bytes with `itest.b`: byte 0 below `0x80` = Vol+ (bit 7), byte 1 `0xfe`
   (or `0x7e`) = Vol- (bit 0; the other B pins are pulled up). Vol+ is checked first.

The card is **GPT** (the G350 card is MBR). Layout with all three OSes:

| #   | Size  | Contents                                               |
| --- | ----- | ------------------------------------------------------ |
| raw | 16M   | U-Boot (sectors 64–32767, taken from the knulli image) |
| p1  | 4G    | FAT `KNULLI`: knulli boot + squashfs                   |
| p2  | 10.7G | exFAT `SHARE`: knulli `/userdata` (ROMs, BIOS, saves)  |
| p3  | 100M  | FAT `dArkOS_Fat`: dArkOS `/boot`                       |
| p4  | 12G   | btrfs `ROOTFS`: dArkOS root                            |
| p5  | 10.7G | exFAT `EASYROMS`: dArkOS ROMs (`/roms`)                |
| p6  | 64M   | FAT32 `BOOTSEL`: `boot.scr` + `boot.cmd` (bootable)    |
| p7  | 2G    | FAT `ROCKNIX`: ROCKNIX KERNEL/SYSTEM                   |
| p8  | 8G    | ext4 `STORAGE`: ROCKNIX `/storage`                     |
| p9  | 10.7G | exFAT `GAMES`: ROCKNIX ROMs (`/storage/roms`)          |

With two OSes: dArkOS + knulli is p1–p6 as above; dArkOS + ROCKNIX is
p1 `BOOTSEL`, p2 ROCKNIX `GAMES`, p3–p5 dArkOS, p6/p7 ROCKNIX; knulli + ROCKNIX is
p1/p2 knulli, p3 `BOOTSEL`, p4–p6 ROCKNIX. ArkOS (`ARKBOOT`, root, `ARKROMS`) comes
after all of these; with dArkOS + ArkOS only, ArkOS's `ARKROMS` fills p2 and its
BOOT/root are p6/p7. `--plan` shows the exact layout.

What each OS needs, and what the script does about it:

- **dArkOS** must be on **p3/p4/p5** as in its own image: its initramfs ignores `root=`
  and always mounts `/dev/mmcblk1p4` (a customised `scripts/local`), and its
  `fstab.exfat` and scripts use p3/p5. Its `uInitrd` is a plain gzip initramfs despite
  the name, so `booti` gets its size. The script does the same first-boot work as on
  the G350 (EASYROMS, `roms.tar`, themes, `fstab.exfat` as `/etc/fstab`, disables
  `firstboot.service`).
- **knulli** finds its boot partition by `label=KNULLI` and takes the _next_
  partition as `/userdata` (`knulli-part`, single digit only), so it gets p1/p2. Its
  first boot would run `parted resizepart <share> 100%` and reformat the share
  (`autoresize=true` in `knulli-boot.conf`). The script sets `autoresize=false`
  (original kept as `knulli-boot.conf.orig`) and creates the exFAT `SHARE` itself,
  which is what the resize would have produced.
- **ROCKNIX** finds its partitions by label (`boot=LABEL=ROCKNIX disk=LABEL=STORAGE`).
  As with AmberELEC, the script grows STORAGE to 8G and deletes `/.please_resize_me`.
  Its games mount (`automount`) uses `system.gamesdevice` if set. Otherwise it
  mounts the first unmounted partition of any disk over 8GB as "external games",
  which on this card would be another OS's partition. The script therefore seeds
  `/storage/.config` from the image's `/usr/config` (what ROCKNIX does on first boot)
  and sets `system.gamesdevice=/dev/disk/by-partuuid/<GUID>` (its `GAMES`).

### RGB30 notes

- **mkimage** (`uboot-tools`) is needed to compile `boot.scr`, and `unsquashfs`
  (`squashfs-tools`) for ROCKNIX.
- PARTUUIDs are fixed GUIDs `5a3c9e71-0000-4000-8000-0000000000NN` (NN = partition
  number in hex).
- To change `boot.scr`, edit `boot.cmd` on `BOOTSEL`, then rebuild with
  `mkimage -A arm64 -O linux -T script -C none -d boot.cmd boot.scr`.
- knulli's own dtb for the RGB30 **v2** panel is `boot/rk3566-rgb30-v2-linux.dtb`.
  Change `dtb.knulli` in `src/devices/rgb30.json` (or the knulli branch of `boot.cmd`)
  on a v2 unit.
- knulli and ROCKNIX updates only touch files on their own boot partitions.
  ROCKNIX's update copies DTBs but does not rewrite U-Boot.

## RG CubeXX (H700)

`--device cubexx` builds a card with 2 or 3 of knulli, MustardOS and ROCKNIX
(ROCKNIX tested on Vol+ of a three-OS card, see [ROCKNIX on the CubeXX](#rocknix-and-the-cubexx)).
Images (in `img/`):

- `knulli-h700-rg-cubexx-scarab-20260511.img` (always needed: the U-Boot comes from it)
- `MustardOS_RGCUBEXX-H_2606.0_ANDROMEDA-db2a3bd0.img`
- `ROCKNIX-H700.aarch64-20261101-DDR3.img` (only its kernel, dtb and system are used,
  not its DDR3 U-Boot)

```sh
python3 src/flash-dualboot.py --plan --device cubexx --os knulli,mustardos
sudo python3 src/flash-dualboot.py --device cubexx --os knulli,mustardos --default mustardos /dev/sdb
```

The `--default` OS boots with no key held; hold **Vol-** at power-on for the next one
(in the order knulli, MustardOS, ROCKNIX) and **Vol+** for the third.

### How it works (CubeXX)

Both images boot with the same Allwinner vendor U-Boot 2018.05 and the same stock
4.9.170 kernel, packed with each OS's ramdisk in an Android boot image. There is no
boot script: that U-Boot finds partitions by **GPT name** and always runs
`run setargs_mmc boot_normal` (it rewrites `bootcmd` itself). The card gets:

- knulli's boot0 and boot package (sectors 512–73727, as in its image). The GPT has only
  16 entries (sectors 2–5; MustardOS's image has 8): after DRAM training the firmware
  writes boot0 to sector 16, which overwrote a normal GPT's entries (sectors 2–33) on the
  first test card, and then nothing booted. Sectors 6–511 are zeroed: the boot ROM tries
  sector 16 before 512, and a loader left there by an earlier image (ROCKNIX's, on a
  test card) ran instead, with a black screen;
- one shared `env` partition: knulli's env plus a new `boot_normal` that reads the
  volume keys (sets up pins PE1/PE2 as pulled-up inputs and reads the PE data register
  with `setexpr`) and loads the chosen OS's Android boot image with
  `sunxi_flash read 45000000 <name>; bootm 45000000`. The default OS's image partition is
  named `boot` (the name the stock env uses), the other one `boot_<os>`. This U-Boot
  has no `if` (no hush shell, found on the device), so the key bits name the variable
  that is run: `run mb_sel${mb_up}${mb_dn}`;
- the partitions both ramdisks hard-code: knulli's KNULLI on p3 with SHARE on p4, and
  MustardOS's ROOTFS on p5. MustardOS's other partitions are set in its storage `num`
  files, as on the G350; its ROMS is the last partition;
- `boot-resource` (where U-Boot finds `bootlogo.bmp`) is the default OS's FAT partition,
  so the boot logo is the default OS's.

Both OSes boot with knulli's U-Boot device tree: this U-Boot's `bootm` always passes
its own (a dtb loaded with `fdt addr` is ignored). MustardOS's input daemon (`muinput`)
looks for the input device name `muOS-Input-Source`, which knulli's device tree calls
`Anbernic RG CubeXX Controller`, so MustardOS's branch renames it first with
`fdt set /soc@03000000/gpio_keys label muOS-Input-Source` (and sets its 1 ms polling).

Run `--plan` to see the layout and the env variables.

Tested on a CubeXX (DDR3), on a card built by this script, with either default: the
16-entry GPT survives, the env is read, no key boots the default OS and Vol- the
other, and MustardOS's controls work.

If nothing boots, the card can be checked on a PC: the env is in p1 and is readable
with `fw_printenv` (from `uboot-tools`, with a config line `/dev/sdX1 0x0 0x20000`).

### ROCKNIX and the CubeXX

**Tested** with all three OSes, default knulli, ROCKNIX on Vol+: ROCKNIX boots to its
interface, and controls, sound, Wi-Fi, reboot and power-off work. ROCKNIX's own U-Boot (mainline) can't start knulli's or
MustardOS's Android boot images, so on this card ROCKNIX's mainline kernel is started by
the same vendor U-Boot. The script:

- builds an Android boot image from ROCKNIX's `KERNEL` (its initramfs is built in),
  loaded at 0x40200000 (a mainline kernel needs a 2 MB-aligned address), into `boot` /
  `boot_rocknix`. The vendor `bootm` takes at most 32 MB of kernel; the 20261101 kernel
  is 32.1 MB, so a newer ROCKNIX may not fit (the script stops if so);
- writes ROCKNIX's CubeXX dtb (`device_trees/sun50i-h700-anbernic-rgcubexx.dtb`) to the
  raw partition `dtb_rocknix`, with three fixes (`fix_dtb`): a `/memory` node, the
  vendor firmware's memory (0x48000000, 16 MB) reserved, and the DRAM regulator's fixed
  voltage removed (the vendor boot0 already set it for DDR3 or DDR4), renamed so
  ROCKNIX's updater doesn't recognise it;
- switches U-Boot's dtb to ROCKNIX's (`fdt addr -c`) just before `bootm`, and resets the
  display engine: the vendor U-Boot leaves it showing its logo, which otherwise stays on
  screen while ROCKNIX runs (tested). If `bootm` fails, it switches both back so the
  default OS can still boot;
- copies ROCKNIX's FAT (label `ROCKNIX`) and STORAGE (`STORAGE`, grown to 8G) and adds a
  `GAMES` partition (`system.gamesdevice` points at it). ROCKNIX finds them by label.

Known limits:

- **No ROCKNIX updates.** An update would replace `KERNEL`/`SYSTEM` but not the boot
  image built from the old `KERNEL`, and its updater would write ROCKNIX's own U-Boot
  over the card's boot area, after which only ROCKNIX boots. The script sets
  `updates.enabled=0`; rebuild the card for a new ROCKNIX.
- **Release Vol- once the logo shows** when ROCKNIX is the Vol- OS: ROCKNIX starts its
  USB recovery mode if Vol- is still held when its init runs.
- With ROCKNIX as default, the boot logo is knulli's (or MustardOS's): ROCKNIX's FAT has
  no `bootlogo.bmp`.
- Not yet checked: suspend, ROCKNIX as default or on Vol-, and the two-OS cards. If ROCKNIX doesn't start,
  the default OS boots instead (or, with ROCKNIX as default, nothing).

### ROCKNIX on its own card (CubeXX)

ROCKNIX alone, with its own U-Boot:

#### Which ROCKNIX image: DDR3 or DDR4

ROCKNIX has two H700 images, `ROCKNIX-H700.aarch64-<date>-DDR3.img.gz` and
`-DDR4.img.gz`, because its U-Boot must match the device's RAM (the "DDR4" image is
built for LPDDR4). ROCKNIX's own update script tells them apart by the RAM supply
voltage. Boot knulli, MustardOS or the stock firmware, open a terminal (or SSH in) and run:

```sh
for r in /sys/class/regulator/regulator.*; do
  echo "$(cat $r/name 2>/dev/null) $(cat $r/microvolts 2>/dev/null)"
done
```

Look at the `vdd-dram` line (the stock kernel may name it differently, e.g. `dcdc3`):

| `vdd-dram` voltage | Image                       |
| ------------------ | --------------------------- |
| 1100000 µV (1.1 V) | `ROCKNIX-H700…-DDR4.img.gz` |
| 1200000 µV (1.2 V) | `ROCKNIX-H700…-DDR3.img.gz` |

If unsure, try the DDR4 image first; the wrong one just doesn't boot (black screen).

#### Installing ROCKNIX on its own card

From ROCKNIX's [H700 installation guide](https://rocknix.org/configure/h700-installation/).
H700 devices need these manual steps once, after flashing a new image and before the
first boot (regular updates don't need them):

1. Flash the DDR3 or DDR4 image (see above) to the SD card.
2. On the card's **ROCKNIX** partition, copy `device_trees/sun50i-h700-anbernic-rgcubexx.dtb`
   to the root of that partition.
3. Rename the copy to `dtb.img` (all lowercase).
4. Eject the card with your OS's **Eject** function (on Linux: `sync`, then
   `udisksctl unmount -b /dev/sdX1` and `udisksctl power-off -b /dev/sdX`). ROCKNIX warns
   that skipping this can leave the card unbootable, and you'd have to reflash and redo
   these steps.
5. Insert the card in the CubeXX and power it on.

On Linux, steps 2–3 in one go (with the ROCKNIX partition mounted at `/mnt`):

```sh
sudo cp /mnt/device_trees/sun50i-h700-anbernic-rgcubexx.dtb /mnt/dtb.img
```

## Usage

**This erases the whole target device.**

`src/flash-dualboot.py` needs Python 3.8 or newer (standard library only).

```sh
sudo python3 src/flash-dualboot.py [--device g350|cubexx|rgb30] --os LIST [--default OS] [--restore DIR] [--plan] [/dev/sdX]
sudo python3 src/flash-dualboot.py --backup DIR [/dev/sdX]

sudo python3 src/flash-dualboot.py --os amberelec,darkos,mustardos /dev/sdb   # G350, dArkOS default
sudo python3 src/flash-dualboot.py --os amberelec,mustardos --default mustardos /dev/sdb
sudo python3 src/flash-dualboot.py --device rgb30 --os darkos,knulli,rocknix /dev/sdb
python3 src/flash-dualboot.py --plan --os darkos,mustardos     # dry run, no root needed
python3 src/flash-dualboot.py --plan --device rgb30 --os knulli,rocknix
# images somewhere else:
sudo IMGDIR=/path/to/images python3 src/flash-dualboot.py --os darkos,mustardos /dev/sdb
```

- `--device`: `g350` (default), `rgb30` or `cubexx`.
- `--os` (required): comma list naming 2 or more OSes of that device (up to 6 on the
  G350, 4 on the RGB30, 3 on the CubeXX). There is no default: G350
  `amberelec arkos darkos knulli mustardos rocknix`, RGB30 `arkos darkos knulli rocknix`,
  CubeXX `knulli mustardos rocknix`.
- `--default`: the OS that boots with no key held. Must be one of `--os`. Default:
  dArkOS if selected, otherwise the first OS listed in `--os`.
- `--plan`: print the key mapping, partition layout, sfdisk script and generated
  `boot.ini` / `boot.cmd` files or CubeXX env variables (and `multiboot-next`), then exit without touching anything. The target defaults to `/dev/sdb`.

The script checks that the device is a removable disk or SD slot of 32GB–2TiB and is
not the system disk (the ROM partitions grow with the card), asks
you to type `YES`, then does everything, verifies the result and ejects the card.

### Keeping settings when you rebuild a card (`--backup`, `--restore`)

Rebuilding a card erases every OS's settings. To keep the **system and Wi-Fi settings**
(not saves, ROMs, RetroArch or emulator configs beyond those listed), copy them off
the old card first, then hand them to the new build:

```sh
sudo python3 src/flash-dualboot.py --backup backups/2026-11-28 /dev/sdb     # read-only
sudo python3 src/flash-dualboot.py --os ... --restore backups/2026-11-28 /dev/sdb
```

- `--backup DIR` needs no `--os`: it finds each OS's settings on the card by its
  filesystem and a file only that OS has, so it works on any card this script built,
  whatever its layout. It writes `DIR/<os>.tar.gz` and `DIR/manifest.txt`, readable only
  by you (the archives hold Wi-Fi passwords; `backups/` is git-ignored).
  Shut each OS down cleanly before the backup (MustardOS and knulli write some
  settings at shutdown).
- `--restore DIR` unpacks the backup of each `--os` OS onto the new card after the
  script's own setup; OSes without a backup start fresh. Card-specific values the script
  sets are put back afterwards (ROCKNIX `system.gamesdevice`, `updates.enabled`), and
  version stamps, first-boot flags, machine ids and partition numbers are never backed up.
  Restore onto the same device: settings files differ between devices.

| OS            | What is kept                                                                                                                                                                                             | Wi-Fi                                                                                                           |
| ------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| AmberELEC     | `distribution.conf`, EmulationStation settings and input, Bluetooth, timezone                                                                                                                            | connman networks                                                                                                |
| ArkOS, dArkOS | what its own _Backup Settings_ keeps, minus RetroArch/Kodi/savestates: EmulationStation settings and collections, its `~/.config` option flags, timezone, mupen64plus/drastic config, volume, brightness | NetworkManager connections                                                                                      |
| knulli        | `knulli.conf`, EmulationStation settings and input, Bluetooth pairings                                                                                                                                   | from `knulli.conf`, also copied to `knulli-boot.conf` so it connects on the first boot                          |
| MustardOS     | `/opt/muos/config` (without version, boot and device state)                                                                                                                                              | the current network, as a `wifi.conf` its first boot imports (it formats ROMS, losing the other saved profiles) |
| ROCKNIX       | `system.cfg`, EmulationStation settings and input, Bluetooth, timezone                                                                                                                                   | NetworkManager / iwd connections                                                                                |

Tested only on directories standing in for the partitions, not yet on a card.

### Installing the tools

Requires: `sfdisk wipefs e2fsprogs btrfs-progs exfatprogs tar dd`, plus
`dosfstools` (`mkfs.vfat`) when AmberELEC is not selected (`fatlabel` with ArkOS), and `squashfs-tools`
(`unsquashfs`) with ROCKNIX. The RGB30, and the G350 with ROCKNIX, also need
`uboot-tools` (`mkimage`). The script checks for the tools it needs before it
touches the card. The commands below install everything for every combination,
plus Python 3.

Ubuntu / Debian (Ubuntu 22.04 or newer, for `exfatprogs`):

```sh
sudo apt update
sudo apt install fdisk util-linux e2fsprogs btrfs-progs exfatprogs dosfstools \
  squashfs-tools u-boot-tools parted udev eject tar coreutils python3
```

Arch Linux:

```sh
sudo pacman -Syu --needed util-linux e2fsprogs btrfs-progs exfatprogs dosfstools \
  squashfs-tools uboot-tools parted systemd tar coreutils python
```

| Tool                                              | Ubuntu package     | Arch package       |
| ------------------------------------------------- | ------------------ | ------------------ |
| `sfdisk`                                          | `fdisk`            | `util-linux`       |
| `wipefs`, `blockdev`, `lsblk`, `findmnt`, `mount` | `util-linux`       | `util-linux`       |
| `eject`                                           | `eject`            | `util-linux`       |
| `e2fsck`, `resize2fs`, `debugfs`, `dumpe2fs`      | `e2fsprogs`        | `e2fsprogs`        |
| `btrfs`                                           | `btrfs-progs`      | `btrfs-progs`      |
| `mkfs.exfat`                                      | `exfatprogs`       | `exfatprogs`       |
| `mkfs.vfat`, `fatlabel`                           | `dosfstools`       | `dosfstools`       |
| `unsquashfs`                                      | `squashfs-tools`   | `squashfs-tools`   |
| `mkimage`                                         | `u-boot-tools`     | `uboot-tools`      |
| `partprobe`                                       | `parted`           | `parted`           |
| `udevadm`                                         | `udev`             | `systemd`          |
| `dd`, `tar`                                       | `coreutils`, `tar` | `coreutils`, `tar` |

Most of these are already installed on a desktop system; the ones usually missing
are `btrfs-progs`, `exfatprogs`, `squashfs-tools` and `u-boot-tools`.

## Files

- [`docs/partition-layouts.md`](docs/partition-layouts.md): diagrams (Mermaid) of each device's full card: partitions, which OS owns them, which key boots what
- `src/flash-dualboot.py`: builds the card (see Usage); one class per OS
- `src/devices/<device>.json`: per-device data: image file names (with `*`), the
  partitions copied from each image (by partition number), dtbs, key pins, filesystem UUIDs, which U-Boot is used
- `src/boot/<os>.<bootmode>.cmd`: each OS's U-Boot commands in the shared boot script
  (`env-h700`: in the CubeXX env, one variable per OS);
  `src/boot/keys.<bootmode>.cmd`: the key reading
- `src/boot.ini.generated` (not in git): the shared boot script from the last run,
  installed on p1 as `boot.ini` and `boot.ini.dualboot`
- `src/boot.cmd.generated` (not in git): the RGB30 boot script source from the last
  run, installed on p1 as `boot.cmd` and compiled to `boot.scr`
- `src/boot.env.generated` (not in git): the CubeXX env variables from the last run,
  added to the env on p1
- `src/boot.ini.darkos`: template for dArkOS's own `/boot/boot.ini` (`@BOOT@`/`@ROOT@`/`@ROOT2@`
  are filled in by the script)
- `src/boot.ini.arkos`: the same for ArkOS's `/boot/boot.ini` on the G350
- `src/boot.ini.mustardos`: template for the MustardOS-only `boot.ini`, installed on
  MustardOS BOOT for reference
- `src/multiboot-next`: template for the [`multiboot-next`](#booting-another-os-once-multiboot-next)
  helper installed on each OS (`@PARTUUID@` etc. are filled in by the script)

## Notes (G350)

- AmberELEC updates overwrite `boot.ini` on p1. Restore it with
  `cp boot.ini.dualboot boot.ini` on that partition.
  The original is kept as `boot.ini.amberelec`.
- **MustardOS updates** may overwrite `reset.sh` and the `storage/*/num` files.
  If the numbers go back to `1`/`2`/`3`, MustardOS would mount p1 as its boot
  partition and p3 (or nothing) as its ROMs. After every MustardOS update, check
  those files on the MustardOS root and re-apply the edits (the numbers the script
  printed as `MUS_BOOT_N`/`MUS_ROOT_N`/`MUS_ROM_N`, and comment out the
  `fdisk`/`parted` lines in `reset.sh`).
- If a key is ignored, try `gpio input gpio2_a1` (Vol-) or `gpio input gpio2_a0`
  (Vol+) in `boot.ini`; the pin name depends on the U-Boot build.
- If `elif` is not accepted by U-Boot's hush shell, nest an `if gpio input 64` inside
  the `else` branch instead.
- If MustardOS hangs at boot, try `setenv dtb_loadaddr "0x1000000"` (MustardOS's own
  value) in the MustardOS branch of `boot.ini`. Last resort: MustardOS's
  `opt/muos/device/package/uboot.img`. Its boot.ini header is `BATLEXP-UBOOT-CONFIG`,
  and dArkOS and AmberELEC would need retesting with it.
- ROCKNIX updates rewrite DTBs on their own partition only. If ROCKNIX hangs at
  boot, try `setenv dtb_loadaddr "0x08000000"` in its branch of `boot.ini`.
- If AmberELEC does not start with the dArkOS U-Boot, write AmberELEC's U-Boot
  to sectors 64–32767 instead.
