**This erases the whole target device.**

`src/flash-dualboot.py` needs Python 3.8 or newer (standard library only).

```sh
sudo python3 src/flash-dualboot.py [--device g350|cubexx|r36s|rgb30] --os LIST [--default OS] [--panel NAME] [--restore DIR] [--wait SECONDS] [--pmamber] [--frontend NAME] [--plan] [/dev/sdX]
sudo python3 src/flash-dualboot.py --backup DIR [/dev/sdX]

sudo python3 src/flash-dualboot.py --os amberelec,darkos,mustardos /dev/sdb   # G350, dArkOS default
sudo python3 src/flash-dualboot.py --os amberelec,mustardos --default mustardos /dev/sdb
sudo python3 src/flash-dualboot.py --device rgb30 --os darkos,knulli,rocknix /dev/sdb
python3 src/flash-dualboot.py --plan --os darkos,mustardos     # dry run, no root needed
python3 src/flash-dualboot.py --plan --device rgb30 --os knulli,rocknix
python3 src/flash-dualboot.py --plan --device r36s --os amberelec,darkos,rocknix --panel "R36S-V21 2024-12-18 2550"
# images somewhere else:
sudo IMGDIR=/path/to/images python3 src/flash-dualboot.py --os darkos,mustardos /dev/sdb
```

