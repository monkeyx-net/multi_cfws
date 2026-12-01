Diagrams and full-card partition tables: [partition layouts](Partition-layouts#rg-cubexx).

`--device cubexx` builds a card with 2 or 3 of BaseOS, knulli, MustardOS and ROCKNIX
(ROCKNIX tested on Vol+ of a three-OS card, see [ROCKNIX on the CubeXX](#rocknix-and-the-cubexx);
[BaseOS](#baseos) tested without a frontend).
Images (in `img/`):

- `knulli-h700-rg-cubexx-scarab-20260511.img` (always needed: the U-Boot comes from it)
- `MustardOS_RGCUBEXX-H_2606.0_ANDROMEDA-db2a3bd0.img`
- `ROCKNIX-H700.aarch64-20261101-DDR3.img` (only its kernel, dtb and system are used,
  not its DDR3 U-Boot)
- `baseos-rgcubexx.img` (1.5.4; its own boot loader is not used)

```sh
python3 src/flash-dualboot.py --plan --device cubexx --os knulli,mustardos
sudo python3 src/flash-dualboot.py --device cubexx --os knulli,mustardos --default mustardos /dev/sdb
```

The `--default` OS boots with no key held; hold **Vol-** at power-on for the next one
(in the order BaseOS, knulli, MustardOS, ROCKNIX) and **Vol+** for the third.

## How it works

knulli's and MustardOS's images boot with the same Allwinner vendor U-Boot 2018.05 and the same stock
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

## ROCKNIX and the CubeXX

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

## BaseOS

**Tested** on a knulli + MustardOS + BaseOS card without a frontend. Not yet: a frontend (so
its controls, sound and Wi-Fi), BaseOS as default, other combinations.

[BaseOS](https://github.com/pvaibhav/BaseOS) is a minimal OS that
starts a frontend. It ships none: add one with [`--frontend`](#frontends---frontend).

```sh
sudo python3 src/flash-dualboot.py --device cubexx --os knulli,mustardos,baseos --default knulli --frontend spruceos /dev/sdb
```

BaseOS expects the card to itself, so the script changes it:

- its kernel (the stock 4.9.170) is unpacked into a new Android boot image, as knulli's
  U-Boot can't start a compressed one;
- its scripts name p5, p6 and p7, which belong to other OSes here: they get this card's
  numbers;
- its fast boot loader installer, updater, first-boot expansion and diagnostics are
  removed. They write the boot area and p4 (knulli's games), change the partition table
  and format p7. If a newer BaseOS release uses the card in a way the script doesn't know,
  the build stops.

Known limits:

- **No BaseOS updates**: a `.bosupd` file is ignored. Rebuild the card for a new BaseOS
  (this erases it).
- **No fast loader**: it starts through the vendor U-Boot, slower than BaseOS's own card.
- BaseOS prefers a card in the second slot (TF2) over its BASEOS partition.
- Holding **MENU** at power-on starts its USB storage mode, which shares only BASEOS (or
  the TF2 card).
- It uses knulli's device tree (screen timing, CPU speeds), with the controls' name
  changed to the one in BaseOS's own.

### Frontends (`--frontend`)

`--frontend NAME` downloads that frontend's latest release from GitHub and installs it on
BASEOS. BaseOS runs one frontend, so name one.

| `--frontend` | Frontend | Download | Systems and CubeXX support |
| --- | --- | --- | --- |
| `nextui` | [NextUI](https://nextui.loveretro.games) | about 240 MB | Multi-system; its H700 version (6.15.0 or later) |
| `spruceos` | [spruceOS](https://spruceui.github.io) | about 1.6 GB | Multi-system; has a CubeXX profile. Needs `7z` and 8 GB per OS on the card |
| `slot` | [Slot](https://github.com/slot-cfw/slot) | about 14 MB | GB, GBC and GBA only. CubeXX isn't on its supported list, but its code knows the CubeXX's stick, screen and name |

- The download and its SHA-256 check happen before the card is erased. The archive stays in
  `img/` and is used again while it is still the latest release. `--plan` downloads nothing.
- NextUI and spruceOS finish installing on BaseOS's first start, so that one takes longer.
- BaseOS's own notes are on BASEOS as `README-BaseOS.txt`, its settings as `baseos.conf`.
- **Boot logo tools:** NextUI's *Bootlogo* and spruceOS's *BootLogo* write to p2, which here is
  another OS's or isn't a FAT partition. At worst they replace MustardOS's boot logo (they
  keep a copy), and NextUI's can leave an unused file on ROCKNIX's partition. Slot would
  install its logo by itself on the default OS's partition, so the script leaves out
  `System/bootlogo.bmp`; a Slot update can bring it back.
- spruceOS's *Firmware Update* and Slot can download a BaseOS update; it is ignored here.
- **By hand:** without `--frontend`, copy one to the root of BASEOS yourself: NextUI's `-all`
  zip unpacked (leave `MinUI.zip` and the `.pakz` files packed), spruceOS's `.7z` unpacked, or
  the contents of Slot's `slot-<version>` folder. See BaseOS's
  [frontend guide](https://github.com/pvaibhav/BaseOS#frontends).

## ROCKNIX on its own card (CubeXX)

ROCKNIX alone, with its own U-Boot:

### Which ROCKNIX image: DDR3 or DDR4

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

### Installing ROCKNIX on its own card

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
