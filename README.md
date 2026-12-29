# multi_cfws

![multi_cfws: an R36S showing the multi-boot menu, surrounded by the AmberELEC, andr36oid, Arch R (ArcherOS), ArkOS, BaseOS, dArkOS, knulli, MustardOS and ROCKNIX logos](docs/banner.png)

Builds one SD card that boots several custom firmwares on a handheld. Hold a key at
power-on to pick the OS.

| Device | OSes (`--os`) | Per card | Image always needed |
| --- | --- | --- | --- |
| [G350](https://github.com/monkeyx-net/multi_cfws/wiki/G350) (RK3326) | `amberelec android archr arkos darkos knulli mustardos rocknix` | 2–6 | dArkOS (with `rocknix` or `archr`: ROCKNIX instead) |
| [RGB30](https://github.com/monkeyx-net/multi_cfws/wiki/RGB30) (RK3566) | `arkos darkos knulli rocknix` | 2–4 | knulli |
| [RG CubeXX](https://github.com/monkeyx-net/multi_cfws/wiki/RG-CubeXX) (H700) | `baseos knulli mustardos rocknix` | 2–3 | knulli |
| [R36S](https://github.com/monkeyx-net/multi_cfws/wiki/R36S) (RK3326, original boards) | `amberelec android archr darkos knulli rocknix` | 2–6 | dArkOS R36 |

On the G350 and RGB30, `knulli2` adds a second knulli version with its own ROMs (untested,
[details](https://github.com/monkeyx-net/multi_cfws/wiki/G350#two-knulli-versions-knulli2)).

The "always needed" image supplies the card's U-Boot, even if you don't install that OS.
ArkOS on the G350 also needs the dArkOS image. The R36S always needs the dArkOS R36 image
for its board dtbs: name your board with `--panel` (`--plan` lists them).

`android` is [andr36oid](https://github.com/andr36oid) (Android 11), tested on the G350
with dArkOS, untested on the R36S
([G350](https://github.com/monkeyx-net/multi_cfws/wiki/G350#android-andr36oid-on-the-g350): not with ArkOS and MustardOS; [R36S](https://github.com/monkeyx-net/multi_cfws/wiki/R36S#android-andr36oid)).
Put its `-apps.zip` in `img/` too: RetroArch and the other emulators are in it.
`archr` is [Arch R](https://github.com/archr-linux/Arch-R), also untested: its `clone` image on the
[G350](https://github.com/monkeyx-net/multi_cfws/wiki/G350#arch-r-on-the-g350), its `original` one
on the [R36S](https://github.com/monkeyx-net/multi_cfws/wiki/R36S#arch-r).

## Quick start

Needs Linux, Python 3.8+ and a few
[tools](https://github.com/monkeyx-net/multi_cfws/wiki/Installing-the-tools), and an SD card
of 32GB or more (six OSes need about 68GB, so a 128GB card).

1. Put the unpacked `.img` files in `img/`. The newest file for each OS is used.
2. Check the layout, images and keys. This needs no root and writes nothing:

   ```sh
   python3 src/flash-dualboot.py --plan --os amberelec,darkos,mustardos
   ```

3. Build the card. **This erases the whole target device**; the script asks you to type
   `YES` first:

   ```sh
   sudo python3 src/flash-dualboot.py --os amberelec,darkos,mustardos --default darkos /dev/sdX
   ```

Replace `/dev/sdX` with your card. For the other devices add `--device rgb30`,
`--device cubexx` or `--device r36s --panel "R36S-V21 2024-12-18 2550"`. All options: [Usage](https://github.com/monkeyx-net/multi_cfws/wiki/Usage).

## Keys

The `--default` OS boots with no key held. The others, in the order shown in the device
table, get:

| Device | Keys |
| --- | --- |
| G350 | Vol-, Vol+, L1, R1, L2 |
| RGB30 | Vol-, Vol+, L1 |
| RG CubeXX | Vol-, Vol+ |
| R36S | Vol-, Vol+, L1, R1, L2 |

Arch R never gets Vol- (it opens a USB mode while that is held): it swaps with the next OS, or gets
Vol+ when it is the only one with a key.

`--plan` prints the mapping for your card.

## PortMaster on AmberELEC

`--pmamber` downloads the latest PortMaster and installs it in AmberELEC's `roms/ports`. It
only works with `amberelec` in `--os`
([details](https://github.com/monkeyx-net/multi_cfws/wiki/G350#portmaster-on-amberelec---pmamber)).

## PortMaster ports on every OS

Each OS on the card gets `multiboot-autoinstall`. It copies a port zip into the PortMaster
`autoinstall` folder of every OS that has PortMaster, from any OS on the card or from a PC:
`multiboot-autoinstall "Cave Story.zip"`. With `-p` it copies files a port needs into that
port's folder on every OS: `multiboot-autoinstall -p someport/base resource.iso`
([details](https://github.com/monkeyx-net/multi_cfws/wiki/PortMaster-autoinstall)).

## Frontends for BaseOS

`--frontend nextui`, `spruceos` or `slot` downloads that frontend and installs it for BaseOS
(CubeXX). It only works with `baseos` in `--os`
([details](https://github.com/monkeyx-net/multi_cfws/wiki/RG-CubeXX#frontends---frontend)).

## Keeping settings

`--backup DIR` copies each OS's system and Wi-Fi settings (not saves or ROMs) off a card,
and `--restore DIR` puts them on a rebuilt one. Backups contain Wi-Fi passwords. See
[Settings backup](https://github.com/monkeyx-net/multi_cfws/wiki/Settings-backup).

```sh
sudo python3 src/flash-dualboot.py --backup backups/mycard /dev/sdX
sudo python3 src/flash-dualboot.py --os amberelec,darkos,mustardos --restore backups/mycard /dev/sdX
```

## Status

- **G350:** the OSes are tested on cards without ROCKNIX, and dArkOS + AmberELEC + ROCKNIX
  together. With ROCKNIX on the card, ArkOS, knulli and MustardOS are untested, so a
  six-OS card is too.
- **G350 with Arch R:** `archr,darkos` tested, both start (Arch R with no key; on Vol+ untested).
  `archr,darkos,rocknix`: Arch R and ROCKNIX start; dArkOS from a 128GB card, but not from a 233GB one.
- **RGB30:** dArkOS, knulli and ROCKNIX tested; ArkOS untested.
- **RG CubeXX:** knulli and MustardOS tested; ROCKNIX tested on Vol+ with default knulli
  (on these cards it must not be updated); BaseOS tested without a frontend.
- **R36S:** AmberELEC, dArkOS, knulli, ROCKNIX and L1 tested; AmberELEC's sound and
  volume key fixes untested; Wi-Fi only connects in dArkOS and AmberELEC (knulli's and ROCKNIX's drivers
  for the RTL8188EUS). Original R36S
  boards only; clones
  and soysauce boards read their volume keys differently.
- **R36S with Arch R:** untested.
- **G350 with Android (andr36oid):** `android,darkos` works; with `android,archr,rocknix`
  Android and ROCKNIX start, Arch R doesn't yet (blank screen). AmberELEC and knulli untested there.
- **R36S with Android (andr36oid):** untested, for every OS on the card (it needs a GPT card).
- **Untested on a device:** the key picture at power-on and `--wait`, the L1/R1/L2 keys (except L1 on the R36S), `multiboot-next`, `multiboot-autoinstall`, `--pmamber`, `--frontend`, and
  backup/restore on a real card.

## More

- [Wiki](https://github.com/monkeyx-net/multi_cfws/wiki): how each device's card works, known
  issues, `multiboot-next`, `multiboot-autoinstall`, source files
- [Partition layouts](https://github.com/monkeyx-net/multi_cfws/wiki/Partition-layouts): diagrams and tables
- [Changelog](CHANGELOG.md)
