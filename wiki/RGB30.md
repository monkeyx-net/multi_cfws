Diagrams and full-card partition tables: [partition layouts](Partition-layouts#rgb30).

Images (in `img/`):

- `dArkOS_RGB30_trixie_11182026.img`
- `ArkOS_RGB30_v2.0_02092025.img` (see [ArkOS](ArkOS))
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

## How it works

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

## Two knulli versions

`knulli2` adds a second knulli with separate ROMs, see
[Two knulli versions](G350#two-knulli-versions-knulli2).

## Notes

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