- `--device`: `g350` (default), `rgb30`, `cubexx` or `r36s`.
- `--os` (required): comma list naming 2 or more OSes of that device (up to 6 on the
  G350, 4 on the RGB30, 6 on the R36S, 3 on the CubeXX). There is no default: G350
  `amberelec android archr arkos darkos knulli knulli2 mustardos rocknix`, RGB30
  `arkos darkos knulli knulli2 rocknix`, CubeXX `baseos knulli mustardos rocknix`, R36S
  `amberelec android archr darkos knulli rocknix` (`android`: andr36oid, on the [G350](G350#android-andr36oid-on-the-g350), where it doesn't go with
  `arkos`, `mustardos` and `knulli2`, and on the [R36S](R36S#android-andr36oid);
  `archr`: Arch R, on the [G350](G350#arch-r-on-the-g350) and [R36S](R36S#arch-r)). `knulli2` is a
  [second knulli version](G350#two-knulli-versions-knulli2).
- `--default`: the OS that boots with no key held. Must be one of `--os`. Default:
  dArkOS if selected, otherwise the first OS listed in `--os`.
- `--panel NAME` (R36S, required): the board, a folder of `dtb/r36s/` in the dArkOS image.
  `--plan` lists them. See [R36S](R36S#choosing-the-board---panel).
- `--plan`: print the key mapping, partition layout, sfdisk script and generated
  `boot.ini` / `boot.cmd` files or CubeXX env variables (and `multiboot-next`, and the card's
  [`autoinstall.json`](PortMaster-autoinstall)), then exit without touching anything. The target defaults to `/dev/sdb`.
- `--wait SECONDS` (1 to 30): pause before the keys are read, to choose from the
  [key picture](#key-picture). Only on cards that show it.
- `--pmamber`: install the latest PortMaster for AmberELEC, see
  [PortMaster on AmberELEC](G350#portmaster-on-amberelec---pmamber). Needs `amberelec` in `--os`.
- `--frontend nextui|spruceos|slot`: install that frontend's latest release for BaseOS, see
  [Frontends](RG-CubeXX#frontends---frontend). Needs `baseos` in `--os`.
- `--backup DIR` / `--restore DIR`: keep each OS's settings across a rebuild, see
  [Settings backup](Settings-backup).

The script checks that the device is a removable disk or SD slot of 32GB–2TiB and is
not the system disk (the ROM partitions grow with the card), asks
you to type `YES`, then does everything, verifies the result and ejects the card.

## Images

Put the images in `img/` at the repo root (git-ignored; set `IMGDIR` to use another
folder).

| Device                                                                                      | OSes you can pick (`--os`)                        | Image that is **always** needed                                                       |
| ------------------------------------------------------------------------------------------- | ------------------------------------------------- | ------------------------------------------------------------------------------------- |
| **G350** (`--device g350`, the default)                                                     | `amberelec android archr arkos darkos knulli mustardos rocknix` (`archr` tested with `darkos` and `rocknix`; `android` tested with `darkos`, not possible with `arkos mustardos`) | **dArkOS G350**, even without `darkos` in `--os`. With `rocknix` or `archr` and without `android`: **ROCKNIX** instead |
| **RGB30** (`--device rgb30`, see [RGB30](RGB30))                                           | `arkos darkos knulli rocknix`                     | **knulli**, even without `knulli` in `--os`                                           |
| **RG CubeXX** (`--device cubexx`, see [RG CubeXX](RG-CubeXX); ROCKNIX tested on Vol+, BaseOS without a frontend) | `baseos knulli mustardos rocknix`        | **knulli**, even without `knulli` in `--os`                                           |
| **R36S** (`--device r36s`, see [R36S](R36S); original boards, `android` and `archr` untested) | `amberelec android archr darkos knulli rocknix` | **dArkOS R36**, even without `darkos` in `--os` (U-Boot and board dtbs) |

The card's U-Boot is copied from that image. It must be in `img/` even if you don't
install that OS. The script stops before touching the card if it is missing, and
`--plan` prints which image it uses. ArkOS on the G350 also needs the dArkOS image (for
its dtb, see [ArkOS](ArkOS)).

The image names are listed on each device's page: [G350](G350), [RGB30](RGB30),
[RG CubeXX](RG-CubeXX), [R36S](R36S).

**New image releases:** just put the new `.img` in `img/`. Each device's JSON names
its images with a `*` for the date or version (e.g. `dArkOS_G350_*.img`), and the
script uses the newest matching file (by file date). `--plan` shows which files it
picked (`Images:`). The script reads the partitions to copy from each image's own
partition table, so a new release with different partition sizes still works; `--plan`
shows a `NOTE:` line when they differ from the JSON. Older images can stay in `img/`;
to use one, delete or move the newer one, or write its exact file name in the JSON.
The filesystem UUIDs that AmberELEC and ROCKNIX boot with (G350, R36S) are read from the image
in the same way. Things a new release could still break (paths inside the image, such as
dtb names) are checked during the real run, which stops with an error rather than build a card that won't boot.

## Keys

Hold a key at power-on to pick the OS. On the G350 with `--os amberelec,darkos,mustardos`
and the default settings:

| Key  | OS        |
| ---- | --------- |
| none | dArkOS    |
| Vol- | AmberELEC |
| Vol+ | MustardOS |

In general, the `--default` OS boots with no key held. The other selected OSes,
in the fixed order AmberELEC, andr36oid, Arch R, ArkOS, BaseOS, dArkOS, knulli, MustardOS, ROCKNIX, get Vol- and
then Vol+, and on cards with more OSes the next keys:

| Device | OSes per card | Keys after Vol-/Vol+ |
| ------ | ------------- | -------------------- |
| G350   | 2–6           | L1, R1, then L2      |
| RGB30  | 2–4           | L1                   |
| CubeXX | 2–3           | none                 |
| R36S   | 2–6           | L1, R1, then L2      |

### Key picture

At power-on, R36S cards and G350 cards without `archr` or `rocknix` (or with `android`) show a picture of the card's own keys
and OSes instead of the dArkOS logo. It is `logo.bmp` on the first partition; to get the
dArkOS logo back, replace it with `logo-original.bmp` beside it. The keys are probably read very soon after
the picture appears: `--wait 3` gives 3 seconds to choose, but makes every start that much
longer. Other cards use a U-Boot that doesn't show `logo.bmp`. **Not tested on a device.**

### Order of the keys

Arch R never gets Vol-, because it opens a USB mode instead of starting while that is held: it swaps
keys with the next OS in the order, or gets Vol+ when it is the only one with a key.

So all 6 G350 images fit on one card, all 4 RGB30 images, or all 6 R36S images (128G card). The script prints the
mapping before it asks for confirmation. More OSes need a bigger card: each OS's ROM
partition must be at least 2G, and the script says how big the card must be if it is too
small (all 6 on the G350 need about 68G, so a 128G card). **Untested on a device:** the
L1/R1/L2 keys (the volume keys are tested). Their pull-ups are set the same way as the
volume keys' in the boot script.
