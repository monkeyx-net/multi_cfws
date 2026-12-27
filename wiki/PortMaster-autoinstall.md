`multiboot-autoinstall` copies PortMaster ports (zip files) into the PortMaster
`autoinstall` folder of every OS on the card in one go. PortMaster installs them the next
time you start it in each OS. It works on every device and with any boot mode, from any OS
on the card or from a Linux PC with the card in a reader.

```sh
multiboot-autoinstall "Cave Story.zip"            # on the device, from any of its OSes
multiboot-autoinstall -n "Cave Story.zip"         # only show where it would go
multiboot-autoinstall a.zip b.zip c.zip           # several ports at once
multiboot-autoinstall -p someport/base resource.iso   # a file into a port's folder
```

It needs root. OSes where PortMaster isn't installed yet are skipped and listed. Copy the
zip again once you have set up PortMaster there. Each zip is written under a temporary name
and then renamed, so PortMaster never sees a half-copied file.

## Files for a port (`-p`)

Some ports need files you supply yourself, such as game data. `-p PORT/DIR` copies files
and folders into `PORT/DIR` inside the ports folder of every OS where that port is installed:

```sh
multiboot-autoinstall -p someport/base resource.iso
multiboot-autoinstall -p someport/gamedata data1.pak data2.pak music/
```

- An OS is skipped (and listed) when the port's own folder (`someport`) isn't there yet:
  install the port first, then copy its files. `DIR` below it is created if needed.
- A file of the same name is overwritten. It is written under a temporary name and renamed,
  so the old copy stays until the new one is complete.
- A folder is merged into the one there: files of the same name are replaced, others (for
  example saves) are kept. Symlinks can't be copied onto exFAT or FAT32.
- `PORT/DIR` is relative to the ports folder (no `..`, no leading `/`).

## Where it is installed

The card build puts `multiboot-autoinstall` and the card's `autoinstall.json` side by side
on every OS (`--plan` prints the list too):

| OS                       | Path                                                                                  |
| ------------------------ | ------------------------------------------------------------------------------------- |
| ArkOS, dArkOS, MustardOS | `/usr/local/bin/multiboot-autoinstall`                                                |
| AmberELEC, ROCKNIX, Arch R | `/storage/bin/multiboot-autoinstall`                                                  |
| knulli, knulli2          | `/userdata/multiboot-autoinstall` (exFAT: run it with `sh` or `bash`)                 |
| BaseOS                   | root of its `BASEOS` partition (FAT32: run it with `sh`)                              |

It is a POSIX shell script, so `bash` and busybox `sh` both run it. BaseOS may not have
bash.

## From a PC

The build also writes the card's JSON to `src/autoinstall.json.generated` (git-ignored, from
the last build). With the card in a reader:

```sh
sudo sh src/multiboot-autoinstall -d /dev/sdX "Cave Story.zip"
sudo sh src/multiboot-autoinstall -d /dev/sdX -p someport/base resource.iso
```

Without `-d` it looks for the one disk with the card's disk ID (`5a3c9e71`, the same on every
card this project builds), so name the card if more than one is inserted. Use
`-c FILE` for another card's JSON, for example the copy on its knulli `SHARE` partition.
Before writing, it checks each partition's filesystem type and, where it is fixed, its label.
A JSON from a different layout is refused there and reported. The PC must be able to mount
exFAT, ext4, FAT32 and btrfs (see [Installing the tools](Installing-the-tools)).

## Where PortMaster is looked for

`autoinstall.json` lists, for each OS, the partitions and folders where PortMaster may be.
The first folder found gets the zips in its `autoinstall/` subfolder. The paths come from
PortMaster's own installer and launcher:

| OS        | Partition (label)                  | PortMaster folder on it                                         |
| --------- | ---------------------------------- | --------------------------------------------------------------- |
| AmberELEC | `GAMES` (`/storage/roms`)          | `ports/PortMaster`                                              |
| dArkOS    | `EASYROMS` (`/roms`), then root fs | `tools/PortMaster`, then `opt/system/Tools/PortMaster`          |
| ArkOS     | `ARKROMS` (`/roms`), then root fs  | `tools/PortMaster`, then `opt/system/Tools/PortMaster`          |
| knulli    | `SHARE` (`/userdata`)              | `system/.local/share/PortMaster`                                |
| knulli2   | `SHARE2` (`/userdata`)             | `system/.local/share/PortMaster`                                |
| MustardOS | `ROMS` (`/mnt/mmc`)                | `MUOS/PortMaster`                                               |
| ROCKNIX   | `GAMES`, then `STORAGE`            | `roms/ports/PortMaster` or `ports/PortMaster`, then `games-internal/roms/ports/PortMaster` or `roms/ports/PortMaster` |
| Arch R    | `ARCHR_ROMS`                       | `ports/PortMaster` (untested) |
| BaseOS    | `BASEOS`                           | `Persistent/portmaster` (spruceOS) or `Apps/PortMaster`         |

