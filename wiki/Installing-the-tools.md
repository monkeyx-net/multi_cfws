Requires: `sfdisk wipefs e2fsprogs btrfs-progs exfatprogs tar dd`, plus
`dosfstools` (`mkfs.vfat`) when AmberELEC is not selected (`fatlabel` with ArkOS), and `squashfs-tools`
(`unsquashfs`) with ROCKNIX. BaseOS needs `dosfstools`, and `--frontend spruceos` also `7z`. The RGB30, and the G350 with ROCKNIX or Arch R, also need
`uboot-tools` (`mkimage`). ROCKNIX on the CubeXX and the R36S, and Arch R on the R36S, need `fdtput`/`fdtget`
(`device-tree-compiler`, Arch `dtc`). The script checks for the tools it needs before it
touches the card. The commands below install everything for every combination,
plus Python 3.

Ubuntu / Debian (Ubuntu 22.04 or newer, for `exfatprogs`):

```sh
sudo apt update
sudo apt install fdisk util-linux e2fsprogs btrfs-progs exfatprogs dosfstools \
  squashfs-tools u-boot-tools device-tree-compiler parted udev eject tar coreutils python3
```

Arch Linux:

```sh
sudo pacman -Syu --needed util-linux e2fsprogs btrfs-progs exfatprogs dosfstools \
  squashfs-tools uboot-tools dtc parted systemd tar coreutils python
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
| `fdtput`, `fdtget` (ROCKNIX on CubeXX, R36S; Arch R on R36S) | `device-tree-compiler` | `dtc`          |
| `partprobe`                                       | `parted`           | `parted`           |
| `7z` (only `--frontend spruceos`)                 | `7zip` (22.04: `p7zip-full`) | `7zip`   |
| `udevadm`                                         | `udev`             | `systemd`          |
| `dd`, `tar`                                       | `coreutils`, `tar` | `coreutils`, `tar` |

Most of these are already installed on a desktop system; the ones usually missing
are `btrfs-progs`, `exfatprogs`, `squashfs-tools` and `u-boot-tools`.
