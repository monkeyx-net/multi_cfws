The card each device gets with all its OSes, from `--plan` (G350 and RGB30 on a 128 GB
card, CubeXX and R36S on 64 GB). Fewer OSes keep the same order but leave partitions out; run
`--plan` for your exact layout.

Each diagram shows which key boots which OS. The table under it lists the partitions in
number order. **Bold** partitions sit at numbers the OS hard-codes. Sizes marked "rest"
share the remaining space, so they grow with the card.

- [G350](#g350)
- [RGB30](#rgb30)
- [RG CubeXX](#rg-cubexx)
- [R36S](#r36s)
- [R36S and G350 with Android](#r36s-and-g350-with-android)

## G350

MBR, 6 OSes, default dArkOS.

```mermaid
flowchart LR
    S["<b>U-Boot</b><br/>from ROCKNIX<br/><br/>boot.scr<br/>on p1"]
    S -- "no key" --> DRK["<b>dArkOS</b><br/>p7-p9"]
    S -- "Vol-" --> AMB["<b>AmberELEC</b><br/>p1-p3"]
    S -- "Vol+" --> ARK["<b>ArkOS</b><br/>p10-p12"]
    S -- "L1" --> KNU["<b>knulli</b><br/>p5-p6"]
    S -- "R1" --> MUS["<b>MustardOS</b><br/>p16-p18"]
    S -- "L2" --> RNX["<b>ROCKNIX</b><br/>p13-p15"]
```

| # | OS | Partition | Size |
|---|---|---|---|
| **p1** | AmberELEC | **AMBRELC** FAT, boot + shared `boot.scr` | 2G |
| **p2** | AmberELEC | **STORAGE** ext4 | 8G |
| **p3** | AmberELEC | **GAMES** exFAT, roms | rest |
| p4 | - | extended (holds p5 onwards) | - |
| **p5** | knulli | **KNULLI** FAT, boot | 3G |
| **p6** | knulli | **SHARE** exFAT, roms | rest |
| p7 | dArkOS | EASYROMS exFAT, roms | rest |
| p8 | dArkOS | BOOT FAT | 100M |
| p9 | dArkOS | ROOTFS btrfs | 12G |
| p10 | ArkOS | ARKBOOT FAT | 112M |
| p11 | ArkOS | root ext4 | 12G |
| p12 | ArkOS | ARKROMS exFAT, roms | rest |
| p13 | ROCKNIX | ROCKNIX FAT, boot | 2G |
| p14 | ROCKNIX | STORAGE ext4 | 8G |
| p15 | ROCKNIX | GAMES exFAT, roms | rest |
| p16 | MustardOS | BOOT FAT | 512M |
| p17 | MustardOS | ROOTFS ext4 | 8G |
| **p18** | MustardOS | **ROMS** exFAT (must be last) | rest |

- U-Boot (sectors 64-32767) comes from the ROCKNIX image when ROCKNIX is on the card.
  Without it, dArkOS's U-Boot runs `boot.ini` instead.
- AmberELEC must be p1-p3: its initramfs mounts p3 as ROMs. Without AmberELEC, p1 is a
  64M `BOOTSEL`.
- knulli must be p5/p6 (SHARE = boot + 1, one digit).
- MustardOS ROMS must be last (its factory reset grows it).
- Arch R (untested; not in the diagram, as a card takes 6 of the 7) goes after ROCKNIX, before
  MustardOS: ARCHR FAT (256M), ARCHR_ROOT ext4 (6G), ARCHR_STORAGE ext4 (8G), ARCHR_ROMS exFAT
  (rest). It boots by label. With it, U-Boot comes from the ROCKNIX image, even without ROCKNIX on the card.
- AmberELEC and ROCKNIX boot by filesystem UUID (both have an ext4 `STORAGE`), the others
  by PARTUUID or label.

## RGB30

GPT, 4 OSes, default dArkOS.

```mermaid
flowchart LR
    S["<b>U-Boot</b><br/>from knulli<br/><br/>boot.scr<br/>on p6 BOOTSEL"]
    S -- "no key" --> DRK["<b>dArkOS</b><br/>p3-p5"]
    S -- "Vol-" --> ARK["<b>ArkOS</b><br/>p10-p12"]
    S -- "Vol+" --> KNU["<b>knulli</b><br/>p1-p2"]
    S -- "L1" --> RNX["<b>ROCKNIX</b><br/>p7-p9"]
```

| # | OS | Partition | Size |
|---|---|---|---|
| **p1** | knulli | **KNULLI** FAT, boot | 4G |
| **p2** | knulli | **SHARE** exFAT, roms | rest |
| **p3** | dArkOS | **BOOT** FAT | 100M |
| **p4** | dArkOS | **ROOTFS** btrfs | 12G |
| **p5** | dArkOS | **EASYROMS** exFAT, roms | rest |
| p6 | shared | BOOTSEL FAT32, `boot.scr` | 64M |
| p7 | ROCKNIX | ROCKNIX FAT, boot | 2G |
| p8 | ROCKNIX | STORAGE ext4 | 8G |
| p9 | ROCKNIX | GAMES exFAT, roms | rest |
| p10 | ArkOS | ARKBOOT FAT | 100M |
| p11 | ArkOS | root ext4 | 12G |
| p12 | ArkOS | ARKROMS exFAT, roms | rest |

- U-Boot (sectors 64-32767) always comes from the knulli image. It boots `boot.scr` from
  `BOOTSEL`, the only partition marked bootable.
- dArkOS must be p3/p4/p5: its initramfs hard-codes `/dev/mmcblk1p4`.
- knulli must be p1/p2.
- ArkOS's initramfs is patched to follow `root=`, so it can go last.

## RG CubeXX

GPT with 16 entries, 3 OSes, default knulli. Below is knulli + MustardOS + ROCKNIX, then
[knulli + MustardOS + BaseOS](#rg-cubexx-with-baseos).

```mermaid
flowchart LR
    S["<b>U-Boot</b><br/>from knulli<br/><br/>boot_normal<br/>in p1 env"]
    S -- "no key" --> KNU["<b>knulli</b><br/>p3, p4, p6"]
    S -- "Vol-" --> MUS["<b>MustardOS</b><br/>p2, p5, p7, p13"]
    S -- "Vol+" --> RNX["<b>ROCKNIX</b><br/>p8-p12"]
```

| # | OS | Partition | Size |
|---|---|---|---|
| p1 | shared | env raw, U-Boot settings | 16M |
| p2 | MustardOS | BOOT FAT, bootlogo | 32M |
| **p3** | knulli | **KNULLI** FAT, squashfs + bootlogo | 5G |
| **p4** | knulli | **SHARE** exFAT, roms | rest |
| **p5** | MustardOS | **ROOTFS** ext4 | 8G |
| p6 | knulli | boot raw, kernel | 20M |
| p7 | MustardOS | boot_mustardos raw, kernel | 64M |
| p8 | ROCKNIX | ROCKNIX FAT, system | 2G |
| p9 | ROCKNIX | STORAGE ext4 | 8G |
| p10 | ROCKNIX | boot_rocknix raw, kernel | 48M |
| p11 | ROCKNIX | dtb_rocknix raw, fixed dtb | 1M |
| p12 | ROCKNIX | GAMES exFAT, roms | rest |
| **p13** | MustardOS | **ROMS** exFAT (must be last) | rest |

- The vendor boot0 and U-Boot (sectors 512-73727) come from the knulli image. Sectors
  16-511 are zeroed outside the partition table (the boot ROM tries sector 16 first).
- U-Boot finds partitions by GPT name. `boot_normal` reads Vol+/Vol- and runs the chosen
  OS.
- knulli's ramdisk hard-codes p3 (SHARE = p4) and MustardOS's p5.
- The kernel partitions (p6, p7, p10) are Android boot images. The default OS's is named
  `boot`, the others `boot_<os>`: names, not numbers, follow the default.

### RG CubeXX with BaseOS

knulli + MustardOS + BaseOS, default knulli (BaseOS tested without a frontend).

```mermaid
flowchart LR
    S["<b>U-Boot</b><br/>from knulli<br/><br/>boot_normal<br/>in p1 env"]
    S -- "no key" --> KNU["<b>knulli</b><br/>p3, p4, p6"]
    S -- "Vol-" --> BAS["<b>BaseOS</b><br/>p8-p11"]
    S -- "Vol+" --> MUS["<b>MustardOS</b><br/>p2, p5, p7, p12"]
```

| # | OS | Partition | Size |
|---|---|---|---|
| p1 | shared | env raw, U-Boot settings | 16M |
| p2 | MustardOS | BOOT FAT, bootlogo | 32M |
| **p3** | knulli | **KNULLI** FAT, squashfs + bootlogo | 5G |
| **p4** | knulli | **SHARE** exFAT, roms | rest |
| **p5** | MustardOS | **ROOTFS** ext4 | 8G |
| p6 | knulli | boot raw, kernel | 20M |
| p7 | MustardOS | boot_mustardos raw, kernel | 64M |
| p8 | BaseOS | rootfs ext4 | 512M |
| p9 | BaseOS | userdata ext4 | 128M |
| p10 | BaseOS | boot_baseos raw, kernel | 32M |
| p11 | BaseOS | BASEOS FAT32, frontend and roms | rest |
| **p12** | MustardOS | **ROMS** exFAT (must be last) | rest |

- BaseOS's partitions can have any number: the script writes the numbers into its scripts.
  On cards without knulli or MustardOS they fill the free low numbers.
- With BaseOS as default (or BaseOS + ROCKNIX) there is one more partition: its 32M
  `boot-resource` FAT with its boot logo.

## R36S

MBR, 4 OSes, default dArkOS (original R36S boards; AmberELEC + dArkOS tested, knulli and
ROCKNIX not).

```mermaid
flowchart LR
    S["<b>U-Boot</b><br/>from dArkOS<br/><br/>boot.ini<br/>on p1"]
    S -- "no key" --> DRK["<b>dArkOS</b><br/>p7-p9"]
    S -- "Vol-" --> AMB["<b>AmberELEC</b><br/>p1-p3"]
    S -- "Vol+" --> KNU["<b>knulli</b><br/>p5-p6"]
    S -- "L1" --> RNX["<b>ROCKNIX</b><br/>p10-p12"]
```

| # | OS | Partition | Size |
|---|---|---|---|
| **p1** | AmberELEC | **AMBRELC** FAT, boot + shared `boot.ini` + `rg351mp-uboot.dtb` | 2G |
| **p2** | AmberELEC | **STORAGE** ext4 | 8G |
| **p3** | AmberELEC | **GAMES** exFAT, roms | rest |
| p4 | - | extended (holds p5 onwards) | - |
| p5 | knulli | KNULLI FAT, boot + squashfs + `--panel` dtb | 3G |
| p6 | knulli | SHARE exFAT, `/userdata` (roms) | rest |
| p7 | dArkOS | EASYROMS exFAT, roms | rest |
| p8 | dArkOS | BOOT FAT, `--panel` dtbs | 100M |
| p9 | dArkOS | ROOTFS btrfs | 12G |
| p10 | ROCKNIX | ROCKNIX FAT, boot | 2G |
| p11 | ROCKNIX | STORAGE ext4 | 8G |
| p12 | ROCKNIX | GAMES exFAT, roms | rest |

- The same order as the G350 (`layout_g350`). U-Boot (sectors 64-32767) always comes from
  the dArkOS image and runs `boot.ini` (ROCKNIX's own U-Boot gave black screens). With
  ROCKNIX, its trust image (BL31, sectors 24576-32767) replaces dArkOS's (tested with all four
  OSes).
- AmberELEC must be p1-p3. Without AmberELEC, p1 is a 64M `BOOTSEL`. knulli must be p5/p6
  (it finds `/userdata` on the next partition, one digit only).
- Rest = the free space shared equally (5.8G each on a 64 GB card).
- AmberELEC and ROCKNIX boot by filesystem UUID, dArkOS by PARTUUID.
- Arch R (untested) goes last: with all of the above p13 ARCHR FAT (256M), p14 ARCHR_ROOT ext4
  (6G), p15 ARCHR_STORAGE ext4 (8G), p16 ARCHR_ROMS exFAT (rest). It boots by label.

## R36S and G350 with Android

GPT, 5 OSes, default dArkOS (128GB card; untested). Numbers are fixed and in another order than
on the card: this is the order on the card. Without one of the OSes its numbers are unused.
The G350 uses the same numbers; there `android,darkos` is tested, and Android and ROCKNIX of
`android,archr,rocknix`.

```mermaid
flowchart LR
    S["<b>U-Boot</b><br/>from dArkOS<br/><br/>boot.ini<br/>on p1"]
    S -- "no key" --> DRK["<b>dArkOS</b><br/>p16-p18"]
    S -- "Vol-" --> AMB["<b>AmberELEC</b><br/>p3, p14, p15"]
    S -- "Vol+" --> AND["<b>andr36oid</b><br/>p6-p13"]
    S -- "L1" --> KNU["<b>knulli</b><br/>p4-p5"]
    S -- "R1" --> RNX["<b>ROCKNIX</b><br/>p19-p21"]
```

| # | OS | Partition (GPT name if different) | Size |
|---|---|---|---|
| **p1** | shared | BOOTSEL FAT, `boot.ini`, `logo.bmp` (key picture), `logo-original.bmp` | 64M |
| **p3** | AmberELEC | **GAMES** exFAT, roms (`AMBROMS`) | rest |
| p14 | AmberELEC | AMBRELC FAT, boot | 2G |
| p15 | AmberELEC | STORAGE ext4 (`AMBSTORAGE`) | 8G |
| **p4** | knulli | **KNULLI** FAT, boot | 3G |
| **p5** | knulli | **SHARE** exFAT, roms | rest |
| p8 | andr36oid | ANDBOOT FAT, kernel (**`BOOT`**) | 256M |
| p9 | andr36oid | **`system`** erofs | 2.2G |
| p10 | andr36oid | **`vendor`** erofs | 160M |
| p11 | andr36oid | **`metadata`** ext4 | 16M |
| p12 | andr36oid | **`misc`** raw | 4M |
| p13 | andr36oid | **`cache`** ext4 | 76M |
| p6 | andr36oid | **`userdata`**, formatted by Android | 16G |
| **p7** | andr36oid | ANDROMS exFAT, games (**`EASYROMS`**) | rest |
| p16 | dArkOS | BOOT FAT (`DRKBOOT`) | 100M |
| p17 | dArkOS | ROOTFS btrfs (`DRKROOT`) | 12G |
| p18 | dArkOS | EASYROMS exFAT, roms (`DRKROMS`) | rest |
| p19 | ROCKNIX | ROCKNIX FAT, boot | 2G |
| p20 | ROCKNIX | STORAGE ext4 (`RNXSTORAGE`) | 8G |
| p21 | ROCKNIX | GAMES exFAT, roms (`RNXROMS`) | rest |

With Arch R (6 OSes; its key follows the order in [R36S](R36S#keys)) also:

| # | OS | Partition (GPT name if different) | Size |
|---|---|---|---|
| p22 | Arch R | ARCHR FAT, boot | 256M |
| p23 | Arch R | ARCHR_ROOT ext4 (`ARCHRROOT`) | 6G |
| p24 | Arch R | ARCHR_STORAGE ext4 (`ARCHRSTORAGE`) | 8G |
| p25 | Arch R | ARCHR_ROMS exFAT, roms (`ARCHRROMS`) | rest |

- p2 is left out on purpose: andr36oid's repartitioning script stops without it.