A folder reached through a symlink is skipped, because the link points into the other OS's
filesystem tree, not the one mounted by the script. If the script runs in an OS whose
partition is already mounted (for example `/userdata` in knulli), it uses that mount,
remounting it read-write if needed and back to read-only afterwards.

The ports folder (for `-p`), the same way:

| OS        | Partition (label)                  | Ports folder on it                                              |
| --------- | ---------------------------------- | --------------------------------------------------------------- |
| AmberELEC | `GAMES` (`/storage/roms`)          | `ports`                                                         |
| dArkOS    | `EASYROMS` (`/roms`)               | `ports`                                                         |
| ArkOS     | `ARKROMS` (`/roms`)                | `ports`                                                         |
| knulli    | `SHARE` (`/userdata`)              | `roms/ports`                                                    |
| knulli2   | `SHARE2` (`/userdata`)             | `roms/ports`                                                    |
| MustardOS | `ROMS` (`/mnt/mmc`)                | `ports`                                                         |
| ROCKNIX   | `GAMES`, then `STORAGE`            | `roms/ports` or `ports`, then `games-internal/roms/ports` or `roms/ports` |
| Arch R    | `ARCHR_ROMS`                       | `ports` (untested) |
| BaseOS    | `BASEOS`                           | `Roms/ports` (spruceOS) or `Data/ports`                         |

## `autoinstall.json`

One file per card, written by the build. Each `targets` line is one place to try, in order.
`kind` is `portmaster` (for zips) or `ports` (for `-p`):

```json
{
  "format": 2,
  "device": "G350",
  "table": "mbr",
  "disk_id": "5a3c9e71",
  "default": "darkos",
  "oses": ["amberelec", "darkos", "mustardos"],
  "targets": [
    {"kind": "portmaster", "os": "amberelec", "name": "AmberELEC", "part": 3, "fstype": "exfat", "label": "GAMES", "dir": "ports/PortMaster"},
    {"kind": "portmaster", "os": "darkos", "name": "dArkOS", "part": 5, "fstype": "exfat", "label": "EASYROMS", "dir": "tools/PortMaster"},
    {"kind": "portmaster", "os": "darkos", "name": "dArkOS", "part": 7, "fstype": "btrfs", "label": "", "dir": "opt/system/Tools/PortMaster"},
    {"kind": "portmaster", "os": "mustardos", "name": "MustardOS", "part": 10, "fstype": "exfat", "label": "", "dir": "MUOS/PortMaster"},
    {"kind": "ports", "os": "amberelec", "name": "AmberELEC", "part": 3, "fstype": "exfat", "label": "GAMES", "dir": "ports"},
    {"kind": "ports", "os": "darkos", "name": "dArkOS", "part": 5, "fstype": "exfat", "label": "EASYROMS", "dir": "ports"},
    {"kind": "ports", "os": "mustardos", "name": "MustardOS", "part": 10, "fstype": "exfat", "label": "", "dir": "ports"}
  ]
}
```

The script reads it with `sed`, as not every OS has `jq` or Python. Keep one target per line
if you edit it. An empty `label` is not checked: MustardOS formats its `ROMS` on first boot.
The script only reads format 2. A card built with V0.6.5 has format 1: rebuild it, or save
the JSON that `--plan` prints for the same options (same layout) and pass it with `-c`.

## Status

Tested in a Linux container on a sparse G350 card image (AmberELEC, dArkOS, MustardOS): copies,
skips, symlink check, an already-mounted read-only partition, wrong-card JSON, with bash
and busybox `sh`. `-p` tested the same way on an RGB30 image (dArkOS, knulli, ROCKNIX):
overwrite, folder merge (other files kept), ports missing on some OSes, ROCKNIX's
fallback to `STORAGE`. **Not tested on a device yet**. The ROCKNIX and BaseOS folders above are
taken from PortMaster's source and not yet checked on a card.
