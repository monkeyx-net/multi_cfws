#!/usr/bin/env python3
"""Build a multi-boot SD card for one device (src/devices/<device>.json).

Python version of flash-dualboot.sh: same options, same card, same --plan output.
Standard library only. Device data (images, source partitions, dtbs, key pins, UUIDs)
is in src/devices/*.json; each OS's U-Boot commands are in src/boot/<os>.<bootmode>.cmd.
The file reads top to bottom in the order things happen:

  1. settings      units, sizes, loading the device file
  2. choices       command line -> which OSes, default OS, keys, boot mode
  3. layout        partition table (one Part per partition, no hidden state)
  4. per-OS code   one class per OS: its boot commands and every step it needs
  5. boot script   the shared boot.ini / boot.cmd that picks an OS by key
  6. plan          the --plan report
  7. flash         the real run, step by step
"""
from __future__ import annotations

import fnmatch
import glob
import gzip
import gzip
import hashlib
import http.client
import io
import json
import math
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import types
import urllib.request
import uuid
import zipfile
import zlib
from contextlib import contextmanager
from dataclasses import dataclass, field, replace

HERE = os.path.dirname(os.path.abspath(__file__))
IMGDIR = os.environ.get("IMGDIR") or os.path.dirname(HERE) + "/img"   # sudo IMGDIR=/path ...


# ============================================================================ 1. settings
S = 512                          # bytes per sector; all sizes below are in sectors
MIB = 2048
GIB = 1024 * MIB
GAP = 2048                       # MBR: gap before each logical partition
PLAN_TOTAL = 122070312           # --plan without a readable card: ~62.5GB
DISKID = "5a3c9e71"              # MBR disk ID; root=PARTUUID=5a3c9e71-NN

AMB_BOOT_SIZE = 2 * GIB          # partition sizes on the card (AmberELEC's are grown)
AMB_STOR_SIZE = 8 * GIB
RNX_STOR_SIZE = 8 * GIB
BOOTSEL_SIZE = 64 * MIB
RNX_ABOOT_SIZE = 48 * MIB        # CubeXX: read to 0x45000000, must end below BL31 (0x48000000)
BAS_ABOOT_SIZE = 32 * MIB        # CubeXX: BaseOS boot image (unpacked kernel: 17.6M)
RNX_DTB_SIZE = 1 * MIB           # CubeXX: read whole to 0x43000000 (below 0x44000000)
DRK_BOOT_SIZE = 100 * MIB
DRK_ROOT_SIZE = 12 * GIB
ARC_STOR_SIZE = 8 * GIB          # what Arch R itself makes it on its first boot
AND_DATA_SIZE = 16 * GIB         # andr36oid userdata: the least its own installer gives it
ARK_ROOT_SIZE = 12 * GIB         # ArkOS's own first boot grows its ext4 to ~11GB
# MustardOS BOOT/ROOTFS, knulli KNULLI and ROCKNIX's FAT partition keep their image size.

# ArkOS's BOOT and ROMS are relabelled: dArkOS mounts LABEL=BOOT and LABEL=EASYROMS,
# which ArkOS's partitions would also carry. ArkOS itself mounts by PARTUUID (its fstab
# is rewritten), nothing in it uses labels.
ARK_BOOT_LABEL = "ARKBOOT"
ARK_ROMS_LABEL = "ARKROMS"
# The same for andr36oid, which finds its partitions by GPT name, not by label.
AND_BOOT_LABEL = "ANDBOOT"
AND_ROMS_LABEL = "ANDROMS"
AND_APPS_DIR = "andr36oid-apps"  # folder on ANDROMS for the bundled .apk files
# Arch R mounts by label, and AmberELEC's and ROCKNIX's ext4 are labelled STORAGE too.
ARC_STOR_LABEL = "ARCHR_STORAGE"
ARC_ROMS_LABEL = "ARCHR_ROMS"    # the label its initramfs and tools expect

KEY_NAMES = ("Vol-", "Vol+")     # keys are handed out in this order, then extra_keys
MAX_WAIT = 30                    # --wait, seconds
KEY_FONT = f"{HERE}/keys-font.pgm"      # key picture: ASCII 32-126, 16x32 grey cells in one column
KEY_VARS = ("volminus", "volplus")


@dataclass
class Key:
    """A power-on key (or a combination: several pins held together)."""
    name: str                    # Vol-, Vol+, L1, L2 (or a combination, e.g. L1+R1)
    var: str                     # its ${key} value in boot.scr
    pins: tuple                  # GPIO numbers, all active low


@dataclass
class Settings:
    """System / Wi-Fi settings of one OS on one of its partitions (--backup / --restore).
    The backup finds the partition on the card by fstype + marker, not by number, so it
    works on any card this script built."""
    role: str                    # where --restore puts them back (MUS_ROOT, RNX_STOR, ...)
    fstype: str                  # ext4, btrfs, exfat
    marker: str                  # path only this OS's partition has, relative to its root
    paths: tuple                 # files / dirs to back up, relative to the partition root
                                 # (may contain * ? [...])
    exclude: tuple = ()          # fnmatch patterns (relative paths) left out
    prev_label: str = ""         # label the partition before it must have (which copy of an OS)


@dataclass
class Frontend:
    """A frontend for BaseOS (--frontend): the newest asset of a GitHub repo's latest release,
    unpacked to the root of BASEOS."""
    name: str
    repo: str
    asset: str                   # regex of the asset's whole name (.zip or .7z)
    marker: str                  # file that must be in it (what BaseOS looks for)
    max_size: int                # bytes, as downloaded and unpacked
    min_size: int                # sectors BASEOS needs (the frontend unpacks more on first boot)
    strip: bool = False          # everything is in one top folder, which is dropped
    skip: tuple = ()             # files left out


FRONTENDS = {
    "nextui": Frontend("NextUI", "LoveRetro/NextUI", r"NextUI-.*-all\.zip", "MinUI.zip",
                       4 * GIB * S, 3 * GIB),
    "spruceos": Frontend("spruceOS", "spruceUI/spruceOS", r"spruceV[0-9.]*\.7z",
                         "spruce/scripts/runtime.sh", 8 * GIB * S, 8 * GIB),
    # Without its logo: on its first start it would write it to "boot-resource", the default OS's.
    "slot": Frontend("Slot", "slot-cfw/slot", r"slot-v.*-h700\.zip", "System/slot",
                     1 * GIB * S, 2 * GIB, strip=True, skip=("System/bootlogo.bmp",)),
}


@dataclass
class Src:
    """A partition inside an image file (start and size in sectors). part: its number in
    the image; then start/size are read from the image's own partition table when the
    image is present (image_partitions), and the JSON values are only the fallback."""
    start: int
    size: int
    part: int = 0


@dataclass
class Device:
    """One device, read from src/devices/<key>.json. Everything tied to the device's
    images (file names, offsets, dtbs, UUIDs) lives there; see load_device for the fields."""
    key: str                     # file name: g350 / rgb30
    name: str                    # G350 / RGB30
    soc: str
    all_os: tuple                # fixed order: also the order keys are handed out
    key_pins: tuple              # Vol-, Vol+ GPIO numbers
    table: str                   # mbr / gpt
    layout: str                  # LAYOUTS key: which layout function builds the card
    uboot_sectors: tuple         # raw U-Boot area copied from the U-Boot image: [first, end)
    boot: tuple                  # rules {"if": os, "bootmode", "uboot_os", "trust", "untested"}: first match wins
    images: dict                 # os -> image file (full path)
    src: dict                    # os -> partitions copied from its image, in order (Src)
    dtb: dict                    # os -> dtb path on its boot partition
    uuids: dict                  # role -> filesystem UUID inside the image
    os_opts: dict                # os -> {setting: value} for this device's image of it
    os_boot_ini: tuple           # OSes whose BOOT gets src/boot.ini.<os>
    unique_labels: tuple         # labels that must not appear twice on the card
    numbers: tuple               # role groups on the --plan "Numbers:" line
    untested: dict               # bootmode -> OSes not yet booted that way
    env_src: tuple = ()          # env-* boot modes: [start, size] of the U-Boot env partition
    env_size: int = 0            # in the uboot_os image, and the env's size in bytes
    gpt_entries: int = 0         # GPT entry array length (0: sfdisk's 128, sectors 2-33)
    extra_keys: tuple = ()       # keys after Vol-/Vol+ for more OSes: {name, var, pins}
    copies: dict = field(default_factory=dict)   # os -> os it is a second copy of ("knulli2": "knulli")
    variants: dict = field(default_factory=dict)   # os -> fields replaced when it is selected
                                 # ("oses": the only OSes it can share the card with)
    panels: dict = field(default_factory=dict)   # --panel: board dtb folders in an OS's image (R36S)
    key_source: str = "the gpio-keys node in rk3326-g350-linux.dtb"   # boot.ini comment
    extra_key_source: str = "rk3326-g350-linux.dtb"   # @KEY_DTB@ in keys.<mode>.extra.cmd
    image_notes: tuple = ()      # (os, text): where an image's partitions differ from the JSON

    @property
    def keys(self) -> list:
        """Vol-, Vol+, then extra_keys: the order keys are handed out to the OSes."""
        vol = [Key(n, v, (p,)) for n, v, p in zip(KEY_NAMES, KEY_VARS, self.key_pins)]
        return vol + [Key(k["name"], k["var"], tuple(k["pins"])) for k in self.extra_keys]

    @property
    def gpt(self) -> bool:
        return self.table == "gpt"

    def opt(self, os_key: str, name: str, default=None):
        return self.os_opts.get(os_key, {}).get(name, default)


DEVICE_DIR = f"{HERE}/devices"
DEVICE_FIELDS = ("name", "soc", "all_os", "key_pins", "table", "layout", "uboot_sectors", "boot",
                 "images", "src", "dtb", "uuids", "os_opts", "os_boot_ini", "unique_labels",
                 "numbers", "untested")


def resolve_image(imgdir: str, name: str, nth: int = 0) -> str:
    """An image name from the JSON: a file in imgdir, or a pattern (* ? [) of which the
    newest matching file (by modification time) is used. No match: the name as given.
    nth=1: the next newest, for a second copy of an OS (the newest if there is only one)."""
    path = f"{imgdir}/{name}"
    if not any(ch in name for ch in "*?["):
        return path
    found = [f for f in glob.glob(path) if os.path.isfile(f)]
    found.sort(key=lambda f: (os.path.getmtime(f), f), reverse=True)
    return found[nth if nth < len(found) else 0] if found else path


def android_apps_zip(imgdir: str, pattern: str, image: str) -> tuple:
    """(path, note) of andr36oid's bundled apps ZIP of the image's release, "" without one.
    Two names exist: <image name>-apps.zip, or without the image's kernel suffix."""
    if not pattern:
        return "", ""
    stem = re.sub(r"\.img$", "", os.path.basename(image))
    found = sorted((f for f in glob.glob(f"{imgdir}/{pattern}") if os.path.isfile(f)), key=len)
    for f in reversed(found):
        name = os.path.basename(f)[:-len("-apps.zip")]
        if stem == name or stem.startswith(name + "-"):
            return f, ""
    if found:
        return "", f"{os.path.basename(found[0])} is not from this andr36oid image's release"
    return "", "no apps ZIP in the image folder: RetroArch and the other bundled apps are missing"


def image_partitions(path: str) -> dict:
    """Partition number -> (start, size) in sectors, from an image's MBR (primary
    partitions) or GPT. Empty if the file has neither."""
    with open(path, "rb") as f:
        mbr = f.read(S)
        if len(mbr) < S or mbr[510:512] != b"\x55\xaa":
            return {}
        ents = [struct.unpack_from("<4xB3xII", mbr, 0x1BE + 16 * i) for i in range(4)]
        if not any(t == 0xEE for t, _, _ in ents):
            return {i + 1: (start, size) for i, (t, start, size) in enumerate(ents) if t}
        f.seek(S)
        head = f.read(92)
        if head[:8] != b"EFI PART":
            return {}
        lba, count, esize = struct.unpack_from("<QII", head, 72)
        f.seek(lba * S)
        raw = f.read(count * esize)
    parts = {}
    for i in range(count):
        e = raw[i * esize:(i + 1) * esize]
        if len(e) == esize and e[:16] != bytes(16):
            first, last = struct.unpack_from("<QQ", e, 32)
            parts[i + 1] = (first, last - first + 1)
    return parts


def image_uuid(image: str, start: int):
    """UUID of the FAT32 or ext4 file system at a partition start (in sectors) inside an
    image, written as blkid does; None for anything else. Needs no root."""
    with open(image, "rb") as f:
        f.seek(start * S)
        head = f.read(2048)
    if len(head) < 2048:
        return None
    if head[82:87] == b"FAT32":
        vol = struct.unpack_from("<I", head, 67)[0]
        return f"{vol >> 16:04X}-{vol & 0xFFFF:04X}"
    if head[1024 + 56:1024 + 58] == b"\x53\xef":
        return str(uuid.UUID(bytes=head[1024 + 104:1024 + 120]))
    return None


def load_uuids(uuids: dict, src: dict, images: dict, notes: list) -> dict:
    """The JSON "uuids" (role -> file system UUID), with the image's own where the image is
    present: every ROCKNIX release has new ones, and ROCKNIX boots by them."""
    found = dict(uuids)
    for o in ALL_OSES:
        image = images.get(o.key, "")
        if not os.path.isfile(image):
            continue
        for s, role in zip(src.get(o.key, ()), o.copied):
            if role not in uuids:
                continue
            real = image_uuid(image, s.start)
            if real and real != uuids[role]:
                notes.append((o.key, f"{os.path.basename(image)} {role}: UUID {real} "
                                     f"(the JSON says {uuids[role]}; using the image's)"))
                found[role] = real
    return found


def load_src(o: str, image: str, entries: list, notes: list, copy: bool = False) -> tuple:
    """An OS's "src" entries: [start, size, note] or ["pN", start, size, note]. With "pN"
    and the image present, start/size come from the image's partition N. A bad image of a
    second copy gives () (Choices refuses it if selected), so other builds still work."""
    srcs = []
    for e in entries:
        if isinstance(e[0], str):
            srcs.append(Src(e[1], e[2], int(e[0].lstrip("p"))))
        else:
            srcs.append(Src(e[0], e[1]))
    if not any(s.part for s in srcs) or not os.path.isfile(image):
        return tuple(srcs)
    table = image_partitions(image)
    for s in srcs:
        if not s.part:
            continue
        if s.part not in table and copy:
            return ()
        if s.part not in table:
            die(f"{os.path.basename(image)} has no partition {s.part} (devices JSON src.{o})")
        start, size = table[s.part]
        if (start, size) != (s.start, s.size):
            notes.append((o, f"{os.path.basename(image)} p{s.part}: start {start}, size {size} "
                         f"(the JSON says {s.start}, {s.size}; using the image's)"))
            s.start, s.size = start, size
    return tuple(srcs)


def fat_listdir(image: str, start: int, path: str) -> dict:
    """Entries of a directory on a FAT32 file system inside an image, without mounting it
    (--plan runs without root): name -> True for a directory. start: partition start in
    sectors; path: "dir/sub" (case-insensitive, as FAT). Long names are read; {} if the
    path or the file system is not there."""
    return {k: v[0] for k, v in _fat(image, start, path).items()}


def fat_read(image: str, start: int, path: str):
    """A file's contents from a FAT32 file system inside an image (see fat_listdir);
    None if it is not there."""
    folder, _, name = path.rpartition("/")
    hit = [v for k, v in _fat(image, start, folder).items() if k.lower() == name.lower() and not v[0]]
    return _fat(image, start, folder, read=hit[0]) if hit else None


def _fat(image: str, start: int, path: str, read=None):
    """fat_listdir / fat_read: name -> (is_dir, first cluster, size), or with read=(is_dir,
    cluster, size) that file's bytes."""
    with open(image, "rb") as f:
        def at(sector, count=1):
            f.seek((start + sector) * S)
            return f.read(count * S)
        bpb = at(0)
        if len(bpb) < S or bpb[82:87] != b"FAT32":
            return {}
        bps, spc, reserved, nfats = struct.unpack_from("<HBHB", bpb, 11)
        fatsz, root = struct.unpack_from("<I4xI", bpb, 36)
        if bps != S or not spc:
            return {}
        data = data_start = reserved + nfats * fatsz

        def chain(cl):
            seen = set()
            while 2 <= cl < 0x0FFFFFF8 and cl not in seen:
                seen.add(cl)
                yield cl
                f.seek((start + reserved) * S + cl * 4)
                cl = struct.unpack("<I", f.read(4))[0] & 0x0FFFFFFF

        def entries(cl):
            out, lfn = {}, {}
            for c in chain(cl):
                raw = at(data + (c - 2) * spc, spc)
                for i in range(0, len(raw), 32):
                    e = raw[i:i + 32]
                    if e[0] == 0:
                        return out
                    if e[0] == 0xE5:
                        lfn = {}
                        continue
                    if e[11] == 0x0F:                              # long name piece
                        part = e[1:11] + e[14:26] + e[28:32]
                        lfn[e[0] & 0x1F] = part.decode("utf-16-le", "replace").split("\0")[0]
                        continue
                    if e[11] & 0x08:                               # volume label
                        lfn = {}
                        continue
                    short = e[:8].decode("latin-1").rstrip()
                    ext = e[8:11].decode("latin-1").rstrip()
                    name = "".join(lfn[k] for k in sorted(lfn)) or (short + ("." + ext if ext else ""))
                    lfn = {}
                    if name in (".", ".."):
                        continue
                    hi, lo = struct.unpack_from("<H", e, 20)[0], struct.unpack_from("<H", e, 26)[0]
                    out[name] = (bool(e[11] & 0x10), hi << 16 | lo, struct.unpack_from("<I", e, 28)[0])
            return out

        if read:
            data = b"".join(at(data_start + (c - 2) * spc, spc) for c in chain(read[1]))
            return data[:read[2]]
        cur = entries(root)
        for part in [p for p in path.split("/") if p]:
            match = [v for k, v in cur.items() if k.lower() == part.lower() and v[0]]
            if not match:
                return {}
            cur = entries(match[0][1])
        return cur


def fdt_parse(blob: bytes) -> dict:
    """A flattened device tree -> {"/path": {prop: bytes}} (no root needed)."""
    magic, _, off_struct, off_strings = struct.unpack_from(">IIII", blob, 0)
    if magic != 0xD00DFEED:
        die("not a device tree blob")
    nodes, path, pos = {}, [], off_struct
    while True:
        tok = struct.unpack_from(">I", blob, pos)[0]
        pos += 4
        if tok == 1:                                    # FDT_BEGIN_NODE
            end = blob.index(b"\0", pos)
            path.append(blob[pos:end].decode())
            pos = (end + 4) & ~3
            nodes["/" + "/".join(path[1:])] = {}
        elif tok == 2:                                  # FDT_END_NODE
            path.pop()
        elif tok == 3:                                  # FDT_PROP
            size, nameoff = struct.unpack_from(">II", blob, pos)
            name = blob[off_strings + nameoff:blob.index(b"\0", off_strings + nameoff)].decode()
            nodes["/" + "/".join(path[1:])][name] = blob[pos + 8:pos + 8 + size]
            pos = (pos + 8 + size + 3) & ~3
        elif tok == 9:                                  # FDT_END
            return nodes
        elif tok != 4:                                  # FDT_NOP
            die(f"bad device tree token {tok}")


def fdt_rename_node(blob: bytes, path: str, new: str) -> bytes:
    """Renames the node at path (fdtput can't). Only the struct block changes size; the
    header's offsets and sizes are rewritten (mem_rsvmap before struct, strings after)."""
    magic, _, off_struct, off_strings, off_rsv, version, _, _, size_strings, size_struct = \
        struct.unpack_from(">10I", blob, 0)
    if magic != 0xD00DFEED or version < 17 or not off_rsv < off_struct < off_strings:
        die("unsupported device tree blob")
    out, names, pos, found = bytearray(), [], off_struct, False
    while True:
        tok = struct.unpack_from(">I", blob, pos)[0]
        if tok == 1:                                    # FDT_BEGIN_NODE
            end = blob.index(b"\0", pos + 4)
            names.append(blob[pos + 4:end].decode())
            nxt = (end + 4) & ~3
            if "/" + "/".join(names[1:]) == path:
                found = True
                raw = new.encode() + b"\0"
                out += blob[pos:pos + 4] + raw + b"\0" * (-len(raw) % 4)
            else:
                out += blob[pos:nxt]
        else:
            if tok == 2:                                # FDT_END_NODE
                names.pop()
                nxt = pos + 4
            elif tok == 3:                              # FDT_PROP
                nxt = (pos + 12 + struct.unpack_from(">I", blob, pos + 4)[0] + 3) & ~3
            elif tok in (4, 9):                         # FDT_NOP, FDT_END
                nxt = pos + 4
            else:
                die(f"bad device tree token {tok}")
            out += blob[pos:nxt]
            if tok == 9:
                break
        pos = nxt
    if not found:
        die(f"no {path} in the device tree")
    strings = blob[off_strings:off_strings + size_strings]
    head = bytearray(blob[:off_struct])
    new_strings = off_struct + len(out)
    struct.pack_into(">I", head, 4, new_strings + len(strings))         # totalsize
    struct.pack_into(">I", head, 12, new_strings)                       # off_dt_strings
    struct.pack_into(">I", head, 36, len(out))                          # size_dt_struct
    return bytes(head + out + strings)


# A stock (vendor 4.4) dtb's DSI panel -> ROCKNIX's "rocknix,generic-dsi" panel_description,
# as ROCKNIX's /usr/libexec/generic-dsi/importpanel.py does (GPL-2.0-or-later, ROCKNIX;
# ported to the standard library; its dtbo output, without comments). ROCKNIX applies it
# as overlays/mipi-panel.dtbo; dArkOS's U-Boot cannot apply overlays, so the script writes
# the two properties into a copy of ROCKNIX's dtb instead (panel_dtb).
PANEL_TARGETS = ("/dsi@ff450000/panel@0", "/dsi@fe060000/panel@0")


def panel_description(stock: bytes) -> tuple:
    """(target node path, panel_description lines)."""
    dt = fdt_parse(stock)
    target = next((t for t in PANEL_TARGETS if t in dt), None)
    if not target:
        die("no DSI panel node in the stock dtb")
    panel = dt[target]

    def u32(props, name, default=None):
        if name not in props:
            if default is None:
                die(f"stock dtb panel: no {name}")
            return default
        return struct.unpack(">I", props[name][:4])[0]

    delays = ",".join(str(u32(panel, n, 50)) for n in
                      ("prepare-delay-ms", "reset-delay-ms", "init-delay-ms", "enable-delay-ms")) + ",20"
    fmt = ["rgb888", "rgb666", "rgb666_packed", "rgb565"][u32(panel, "dsi,format", 0)]
    lanes, flags = u32(panel, "dsi,lanes"), u32(panel, "dsi,flags") | 0x0400
    tpath = f"{target}/display-timings"
    if tpath not in dt:
        die("stock dtb panel: no display-timings")
    native = u32(dt[tpath], "native-mode", 0)
    modes, orig_def_fps = {}, None
    for path in [k for k in dt if k.startswith(tpath + "/") and k.count("/") == tpath.count("/") + 1]:
        m = dt[path]
        clock = round(u32(m, "clock-frequency") / 1000)
        hor = [u32(m, n) for n in ("hactive", "hfront-porch", "hsync-len", "hback-porch")]
        ver = [u32(m, n) for n in ("vactive", "vfront-porch", "vsync-len", "vback-porch")]
        fps = clock * 1000 / (sum(hor) * sum(ver))
        if fps not in modes:
            modes[fps] = {"clock": clock, "hor": hor, "ver": ver}
        if u32(m, "phandle", 0) == native:
            orig_def_fps = fps
    if "width-mm" not in panel or "height-mm" not in panel:
        die("stock dtb panel: no width-mm/height-mm")
    acc = [f"G size={u32(panel, 'width-mm')},{u32(panel, 'height-mm')} delays={delays} "
           f"format={fmt} lanes={lanes} flags=0x{flags:x}"]

    def absfrac(x):
        return abs(x - round(x))

    def_fps = orig_def_fps or 60
    common = [50 / 1.001, 50, 50.0070, 54.8766, 57.5, 59.7275, 60 / 1.001, 60, 60.0988, 75.47, 90, 120]
    for targetfps in [orig_def_fps] + [f for f in common if f != orig_def_fps]:
        if not targetfps:
            continue
        greater = [f for f in modes if f >= targetfps]
        if not greater:
            base, clock = modes[max(modes)], None
        else:
            base = modes[min(greater)]
            clock = base["clock"]
        hor, ver = base["hor"].copy(), base["ver"].copy()
        htotal, vtotal = sum(hor), sum(ver)
        perfect = targetfps * htotal * vtotal / 1000
        if not clock or clock > 1.25 * perfect:
            clock = math.ceil(perfect / 10) * 10
        options = [(absfrac(cl * 1000 / targetfps / vt), cl, vt)
                   for vt in range(vtotal, round(vtotal * 1.25) + 1)
                   for cl in range(clock, round(1.25 * perfect), 10)
                   if htotal <= cl * 1000 / targetfps / vt < htotal * 1.05]
        if not options:
            acc.append(f"# failed to find mode for fps={targetfps:.6f} c={clock} h={htotal} v={vtotal}")
            continue
        _, newclock, newvtotal = min(options)
        newhtotal = round(newclock * 1000 / targetfps / newvtotal)
        hor[2] += newhtotal - htotal
        ver[2] += newvtotal - vtotal
        default = " default=1" if targetfps == def_fps else ""
        acc.append(f"M clock={newclock} horizontal={','.join(map(str, hor))} "
                   f"vertical={','.join(map(str, ver))}{default}")
    seq = panel.get("panel-init-sequence", b"")
    while seq:
        wait, size = seq[1], seq[2]
        data, seq = seq[3:3 + size], seq[3 + size:]
        acc.append(f"I seq={data.hex()}" + (f" wait={wait}" if wait else ""))
    return target, acc


def load_device(key: str, imgdir: str) -> Device:
    """src/devices/<key>.json -> Device. Keys starting with "_" are comments."""
    path = f"{DEVICE_DIR}/{key}.json"
    try:
        with open(path) as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        die(f"cannot read {path}: {e}")
    missing = [k for k in DEVICE_FIELDS if k not in d]
    if missing:
        die(f"{path}: missing {', '.join(missing)}")
    d = {k: v for k, v in d.items() if not k.startswith("_")}
    images = {o: resolve_image(imgdir, f) for o, f in d["images"].items()}
    # A second copy has its original's data and the next newest image (or its own "images").
    for o, orig in d.get("copies", {}).items():
        images.setdefault(o, resolve_image(imgdir, d["images"][orig], 1))
        for k in ("src", "dtb", "os_opts"):
            if orig in d[k]:
                d[k] = {o: d[k][orig], **d[k]}
    notes = []
    src = {o: load_src(o, images.get(o, ""), parts, notes, o in d.get("copies", {}))
           for o, parts in d["src"].items()}
    uuids = load_uuids(d["uuids"], src, images, notes)
    dev = Device(key=key, **{**d,
        "all_os": tuple(d["all_os"]), "key_pins": tuple(d["key_pins"]),
        "uboot_sectors": tuple(d["uboot_sectors"]), "boot": tuple(d["boot"]),
        "extra_keys": tuple(d.get("extra_keys", ())),
        "env_src": tuple(d.get("env_src", ())),
        "images": images,
        "src": src, "uuids": uuids,
        "os_boot_ini": tuple(d["os_boot_ini"]), "unique_labels": tuple(d["unique_labels"]),
        "numbers": tuple(tuple(g) for g in d["numbers"]), "image_notes": tuple(notes)})
    for o in dev.all_os:
        if o not in dev.images or o not in dev.src:
            die(f"{path}: {o} has no image or src")
    if dev.table not in ("mbr", "gpt"):
        die(f"{path}: table must be mbr or gpt")
    if not dev.boot or "if" in dev.boot[-1]:
        die(f"{path}: the last boot rule must have no \"if\"")
    if any(r["bootmode"].startswith("env-") for r in dev.boot) and not (dev.env_src and dev.env_size):
        die(f"{path}: env-* boot modes need env_src and env_size")
    return dev


def device_keys() -> list:
    """Every src/devices/*.json, the default device first."""
    keys = sorted(os.path.basename(p)[:-5] for p in glob.glob(f"{DEVICE_DIR}/*.json"))
    return [DEFAULT_DEVICE] + [k for k in keys if k != DEFAULT_DEVICE]


DEFAULT_DEVICE = "g350"


# ---------------------------------------------------------------------------- helpers
def die(msg: str):
    sys.stderr.write(f"\033[1;31mERROR: {msg}\033[0m\n")
    sys.exit(1)


def log(msg: str):
    print(f"\n\033[1;32m==> {msg}\033[0m")


def hx(n: int) -> str:
    """U-Boot parses the part of "dev:part" as hex."""
    return format(n, "x")


def hsize(sectors: int) -> str:
    if sectors >= 2 * 1024 * 1024:
        return f"{sectors / 2097152:.1f}G"
    return f"{sectors // 2048}M"


def fill(text: str, **values) -> str:
    """Replace @NAME@ placeholders; every placeholder in text must be given."""
    missing = set(re.findall(r"@([A-Z][A-Z0-9_]*)@", text)) - set(values)
    if missing:
        die(f"internal: no value for {', '.join(sorted(missing))}")
    for name, value in values.items():
        text = text.replace(f"@{name}@", str(value))
    return text


def run(cmd: list, check: bool = True, **kw) -> subprocess.CompletedProcess:
    """Run a command, its output going to the terminal unless redirected in kw."""
    sys.stdout.flush()
    try:
        r = subprocess.run(cmd, **kw)
    except FileNotFoundError:
        if check:
            die(f"missing tool: {cmd[0]}")
        return subprocess.CompletedProcess(cmd, 127, "", "")
    if check and r.returncode != 0:
        die(f"command failed (exit {r.returncode}): {' '.join(map(str, cmd))}")
    return r


def output(cmd: list, check: bool = True) -> str:
    return run(cmd, check, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout


def need_file(path: str):
    if not os.path.isfile(path):
        die(f"missing {path} (image layout changed?)")


def rm_f(*paths: str):
    for p in paths:
        if os.path.lexists(p):
            os.remove(p)


def grep_n(path: str, regex: str) -> list:
    """Lines of a file matching regex, as grep -n prints them."""
    with open(path, errors="surrogateescape") as f:
        return [f"{i}:{line.rstrip(chr(10))}" for i, line in enumerate(f, 1) if re.search(regex, line)]


# ============================================================================ 2. choices
def usage() -> str:
    devs = [load_device(k, IMGDIR) for k in device_keys()]
    lines = [
        "Build a multi-boot SD card for the " + " or the ".join(f"{d.name} ({d.soc})" for d in devs) + ".",
        f"Usage: sudo python3 src/flash-dualboot.py [--device {'|'.join(d.key for d in devs)}] "
        "--os LIST [--default OS] [--panel NAME] [--restore DIR] [--wait SECONDS] [--pmamber] [--frontend NAME] [--plan] [/dev/sdX]",
        "       sudo python3 src/flash-dualboot.py --backup DIR [/dev/sdX]",
    ]
    for i, d in enumerate(devs):
        first = "  --device   " if i == 0 else "             "
        lines.append(f"{first}{d.key}{' (default)' if i == 0 else ''}: {', '.join(d.all_os)}")
    lines.append("             Always needed (U-Boot source, even if not in --os):")
    for d in devs:
        rule = d.boot[-1]
        extra = "".join(f" (the {r['uboot_os']} image instead when {r['if']} is selected)"
                        for r in d.boot[:-1])
        lines.append(f"               {d.key}: the {rule['uboot_os']} image{extra}")
    lines += [
        "  --os       required: comma list naming 2 or more of the device's OSes (up to one more than its keys)",
        "  --default  OS that boots with no key held (default: darkos if selected, else the first --os entry)",
        "  --plan     print the partition layout, key mapping and boot script, then exit (no root, no writes)",
        "  --backup DIR   copy each OS's system and Wi-Fi settings (not saves) from a card built by",
        "             this script into DIR/<os>.tar.gz, then exit (read-only; no --os needed)",
        "  --restore DIR  put those settings back on the new card, for the --os that have one",
        f"  --wait SECONDS  pause (1 to {MAX_WAIT}) before the keys are read, to choose from the key picture",
        "             (only on cards that show it: R36S, and G350 without archr or rocknix, or with android)",
        "  --pmamber  download the latest PortMaster release and install it in AmberELEC's roms/ports",
        "             (only with amberelec in --os; needs an internet connection)",
        f"  --frontend {'|'.join(FRONTENDS)}",
        "             download that frontend's latest release and install it on BaseOS's partition",
        "             (only with baseos in --os; kept in img/ for the next build)",
        "  --panel NAME  board/panel dtb (needed by devices with several boards; --plan lists them):",
        *(f"             {d.key}: a folder of {d.panels['dir']}/ on the {d.panels['os']} image's BOOT"
          for d in devs if d.panels),
        "The target defaults to /dev/sdb. ERASES THE WHOLE TARGET DEVICE.",
    ]
    return "\n".join(lines) + "\n"


def parse_args(argv: list) -> dict:
    opts = {"device": DEFAULT_DEVICE, "os": "", "default": "", "plan": False, "dev": "/dev/sdb",
            "backup": "", "restore": "", "wait": "", "pmamber": False, "frontend": "", "panel": ""}
    valued = ("--device", "--os", "--default", "--backup", "--restore", "--wait", "--frontend", "--panel")
    args = list(argv)
    while args:
        a = args.pop(0)
        name, eq, value = a.partition("=")
        if name in valued and eq:
            opts[name[2:]] = value
        elif a in valued:
            if not args:
                die(f"{a} needs a value")
            opts[a[2:]] = args.pop(0)
        elif a in ("--plan", "--pmamber"):
            opts[a[2:]] = True
        elif a in ("-h", "--help"):
            print(usage(), end="")
            sys.exit(0)
        elif a.startswith("-"):
            die(f"unknown option: {a} (see --help)")
        else:
            opts["dev"] = a
    return opts


class Choices:
    """What the command line asks for, checked: device, OSes, default OS, keys, boot mode."""

    def __init__(self, opts: dict):
        self.plan = opts["plan"]
        self.pmamber = opts["pmamber"]               # --pmamber: PortMaster on AmberELEC
        self.portmaster = ("", b"")                  # its release tag and zip (preflight)
        self.frontend = None                         # --frontend: a Frontend for BaseOS
        self.frontend_file = ("", "")                # its release tag and archive (preflight)
        self.restore = opts["restore"]               # --restore DIR (settings backup)
        self.dev = opts["dev"]                       # target block device
        key = opts["device"].lower()
        if key not in device_keys():
            die(f"unknown --device '{key}' (choose from: {' '.join(device_keys())})")
        d = self.device = load_device(key, IMGDIR)
        all_os = " ".join(d.all_os)
        if not opts["os"]:
            die(f"--os is required: name 2 to {len(d.keys) + 1} of: {all_os} (see --help)")

        self.user_os = []                            # in the order given, deduplicated
        for o in opts["os"].lower().split("\n")[0].split(","):
            o = re.sub(r"[ \t\n\v\f\r]", "", o)
            if not o:
                continue
            if o not in d.all_os:
                die(f"unknown OS '{o}' for {d.key} (choose from: {all_os})")
            if o not in self.user_os:
                self.user_os.append(o)
        # An OS that needs another card layout (andr36oid: GPT on the R36S) changes the
        # device's fields for the whole card.
        for o, fields in d.variants.items():
            if self.sel(o):
                d = self.device = replace(d, **{k: v for k, v in fields.items() if k != "oses"})
                bad = [osname(x) for x in self.user_os if x not in fields.get("oses", d.all_os)]
                if bad:
                    die(f"{osname(o)} can't share a {d.name} card with {', '.join(bad)} yet "
                        f"(only with: {' '.join(x for x in fields['oses'] if x != o)})")
        for o, orig in d.copies.items():
            if self.sel(o) and not self.sel(orig):
                die(f"{o} is a second {orig}: add {orig} to --os too")
            if self.sel(o) and not d.src[o]:
                die(f"{o}: {d.images[o]} is not a usable {orig} image (its partitions are missing)")
        if self.pmamber and not self.sel("amberelec"):
            die("--pmamber installs PortMaster for AmberELEC: add amberelec to --os")
        if opts["frontend"]:
            name = opts["frontend"].lower()
            if name not in FRONTENDS:
                die(f"unknown --frontend '{name}' (choose from: {' '.join(FRONTENDS)})")
            if not self.sel("baseos"):
                die("--frontend installs a frontend for BaseOS: add baseos to --os (--device cubexx)")
            self.frontend = FRONTENDS[name]
        self.panel = self.check_panel(opts["panel"])   # --panel: board dtb folder (R36S)
        # The board folder's own boot.ini (dArkOSen has one per board: its dtb name and
        # kernel arguments differ); "" if the folder has none or the image is missing.
        ini = self.panel_file("boot.ini") if self.panel else None
        self.panel_ini = ini.decode("utf-8", "replace").replace("\r", "") if ini else ""
        if self.panel and self.sel("android") and not self.android_profile:
            die(f"{osname('android')} has no profile for --panel '{self.panel}' (choose from: "
                f"{', '.join(d.opt('android', 'profiles', {}))})")
        max_os = len(d.keys) + 1
        if len(self.user_os) < 2:
            die(f"--os needs at least 2 of: {all_os}")
        if len(self.user_os) > max_os:
            die(f"--os takes at most {max_os} OSes (no key, {', '.join(k.name for k in d.keys)})")

        self.default = opts["default"].lower()
        if not self.default:
            self.default = "darkos" if self.sel("darkos") else self.user_os[0]
        if not self.sel(self.default):
            die(f"--default {self.default} is not one of the selected OSes ({' '.join(self.user_os)})")

        # Keys: the default OS gets no key; the others, in all_os order, get Vol- then Vol+.
        # An OS that can't start while Vol- is held (no_volminus) swaps with the next one, or
        # gets Vol+ when it is the only one with a key.
        self.key_os = [o for o in d.all_os if self.sel(o) and o != self.default]
        keys = d.keys
        if OS_BY_KEY[self.key_os[0]].no_volminus:
            if len(self.key_os) > 1:
                self.key_os[:2] = self.key_os[1::-1]
            else:
                keys = keys[1:]
        self.key_pairs = list(zip(keys, self.key_os))      # [(Key, OS key)]

        # Boot mode (which U-Boot runs, and what it reads from p1), from the device's
        # boot rules (first match wins):
        #   ini       G350: dArkOS's Hardkernel U-Boot 2017.09 runs boot.ini.
        #   scr-g350  G350 with ROCKNIX: ROCKNIX's mainline U-Boot 2025.10 runs boot.scr.
        #             (The Hardkernel U-Boot crashes ROCKNIX's mainline kernel.)
        #             With Arch R the same, even without ROCKNIX on the card.
        #   scr-rgb30 RGB30: knulli's mainline U-Boot runs boot.scr.
        rule = next(r for r in d.boot if "if" not in r or self.sel(r["if"]))
        self.bootmode, self.uboot_os = rule["bootmode"], rule["uboot_os"]
        self.uboot_img = d.images[self.uboot_os]
        # "trust": {"os", "sectors": [first, end)}: that part of the U-Boot area (the ARM
        # trusted firmware, BL31) from another image, written over the uboot_os one's (R36S).
        self.trust = rule.get("trust")
        # --wait: seconds between the key picture (key_logo) and reading the keys; "" = none
        self.wait = opts["wait"]
        if self.wait:
            if not re.fullmatch(r"[0-9]{1,2}", self.wait) or not 1 <= int(self.wait) <= MAX_WAIT:
                die(f"--wait takes whole seconds, 1 to {MAX_WAIT}")
            self.wait = str(int(self.wait))
            if self.bootmode != "ini":
                die("--wait is only for cards that show the key picture at power-on "
                    f"(not with the {osname(self.uboot_os)} U-Boot this card uses)")
        self.untested = rule.get("untested", d.untested.get(self.bootmode, ()))   # OSes

        self.total = 0          # card size in sectors (set by check_plan / preflight)
        self.lay: Layout        # set by make_layout
        self.mnt = ""           # mount directory during the real run

    def sel(self, os_key: str) -> bool:
        return os_key in self.user_os

    def panels(self) -> list:
        """Board folders (--panel) in the panels image's BOOT partition (read without
        mounting); [] if the image is not there."""
        p = self.device.panels
        img, src = self.device.images[p["os"]], self.device.src[p["os"]][0]
        if not os.path.isfile(img):
            return []
        return sorted(k for k, is_dir in fat_listdir(img, src.start, p["dir"]).items() if is_dir)

    def check_panel(self, name: str) -> str:
        d = self.device
        if not d.panels:
            if name:
                die(f"--panel is only for devices with several boards ({d.name} has one dtb)")
            return ""
        found = self.panels()
        listing = "\n  ".join(found) or f"(none: {d.images[d.panels['os']]} not found or no {d.panels['dir']}/)"
        if not name:
            die(f"--panel is required on the {d.name}: one of\n  {listing}")
        if found and name not in found:
            die(f"unknown --panel '{name}' for the {d.name}: one of\n  {listing}")
        return name

    @property
    def android_profile(self) -> str:
        """andr36oid's profile folder (on its BOOT): the device's, or the --panel board's;
        "" if none."""
        return (self.device.opt("android", "profile", "")
                or self.device.opt("android", "profiles", {}).get(self.panel, ""))

    @property
    def amb_p1(self) -> bool:
        """AmberELEC's FAT partition is p1 and holds the shared boot script (MBR layout);
        otherwise p1 is a BOOTSEL of its own."""
        return self.sel("amberelec") and not self.device.gpt

    @property
    def panel_dir(self) -> str:
        """The chosen board's folder on the panels image's BOOT partition."""
        return f"{self.device.panels['dir']}/{self.panel}"

    def panel_file(self, name: str):
        """A file of the chosen board's folder (bytes), or None."""
        p = self.device.panels
        img, src = self.device.images[p["os"]], self.device.src[p["os"]][0]
        if not os.path.isfile(img):
            return None
        return fat_read(img, src.start, f"{self.panel_dir}/{name}")

    def dtb(self, os_key: str) -> str:
        """The dtb an OS boots with: Device.dtb, or for the --panel OSes the one the
        board folder's boot.ini loads."""
        if self.panel and os_key in self.device.panels["for"]:
            m = re.search(r"\$\{dtb_loadaddr\}\s+(\S+)", self.panel_ini)
            if m:
                return m[1]
        if self.panel and self.device.opt(os_key, "panel_dtb"):
            return self.device.opt(os_key, "panel_dtb")      # panel_dtb writes it
        return self.device.dtb.get(os_key, "")

    @property
    def scr(self) -> bool:
        """boot.scr modes: boot.cmd on BOOTSEL, compiled with mkimage, with multiboot-next."""
        return self.bootmode.startswith("scr-")

    @property
    def oses(self) -> list:
        """The selected OS objects, in the order the flashing steps handle them."""
        return [o for o in ALL_OSES if self.sel(o.key)]

    def images(self) -> list:
        """Image files the run reads: the U-Boot source first."""
        imgs = [self.uboot_img]
        order = ("darkos", "amberelec", "arkos", "mustardos", "rocknix", "knulli", "knulli2", "baseos", "android",
                 "archr")
        imgs += [self.device.images[o] for o in order
                 if self.sel(o) and self.device.images[o] not in imgs]
        # G350 ArkOS boots with dArkOS's G350 dtb, copied from the dArkOS image; --panel
        # files (and AmberELEC's dtb on the R36S) come from it too.
        if (((self.sel("arkos") and self.device.opt("arkos", "dtb_from_darkos")) or self.device.panels)
                and self.device.images["darkos"] not in imgs):
            imgs.append(self.device.images["darkos"])
        return imgs

    # Partition numbers and device paths
    def n(self, role: str) -> int:
        return self.lay.n[role]

    def path(self, num: int) -> str:
        """/dev/sdb + N, or /dev/mmcblk0 + pN."""
        if any(s in self.dev for s in ("mmcblk", "nvme", "loop")):
            return f"{self.dev}p{num}"
        return f"{self.dev}{num}"

    def part(self, role: str) -> str:
        return self.path(self.n(role))

    def partuuid(self, num: int) -> str:
        """MBR: disk ID + N in hex. GPT: a fixed GUID ending in N."""
        if self.device.gpt:
            return f"{DISKID}-0000-4000-8000-{num:012x}"
        return f"{DISKID}-{num:02x}"


# ============================================================================ 3. layout
@dataclass
class Part:
    num: int
    shown: str                   # size as shown in the layout listing
    desc: str
    rom: bool = False            # exFAT ROM partition (wiped before mkfs)
    extended: bool = False

    def line(self) -> str:
        return f"p{str(self.num):<3} {self.shown:>7}  {self.desc}"


class Layout:
    """Builds the sfdisk script one partition at a time, keeping its own position."""

    def __init__(self, c: Choices, header: str, first_logical: int, gap: int, rom_sizes):
        """rom_sizes None: a dry run that only adds up the fixed partitions (ROMs are 0)."""
        self.c = c
        self.sfdisk = header
        self.parts: list = []    # in listing order (MBR extended partition included)
        self.n: dict = {}        # role -> partition number, e.g. n["DRK_BOOT"]
        self.pos = c.device.uboot_sectors[1]   # next free sector: right after U-Boot
        self.next_num = first_logical
        self.gap = gap
        self.rom_sizes = rom_sizes

    def rom_size(self) -> int:
        """Size of the next ROM partition; the last one takes the remainder."""
        return 0 if self.rom_sizes is None else self.rom_sizes.pop(0)

    def _add(self, sfd: str, part: Part, role: str, size: int):
        self.sfdisk += sfd + "\n"
        self.parts.append(part)
        if role:
            self.n[role] = part.num
        self.pos += size

    def primary(self, num, size, typ, desc, role="", rom=False, bootable=False):
        sfd = f"start={self.pos}, size={size}, type={typ}" + (", bootable" if bootable else "")
        self._add(sfd, Part(num, hsize(size), desc, rom), role, size)

    def extended(self, num):
        self._add(f"start={self.pos}, type=5", Part(num, "", "extended", extended=True), "", 0)

    def logical(self, size, typ, desc, role="", rom=False):
        """MBR logical partition; size None fills the rest of the card."""
        self.pos += self.gap
        if size is None:
            size = 0 if self.rom_sizes is None else self.c.total - self.pos
            sfd, shown = f"start={self.pos}, type={typ}", "~" + hsize(size)
        else:
            sfd, shown = f"start={self.pos}, size={size}, type={typ}", hsize(size)
        num, self.next_num = self.next_num, self.next_num + 1
        self._add(sfd, Part(num, shown, desc, rom), role, size)

    def gpt(self, size, typ, name, desc, role="", rom=False, bootable=False, num=None):
        """num: a fixed number (they need not follow the order on the card, and may leave
        holes); without it the next one."""
        given = num is not None
        if not given:
            num, self.next_num = self.next_num, self.next_num + 1
        sfd = ((f"p{num} : " if given else "") + f'start={self.pos}, size={size}, type={typ}, uuid={self.c.partuuid(num)}, name="{name}"'
               + (', attrs="LegacyBIOSBootable"' if bootable else ""))
        self._add(sfd, Part(num, hsize(size), desc, rom), role, size)

    def numbered(self) -> list:
        """Every partition that must exist afterwards (not the extended one)."""
        return [p.num for p in self.parts if not p.extended]


T_DATA = "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7"    # GPT "Microsoft basic data" (FAT, exFAT)
T_LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"   # GPT Linux filesystem


def table_end(d: Device) -> int:
    """First sector after the partition table (MBR: sector 0; GPT: header + entry array)."""
    if d.table != "gpt":
        return 1
    return 2 + (((d.gpt_entries or 128) * 128) + S - 1) // S


def make_layout(c: Choices) -> Layout:
    d = c.device
    if d.layout not in LAYOUTS:
        die(f"unknown layout '{d.layout}' in src/devices/{d.key}.json (choose from: {' '.join(LAYOUTS)})")
    if not d.gpt:
        gap, end = GAP, c.total
        header, first = f"label: dos\nlabel-id: 0x{DISKID}\nunit: sectors\n\n", 5
    else:
        gap = 0                                    # GPT: no extended partition, no gaps
        end = (c.total - 34) // MIB * MIB          # keep the last 33 sectors for the backup GPT
        # A short entry array leaves sector 16 on for a boot0 the firmware rewrites (CubeXX).
        length = f"table-length: {d.gpt_entries}\n" if d.gpt_entries else ""
        header, first = f"label: gpt\nlabel-id: {c.partuuid(0)}\n{length}unit: sectors\n\n", 1
    # Space left for ROM partitions is split equally between the selected OSes. The fixed
    # partitions (and MBR gaps) are added up by a dry run of the layout with empty ROMs.
    dry = Layout(c, header, first, gap, None)
    LAYOUTS[d.layout](c, dry)
    free = end - dry.pos
    nrom = len(c.user_os)
    rom = free // nrom // MIB * MIB
    last = (free - (nrom - 1) * rom) // MIB * MIB
    if not rom > 2 * GIB:
        need = dry.pos + nrom * (2 * GIB + MIB) + (c.total - end)
        die(f"card too small ({hsize(c.total)}): {', '.join(c.user_os)} need at least {hsize(need)} "
            "(each OS's ROM partition at least 2G)")
    if c.frontend and rom < c.frontend.min_size:
        die(f"card too small: {c.frontend.name} needs a BaseOS partition of at least "
            f"{hsize(c.frontend.min_size)}, this card leaves {hsize(rom)} per OS")
    rom_sizes = [rom] * (nrom - 1) + [last]

    lay = Layout(c, header, first, gap, rom_sizes)
    LAYOUTS[d.layout](c, lay)
    if d.gpt_entries and len(lay.numbered()) > d.gpt_entries:
        die(f"{len(lay.numbered())} partitions, but the {d.name} GPT holds {d.gpt_entries}")
    if lay.pos > end:
        die(f"layout overflows the card ({lay.pos} > {end} sectors)")
    return lay


def layout_g350(c: Choices, lay: Layout):
    """MBR. Logical partitions always start at p5, in the order knulli, dArkOS, ArkOS,
    ROCKNIX, Arch R, MustardOS."""
    src = c.device.src
    lay.n["BOOTSEL"] = 1                     # U-Boot reads boot.ini / boot.scr from p1
    bootfile = "boot.ini" if c.bootmode == "ini" else "boot.scr"
    if c.sel("amberelec"):
        # p3 must be AmberELEC's games partition: its initramfs (inside KERNEL) mounts the
        # first of mmcblk1p3/mmcblk1p1/mmcblk1/mmcblk0p3 at /storage/roms. U-Boot reads
        # boot.ini from p1, so AmberELEC's FAT partition stays p1.
        lay.primary(1, AMB_BOOT_SIZE, "c", f"FAT32 AMBRELC: AmberELEC KERNEL/SYSTEM + shared {bootfile}",
                    "AMB_BOOT", bootable=True)
        lay.primary(2, AMB_STOR_SIZE, "83", "ext4 STORAGE: AmberELEC /storage", "AMB_STOR")
        lay.primary(3, lay.rom_size(), "7", "exFAT GAMES: AmberELEC roms", "AMB_ROMS", rom=True)
        lay.extended(4)
    else:
        # No AmberELEC: a small FAT partition only holds the shared boot.ini and logo.bmp
        # (or boot.scr with the ROCKNIX U-Boot).
        what = "shared boot.ini + logo.bmp" if c.bootmode == "ini" else "shared boot.scr"
        lay.primary(1, BOOTSEL_SIZE, "c", f"FAT32 BOOTSEL: {what}", bootable=True)
        lay.extended(2)
    if c.sel("knulli"):
        # knulli-part takes /userdata as "boot partition + 1" and parses one digit only,
        # so knulli comes first: p5/p6.
        lay.logical(src["knulli"][0].size, "c", "FAT KNULLI: knulli boot + squashfs", "KNU_BOOT")
        lay.logical(lay.rom_size(), "7", "exFAT SHARE: knulli /userdata (roms)", "KNU_SHARE", rom=True)
    if c.sel("knulli2"):                         # same rule: p7/p8
        lay.logical(src["knulli2"][0].size, "c", "FAT KNULLI2: knulli2 boot + squashfs", "KNU2_BOOT")
        lay.logical(lay.rom_size(), "7", "exFAT SHARE2: knulli2 /userdata (roms)", "KNU2_SHARE", rom=True)
    if c.sel("darkos"):
        # dArkOS mounts LABEL=EASYROMS, so its roms can live in a logical partition.
        lay.logical(lay.rom_size(), "7", "exFAT EASYROMS: dArkOS roms", "DRK_ROMS", rom=True)
        lay.logical(DRK_BOOT_SIZE, "c", "FAT BOOT: dArkOS /boot", "DRK_BOOT")
        lay.logical(DRK_ROOT_SIZE, "83", "btrfs ROOTFS: dArkOS root", "DRK_ROOT")
    if c.sel("arkos"):
        # ArkOS boots by PARTUUID and mounts by PARTUUID (fstab rewritten in ArkOS.prepare).
        lay.logical(src["arkos"][0].size, "c", f"FAT {ARK_BOOT_LABEL}: ArkOS /boot", "ARK_BOOT")
        lay.logical(ARK_ROOT_SIZE, "83", "ext4 root: ArkOS root", "ARK_ROOT")
        lay.logical(lay.rom_size(), "7", f"exFAT {ARK_ROMS_LABEL}: ArkOS roms", "ARK_ROMS", rom=True)
    if c.sel("rocknix"):
        # ROCKNIX boots by filesystem UUID (set in boot.scr) and finds its games
        # partition through system.gamesdevice (set in Rocknix.prepare).
        lay.logical(src["rocknix"][0].size, "c", "FAT ROCKNIX: ROCKNIX KERNEL/SYSTEM", "RNX_BOOT")
        lay.logical(RNX_STOR_SIZE, "83", "ext4 STORAGE: ROCKNIX /storage", "RNX_STOR")
        lay.logical(lay.rom_size(), "7", "exFAT GAMES: ROCKNIX roms", "RNX_ROMS", rom=True)
    if c.sel("archr"):
        # Arch R expects STORAGE on p3 and its roms on p4: archr.mount-storage.sh fixes that.
        lay.logical(src["archr"][0].size, "c", "FAT ARCHR: Arch R kernel + dtbs", "ARC_BOOT")
        lay.logical(src["archr"][1].size, "83", "ext4 ARCHR_ROOT: Arch R root", "ARC_ROOT")
        lay.logical(ARC_STOR_SIZE, "83", f"ext4 {ARC_STOR_LABEL}: Arch R /storage", "ARC_STOR")
        lay.logical(lay.rom_size(), "7", f"exFAT {ARC_ROMS_LABEL}: Arch R roms", "ARC_ROMS", rom=True)
    if c.sel("mustardos"):
        lay.logical(src["mustardos"][0].size, "c", "FAT BOOT: MustardOS kernel + dtbs", "MUS_BOOT")
        lay.logical(src["mustardos"][1].size, "83", "ext4 ROOTFS: MustardOS root", "MUS_ROOT")
        # MustardOS ROMS MUST be the last partition: its factory reset resizes its rom
        # partition to 100% (patched out in MustardOS.prepare, but harmless if it runs).
        lay.logical(None, "7", "exFAT ROMS: MustardOS roms (last)", "MUS_ROM", rom=True)
    check_knulli_parts(c, lay)


def layout_r36s_gpt(c: Choices, lay: Layout):
    """GPT, for R36S and G350 cards with andr36oid: it finds its partitions by GPT name, except its
    games partition, which must be p7 (fstab: voldmanaged=sdcard1:7). Every partition has a
    fixed number, whatever is selected:
      p2 is never used: andr36oid's first-start script (andr36oid-firstresize.sh), which
        repartitions the card, stops at once when the card has no p2;
      p3 is AmberELEC's games partition (its initramfs mounts mmcblk1p3);
      p4/p5 are knulli's (boot partition + 1, one digit only).
    No other partition may have a GPT name andr36oid looks up: BOOT, system, vendor,
    metadata, misc, cache, userdata, EASYROMS, uboot, trust, idbloader, AUTOAPK, LINUX."""
    src = c.device.src

    def whole(sectors):                          # its system partition is not a whole number of MiB
        return (sectors + MIB - 1) // MIB * MIB

    def add(num, size, typ, name, desc, role, **kw):
        lay.gpt(size, typ, name, desc, role, num=num, **kw)

    add(1, BOOTSEL_SIZE, T_DATA, "BOOTSEL", "FAT32 BOOTSEL: shared boot.ini + logo.bmp", "BOOTSEL")
    if c.sel("amberelec"):
        add(3, lay.rom_size(), T_DATA, "AMBROMS", "exFAT GAMES: AmberELEC roms", "AMB_ROMS", rom=True)
        add(14, AMB_BOOT_SIZE, T_DATA, "AMBRELC", "FAT32 AMBRELC: AmberELEC KERNEL/SYSTEM", "AMB_BOOT")
        add(15, AMB_STOR_SIZE, T_LINUX, "AMBSTORAGE", "ext4 STORAGE: AmberELEC /storage", "AMB_STOR")
    if c.sel("knulli"):
        add(4, src["knulli"][0].size, T_DATA, "KNULLI", "FAT KNULLI: knulli boot + squashfs", "KNU_BOOT")
        add(5, lay.rom_size(), T_DATA, "SHARE", "exFAT SHARE: knulli /userdata (roms)", "KNU_SHARE", rom=True)
    if c.sel("android"):
        boot, system, vendor, meta, misc, cache = (whole(s.size) for s in src["android"])
        add(8, boot, T_DATA, "BOOT", f"FAT {AND_BOOT_LABEL}: andr36oid kernel + ramdisk + dtb", "AND_BOOT")
        add(9, system, T_LINUX, "system", "erofs: andr36oid system", "AND_SYS")
        add(10, vendor, T_LINUX, "vendor", "erofs: andr36oid vendor", "AND_VENDOR")
        add(11, meta, T_LINUX, "metadata", "ext4: andr36oid metadata", "AND_META")
        add(12, misc, T_LINUX, "misc", "raw: andr36oid misc", "AND_MISC")
        add(13, cache, T_LINUX, "cache", "ext4: andr36oid cache", "AND_CACHE")
        add(6, AND_DATA_SIZE, T_LINUX, "userdata", "andr36oid /data (Android formats it)", "AND_DATA")
        add(7, lay.rom_size(), T_DATA, "EASYROMS", f"exFAT {AND_ROMS_LABEL}: andr36oid games", "AND_ROMS",
            rom=True)
    if c.sel("darkos"):
        add(16, DRK_BOOT_SIZE, T_DATA, "DRKBOOT", "FAT BOOT: dArkOS /boot", "DRK_BOOT")
        add(17, DRK_ROOT_SIZE, T_LINUX, "DRKROOT", "btrfs ROOTFS: dArkOS root", "DRK_ROOT")
        add(18, lay.rom_size(), T_DATA, "DRKROMS", "exFAT EASYROMS: dArkOS roms", "DRK_ROMS", rom=True)
    if c.sel("rocknix"):
        add(19, src["rocknix"][0].size, T_DATA, "ROCKNIX", "FAT ROCKNIX: ROCKNIX KERNEL/SYSTEM", "RNX_BOOT")
        add(20, RNX_STOR_SIZE, T_LINUX, "RNXSTORAGE", "ext4 STORAGE: ROCKNIX /storage", "RNX_STOR")
        add(21, lay.rom_size(), T_DATA, "RNXROMS", "exFAT GAMES: ROCKNIX roms", "RNX_ROMS", rom=True)
    if c.sel("archr"):
        add(22, src["archr"][0].size, T_DATA, "ARCHR", "FAT ARCHR: Arch R kernel + dtbs", "ARC_BOOT")
        add(23, src["archr"][1].size, T_LINUX, "ARCHRROOT", "ext4 ARCHR_ROOT: Arch R root", "ARC_ROOT")
        add(24, ARC_STOR_SIZE, T_LINUX, "ARCHRSTORAGE", f"ext4 {ARC_STOR_LABEL}: Arch R /storage", "ARC_STOR")
        add(25, lay.rom_size(), T_DATA, "ARCHRROMS", f"exFAT {ARC_ROMS_LABEL}: Arch R roms", "ARC_ROMS", rom=True)
    check_knulli_parts(c, lay)
    if 2 in lay.numbered() or (c.sel("amberelec") and lay.n["AMB_ROMS"] != 3):
        die("internal: p2 must stay unused and AmberELEC's roms must be p3")


def check_knulli_parts(c: Choices, lay: Layout):
    for o, p in (("knulli", "KNU"), ("knulli2", "KNU2")):
        if c.sel(o) and not (lay.n[f"{p}_SHARE"] == lay.n[f"{p}_BOOT"] + 1 <= 9):
            die(f"internal: {o} SHARE must be its boot partition + 1, at most p9")


def layout_rgb30(c: Choices, lay: Layout):
    """GPT. dArkOS's initramfs ignores root= and always mounts /dev/mmcblk1p4, and its
    scripts expect BOOT on p3 and roms on p5, so dArkOS gets p3/p4/p5 as in its image.
    knulli takes "its boot partition + 1" as /userdata (one digit only): p1/p2; a second
    knulli comes right after BOOTSEL (p4/p5, or p7/p8 with dArkOS).
    ArkOS's initramfs is patched to follow root= (ArkOS.prepare), so it goes anywhere.
    U-Boot (knulli's) runs boot.scr from BOOTSEL, the only partition marked bootable."""
    src = c.device.src

    def bootsel():
        lay.gpt(BOOTSEL_SIZE, T_DATA, "BOOTSEL", "FAT32 BOOTSEL: shared boot.scr (bootable)",
                "BOOTSEL", bootable=True)

    def knulli():
        lay.gpt(src["knulli"][0].size, T_DATA, "KNULLI", "FAT KNULLI: knulli boot + squashfs", "KNU_BOOT")
        lay.gpt(lay.rom_size(), T_DATA, "SHARE", "exFAT SHARE: knulli /userdata (roms)", "KNU_SHARE", rom=True)

    def knulli2():
        lay.gpt(src["knulli2"][0].size, T_DATA, "KNULLI2", "FAT KNULLI2: knulli2 boot + squashfs", "KNU2_BOOT")
        lay.gpt(lay.rom_size(), T_DATA, "SHARE2", "exFAT SHARE2: knulli2 /userdata (roms)", "KNU2_SHARE", rom=True)

    def darkos():
        lay.gpt(DRK_BOOT_SIZE, T_DATA, "BOOT", "FAT BOOT: dArkOS /boot", "DRK_BOOT")
        lay.gpt(DRK_ROOT_SIZE, T_LINUX, "ROOTFS", "btrfs ROOTFS: dArkOS root", "DRK_ROOT")
        lay.gpt(lay.rom_size(), T_DATA, "EASYROMS", "exFAT EASYROMS: dArkOS roms", "DRK_ROMS", rom=True)

    # ROCKNIX finds KERNEL/SYSTEM and /storage by label (boot=LABEL=ROCKNIX disk=LABEL=STORAGE)
    # and its games partition through system.gamesdevice (set in Rocknix.prepare).
    def rocknix_sys():
        lay.gpt(src["rocknix"][0].size, T_DATA, "ROCKNIX", "FAT ROCKNIX: ROCKNIX KERNEL/SYSTEM", "RNX_BOOT")
        lay.gpt(RNX_STOR_SIZE, T_LINUX, "STORAGE", "ext4 STORAGE: ROCKNIX /storage", "RNX_STOR")

    def rocknix_games():
        lay.gpt(lay.rom_size(), T_DATA, "GAMES", "exFAT GAMES: ROCKNIX roms", "RNX_ROMS", rom=True)

    def arkos_sys():
        lay.gpt(src["arkos"][0].size, T_DATA, ARK_BOOT_LABEL, f"FAT {ARK_BOOT_LABEL}: ArkOS /boot", "ARK_BOOT")
        lay.gpt(ARK_ROOT_SIZE, T_LINUX, "ARKROOT", "ext4 root: ArkOS root", "ARK_ROOT")

    def arkos_roms():
        lay.gpt(lay.rom_size(), T_DATA, ARK_ROMS_LABEL, f"exFAT {ARK_ROMS_LABEL}: ArkOS roms", "ARK_ROMS", rom=True)

    systems = {"rocknix": rocknix_sys, "arkos": arkos_sys}
    games = {"rocknix": rocknix_games, "arkos": arkos_roms}
    others = [o for o in ("rocknix", "arkos") if c.sel(o)]     # placed after the fixed ones
    if c.sel("darkos") and c.sel("knulli"):
        knulli(); darkos(); bootsel()
    elif c.sel("darkos"):
        # p2 is free before dArkOS's p3: the first other OS's ROM partition goes there.
        first = others.pop(0)
        bootsel(); games[first](); darkos(); systems[first]()
    elif c.sel("knulli"):
        knulli(); bootsel()
    else:
        bootsel()
    if c.sel("knulli2"):
        knulli2()
    for o in others:
        systems[o](); games[o]()

    n = lay.n
    if c.sel("darkos") and (n["DRK_BOOT"], n["DRK_ROOT"], n["DRK_ROMS"]) != (3, 4, 5):
        die("internal: dArkOS must be p3/p4/p5")
    if c.sel("knulli") and (n["KNU_BOOT"], n["KNU_SHARE"]) != (1, 2):
        die("internal: knulli must be p1/p2")
    check_knulli_parts(c, lay)


def aboot_name(c: Choices, os_key: str) -> str:
    """CubeXX: GPT name of an OS's Android boot image partition. The default OS's is
    "boot", the name the vendor U-Boot itself reads; the others are boot_<os>."""
    return "boot" if os_key == c.default else f"boot_{os_key}"


def dtb_part_name(os_key: str) -> str:
    """CubeXX: GPT name of the raw partition holding an OS's own dtb (read by sunxi_flash)."""
    return f"dtb_{os_key}"


def layout_cubexx(c: Choices, lay: Layout):
    """GPT, vendor U-Boot (env-h700). Both ramdisks hard-code their partitions: knulli's
    mounts /dev/mmcblk0p3 (KNULLI) and takes p4 as SHARE, MustardOS's mounts
    /dev/mmcblk0p5 (ROOTFS). U-Boot finds the rest by GPT name: "env" (shared), the
    Android boot images (aboot_name), ROCKNIX's dtb (dtb_part_name) and "boot-resource"
    (bootlogo.bmp). MustardOS finds BOOT and ROMS through its storage num files. ROCKNIX
    (labels ROCKNIX/STORAGE) fills p2 or p3/p4 when knulli or MustardOS is missing, else
    BaseOS does (any numbers: BaseOS.patch_root writes them into its scripts)."""
    src = c.device.src
    # "boot-resource": where U-Boot finds bootlogo.bmp, the default OS's FAT. ROCKNIX's has
    # none, so with ROCKNIX as default it is knulli's (else MustardOS's, BaseOS's); all find
    # their FAT by number, not by name. BaseOS's is only copied when it is the one.
    logo = c.default if c.default != "rocknix" else next(
        o for o in ("knulli", "mustardos", "baseos") if c.sel(o))
    res = lambda os_key, name: "boot-resource" if logo == os_key else name

    def rocknix_boot():
        lay.gpt(src["rocknix"][0].size, T_DATA, res("rocknix", "rocknix"),
                "FAT ROCKNIX: ROCKNIX KERNEL/SYSTEM", "RNX_BOOT")

    def rocknix_stor():
        lay.gpt(RNX_STOR_SIZE, T_LINUX, "storage", "ext4 STORAGE: ROCKNIX /storage", "RNX_STOR")

    def baseos_root():
        lay.gpt(src["baseos"][0].size, T_LINUX, "bas-root", "ext4 rootfs: BaseOS root", "BAS_ROOT")

    def baseos_data():
        lay.gpt(src["baseos"][1].size, T_LINUX, "bas-data", "ext4 userdata: BaseOS /data", "BAS_DATA")

    lay.gpt(c.device.env_src[1], T_LINUX, "env", "U-Boot env: shared, boot_normal picks the OS", "ENV")
    if c.sel("mustardos"):
        lay.gpt(src["mustardos"][0].size, T_DATA, res("mustardos", "mus-boot"),
                "FAT BOOT: MustardOS bootlogo", "MUS_BOOT")
    elif c.sel("rocknix"):
        rocknix_boot()                                    # p2 (knulli + ROCKNIX)
    else:
        baseos_root()                                     # p2 (knulli + BaseOS)
    if c.sel("knulli"):
        lay.gpt(src["knulli"][0].size, T_DATA, res("knulli", "knulli"),
                "FAT KNULLI: knulli squashfs + bootlogo", "KNU_BOOT")
        lay.gpt(lay.rom_size(), T_DATA, "SHARE", "exFAT SHARE: knulli /userdata (roms)", "KNU_SHARE", rom=True)
    elif c.sel("mustardos") and c.sel("rocknix"):
        rocknix_boot(); rocknix_stor()                    # p3/p4 (MustardOS + ROCKNIX)
    elif c.sel("mustardos"):
        baseos_root(); baseos_data()                      # p3/p4 (MustardOS + BaseOS)
    if c.sel("mustardos"):
        lay.gpt(src["mustardos"][1].size, T_LINUX, "rootfs", "ext4 ROOTFS: MustardOS root", "MUS_ROOT")
    if c.sel("knulli"):
        lay.gpt(src["knulli"][1].size, T_LINUX, aboot_name(c, "knulli"),
                "Android boot image: knulli kernel + ramdisk", "KNU_ABOOT")
    if c.sel("mustardos"):
        lay.gpt(src["mustardos"][2].size, T_LINUX, aboot_name(c, "mustardos"),
                "Android boot image: MustardOS kernel + ramdisk", "MUS_ABOOT")
    if c.sel("rocknix"):
        if "RNX_BOOT" not in lay.n:
            rocknix_boot()
        if "RNX_STOR" not in lay.n:
            rocknix_stor()
        lay.gpt(RNX_ABOOT_SIZE, T_LINUX, aboot_name(c, "rocknix"),
                "Android boot image: ROCKNIX KERNEL (built by the script)", "RNX_ABOOT")
        lay.gpt(RNX_DTB_SIZE, T_LINUX, dtb_part_name("rocknix"),
                "raw dtb: ROCKNIX CubeXX dtb (fixed for the vendor firmware)", "RNX_DTB")
        lay.gpt(lay.rom_size(), T_DATA, "games", "exFAT GAMES: ROCKNIX roms", "RNX_ROMS", rom=True)
    if c.sel("baseos"):
        if "BAS_ROOT" not in lay.n:
            baseos_root()
        if "BAS_DATA" not in lay.n:
            baseos_data()
        if logo == "baseos":
            lay.gpt(src["baseos"][2].size, T_DATA, "boot-resource", "FAT: BaseOS bootlogo", "BAS_RES")
        lay.gpt(BAS_ABOOT_SIZE, T_LINUX, aboot_name(c, "baseos"),
                "Android boot image: BaseOS kernel (built by the script)", "BAS_ABOOT")
        lay.gpt(lay.rom_size(), T_DATA, "baseos", "FAT32 BASEOS: BaseOS frontend + roms", "BAS_ROMS", rom=True)
    if c.sel("mustardos"):
        # MustardOS ROMS MUST be the last partition (its factory reset resizes it to 100%).
        lay.gpt(lay.rom_size(), T_DATA, "roms", "exFAT ROMS: MustardOS roms (last)", "MUS_ROM", rom=True)
    n = lay.n
    if c.sel("knulli") and (n["KNU_BOOT"], n["KNU_SHARE"]) != (3, 4):
        die("internal: knulli must be p3/p4")
    if c.sel("mustardos") and (n["MUS_ROOT"] != 5 or n["MUS_ROM"] != max(lay.numbered())):
        die("internal: MustardOS ROOTFS must be p5 and ROMS last")


# The layout functions by name ("layout" in src/devices/<device>.json). The partition
# order and the numbers each OS needs are code, not data: see the checks at their ends.
LAYOUTS = {"g350": layout_g350, "rgb30": layout_rgb30, "cubexx": layout_cubexx,
           "r36s-gpt": layout_r36s_gpt}


# ============================================================================ 4. per-OS code
# Each OS class holds everything about that OS:
#   prefix   partition roles are <prefix>_BOOT, <prefix>_ROOT, ...
#   copied   roles that receive the image's partitions (Device.src), in order
#   optional roles in copied that some layouts leave out
#   roms     (role, exFAT label, what) of its ROM partition
#   tools    commands its steps need (checked before the real run)
#   boot_ini where src/boot.ini.<os> goes on its BOOT partition (devices listing it in
#            "os_boot_ini")
#   settings Settings for --backup / --restore (after_restore re-applies what prepare
#            set on a file that the restore replaced)
#   fix_fs / prepare / verify   steps of the real run (copying and mkfs are generic)
# Its U-Boot commands, as they appear in the shared boot script, are in
# src/boot/<os>.<bootmode>.cmd (@BOOTX@ = BOOT number in hex, @ROOT@ / @ROOT_PU@ = root
# number / PARTUUID, @DTB@ = the device's dtb for it). If you change them, change
# src/boot.ini.<os> too where it exists.
BOOT_DIR = f"{HERE}/boot"


class OS:
    key = name = prefix = ""
    boot_key = ""                # src/boot/<boot_key>.<bootmode>.cmd (default: key)
    copied: tuple = ()
    optional: tuple = ()         # roles in copied that some layouts leave out
    no_volminus = False          # never give it Vol-: it does not start while that is held
    roms: tuple = ()
    tools: tuple = ()
    boot_ini = ""
    settings: tuple = ()
    # Where PortMaster may be on this OS's partitions, for multiboot-autoinstall (first
    # found wins): (role, fstype, label or "" if not fixed, PortMaster folder on it).
    portmaster: tuple = ()
    ports: tuple = ()            # the same for its ports folder (each port's data folder)

    def branch(self, c: Choices) -> str:
        path = f"{BOOT_DIR}/{self.boot_key or self.key}.{c.bootmode}.cmd"
        if not os.path.isfile(path):
            die(f"{self.name} has no boot commands for boot mode {c.bootmode} ({path})")
        return fill(read(path), **self.boot_values(c))

    def tools_for(self, c) -> tuple:
        return self.tools

    def boot_values(self, c: Choices) -> dict:
        v = {"DTB": c.dtb(self.key)}
        if f"{self.prefix}_BOOT" in c.lay.n:
            v.update(BOOTX=hx(c.n(f"{self.prefix}_BOOT")))
        root = c.lay.n.get(f"{self.prefix}_ROOT")
        if root:
            v.update(ROOT=root, ROOT_PU=c.partuuid(root))
        if f"{self.prefix}_ABOOT" in c.lay.n:
            v.update(ABOOT=aboot_name(c, self.key))
        if f"{self.prefix}_DTB" in c.lay.n:
            v.update(DTBPART=dtb_part_name(self.key))
        return v

    def copy(self, c: Choices):
        """dd each Device.src partition to its role in copied (devices list fewer)."""
        image = c.device.images[self.key]
        for src, role in zip(c.device.src[self.key], self.copied):
            if role in self.optional and role not in c.lay.n:
                continue
            target = c.part(role)
            log(f"dd {os.path.basename(image)} [{src.start} +{src.size}] -> {target}")
            run(["dd", f"if={image}", f"of={target}", "bs=4M", "iflag=skip_bytes,count_bytes",
                 f"skip={src.start * S}", f"count={src.size * S}", "conv=fsync", "status=progress"])

    def format(self, c: Choices):
        role, label, what = self.roms
        log(f"Creating exFAT {label} ({what}) on {c.part(role)}")
        run(["mkfs.exfat", "-F", "-c", "16K", "-L", label, c.part(role)])

    def fix_fs(self, c: Choices):
        pass

    def prepare(self, c: Choices):
        pass

    def verify(self, c: Choices):
        pass

    def after_restore(self, c: Choices, role: str, mnt: str):
        pass


class AmberELEC(OS):
    """Must be p1/p2/p3: its initramfs is inside KERNEL and mounts mmcblk1p3 as ROMs.
    Boots by filesystem UUID, so its partitions are copied, never reformatted."""
    key, name, prefix = "amberelec", "AmberELEC", "AMB"
    copied = ("AMB_BOOT", "AMB_STOR")
    roms = ("AMB_ROMS", "GAMES", "AmberELEC roms")   # AmberELEC creates its folders via tmpfiles.d
    tools = ("e2fsck", "resize2fs", "debugfs", "dumpe2fs")
    portmaster = (("AMB_ROMS", "exfat", "GAMES", "ports/PortMaster"),)       # /roms/ports
    ports = (("AMB_ROMS", "exfat", "GAMES", "ports"),)
    # /storage. Wi-Fi: connman (networks with their passphrases in .cache/connman; wifi.*
    # also in distribution.conf). userconfig-setup only adds missing defaults on first
    # boot (rsync --ignore-existing), so restored files are kept.
    settings = (Settings("AMB_STOR", "ext4", ".config/distribution/configs/distribution.conf", (
        ".config/distribution/configs/distribution.conf",
        ".config/emulationstation/es_settings.cfg",
        ".config/emulationstation/es_input.cfg",
        ".cache/connman",
        ".cache/bluetooth",
        ".cache/system_timezone",
    )),)

    def tools_for(self, c) -> tuple:
        fdt = c.panel and (c.device.opt(self.key, "model") or c.device.opt(self.key, "rename_nodes"))
        return self.tools + (("fdtput", "fdtget") if fdt else ())

    def fix_dtb(self, c, path: str):
        """os_opts rename_nodes ({"/old": "new"}, top-level nodes): its volume_sense.sh reads
        the volume keys from /dev/input/by-path/platform-rg351-keys-event, named after the
        gpio-keys node."""
        renames = c.device.opt(self.key, "rename_nodes") or {}
        if not renames:
            return
        name = os.path.basename(path)
        with open(path, "rb") as f:
            blob = f.read()
        for old, new in renames.items():
            if old not in fdt_parse(blob):
                die(f"AmberELEC: no {old} in {name}")
            log(f"AmberELEC: {name} node {old} -> /{new}")
            blob = fdt_rename_node(blob, old, new)
        with open(path, "wb") as f:
            f.write(blob)
        for label, value in fdt_parse(blob).get("/__symbols__", {}).items():
            target = value.rstrip(b"\0").decode(errors="replace")
            if target in renames:                               # gpio_keys = "/odroidgo3-keys"
                run(["fdtput", "-t", "s", path, "/__symbols__", label, "/" + renames[target]])
        with open(path, "rb") as f:
            nodes = fdt_parse(f.read())
        if any(o in nodes or "/" + n not in nodes for o, n in renames.items()):
            die(f"AmberELEC: renaming nodes in {name} failed")

    def fix_fs(self, c):
        log("AmberELEC STORAGE: fsck + grow to 8G + remove .please_resize_me")
        grow_storage(c.part("AMB_STOR"))
        if c.scr:
            with mounted(c, c.part("AMB_STOR"), "ext4", "ambstor") as stor:   # /storage
                install_next(c, "amberelec", stor)

    def prepare(self, c):
        if c.panel and self.key in c.device.panels["for"]:
            # No dtb for this board in AmberELEC: dArkOS's (same 4.4 vendor kernel tree), and
            # a copy of its extlinux conf naming it (the boot.ini branch runs extlinux/<dtb>.conf).
            dtb = c.dtb(self.key)
            base = c.device.opt(self.key, "extlinux_base")
            with mounted(c, c.part("AMB_BOOT"), "vfat", "ambboot") as boot:
                install_panel(c, self.key, boot)
                self.fix_dtb(c, f"{boot}/{dtb}")
                model = c.device.opt(self.key, "model")
                if model:
                    # Its autostart.sh only sets 'Playback Path' SPK_HP (else no sound) for
                    # the dtb models it knows, so its copy of the board dtb gets one.
                    log(f"AmberELEC: {dtb} model -> {model}")
                    run(["fdtput", "-t", "s", f"{boot}/{dtb}", "/", "model", model])
                    if output(["fdtget", f"{boot}/{dtb}", "/", "model"]).strip() != model:
                        die(f"AmberELEC: could not set the model of {dtb}")
                need_file(f"{boot}/extlinux/{base}")
                conf = re.sub(r"(?m)^(\s*FDT\s+).*$", lambda m: f"{m[1]}/{dtb}", read(f"{boot}/extlinux/{base}"), count=1)
                write(f"{boot}/extlinux/{dtb}.conf", conf)
                print(f"--- AmberELEC extlinux/{dtb}.conf:")
                print(conf, end="")
        if c.pmamber:
            tag, data = c.portmaster
            log(f"AmberELEC: PortMaster {tag} -> roms/ports (p{c.n('AMB_ROMS')})")
            with mounted(c, c.part("AMB_ROMS"), "exfat", "ambroms") as roms:
                install_portmaster(data, f"{roms}/ports")

    def verify(self, c):
        check_label(c, "AMB_ROMS", "GAMES")
        if blkid(c.part("AMB_BOOT"), "UUID") != c.device.uuids["AMB_BOOT"]:
            die("AMBRELC UUID changed")
        if blkid(c.part("AMB_STOR"), "UUID") != c.device.uuids["AMB_STOR"]:
            die("STORAGE UUID changed")
        for line in output(["dumpe2fs", "-h", c.part("AMB_STOR")]).splitlines():
            if re.search("Block count|Block size", line):
                print(line)


class DarkOS(OS):
    """G350: any partitions (boots by PARTUUID, mounts LABEL=EASYROMS).
    RGB30: must be p3/p4/p5, its initramfs hard-codes /dev/mmcblk1p4."""
    key, name, prefix = "darkos", "dArkOS", "DRK"
    copied = ("DRK_BOOT", "DRK_ROOT")
    roms = ("DRK_ROMS", "EASYROMS", "dArkOS roms")
    tools = ("btrfs", "tar")
    boot_ini = "/boot.ini"
    # /roms/tools (PortMaster's /opt/system/Tools), else a real folder on the root fs
    portmaster = (("DRK_ROMS", "exfat", "EASYROMS", "tools/PortMaster"),
                  ("DRK_ROOT", "btrfs", "", "opt/system/Tools/PortMaster"))
    ports = (("DRK_ROMS", "exfat", "EASYROMS", "ports"),)
    # Root fs, as its own "Backup dArkOS Settings.sh" (without RetroArch, Kodi and the
    # amiberry savestates) plus volume and brightness. Wi-Fi: NetworkManager keyfiles
    # (root 0600). The ~/.config flag files are what its restore script rebuilds from
    # es_settings.cfg. First boot does not touch these (firstboot.service is disabled).
    settings = (Settings("DRK_ROOT", "btrfs", "opt/system/Advanced/Backup dArkOS Settings.sh", (
        "etc/NetworkManager/system-connections",
        "etc/localtime",
        "home/ark/.emulationstation/es_settings.cfg",
        "home/ark/.emulationstation/collections",
        "home/ark/.config/.SWAPPOWERANDSUSPEND",
        "home/ark/.config/.NOVERBALBATTERYWARNING",
        "home/ark/.config/.MBROLA_VOICE_*",
        "home/ark/.config/.GameLoadingIMode*",
        "home/ark/.config/.LOADING_IMAGE_*",
        "home/ark/.config/.TIMEOUT",
        "home/ark/.config/panel_settings.txt",
        "opt/mupen64plus/InputAutoCfg.ini",
        "opt/drastic/config/drastic.cfg",
        "var/lib/alsa/asound.state",
        "var/lib/systemd/backlight",
        "var/local/asound.state",
        "home/ark/.config/.BRMODE",
        "home/ark/.config/filebrowser.db",
    )),)

    def branch(self, c):
        """With a --panel folder boot.ini (dArkOSen): its commands, as on a one-OS card."""
        if not (c.panel_ini and self.key == c.device.panels["os"] and c.bootmode == "ini"):
            return super().branch(c)
        body = panel_boot_ini(c, c.n("DRK_BOOT"), c.n("DRK_ROOT"))
        lines = [ln.strip() for ln in body.splitlines()]
        lines = [ln for ln in lines if ln and not ln.startswith("#") and ln != "odroidgoa-uboot-config"]
        return f"  # dArkOS (from {c.panel_dir}/boot.ini)\n" + "".join(f"  {ln}\n" for ln in lines)

    def prepare(self, c):
        """Do what dArkOS's first boot would do (it would repartition the card)."""
        with mounted(c, c.part("DRK_ROOT"), "btrfs", "root", "compress=zlib:1") as root, \
             mounted(c, c.part("DRK_BOOT"), "vfat", "boot") as boot, \
             mounted(c, c.part("DRK_ROMS"), "exfat", "roms") as roms:
            log(f"Growing btrfs ROOTFS to fill {c.part('DRK_ROOT')}")
            run(["btrfs", "filesystem", "resize", "max", root])

            unpack_roms(root, roms, "EASYROMS")
            # roms.tar is kept: expandtoexfat.sh keeps it too (G350 and RGB30)

            log("Finishing dArkOS first-boot steps (fstab, disable firstboot.service)")
            # On the RGB30 dArkOS is on p3/p4/p5 as in its image, so its fstab.exfat
            # (/dev/mmcblk1p3/p4/p5) is used as is, like on the G350.
            shutil.copyfile(f"{boot}/fstab.exfat", f"{root}/etc/fstab")
            if c.panel:
                install_panel(c, "darkos", boot)
            if c.dtb("darkos"):                         # loaded by the boot script itself
                for f in ("Image", "uInitrd", c.dtb("darkos")):
                    need_file(f"{boot}/{f}")
            rm_f(f"{root}/etc/systemd/system/multi-user.target.wants/firstboot.service",
                 f"{boot}/firstboot.sh", f"{boot}/expandtoexfat.sh", f"{boot}/fstab.exfat",
                 *glob.glob(f"{boot}/doneit*"))
            if self.key in c.device.os_boot_ini:
                write(f"{boot}{self.boot_ini}", render(c, self.key))
            print("--- dArkOS /etc/fstab:")
            print(read(f"{root}/etc/fstab"), end="")
            if c.scr:
                install_next(c, "darkos", root)

    def verify(self, c):
        check_label(c, "DRK_ROMS", "EASYROMS")
        check_partuuid(c, "DRK_ROOT")
        if c.device.gpt:
            check_partuuid(c, "DRK_BOOT")


def unpack_roms(root: str, roms: str, label: str):
    """dArkOS / ArkOS first boot (expandtoexfat.sh): /roms.tar and /tempthemes into roms."""
    log(f"Extracting /roms.tar into {label} (as expandtoexfat.sh does)")
    tarball = f"{root}/roms.tar"
    names = output(["tar", "-tf", tarball]).splitlines()
    bad = sum(1 for n in names if not re.match(r"roms(/|$)", n))
    if bad:
        die(f"roms.tar has {bad} entries outside roms/")
    r = run(["tar", "--no-same-permissions", "--no-same-owner", "-xf", tarball,
             "-C", roms, "--strip-components=1"], check=False)
    if r.returncode:
        print("WARN: tar reported errors (expected for symlinks/ownership on exFAT)")

    log(f"Installing themes from /tempthemes into {label}/themes")
    shutil.rmtree(f"{roms}/themes/es-theme-nes-box", ignore_errors=True)
    os.makedirs(f"{roms}/themes", exist_ok=True)
    if not tar_copy(f"{root}/tempthemes", f"{roms}/themes"):
        print("WARN: theme copy reported errors (expected for symlinks on exFAT)")
    shutil.rmtree(f"{root}/tempthemes", ignore_errors=True)


class ArkOS(OS):
    """dArkOS's parent. Boots by PARTUUID; its fstab (/dev/mmcblk0pN on the G350,
    mmcblk1pN on the RGB30) is rewritten to PARTUUIDs, and its BOOT/ROMS labels are
    changed so they don't clash with dArkOS's. The RGB30 initramfs hard-codes
    /dev/mmcblk1p4 as root (like dArkOS's); it is patched to follow root=."""
    key, name, prefix = "arkos", "ArkOS", "ARK"
    copied = ("ARK_BOOT", "ARK_ROOT")
    roms = ("ARK_ROMS", ARK_ROMS_LABEL, "ArkOS roms")
    tools = ("e2fsck", "resize2fs", "fatlabel", "tar")
    boot_ini = "/boot.ini"
    portmaster = (("ARK_ROMS", "exfat", ARK_ROMS_LABEL, "tools/PortMaster"),
                  ("ARK_ROOT", "ext4", "", "opt/system/Tools/PortMaster"))
    ports = (("ARK_ROMS", "exfat", ARK_ROMS_LABEL, "ports"),)
    # Root fs, as its own "Backup ArkOS Settings.sh" (without RetroArch, Kodi and the
    # amiberry savestates) plus volume and brightness. Wi-Fi: NetworkManager keyfiles
    # (root 0600). The ~/.config flag files are what its restore script rebuilds from
    # es_settings.cfg. First boot does not touch these (firstboot.service is disabled).
    settings = (Settings("ARK_ROOT", "ext4", "opt/system/Advanced/Backup ArkOS Settings.sh", (
        "etc/NetworkManager/system-connections",
        "etc/localtime",
        "home/ark/.emulationstation/es_settings.cfg",
        "home/ark/.emulationstation/collections",
        "home/ark/.config/.SWAPPOWERANDSUSPEND",
        "home/ark/.config/.NOVERBALBATTERYWARNING",
        "home/ark/.config/.MBROLA_VOICE_*",
        "home/ark/.config/.GameLoadingIMode*",
        "home/ark/.config/.LOADING_IMAGE_*",
        "home/ark/.config/.TIMEOUT",
        "home/ark/.config/panel_settings.txt",
        "opt/mupen64plus/InputAutoCfg.ini",
        "opt/drastic/config/drastic.cfg",
        "var/lib/alsa/asound.state",
        "var/lib/systemd/backlight",
    )),)
    INITRD_OLD = b'local dev_id="/dev/mmcblk1p4"'     # scripts/local in the RGB30 uInitrd
    INITRD_NEW = b'local dev_id="$1"'.ljust(len(INITRD_OLD))   # same length: cpio sizes stay valid

    def fix_fs(self, c):
        log(f"ArkOS root: fsck + grow to {hsize(ARK_ROOT_SIZE)}; BOOT label -> {ARK_BOOT_LABEL}")
        fsck(c.part("ARK_ROOT"))
        run(["resize2fs", c.part("ARK_ROOT")])
        run(["fatlabel", c.part("ARK_BOOT"), ARK_BOOT_LABEL])

    def fstab(self, c, image_fstab: str) -> str:
        """The image's fstab.exfat with PARTUUIDs for /, /boot and /roms."""
        roles = {"/": "ARK_ROOT", "/boot": "ARK_BOOT", "/roms": "ARK_ROMS"}
        out, seen = [], set()
        for line in image_fstab.splitlines():
            f = line.split()
            if len(f) >= 2 and not f[0].startswith("#") and f[1] in roles:
                seen.add(f[1])
                line = f"PARTUUID={c.partuuid(c.n(roles[f[1]]))} " + " ".join(f[1:])
            out.append(line)
        if seen != set(roles):
            die(f"ArkOS fstab.exfat lacks {' '.join(sorted(set(roles) - seen))}")
        return "\n".join(out) + "\n"

    def patch_initrd(self, path: str):
        with open(path, "rb") as f:
            data = gzip.decompress(f.read())
        if data.count(self.INITRD_OLD) != 1:
            die(f"{self.INITRD_OLD.decode()} not found once in ArkOS uInitrd (image changed?)")
        data = data.replace(self.INITRD_OLD, self.INITRD_NEW)
        shutil.copyfile(path, f"{path}.orig")
        with open(path, "wb") as f:
            f.write(gzip.compress(data, mtime=0))

    def prepare(self, c):
        """Do what ArkOS's first boot would do (it would repartition the card)."""
        with mounted(c, c.part("ARK_ROOT"), "ext4", "arkroot") as root, \
             mounted(c, c.part("ARK_BOOT"), "vfat", "arkboot") as boot, \
             mounted(c, c.part("ARK_ROMS"), "exfat", "arkroms") as roms:
            if c.device.opt("arkos", "dtb_from_darkos"):
                log(f"ArkOS: copying {c.device.dtb['arkos']} from the dArkOS image ({c.device.name} panel)")
                copy_from_darkos_boot(c, c.device.dtb["arkos"], boot)
            for f in ("Image", "uInitrd", c.device.dtb["arkos"], "fstab.exfat"):
                need_file(f"{boot}/{f}")
            unpack_roms(root, roms, ARK_ROMS_LABEL)
            # roms.tar is kept: expandtoexfat.sh keeps it too on the RG351MP and RK3566

            log("Finishing ArkOS first-boot steps (fstab by PARTUUID, disable firstboot.service)")
            write(f"{root}/etc/fstab", self.fstab(c, read(f"{boot}/fstab.exfat")))
            aspect = c.device.opt("arkos", "aspect_ratio_index")
            if aspect:
                # firstboot.sh's own fix (RK3566), done before it calls expandtoexfat.sh
                for cfg in ("retroarch.cfg", "retroarch.cfg.bak"):
                    p = f"{root}/home/ark/.config/retroarch/{cfg}"
                    if os.path.isfile(p):
                        text = re.sub(r'(?m)^aspect_ratio_index = ".*$', f'aspect_ratio_index = "{aspect}"', read(p))
                        write(p, text)
                        os.chown(p, 1002, 1002)              # ark:ark
            if c.device.opt("arkos", "patch_initrd"):
                log("ArkOS: patching uInitrd to follow root= (it hard-codes /dev/mmcblk1p4)")
                self.patch_initrd(f"{boot}/uInitrd")
            rm_f(f"{root}/etc/systemd/system/multi-user.target.wants/firstboot.service",
                 f"{boot}/firstboot.sh", f"{boot}/expandtoexfat.sh", f"{boot}/fstab.exfat",
                 *glob.glob(f"{boot}/doneit*"))
            if self.key in c.device.os_boot_ini:
                shutil.copyfile(f"{boot}{self.boot_ini}", f"{boot}{self.boot_ini}.orig")
                write(f"{boot}{self.boot_ini}", render(c, self.key))
            print("--- ArkOS /etc/fstab:")
            print(read(f"{root}/etc/fstab"), end="")
            if c.scr:
                install_next(c, "arkos", root)

    def verify(self, c):
        check_label(c, "ARK_BOOT", ARK_BOOT_LABEL)
        check_label(c, "ARK_ROMS", ARK_ROMS_LABEL)
        check_partuuid(c, "ARK_ROOT")
        check_partuuid(c, "ARK_BOOT")
        check_partuuid(c, "ARK_ROMS")


class MustardOS(OS):
    """Finds its partitions through /opt/muos/device/config/storage/*/num on its rootfs.
    Its ROMS must be the last partition (its factory reset resizes it to 100%)."""
    key, name, prefix = "mustardos", "MustardOS", "MUS"
    copied = ("MUS_BOOT", "MUS_ROOT", "MUS_ABOOT")    # ABOOT: CubeXX Android boot image
    roms = ("MUS_ROM", "ROMS", "MustardOS roms")      # MustardOS reformats it on first boot
    portmaster = (("MUS_ROM", "exfat", "", "MUOS/PortMaster"),)     # /mnt/mmc (label: its format)
    ports = (("MUS_ROM", "exfat", "", "ports"),)
    # /opt/muos/config, without what its own settings backup leaves out (script/archive/
    # settings.sh) and boot/ (factory_reset=1 must stay: the first boot formats ROMS).
    # Wi-Fi: wpa_supplicant from the profiles in ROMS:/MUOS/network, lost in that format;
    # its first boot imports a wifi.conf from ROMS before formatting (IMPORT_OEM_PROFILE),
    # so after_restore writes one from the restored current network (config/network).
    settings = (Settings("MUS_ROOT", "ext4", "opt/muos/config", ("opt/muos/config",), exclude=tuple(
        f"opt/muos/config/{d}{tail}" for d in ("boot", "system", "extra", "bluetooth",
                                               "g350-pstore", "settings/general/audiosink")
        for tail in ("", "/*"))),)
    WIFI_KEYS = ("ssid", "pass", "type", "address", "subnet", "gateway", "dns")
    tools = ("e2fsck",)
    boot_ini = "/boot.ini"
    NUM_FILES = {"boot": "MUS_BOOT", "root": "MUS_ROOT", "rom": "MUS_ROM"}
    STORAGE_CFG = "opt/muos/device/config/storage"

    def fix_fs(self, c):
        log("MustardOS ROOTFS: fsck")
        fsck(c.part("MUS_ROOT"))

    def prepare(self, c):
        n = c.lay.n
        log(f"MustardOS: point storage config at p{n['MUS_BOOT']}/p{n['MUS_ROOT']}/p{n['MUS_ROM']}, "
            "neutralise partition-table edits")
        with mounted(c, c.part("MUS_ROOT"), "ext4", "muroot") as root, \
             mounted(c, c.part("MUS_BOOT"), "vfat", "muboot") as boot:
            scfg = f"{root}/{self.STORAGE_CFG}"
            for d in self.NUM_FILES:
                if not os.path.isfile(f"{scfg}/{d}/num"):
                    die(f"missing {scfg}/{d}/num")
            for d, role in self.NUM_FILES.items():
                write(f"{scfg}/{d}/num", str(n[role]))

            # Comment out the fdisk/parted lines of the factory reset (": # ...").
            reset = f"{root}/opt/muos/script/system/reset.sh"
            if not os.path.isfile(reset):
                die(f"missing {reset}")
            lines = read(reset).split("\n")
            target = re.compile(r'\| fdisk /dev/"\$ROM_DEV"|parted ---pretend-input-tty')
            lines = [re.sub(r"^([ \t\v\f\r]*)", r"\1: # ", ln, count=1) if target.search(ln) else ln
                     for ln in lines]
            write(reset, "\n".join(lines))
            active = [ln for ln in grep_n(reset, r"(^|[^A-Za-z0-9_])(fdisk|parted)([ \t\n\v\f\r]|$)")
                      if not re.match(r"[0-9]+:[ \t\v\f\r]*: #", ln)]
            if active:
                print("\n".join(active))
                die("active fdisk/parted lines remain in reset.sh")
            patched = grep_n(reset, r"^[ \t\v\f\r]*: #")
            if not patched:
                die("no fdisk/parted lines found to patch in reset.sh (script changed?)")
            print("--- patched reset.sh lines:")
            print("\n".join(patched))

            if self.key in c.device.os_boot_ini:           # reference only; U-Boot reads p1
                shutil.copyfile(f"{boot}{self.boot_ini}", f"{boot}{self.boot_ini}.orig")
                write(f"{boot}{self.boot_ini}", render(c, self.key))
            if c.scr:
                install_next(c, "mustardos", root)

    def after_restore(self, c, role, mnt):
        net = f"{mnt}/opt/muos/config/network"
        values = {k: read(f"{net}/{k}").strip() for k in self.WIFI_KEYS if os.path.isfile(f"{net}/{k}")}
        if role != "MUS_ROOT" or not values.get("ssid"):
            return
        log(f"MustardOS: Wi-Fi {values['ssid']} -> wifi.conf on ROMS (imported on its first boot)")
        with mounted(c, c.part("MUS_ROM"), "exfat", "muroms") as roms:
            write(f"{roms}/wifi.conf", "".join(f"{k}={v}\n" for k, v in values.items() if v))

    def verify(self, c):
        check_label(c, "MUS_ROM", "ROMS")
        check_partuuid(c, "MUS_ROOT")
        n = c.lay.n
        with mounted(c, c.part("MUS_ROOT"), "ext4", "muroot", "ro") as root:
            for d, role in self.NUM_FILES.items():
                got = read(f"{root}/{self.STORAGE_CFG}/{d}/num")
                if got != str(n[role]):
                    die(f"MustardOS storage/{d}/num is '{got}', expected {n[role]}")
        print(f"MustardOS storage num files: boot={n['MUS_BOOT']} root={n['MUS_ROOT']} rom={n['MUS_ROM']}")


class Knulli(OS):
    """knulli-part takes /userdata as boot partition + 1 (one digit): p1/p2 on the RGB30,
    p5/p6 on the G350. The G350 image has a vendor 4.4 kernel (uImage, bootm)."""
    key, name, prefix = "knulli", "knulli", "KNU"
    label, share = "KNULLI", "SHARE"                  # filesystem labels (label= in bootargs)
    copied = ("KNU_BOOT", "KNU_ABOOT")                # ABOOT: CubeXX Android boot image
    roms = ("KNU_SHARE", "SHARE", "knulli /userdata")   # what knulli's autoresize would leave
    portmaster = (("KNU_SHARE", "exfat", "SHARE", "system/.local/share/PortMaster"),)   # $XDG_DATA_HOME
    ports = (("KNU_SHARE", "exfat", "SHARE", "roms/ports"),)
    # /userdata/system (its factory reset moves that aside). Wi-Fi: connman, rebuilt every
    # boot from wifi*.ssid/key in knulli.conf; S12populateshare keeps knulli.conf and
    # es_settings.cfg if present. S08connman runs before /userdata is mounted and reads
    # knulli-boot.conf instead, so after_restore copies BOOT_KEYS there (what knulli's
    # S65values4boot does at shutdown); otherwise Wi-Fi only connects from the 2nd boot.
    settings = (Settings("KNU_SHARE", "exfat", "system/knulli.conf", (
        "system/knulli.conf",
        "system/configs/emulationstation/es_settings.cfg",
        "system/configs/emulationstation/es_input.cfg",
        "system/bluetooth/bluetooth.tar",
        "system/network-connman.config",
    ), prev_label="KNULLI"),)
    BOOT_KEYS = re.compile(r"(wifi\.(enabled|ssid|key)|wifi[23]\.[^=]*|wifi\.(hidden|adhoc)\.[^=]*|"
                           r"splash\.screen\.enabled|system\.timezone|es\.resolution|"
                           r"system\.hostname)=")
    # G350: vibrates from ~3 s after power-on until knulli's logo (its S01pwm stops the
    # rumble motor). Tried from boot.ini, all on a G350: "gpio set 15" (no change), PWM0
    # at 100% duty (no change), that plus pin mux to PWM0 and PWM0 disabled in its dtb
    # (both: vibration that never stops). Left as is.
    # G350: knulli's boot.ini loads boot/linux (a uImage that bootm copies to 0x01080000)
    # at 0x02000000; that overlaps its copy, which mainline U-Boot refuses, so the
    # uImage and uInitrd are loaded higher up.

    def boot_values(self, c):
        return {**super().boot_values(c), "LABEL": self.label}

    def prepare(self, c):
        log(f"{self.name}: disable autoresize (it would resize p{c.n(self.prefix + '_SHARE')} to 100% of the card)")
        with mounted(c, c.part(f"{self.prefix}_BOOT"), "vfat", "knboot") as boot:
            conf = f"{boot}/knulli-boot.conf"
            need_file(conf)
            if c.panel and self.key in c.device.panels["for"]:
                install_panel(c, self.key, boot)          # R36S: the board's dtb
            for f in [*c.device.opt(self.key, "boot_files", ()), c.dtb(self.key)]:
                if f:
                    need_file(f"{boot}/{f}")
            shutil.copyfile(conf, f"{conf}.orig")
            text = re.sub(r"(?m)^[ \t\v\f\r]*autoresize[ \t\v\f\r]*=.*$", "autoresize=false", read(conf))
            write(conf, text)
            if re.search(r"(?m)^ *autoresize *= *true *$", text):
                die("autoresize still enabled in knulli-boot.conf")
            if re.search(r"(?m)^ *format-internal *=", text):
                die("format-internal is set in knulli-boot.conf")
            print("\n".join(grep_n(conf, "autoresize")))
            rm_f(f"{boot}/boot/autoresize")              # first-boot flag (CubeXX image)
        if c.scr:
            with mounted(c, c.part(f"{self.prefix}_SHARE"), "exfat", "knshare") as share:   # /userdata
                install_next(c, self.key, share)

    def after_restore(self, c, role, mnt):
        conf = f"{mnt}/system/knulli.conf"
        if role != f"{self.prefix}_SHARE" or not os.path.isfile(conf):
            return
        keys = [ln for ln in read(conf).splitlines() if self.BOOT_KEYS.match(ln.strip())]
        log(f"{self.name}: {len(keys)} wifi/boot values from knulli.conf -> knulli-boot.conf")
        with mounted(c, c.part(f"{self.prefix}_BOOT"), "vfat", "knboot") as boot:
            boot_conf = f"{boot}/knulli-boot.conf"
            lines = [ln for ln in read(boot_conf).splitlines()
                     if not self.BOOT_KEYS.match(ln.strip())]
            write(boot_conf, "\n".join(lines + keys) + "\n")

    def verify(self, c):
        check_label(c, f"{self.prefix}_BOOT", self.label)
        check_label(c, f"{self.prefix}_SHARE", self.share)
        if c.n(f"{self.prefix}_SHARE") != c.n(f"{self.prefix}_BOOT") + 1:
            die(f"{self.name} SHARE must directly follow its boot partition")


class Knulli2(Knulli):
    """A second knulli (usually another version) with its own /userdata. Everything knulli
    runs after its ramdisk works from the mounted /boot; the ramdisk finds that by label=,
    so only the labels differ. Not tested on a device."""
    key, name, prefix = "knulli2", "knulli2", "KNU2"
    boot_key = "knulli"
    label, share = "KNULLI2", "SHARE2"
    copied = ("KNU2_BOOT",)
    roms = ("KNU2_SHARE", "SHARE2", "knulli2 /userdata")
    portmaster = (("KNU2_SHARE", "exfat", "SHARE2", "system/.local/share/PortMaster"),)
    ports = (("KNU2_SHARE", "exfat", "SHARE2", "roms/ports"),)
    tools = ("fatlabel",)
    settings = tuple(replace(st, role="KNU2_SHARE", prev_label="KNULLI2") for st in Knulli.settings)

    def fix_fs(self, c):
        # Before anything can look for KNULLI: the image's label is the same as knulli's.
        log(f"knulli2: label {c.part('KNU2_BOOT')} {self.label}")
        run(["fatlabel", c.part("KNU2_BOOT"), self.label])


class Rocknix(OS):
    """Needs system.gamesdevice, or its automount takes another OS's partition as games.
    On the G350 it needs its own U-Boot and boots by filesystem UUID (AmberELEC's ext4
    is labelled STORAGE too)."""
    key, name, prefix = "rocknix", "ROCKNIX", "RNX"
    copied = ("RNX_BOOT", "RNX_STOR")
    roms = ("RNX_ROMS", "GAMES", "ROCKNIX roms")
    tools = ("e2fsck", "resize2fs", "debugfs", "unsquashfs")
    # /storage/roms/ports: its games card (games-external) or /storage (games-internal).
    # Not checked on a ROCKNIX card yet: every place it may be, in that order.
    portmaster = (("RNX_ROMS", "exfat", "GAMES", "roms/ports/PortMaster"),
                  ("RNX_ROMS", "exfat", "GAMES", "ports/PortMaster"),
                  ("RNX_STOR", "ext4", "STORAGE", "games-internal/roms/ports/PortMaster"),
                  ("RNX_STOR", "ext4", "STORAGE", "roms/ports/PortMaster"))
    ports = tuple((r, f, lb, d[:-len("/PortMaster")]) for r, f, lb, d in portmaster)
    # /storage. Wi-Fi: NetworkManager with iwd (keyfiles with the PSK, root 0600; wifi.*
    # also in system.cfg). Restored after prepare's /usr/config seeding (chksysconfig would
    # rsync it over system.cfg otherwise); after_restore puts the card's lines back.
    settings = (Settings("RNX_STOR", "ext4", ".config/system/configs/system.cfg", (
        ".config/system/configs/system.cfg",
        ".config/emulationstation/es_settings.cfg",
        ".config/emulationstation/es_input.cfg",
        ".config/NetworkManager/system-connections",
        ".cache/iwd",
        ".cache/bluetooth",
        ".cache/system_timezone",
    ), exclude=("*NETPLAY_AP*",)),)

    def boot_values(self, c):
        u = c.device.uuids
        return {**super().boot_values(c), "RNX_BOOT_UUID": u.get("RNX_BOOT", ""),
                "RNX_STOR_UUID": u.get("RNX_STOR", "")}

    @staticmethod
    def uses_extlinux(c) -> bool:
        """G350 (scr-g350) and R36S (ini): /extlinux/extlinux.conf.dualboot on ROCKNIX's FAT."""
        return c.sel("rocknix") and c.bootmode in ("scr-g350", "ini")

    def extlinux(self, c) -> str:
        """/extlinux/extlinux.conf.dualboot on ROCKNIX's FAT partition; with the device's
        os_opts overlay (R36S panel), an FDTOVERLAYS line as in ROCKNIX's own one."""
        text = fill(read(f"{BOOT_DIR}/rocknix.extlinux.conf"), **self.boot_values(c))
        overlay = c.device.opt(self.key, "overlay")
        if overlay:
            text = re.sub(r"(?m)^(\s*)(FDT .*\n)", lambda m: f"{m[1]}{m[2]}{m[1]}FDTOVERLAYS {overlay}\n", text, count=1)
        return text

    def tools_for(self, c) -> tuple:
        fdt = c.device.opt(self.key, "aboot") or (c.panel and c.device.opt(self.key, "panel_dtb"))
        return self.tools + (("fdtput", "fdtget") if fdt else ())

    def fix_fs(self, c):
        log("ROCKNIX STORAGE: fsck + grow to 8G + remove .please_resize_me")
        grow_storage(c.part("RNX_STOR"))

    def prepare(self, c):
        # automount mounts system.gamesdevice if it exists; otherwise it mounts the first
        # unmounted partition of any >8GB disk as "external games", which here would be
        # another OS's partition. system.cfg lives on /storage, and chksysconfig restores
        # all of /usr/config over it on boot while retroarch.cfg is missing, so the whole
        # default config is seeded first (what ROCKNIX does on its first boot).
        log(f"ROCKNIX: seed /storage/.config and set system.gamesdevice to p{c.n('RNX_ROMS')}")
        with mounted(c, c.part("RNX_BOOT"), "vfat", "rnboot") as boot, \
             mounted(c, c.part("RNX_STOR"), "ext4", "rnstor") as stor:
            for f in ("KERNEL", "SYSTEM", c.device.dtb["rocknix"]):
                need_file(f"{boot}/{f}")
            if c.panel and c.device.opt(self.key, "panel_dtb"):
                panel_dtb(c, self.key, boot)
            rnsys = f"{c.mnt}/rnsys"
            run(["unsquashfs", "-q", "-f", "-d", rnsys, f"{boot}/SYSTEM", "usr/config"],
                stdout=subprocess.DEVNULL)
            if not os.path.isdir(f"{rnsys}/usr/config"):
                die("usr/config not found in ROCKNIX SYSTEM")
            os.makedirs(f"{stor}/.config", exist_ok=True)
            run(["cp", "-a", f"{rnsys}/usr/config/.", f"{stor}/.config/"])
            shutil.rmtree(rnsys)

            need_file(f"{stor}/.config/retroarch/retroarch.cfg")
            self.fix_system_cfg(c, stor)

            if self.uses_extlinux(c):
                conf = f"{boot}/extlinux/extlinux.conf.dualboot"
                write(conf, self.extlinux(c))
                print("--- ROCKNIX extlinux.conf.dualboot:")
                print(read(conf), end="")
            if c.device.opt(self.key, "aboot"):
                self.write_vendor_boot(c, boot)
            if c.scr:
                install_next(c, "rocknix", stor)             # /storage

    def fix_system_cfg(self, c, stor: str):
        """The card-specific lines of system.cfg (also after --restore replaced it)."""
        cfg = f"{stor}/.config/system/configs/system.cfg"
        need_file(cfg)
        lines = read(cfg).splitlines()
        if not any(ln.startswith("system.hostname=") for ln in lines):
            die("system.hostname missing from ROCKNIX system.cfg")
        lines = [ln for ln in lines
                 if not ln.startswith(("system.gamesdevice=", "system.automount="))]
        lines += ["system.automount=1",
                  f"system.gamesdevice=/dev/disk/by-partuuid/{c.partuuid(c.n('RNX_ROMS'))}"]
        if c.device.opt(self.key, "disable_updates"):
            # An update replaces KERNEL/SYSTEM but not the Android boot image built
            # in prepare, and its update.sh writes ROCKNIX's own U-Boot over the boot area.
            lines = [ln for ln in lines if not ln.startswith("updates.enabled=")]
            lines += ["updates.enabled=0"]
        write(cfg, "\n".join(lines) + "\n")
        print("\n".join(grep_n(cfg, r"^(system\.(automount|gamesdevice)|updates\.enabled)=")))

    def after_restore(self, c, role, mnt):
        if role == "RNX_STOR":
            self.fix_system_cfg(c, mnt)

    def write_vendor_boot(self, c, boot: str):
        """CubeXX (vendor U-Boot): KERNEL in an Android boot image (RNX_ABOOT) and the
        device's dtb, fixed for that U-Boot's firmware, raw in RNX_DTB."""
        o = c.device.opt(self.key, "aboot")
        kernel = open(f"{boot}/KERNEL", "rb").read()
        limit = int(o["max_kernel"], 0)
        if len(kernel) > limit:
            die(f"ROCKNIX KERNEL is {len(kernel)} bytes; the vendor U-Boot's bootm takes at most {limit}")
        image = android_boot_image(kernel, o)
        if len(image) > RNX_ABOOT_SIZE * S:
            die(f"ROCKNIX boot image ({len(image)} bytes) does not fit in {RNX_ABOOT_SIZE * S}")
        log(f"ROCKNIX: KERNEL ({len(kernel)} bytes, bootm limit {limit}) -> Android boot image "
            f"on {c.part('RNX_ABOOT')}")
        write_raw(c.part("RNX_ABOOT"), image)

        dtb = f"{c.mnt}/rocknix.dtb"
        shutil.copyfile(f"{boot}/{c.device.dtb['rocknix']}", dtb)
        fix_dtb(dtb, c.device.opt(self.key, "dtb_fixes"))
        blob = open(dtb, "rb").read()
        limit = int(c.device.opt(self.key, "dtb_fixes")["max_size"], 0)
        if len(blob) > min(limit, RNX_DTB_SIZE * S):
            die(f"ROCKNIX dtb is {len(blob)} bytes, more than {limit}")
        log(f"ROCKNIX: {c.device.dtb['rocknix']} ({len(blob)} bytes, fixed) -> {c.part('RNX_DTB')}")
        write_raw(c.part("RNX_DTB"), blob)

    def verify(self, c):
        for role, magic in (("RNX_ABOOT", b"ANDROID!"), ("RNX_DTB", bytes.fromhex("d00dfeed"))):
            if role in c.lay.n:
                with open(c.part(role), "rb") as f:
                    if f.read(len(magic)) != magic:
                        die(f"{c.part(role)}: no {magic!r} at its start")
        check_label(c, "RNX_BOOT", "ROCKNIX")
        check_label(c, "RNX_STOR", "STORAGE")
        check_label(c, "RNX_ROMS", "GAMES")
        check_partuuid(c, "RNX_ROMS")
        boot_uuid = c.device.uuids.get("RNX_BOOT")
        if boot_uuid:                                    # the device boots it by UUID
            if blkid(c.part("RNX_BOOT"), "UUID") != boot_uuid:
                die("ROCKNIX boot UUID changed")
            if blkid(c.part("RNX_STOR"), "UUID") != c.device.uuids["RNX_STOR"]:
                die("ROCKNIX STORAGE UUID changed")
            uuids = [blkid(c.path(n), "UUID") for n in c.lay.numbered()]
            if uuids.count(boot_uuid) != 1:
                die(f"UUID {boot_uuid} is used twice")


class BaseOS(OS):
    """CubeXX. A minimal OS that starts a frontend (NextUI, ...) the user copies to its FAT32
    BASEOS. Made to own the card: its scripts name mmcblk0p5/p6/p7 (rewritten in patch_root)
    and it installs its own boot loader in the raw area and on p4, flips its GPT entry for
    updates and grows and formats p7. On a shared card those destroy other OSes or stop
    everything booting, so these tools are removed (every caller checks that they exist)."""
    key, name, prefix = "baseos", "BaseOS", "BAS"
    copied = ("BAS_ROOT", "BAS_DATA", "BAS_RES")      # src has a 4th: its boot image (aboot)
    optional = ("BAS_RES",)
    roms = ("BAS_ROMS", "BASEOS", "BaseOS frontend + roms")   # FAT32, as its own first boot
    tools = ("e2fsck", "mkfs.vfat")
    # Only some frontends have PortMaster: spruceOS (Persistent/portmaster), TrimUI-style apps.
    portmaster = (("BAS_ROMS", "vfat", "BASEOS", "Persistent/portmaster"),
                  ("BAS_ROMS", "vfat", "BASEOS", "Apps/PortMaster"))
    ports = (("BAS_ROMS", "vfat", "BASEOS", "Roms/ports"),
             ("BAS_ROMS", "vfat", "BASEOS", "Data/ports"))

    def tools_for(self, c):
        return self.tools + ((seven_zip() or "7z",) if c.frontend and ".7z" in
                             c.frontend.asset.replace("\\", "") else ())

    # The frontend (with its Wi-Fi setup) and baseos.conf are on BASEOS and not backed up:
    # finding them would mean mounting every FAT partition on the card.
    settings = (Settings("BAS_DATA", "ext4", "bluealsa", ("bluetooth", "bluealsa", "dropbear",
                                                          "timezone", "ntp-enabled", "no-adb")),)
    REMOVED = ("usr/sbin/baseos-boot-migrate", "usr/sbin/baseos-update", "usr/sbin/expand-storage",
               "usr/sbin/gptgrow", "usr/sbin/gptslot", "usr/sbin/native-health",
               "usr/sbin/baseos-diag",                 # read-only, but reports on a p4 that isn't its
               "usr/share/baseos/native", "usr/share/baseos/boot-gzip", "etc/baseos/native-generation")
    SCANNED = ("init", "etc", "usr/bin", "usr/sbin", "usr/libexec")
    PART_ROLES = {b"p5": "BAS_ROOT", b"p6": "BAS_DATA", b"p7": "BAS_ROMS"}    # in its image
    DISK_RE = re.compile(rb"mmcblk0(p[0-9]+)?")
    README = ("This BaseOS is on a multi-boot card (multi_cfws): .bosupd updates and the fast\n"
              "loader are off. Rebuild the card for a new BaseOS. This partition is already full size.\n\n")

    def boot_image(self, c) -> bytes:
        """The kernel of the image's own boot image, unpacked (its U-Boot gunzips, knulli's
        does not), in a new Android boot image without its empty ramdisk."""
        o = c.device.opt(self.key, "aboot")
        src = c.device.src[self.key][3]
        with open(c.device.images[self.key], "rb") as f:
            f.seek(src.start * S)
            blob = f.read(src.size * S)
        if blob[:8] != b"ANDROID!":
            die("BaseOS: no Android boot image in its boot partition")
        size, page = struct.unpack("<I", blob[8:12])[0], struct.unpack("<I", blob[36:40])[0]
        kernel = blob[page:page + size]
        if kernel[:2] == b"\x1f\x8b":
            z = zlib.decompressobj(31)
            try:
                kernel = z.decompress(kernel)
            except zlib.error as e:
                die(f"BaseOS: cannot unpack its kernel: {e}")
            if not z.eof:
                die("BaseOS: its kernel is cut short")
        if kernel[0x38:0x3c] != b"ARMd":
            die("BaseOS: its kernel is not an arm64 Image")
        limit = int(o["max_kernel"], 0)
        image = android_boot_image(kernel, o)
        if len(kernel) > limit or len(image) > BAS_ABOOT_SIZE * S:
            die(f"BaseOS kernel is {len(kernel)} bytes; at most {min(limit, BAS_ABOOT_SIZE * S)} fit")
        return image

    def scan(self, root: str):
        """(path, bytes) of each file in SCANNED that names the card."""
        for top in self.SCANNED:
            walk = [(root, [], [top])] if os.path.isfile(f"{root}/{top}") else os.walk(f"{root}/{top}")
            for d, _, files in walk:
                for name in sorted(files):
                    path = f"{d}/{name}"
                    if os.path.islink(path) or not os.path.isfile(path):
                        continue
                    with open(path, "rb") as f:
                        data = f.read()
                    if self.DISK_RE.search(data):
                        yield path, data

    def patch_root(self, root: str, n: dict):
        for rel in self.REMOVED:
            path = f"{root}/{rel}"
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            else:
                rm_f(path)
        numbers = {old: b"p%d" % n[role] for old, role in self.PART_ROLES.items()}
        seen = set()
        for path, data in list(self.scan(root)):
            rel = os.path.relpath(path, root)
            for m in self.DISK_RE.finditer(data):
                if b"\0" in data or m.group(1) not in numbers:
                    die(f"BaseOS {rel} uses {m.group().decode()}: a release this script doesn't "
                        "know, which could damage the other OSes")
                seen.add(m.group(1))
            with open(path, "wb") as f:
                f.write(self.DISK_RE.sub(lambda m: b"mmcblk0" + numbers[m.group(1)], data))
            print(f"  patched {rel}")
        if seen != set(numbers):
            die("BaseOS: its scripts no longer name mmcblk0p5/p6/p7 (a new release?)")

    def format(self, c):
        role, label, what = self.roms
        log(f"Creating FAT32 {label} ({what}) on {c.part(role)}")
        run(["mkfs.vfat", "-F", "32", "-n", label, c.part(role)])

    def fix_fs(self, c):
        log("BaseOS rootfs and userdata: fsck")
        fsck(c.part("BAS_ROOT"))
        fsck(c.part("BAS_DATA"))

    def prepare(self, c):
        n = c.lay.n
        image = self.boot_image(c)
        log(f"BaseOS: kernel unpacked -> Android boot image ({len(image)} bytes) on {c.part('BAS_ABOOT')}")
        write_raw(c.part("BAS_ABOOT"), image)
        log(f"BaseOS: partitions p{n['BAS_ROOT']}/p{n['BAS_DATA']}/p{n['BAS_ROMS']}, no boot loader "
            "install, updates or storage expansion")
        with mounted(c, c.part("BAS_ROOT"), "ext4", "basroot") as root, \
             mounted(c, c.part("BAS_ROMS"), "vfat", "basroms", "quiet,utf8") as roms:
            # quiet: FAT has no modes, so setting them must not fail (7z)
            self.patch_root(root, n)
            # what its expand-storage would put there
            share = f"{root}/usr/share/baseos"
            need_file(f"{share}/baseos.conf")
            shutil.copyfile(f"{share}/baseos.conf", f"{roms}/baseos.conf")
            readme = f"{share}/card-readme.txt"
            write(f"{roms}/README-BaseOS.txt", self.README + (read(readme) if os.path.isfile(readme) else ""))
            if c.frontend:
                log(f"BaseOS: {c.frontend.name} {c.frontend_file[0]} -> BASEOS ({c.part('BAS_ROMS')})")
                install_frontend(c.frontend, c.frontend_file[1], roms)

    def verify(self, c):
        with open(c.part("BAS_ABOOT"), "rb") as f:
            if f.read(8) != b"ANDROID!":
                die(f"{c.part('BAS_ABOOT')}: no Android boot image")
        check_label(c, "BAS_ROMS", "BASEOS")
        ours = {b"p%d" % c.n(role) for role in self.PART_ROLES.values()}
        with mounted(c, c.part("BAS_ROOT"), "ext4", "basroot", "ro") as root:
            for rel in self.REMOVED:
                if os.path.lexists(f"{root}/{rel}"):
                    die(f"BaseOS {rel} is still there")
            for path, data in self.scan(root):
                if any(m.group(1) not in ours for m in self.DISK_RE.finditer(data)):
                    die(f"BaseOS {path} still names another partition")


def android_apps(c) -> tuple:
    return android_apps_zip(IMGDIR, c.device.opt("android", "apps"), c.device.images["android"])


def android_apks(path: str) -> list:
    """The .apk entries at the top of the apps ZIP, after checking the whole file."""
    name = os.path.basename(path)
    try:
        with zipfile.ZipFile(path) as z:
            apks = [i for i in z.infolist() if re.fullmatch(r"[\w+-][\w.+ -]*\.apk", i.filename, re.ASCII)
                    and stat.S_IFMT(i.external_attr >> 16) in (0, stat.S_IFREG)]
            size = sum(i.file_size for i in apks)
            if size > 2 * GIB * S * 9 // 10:     # fits on the smallest games partition
                die(f"{name} is too large unpacked ({size >> 20}M of .apk files)")
            if z.testzip():
                die(f"{name} is damaged: download it again")
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as e:
        die(f"{name}: {e}")
    if "RetroArch.apk" not in {i.filename for i in apks}:
        die(f"{name}: no RetroArch.apk (has its layout changed?)")
    return apks


class Android(OS):
    """andr36oid (Android 11). Finds its partitions by GPT name. On a card laid out by its
    own flasher its first start may repartition; layout_r36s_gpt has no p2, which makes that
    script stop. userdata is left blank: Android formats a blank one (fstab: formattable)."""
    key, name, prefix = "android", "andr36oid", "AND"
    copied = ("AND_BOOT", "AND_SYS", "AND_VENDOR", "AND_META", "AND_MISC", "AND_CACHE")
    roms = ("AND_ROMS", AND_ROMS_LABEL, "andr36oid games")
    tools = ("fatlabel",)

    def fix_fs(self, c):
        # dArkOS mounts LABEL=BOOT, which is this partition's label in the image.
        log(f"andr36oid: label {c.part('AND_BOOT')} {AND_BOOT_LABEL}, blank userdata ({c.part('AND_DATA')})")
        run(["fatlabel", c.part("AND_BOOT"), AND_BOOT_LABEL])
        run(["dd", "if=/dev/zero", f"of={c.part('AND_DATA')}", "bs=1M", "count=1", "conv=fsync",
             "status=none"])

    def prepare(self, c):
        """The device's or --panel board's dtb, as its flasher picks a profile, and an
        unpacked kernel."""
        dtb = c.dtb(self.key)
        with mounted(c, c.part("AND_BOOT"), "vfat", "andboot") as boot:
            for f in ("Image.gz", "ramdisk.uimg", f"{c.android_profile}/{dtb}"):
                need_file(f"{boot}/{f}")
            log(f"andr36oid: {dtb} from {c.android_profile}" + (f" (--panel {c.panel})" if c.panel else ""))
            shutil.copyfile(f"{boot}/{c.android_profile}/{dtb}", f"{boot}/{dtb}")
            with gzip.open(f"{boot}/Image.gz", "rb") as f:
                kernel = f.read()
            if kernel[56:60] != b"ARM\x64":
                die("andr36oid Image.gz is not an arm64 kernel (image changed?)")
            with open(f"{boot}/Image", "wb") as f:
                f.write(kernel)
        # Its own installer needs an AUTOAPK partition that firstresize mounts, and that
        # script stops on this card (no p2), so the .apk files are left to install by hand.
        apps, why = android_apps(c)
        if not apps:
            log(f"andr36oid apps: not copied ({why})")
            return
        log(f"andr36oid: .apk files of {os.path.basename(apps)} -> {AND_APPS_DIR}/ on ANDROMS")
        apks = android_apks(apps)
        with mounted(c, c.part("AND_ROMS"), "exfat", "androms") as roms, zipfile.ZipFile(apps) as z:
            os.makedirs(f"{roms}/{AND_APPS_DIR}", exist_ok=True)
            for i in apks:
                with z.open(i) as src, open(f"{roms}/{AND_APPS_DIR}/{i.filename}", "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
        print(f"{len(apks)} .apk files")

    def verify(self, c):
        check_label(c, "AND_BOOT", AND_BOOT_LABEL)
        check_label(c, "AND_ROMS", AND_ROMS_LABEL)
        for role in ("AND_SYS", "AND_VENDOR"):
            if blkid(c.part(role), "TYPE") not in ("erofs", "ext4"):
                die(f"{c.part(role)}: no andr36oid file system")
        for role, name in (("AND_BOOT", "BOOT"), ("AND_SYS", "system"), ("AND_DATA", "userdata"),
                           ("AND_ROMS", "EASYROMS")):
            if blkid(c.part(role), "PARTLABEL") != name:
                die(f"{c.part(role)} is not named {name}")


class ArchR(OS):
    """Arch R (ArcherOS), a ROCKNIX relative: same panel driver, same /storage. Its root is
    an ext4 partition that pacman updates. Its first boot would grow partition 3 and add
    partition 4 (.please_resize_me, removed here); its initramfs mounts the roms from
    STORAGE's partition + 1 only for p3/p4, so /mount-storage.sh on its FAT, a hook of that
    initramfs, mounts them and turns off what would change the shared card."""
    key, name, prefix = "archr", "Arch R", "ARC"
    no_volminus = True     # its initramfs opens the card over USB (recovery) while Vol- is held
    copied = ("ARC_BOOT", "ARC_ROOT", "ARC_STOR")
    roms = ("ARC_ROMS", ARC_ROMS_LABEL, "Arch R roms")
    tools = ("e2fsck", "resize2fs", "debugfs", "e2label")
    # Its roms partition is /storage/roms.
    portmaster = (("ARC_ROMS", "exfat", ARC_ROMS_LABEL, "ports/PortMaster"),)
    ports = (("ARC_ROMS", "exfat", ARC_ROMS_LABEL, "ports"),)
    # /storage; Wi-Fi is connman with iwd. The marker is ROCKNIX's too: prev_label decides.
    settings = (Settings("ARC_STOR", "ext4", ".config/system/configs/system.cfg", (
        ".config/system/configs/system.cfg",
        ".config/archr-launcher",
        ".config/emulationstation/es_settings.cfg",
        ".config/emulationstation/es_input.cfg",
        ".cache/iwd",
        ".cache/connman",
        ".cache/bluetooth",
    ), exclude=(".cache/iwd/ap", ".cache/iwd/ap/*"), prev_label="ARCHR_ROOT"),)

    def extlinux(self, c) -> str:
        return fill(read(f"{BOOT_DIR}/archr.extlinux.conf"), DTB=c.dtb(self.key),
                    STOR_LABEL=ARC_STOR_LABEL)

    def tools_for(self, c) -> tuple:
        return self.tools + (("fdtput", "fdtget") if c.device.opt(self.key, "panel_dtb") else ())

    def fix_fs(self, c):
        log(f"Arch R STORAGE: fsck + grow to 8G + remove .please_resize_me + label {ARC_STOR_LABEL}")
        grow_storage(c.part("ARC_STOR"))
        run(["e2label", c.part("ARC_STOR"), ARC_STOR_LABEL])

    def prepare(self, c):
        with mounted(c, c.part("ARC_BOOT"), "vfat", "arboot") as boot:
            for f in ("KERNEL", c.device.dtb[self.key]):
                need_file(f"{boot}/{f}")
            if c.device.opt(self.key, "panel_dtb"):      # R36S; the G350 dtb has its panel
                panel_dtb(c, self.key, boot)
            write(f"{boot}/extlinux/extlinux.conf.dualboot", self.extlinux(c))
            write(f"{boot}/mount-storage.sh",
                  fill(read(f"{BOOT_DIR}/archr.mount-storage.sh"), ROMS=c.n("ARC_ROMS"),
                       ROMS_LABEL=ARC_ROMS_LABEL))
            print("--- Arch R extlinux.conf.dualboot:")
            print(self.extlinux(c), end="")
        if c.scr:
            with mounted(c, c.part("ARC_STOR"), "ext4", "arstor") as stor:
                install_next(c, self.key, stor)          # /storage
        if not c.restore:
            return
        # chksysconfig copies /usr/config over a restored system.cfg while retroarch.cfg is
        # missing, so the default config goes first (what its first boot does).
        log("Arch R: seed /storage/.config (for --restore)")
        with mounted(c, c.part("ARC_ROOT"), "ext4", "arroot", "ro") as root, \
             mounted(c, c.part("ARC_STOR"), "ext4", "arstor") as stor:
            os.makedirs(f"{stor}/.config", exist_ok=True)
            run(["cp", "-a", f"{root}/usr/config/.", f"{stor}/.config/"])
            need_file(f"{stor}/.config/retroarch/retroarch.cfg")

    def verify(self, c):
        check_label(c, "ARC_BOOT", "ARCHR")
        check_label(c, "ARC_ROOT", "ARCHR_ROOT")
        check_label(c, "ARC_STOR", ARC_STOR_LABEL)
        check_label(c, "ARC_ROMS", ARC_ROMS_LABEL)


ALL_OSES = [AmberELEC(), DarkOS(), ArkOS(), MustardOS(), Knulli(), Knulli2(), Rocknix(), BaseOS(), Android(), ArchR()]
OS_BY_KEY = {o.key: o for o in ALL_OSES}


def osname(key: str) -> str:
    return OS_BY_KEY[key].name


def render(c: Choices, os_key: str) -> str:
    """Fill src/boot.ini.<os> (the copy on the OS's own BOOT partition; U-Boot never reads it)."""
    o = OS_BY_KEY[os_key]
    boot, root = c.n(f"{o.prefix}_BOOT"), c.n(f"{o.prefix}_ROOT")
    if c.panel_ini and os_key == c.device.panels["os"]:
        return panel_boot_ini(c, boot, root)
    path = f"{HERE}/boot.ini.{os_key}"
    if not os.path.isfile(path):
        die(f"missing {path}")
    return fill(read(path), BOOT=boot, BOOTX=hx(boot), ROOT=root, ROOT2=f"{root:02x}",
                ROOT_PU=c.partuuid(root), DTB=c.dtb(os_key))


def panel_boot_ini(c: Choices, boot: int, root: int) -> str:
    """The --panel folder's boot.ini (dArkOSen) for this card: root= by PARTUUID and its
    partition for mmc 1:1. Checked to be the simple form (bootargs, loads, booti)."""
    text = c.panel_ini
    if (len(re.findall(r"(?m)^setenv bootargs .*\broot=\S+", text)) != 1
            or not re.search(r"(?m)^booti ", text) or "mmc 1:1 " not in text
            or re.search(r"(?m)^\s*(if|run|sysboot|source)\b", text)):
        die(f"{c.panel_dir}/boot.ini is not the expected simple boot.ini (image changed?)")
    text = re.sub(r"\broot=[^\s\"]+", f"root=PARTUUID={c.partuuid(root)}", text)
    return text.replace("mmc 1:1 ", f"mmc 1:{hx(boot)} ")


# One-shot "boot OS next" (boot.scr modes only; boot.ini mode would need fatwrite):
# multiboot-next writes next=<os> to NEXT_FILE on the boot selector partition, and
# boot.scr reads it, clears it (fatwrite "next=" + newline) and boots that OS unless
# a key is held.
NEXT_FILE = "nextboot.txt"
NEXT_PATHS = {  # where multiboot-next is installed on each OS: (mount, path under it)
    "amberelec": ("/storage", "/bin/multiboot-next"),
    "darkos": ("", "/usr/local/bin/multiboot-next"),
    "arkos": ("", "/usr/local/bin/multiboot-next"),
    "mustardos": ("", "/usr/local/bin/multiboot-next"),
    "knulli": ("/userdata", "/multiboot-next"),
    "knulli2": ("/userdata", "/multiboot-next"),
    "rocknix": ("/storage", "/bin/multiboot-next"),
    "archr": ("/storage", "/bin/multiboot-next"),
}


def next_path(os_key: str) -> str:
    return "".join(NEXT_PATHS[os_key])


def next_helper(c: Choices) -> str:
    """src/multiboot-next with this card's values."""
    bootsel = c.n("BOOTSEL")
    path = f"{HERE}/multiboot-next"
    if not os.path.isfile(path):
        die(f"missing {path}")
    return fill(read(path), DEVICE=c.device.name, OSES=" ".join(c.user_os),
                PARTUUID=c.partuuid(bootsel), PARTNUM=bootsel,
                DISKID_AT=568 if c.device.gpt else 440,   # GPT: disk GUID in the header
                DISKID_HEX=bytes.fromhex(DISKID)[::-1].hex())          # as stored (little endian)


def install_next(c: Choices, os_key: str, mountpoint: str):
    """Write multiboot-next onto an OS partition mounted at mountpoint."""
    dst = mountpoint + NEXT_PATHS[os_key][1]
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    write(dst, next_helper(c))
    try:
        os.chmod(dst, 0o755)
    except OSError:
        pass                    # exFAT (knulli /userdata) has no modes: run it with sh
    print(f"--- multiboot-next for {osname(os_key)}: {next_path(os_key)}")


# PortMaster autoinstall on every OS: multiboot-autoinstall (src/, the same file everywhere)
# copies port zips into the PortMaster/autoinstall folder of each OS that has PortMaster,
# using this card's autoinstall.json (written beside it). It works from any OS on the card
# or from a PC with the card in a reader.
AUTOINSTALL = "multiboot-autoinstall"
AUTOINSTALL_JSON = "autoinstall.json"
AUTOINSTALL_HOME = {  # where both go on each OS: (role, fstype, its mount on the OS, dir under it)
    "amberelec": ("AMB_STOR", "ext4", "/storage", "/bin"),
    "darkos": ("DRK_ROOT", "btrfs", "", "/usr/local/bin"),
    "arkos": ("ARK_ROOT", "ext4", "", "/usr/local/bin"),
    "mustardos": ("MUS_ROOT", "ext4", "", "/usr/local/bin"),
    "knulli": ("KNU_SHARE", "exfat", "/userdata", ""),
    "knulli2": ("KNU2_SHARE", "exfat", "/userdata", ""),
    "rocknix": ("RNX_STOR", "ext4", "/storage", "/bin"),
    "archr": ("ARC_STOR", "ext4", "/storage", "/bin"),
    "android": ("AND_ROMS", "exfat", f"{AND_ROMS_LABEL}:", ""),   # its games partition
    "baseos": ("BAS_ROMS", "vfat", "BASEOS:", ""),           # the root of its FAT32 partition
}


def autoinstall_path(os_key: str) -> str:
    _, _, mount, sub = AUTOINSTALL_HOME[os_key]
    return f"{mount}{sub}/{AUTOINSTALL}"


def autoinstall_json(c: Choices) -> str:
    """This card's autoinstall.json: one target (partition + folder) per line, kind
    "portmaster" (PortMaster's folder) or "ports" (the ports folder), each OS's in the order
    they are tried. multiboot-autoinstall reads it with sed: keep the layout (one target per
    line, these keys, no quotes or commas in values)."""
    targets = []
    for kind in ("portmaster", "ports"):
        for os_key in c.user_os:
            for role, fstype, label, folder in getattr(OS_BY_KEY[os_key], kind):
                if role in c.lay.n:
                    targets.append({"kind": kind, "os": os_key, "name": osname(os_key),
                                    "part": c.n(role), "fstype": fstype, "label": label,
                                    "dir": folder})
    head = {"format": 2, "device": c.device.name, "table": c.device.table, "disk_id": DISKID,
            "default": c.default}
    lines = ["{"] + [f"  {json.dumps(k)}: {json.dumps(v)}," for k, v in head.items()]
    lines.append(f'  "oses": {json.dumps(c.user_os)},')
    lines.append('  "targets": [')
    lines += [f"    {json.dumps(t)}{',' if i < len(targets) - 1 else ''}" for i, t in enumerate(targets)]
    lines += ["  ]", "}"]
    text = "\n".join(lines) + "\n"
    if json.loads(text)["targets"] != targets:
        die("autoinstall.json does not read back")
    for t in targets:
        if not re.fullmatch(r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*", t["dir"]) or ".." in t["dir"].split("/"):
            die(f"bad PortMaster folder for {t['name']}: {t['dir']}")
    return text


def install_autoinstall(c: Choices):
    """multiboot-autoinstall and autoinstall.json on every OS, and a copy of the JSON in src/."""
    text = autoinstall_json(c)
    generated = f"{HERE}/{AUTOINSTALL_JSON}.generated"          # for use from a PC (gitignored)
    write(generated, text)
    if os.environ.get("SUDO_USER"):
        run(["chown", f"{os.environ['SUDO_USER']}:", generated], check=False)
    script = read(f"{HERE}/{AUTOINSTALL}")
    for os_key in c.user_os:
        role, fstype, _, sub = AUTOINSTALL_HOME[os_key]
        opts = "compress=zlib:1" if fstype == "btrfs" else ""
        log(f"{osname(os_key)}: {AUTOINSTALL} + {AUTOINSTALL_JSON} -> {autoinstall_path(os_key)} "
            f"(p{c.n(role)})")
        with mounted(c, c.part(role), fstype, f"ai-{os_key}", opts) as mnt:
            d = mnt + sub
            os.makedirs(d, exist_ok=True)
            write(f"{d}/{AUTOINSTALL}", script)
            write(f"{d}/{AUTOINSTALL_JSON}", text)
            try:
                os.chmod(f"{d}/{AUTOINSTALL}", 0o755)
            except OSError:
                pass                # FAT/exFAT have no modes: run it with sh or bash
            if read(f"{d}/{AUTOINSTALL_JSON}") != text:
                die(f"{osname(os_key)}: {AUTOINSTALL_JSON} did not read back")


# ============================================================================ 5. boot script
def boot_title(c: Choices) -> str:
    title = f"{osname(c.default)} (no key)"
    for key, os_key in c.key_pairs:
        title += f" / {osname(os_key)} ({key.name})"
    return title


def boot_branches(c: Choices) -> str:
    """if <Vol- held> ... elif <Vol+ held> ... else <default> fi. Key combinations
    (L1+R1) are tested before their single keys."""
    text = ""
    pairs = sorted(c.key_pairs, key=lambda p: -len(p[0].pins))
    for i, (key, os_key) in enumerate(pairs):
        if c.bootmode == "ini":
            cond = " && ".join(f"gpio input {pin}" for pin in key.pins)
        else:
            cond = f'test "${{key}}" = "{key.var}"'
        text += f"{'if' if i == 0 else 'elif'} {cond}; then\n" + OS_BY_KEY[os_key].branch(c)
    if c.bootmode != "ini":                  # one-shot request from multiboot-next (no key held)
        for os_key in c.key_os:
            text += f'elif test "${{next}}" = "{os_key}"; then\n' + OS_BY_KEY[os_key].branch(c)
    return text + "else\n" + OS_BY_KEY[c.default].branch(c) + "fi\n"


def next_block(c: Choices) -> str:
    """boot.scr: read and clear a one-shot request into ${next}."""
    b = hx(c.n("BOOTSEL"))
    return f"""\
# One-shot boot request: multiboot-next (installed on each OS) writes next=<os> to
# {NEXT_FILE} on this partition. It is read and cleared here, before booting; a held
# key still wins. The file is only rewritten when it held a request.
setenv next
if load ${{devtype}} ${{devnum}}:{b} 0x30001000 {NEXT_FILE}; then
  env import -t 0x30001000 ${{filesize}} next
  if test -n "${{next}}"; then
    mw.b 0x30002000 0x6e 1
    mw.b 0x30002001 0x65 1
    mw.b 0x30002002 0x78 1
    mw.b 0x30002003 0x74 1
    mw.b 0x30002004 0x3d 1
    mw.b 0x30002005 0x0a 1
    fatwrite ${{devtype}} ${{devnum}}:{b} 0x30002000 {NEXT_FILE} 6
  fi
fi

"""


def layout_comment(c: Choices) -> list:
    return ["# Layout:"] + [f"#   {p.line()}" for p in c.lay.parts]


# G350, Hardkernel U-Boot: "gpio input" works, so the keys are tested in the branches.
def boot_ini_g350(c: Choices) -> str:
    """G350 and R36S (same SoC, same key pins)."""
    d = c.device
    args = (f" --device {d.key}" if d.key != DEFAULT_DEVICE else "") + f" --os {','.join(c.user_os)}"
    args += f" --default {c.default}" + (f' --panel "{c.panel}"' if c.panel else "")
    args += f" --wait {c.wait}" if c.wait else ""
    lines = [
        "odroidgoa-uboot-config",
        "",
        f"# ---- {d.name} multi-boot: {boot_title(c)} ----",
        f"# Generated by flash-dualboot.sh{args}",
        f"# Hold the key at power-on. Pins are from {d.key_source}:",
        "#   Vol- = GPIO2_A1 = pin 65, Vol+ = GPIO2_A0 = pin 64, both active low.",
        '# U-Boot 2017.09 "gpio input" returns the pin value as exit status, so it is',
        f'# "true" (0) only while the key is held. If the command fails, {osname(c.default)} boots.',
        "#",
        *layout_comment(c),
    ]
    if c.uboot_os != d.boot[-1]["uboot_os"]:
        lines.append(f"# Run by the U-Boot of the {osname(c.uboot_os)} image (needed for {osname(c.uboot_os)}).")
    if c.amb_p1:
        lines.append("# AmberELEC updates overwrite this file: restore it from boot.ini.dualboot.")
    wait = f"# --wait: time to read the key picture (logo.bmp) and hold a key.\nsleep {c.wait}\n\n" if c.wait else ""
    return "\n".join(lines) + "\n\n" + wait + extra_keys_block(c) + boot_branches(c)


def key_logo(c: Choices, w: int, h: int) -> bytes:
    """logo.bmp (24-bit) of w x h pixels listing which key starts which OS; b"" if the
    screen is too small for it. U-Boot (ini mode) shows it at power-on."""
    if w < 480 or h < 320:
        return b""
    with open(KEY_FONT, "rb") as f:
        glyphs = f.read()[-95 * 16 * 32:]
    black, box, white, yellow, grey = ((0, 0, 0), (38, 48, 60), (255, 255, 255), (255, 209, 102), (154, 165, 177))
    rows = [bytearray(w * 3) for _ in range(h)]         # top row first, pixels B G R

    def rect(x, y, x2, y2, color):
        for row in rows[y:y2]:
            row[x * 3:x2 * 3] = bytes(color[::-1]) * (x2 - x)

    def text(x, y, s, color, back):
        x = (w - 16 * len(s)) // 2 if x is None else x
        for i, ch in enumerate(s):
            cell = (ord(ch) - 32) * 512 if " " <= ch <= "~" else 0
            for gy in range(32):
                for gx in range(16):
                    a, px = glyphs[cell + gy * 16 + gx], (x + i * 16 + gx) * 3
                    if a and 0 <= px < w * 3:
                        rows[y + gy][px:px + 3] = bytes(
                            (back[k] * (255 - a) + color[k] * a) // 255 for k in (2, 1, 0))

    lines = [("No button", osname(c.default), yellow)] + [(k.name, osname(o), white) for k, o in c.key_pairs]
    step = min(62, (h - 120) // len(lines))
    x, y = (w - 440) // 2, 64 + (h - 120 - step * len(lines)) // 2
    text(None, 20, "Hold a button to choose", white, black)
    for key, name, color in lines:
        rect(x, y, x + 184, y + min(step - 2, 48), box)
        dy = (min(step - 2, 48) - 32) // 2
        text(x + 20, y + dy, key, white, box)
        text(x + 220, y + dy, name, color, black)
        y += step
    text(None, h - 44, "Let go when the system starts", grey, black)
    pad = bytes(-w * 3 % 4)
    data = b"".join(bytes(row) + pad for row in reversed(rows))
    return (struct.pack("<2sIHHI", b"BM", 54 + len(data), 0, 0, 54)
            + struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(data), 3779, 3779, 0, 0) + data)


def install_key_logo(c: Choices, path: str):
    """Replace the logo.bmp at path (kept as logo-original.bmp) by the key picture, in the
    same size: U-Boot shows that one on this screen."""
    with open(path, "rb") as f:
        head = f.read(26)
    w, h = struct.unpack_from("<ii", head, 18) if head[:2] == b"BM" and len(head) == 26 else (0, 0)
    picture = key_logo(c, w, abs(h)) if w <= 4096 and abs(h) <= 4096 else b""
    if not picture:
        print(f"NOTE: no key picture for a {w}x{abs(h)} logo; keeping the dArkOS one")
        return
    os.replace(path, f"{os.path.dirname(path)}/logo-original.bmp")
    with open(path, "wb") as f:
        f.write(picture)


def keys_block(c: Choices) -> str:
    """boot.scr: read the keys into ${key} (src/boot/keys.<bootmode>.cmd).
    scr-g350: ROCKNIX's mainline U-Boot reads the GPIO register with setexpr.
    scr-rgb30: knulli's U-Boot (no gpio, no setexpr) compares register bytes copied to RAM.
    env-h700: the vendor U-Boot sets up and reads the PE pins with setexpr (${mb_key})."""
    path = f"{BOOT_DIR}/keys.{c.bootmode}.cmd"
    if not os.path.isfile(path):
        die(f"missing {path}")
    return "\n" + read(path) + extra_keys_block(c) + "\n"


def extra_keys_block(c: Choices) -> str:
    """Cards with more OSes than the volume keys cover: src/boot/keys.<bootmode>.extra.cmd
    (pull-ups and reading of the device's extra_keys), appended to the key reading."""
    if len(c.key_os) <= len(KEY_NAMES):
        return ""
    path = f"{BOOT_DIR}/keys.{c.bootmode}.extra.cmd"
    if not os.path.isfile(path):
        die(f"{c.device.name}: more than {len(KEY_NAMES) + 1} OSes need {path}")
    return read(path).replace("@KEY_DTB@", c.device.extra_key_source)


def boot_cmd_g350(c: Choices) -> str:
    uboot = "ROCKNIX's U-Boot 2025.10" if c.uboot_os == "rocknix" else f"{osname(c.uboot_os)}'s mainline U-Boot"
    lines = [
        f"# ---- G350 multi-boot: {boot_title(c)} ----",
        f"# Generated by flash-dualboot.sh --os {','.join(c.user_os)} --default {c.default}",
        f"# Run by {uboot} (script bootmeth). Source of boot.scr:",
        "#   mkimage -A arm64 -O linux -T script -C none -d boot.cmd boot.scr",
        "# Hold the key at power-on. Vol+ = GPIO2_A0, Vol- = GPIO2_A1 (gpio-keys in",
        '# rk3326-batlexp-g350.dtb), both active low. In this U-Boot "gpio input" returns',
        "# success instead of the pin value and nothing enables the pins' pull-ups, so the",
        "# script sets the pull-ups (PX30 GRF GPIO2A_P, 01 = pull-up, upper 16 bits = write",
        "# mask) and reads GPIO2's EXT_PORTA register (bit 0 = Vol+, bit 1 = Vol-).",
        "# Partition numbers after ${devnum}: are hex.",
        "#",
        *layout_comment(c),
    ]
    return "\n".join(lines) + "\n" + keys_block(c) + next_block(c) + boot_branches(c)




def boot_cmd_rgb30(c: Choices) -> str:
    lines = [
        f"# ---- RGB30 multi-boot: {boot_title(c)} ----",
        f"# Generated by flash-dualboot.sh --device rgb30 --os {','.join(c.user_os)} --default {c.default}",
        "# Source of boot.scr (mkimage -A arm64 -T script -C none -d boot.cmd boot.scr).",
        "# Hold the key at power-on. Vol+ = GPIO3_A7, Vol- = GPIO3_B0 (gpio-keys-vol in",
        "# rk3566-powkiddy-rgb30.dtb), both active low. knulli's U-Boot has no gpio or setexpr",
        "# command, so the script enables the pull-ups (RK3568 SYS_GRF GPIO3A_P/GPIO3B_P,",
        "# 01 = pull-up, upper 16 bits = write mask), copies GPIO3's EXT_PORT register to RAM",
        "# and compares bytes: byte 0 bit 7 = Vol+ (< 0x80 = held), byte 1 bit 0 = Vol-",
        "# (0xfe = held, the other B pins are pulled up).",
        "# Partition numbers after ${devnum}: are hex.",
        "#",
        *layout_comment(c),
    ]
    return "\n".join(lines) + "\n" + keys_block(c) + next_block(c) + boot_branches(c)


# CubeXX, Allwinner vendor U-Boot 2018.05 (env-h700): no boot script. Its bootcmd always
# ends in "run setargs_mmc boot_normal" (it rewrites bootcmd itself), so the choice is a
# new boot_normal, plus mb_* variables, added to the uboot_os image's env and written to
# the card's shared "env" partition (env_set_vars). It has the simple command parser
# (no hush: "if" etc. are unknown commands, tested), so a command can't branch: the key
# bits pick the name of the variable to run.
def env_line(text: str) -> str:
    """A src/boot/*.cmd template as one env value: comment lines dropped, ";"-joined."""
    lines = [ln.strip() for ln in text.splitlines()]
    return "; ".join(ln for ln in lines if ln and not ln.startswith("#"))


def boot_env_h700(c: Choices) -> str:
    keys = keys_block(c)
    lines = [
        f"# ---- {c.device.name} multi-boot: {boot_title(c)} ----",
        f"# Generated by flash-dualboot.py --device {c.device.key} --os {','.join(c.user_os)} --default {c.default}",
        f"# U-Boot env variables added to {os.path.basename(c.uboot_img)}'s env (one per line,",
        "# name=value) and written to the shared env partition. Keys, from src/boot/keys.env-h700.cmd:",
        *[f"#   {ln.lstrip('# ')}" for ln in keys.splitlines() if ln.startswith("#")],
        "#",
        *layout_comment(c),
        f"mb_keys={env_line(keys)}",
    ]
    for os_key in c.user_os:
        lines.append(f"mb_{os_key}={env_line(OS_BY_KEY[os_key].branch(c))}")
    # No hush, so no "if": the key bits (1 = released) name the variable to run,
    # mb_sel<Vol+><Vol->. Vol+ wins when both are held. If that fails (no such variable,
    # or the boot fails), boot_normal goes on to the default OS.
    vol = dict(zip(KEY_VARS, c.key_os))               # volminus / volplus -> OS
    sel = {"11": c.default, "10": vol.get("volminus", c.default), "01": vol.get("volplus", c.default),
           "00": vol.get("volplus", vol.get("volminus", c.default))}
    for bits, os_key in sel.items():
        lines.append(f"mb_sel{bits}=run mb_{os_key}")
    lines.append(f"boot_normal=run mb_keys; run mb_sel${{mb_up}}${{mb_dn}}; run mb_{c.default}")
    return "\n".join(lines)


def env_vars(boot_cfg: str) -> list:
    """boot_env_h700 text -> [(name, value)]."""
    return [tuple(ln.split("=", 1)) for ln in boot_cfg.splitlines() if ln and not ln.startswith("#")]


def boot_config(c: Choices) -> str:
    """The shared boot.ini (ini), boot.cmd (scr-*) or env variables (env-*), ending in
    one newline."""
    gen = {"ini": boot_ini_g350, "scr-g350": boot_cmd_g350, "scr-rgb30": boot_cmd_rgb30,
           "env-h700": boot_env_h700}[c.bootmode]
    return gen(c).rstrip("\n") + "\n"


# ============================================================================ 6. plan
def card_size_for_plan(c: Choices):
    r = run(["blockdev", "--getsz", c.dev], check=False,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    c.total = int(r.stdout) if r.returncode == 0 and r.stdout.strip() else 0
    if not c.total:
        c.total = PLAN_TOTAL
        print(f"(plan: {c.dev} not readable, assuming a {PLAN_TOTAL}-sector / 62.5GB card)")
    for f in c.images():
        if not os.path.isfile(f):
            print(f"(plan: WARNING image not found: {f})")
            if f == c.uboot_img:
                print(f"(plan: that image is always needed on the {c.device.name}: U-Boot comes from it)")


def show_plan(c: Choices):
    note = "" if c.sel(c.uboot_os) else f", although {c.uboot_os} is not installed"
    print(f"Device:   {c.device.name}")
    print(f"OSes:     {' '.join(c.user_os)}")
    print(f"U-Boot:   {os.path.basename(c.uboot_img)} (always needed{note})")
    if c.trust:
        a, b = c.trust["sectors"]
        print(f"Trust:    sectors {a}-{b - 1} (BL31) from {os.path.basename(c.device.images[c.trust['os']])}")
    if c.panel:
        p = c.device.panels
        print(f"Panel:    {c.panel} ({p['dir']}/ in the {osname(p['os'])} image; its dtbs go to "
              f"{', '.join(osname(o) for o in p['for'] if c.sel(o))}"
              f"{' and ' if any(c.sel(o) for o in p['for']) else ''}p1)")
    if c.sel("android"):
        print(f"Android:  {c.android_profile}/{c.dtb('android')} (its profile for this "
              f"{'panel' if c.panel else 'device'})")
        apps, why = android_apps(c)
        print("Apps:     " + (f"{os.path.basename(apps)}: its .apk files go to {AND_APPS_DIR}/ on p{c.n('AND_ROMS')}, "
                               "to install by hand in Android" if apps else f"not copied ({why})"))
    used = [o for o in c.device.all_os if c.sel(o)]
    print("Images:   " + "\n          ".join(f"{osname(o)}: {os.path.basename(c.device.images[o])}"
                                          for o in used))
    for o, text in c.device.image_notes:
        if c.sel(o) or (c.device.images[o] == c.uboot_img and o not in c.device.copies):
            print(f"NOTE:     {text}")
    for o, orig in c.device.copies.items():
        if c.sel(o) and c.device.images[o] == c.device.images[orig]:
            print(f"NOTE:     only one {orig} image found: {o} is a second copy of the same version.")
    if c.bootmode == "scr-g350" and c.uboot_os == "rocknix" and c.sel("mustardos"):
        print("WARNING:  MustardOS has not been tested with the ROCKNIX U-Boot (needed for ROCKNIX).")
    untested = [osname(o) for o in c.untested if c.sel(o)]
    if untested:
        uboot = ("" if c.uboot_os == c.device.boot[-1]["uboot_os"]
                 else f" with the {osname(c.uboot_os)} U-Boot")
        print(f"WARNING:  not tested on a {c.device.name}{uboot} yet: {', '.join(untested)}.")
    print(f"Keys:     no key = {osname(c.default)}")
    for key, os_key in c.key_pairs:
        pins = f"pin {key.pins[0]}" if len(key.pins) == 1 else "pins " + "+".join(map(str, key.pins))
        print(f"          {key.name} ({pins}) = {osname(os_key)}")
    if c.bootmode == "ini":
        print("Logo:     picture of these keys at power-on (logo.bmp on p1)"
              + (f", {c.wait} s before they are read" if c.wait else ""))
    if c.scr:
        print(f"Next:     multiboot-next OS boots OS once ({NEXT_FILE} on p{c.n('BOOTSEL')}; a held key wins)")
        for os_key in c.user_os:
            print(f"          {osname(os_key)}: {next_path(os_key)}")
    print(f"Autoinstall: {AUTOINSTALL} ZIP copies ports to each OS's PortMaster/autoinstall;")
    print(f"          {AUTOINSTALL} -p PORT/DIR FILE copies files into each OS's ports/PORT/DIR")
    for os_key in c.user_os:
        o = OS_BY_KEY[os_key]
        pm, pt = (", ".join(f"p{c.n(r)}:{d}" for r, _, _, d in lst if r in c.lay.n)
                  or "none" for lst in (o.portmaster, o.ports))
        print(f"          {o.name}: {autoinstall_path(os_key)} (PortMaster: {pm}; ports: {pt})")
    if c.restore:
        have = [o.name for o, _ in restore_archives(c)] if os.path.isdir(c.restore) else []
        print(f"Restore:  {', '.join(have) or 'nothing'} settings from {c.restore}")
    if c.pmamber:
        print(f"PortMaster: {c.portmaster[0] or 'latest release (downloaded on the real run)'} "
              f"in AmberELEC's roms/ports (p{c.n('AMB_ROMS')})")
    if c.frontend:
        print(f"Frontend: {c.frontend.name} {c.frontend_file[0] or 'latest release (downloaded on the real run)'} "
              f"on BASEOS (p{c.n('BAS_ROMS')})")
    print(f"Partitions on {c.dev} ({hsize(c.total)}):")
    for p in c.lay.parts:
        print(f"  {p.line()}")
    n = c.lay.n
    first, *more = c.device.numbers           # later groups only when their first role exists
    roles = list(first) + [r for g in more if g[0] in n for r in g]
    print("Numbers:  " + " ".join(f"{r}_N={n.get(r, '-')}" for r in roles))


def print_plan(c: Choices, boot_cfg: str):
    show_plan(c)
    print("\n---- sfdisk script")
    print(c.lay.sfdisk, end="")
    if c.bootmode == "ini":
        print("\n---- boot.ini (p1)")
    elif c.scr:
        print("\n---- boot.cmd (p1, compiled to boot.scr)")
    else:
        print(f"\n---- U-Boot env additions (p{c.n('ENV')} \"env\")")
    print(boot_cfg, end="")
    for o in c.oses:
        if not (o.key == "archr" or (o.key == "rocknix" and Rocknix.uses_extlinux(c))):
            continue
        print(f"\n---- {o.name} /extlinux/extlinux.conf.dualboot (p{c.n(o.prefix + '_BOOT')})")
        print(o.extlinux(c), end="")
        found = panel_of(c, o.key)
        if found:
            print(f"\n---- {o.name} /{c.dtb(o.key)} = {c.device.dtb[o.key]} with {found[0]}:")
            print('  compatible = "rocknix,generic-dsi"')
            print("  panel_description (from the --panel stock dtb, as importpanel.py):")
            print("".join(f"    {ln}\n" for ln in found[1]), end="")
    for os_key in c.device.os_boot_ini:
        if c.sel(os_key):
            o = OS_BY_KEY[os_key]
            print(f"\n---- {o.name} {o.boot_ini} (p{c.n(o.prefix + '_BOOT')})")
            print(render(c, os_key), end="")
    if c.scr:
        print("\n---- multiboot-next (installed on each OS)")
        print(next_helper(c), end="")
    print(f"\n---- {AUTOINSTALL_JSON} (installed on each OS beside {AUTOINSTALL})")
    print(autoinstall_json(c), end="")


# ============================================================================ 7. flash
def read(path: str) -> str:
    with open(path, errors="surrogateescape") as f:
        return f.read()


def write(path: str, text: str):
    with open(path, "w", errors="surrogateescape") as f:
        f.write(text)


def is_block(path: str) -> bool:
    try:
        return stat.S_ISBLK(os.stat(path).st_mode)
    except OSError:
        return False


@contextmanager
def mounted(c: Choices, source: str, fstype: str, name: str, options: str = ""):
    """Mount source on <tmp>/<name>; sync and unmount when the block ends. After an
    error the mount is left to cleanup(), as everything is unmounted there."""
    path = f"{c.mnt}/{name}"
    os.makedirs(path, exist_ok=True)
    run(["mount", "-t", fstype, *(["-o", options] if options else []), source, path])
    yield path
    run(["sync"])
    run(["umount", path])


def cleanup(mnt: str):
    for d in sorted(glob.glob(f"{mnt}/*")):
        if os.path.ismount(d):
            run(["umount", d], check=False)
    if any(os.path.ismount(d) for d in glob.glob(f"{mnt}/*")):
        print(f"WARNING: could not unmount everything under {mnt}; not removing it", file=sys.stderr)
    else:
        shutil.rmtree(mnt, ignore_errors=True)


def unmount_dev(dev: str):
    """Unmount every partition of dev that the desktop may have auto-mounted."""
    run(["udevadm", "settle"], check=False)
    with open("/proc/mounts") as f:
        mounts = [line.split()[:2] for line in f]
    unescape = lambda s: re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), s)
    for target in sorted((unescape(m[1]) for m in mounts if m[0].startswith(dev)), reverse=True):
        if run(["umount", target], check=False).returncode:
            run(["umount", "-l", target])


def fsck(part: str):
    """e2fsck -fy; exit code 1 (errors corrected) is fine."""
    if run(["e2fsck", "-fy", part], check=False).returncode > 1:
        die(f"e2fsck failed on {part}")


def grow_storage(part: str):
    """AmberELEC and ROCKNIX: grow the copied ext4 STORAGE and drop the first-boot resize
    flag (their fs-resize would "parted resizepart 100%" the STORAGE partition)."""
    fsck(part)
    run(["resize2fs", part])
    run(["debugfs", "-w", "-R", "rm /.please_resize_me", part])
    if "please_resize_me" in output(["debugfs", "-R", "ls -l /", part]):
        die(f"resize flag still present on {part}")


def tar_copy(src: str, dst: str) -> bool:
    """Copy a tree with tar (no owners/permissions, as exFAT has none)."""
    flags = ["--no-same-permissions", "--no-same-owner"]
    try:
        pack = subprocess.Popen(["tar", *flags, "-cf", "-", "."], cwd=src, stdout=subprocess.PIPE)
    except OSError:
        return False
    unpack = subprocess.run(["tar", *flags, "-xf", "-", "-C", dst], stdin=pack.stdout)
    pack.stdout.close()
    return pack.wait() == 0 and unpack.returncode == 0


def blkid(part: str, tag: str) -> str:
    return output(["blkid", "-s", tag, "-o", "value", part], check=False).strip()


def check_label(c: Choices, role: str, label: str):
    if blkid(c.part(role), "LABEL") != label:
        die(f"{c.part(role)} is not {label}")


def check_partuuid(c: Choices, role: str):
    want = c.partuuid(c.n(role))
    if blkid(c.part(role), "PARTUUID").lower() != want:
        die(f"PARTUUID of {c.part(role)} is not {want}")


# ---------------------------------------------------------------------------- PortMaster
PM_LATEST = "https://api.github.com/repos/PortsMaster/PortMaster-GUI/releases/latest"
PM_ASSET = "PortMaster.zip"
PM_MAX = 512 * MIB * S           # refuse an absurdly large zip (as downloaded, or unpacked)


def fetch(url: str, limit: int) -> bytes:
    if not url.startswith("https://"):
        die(f"not an https URL: {url}")
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            data = r.read(limit + 1)
    except (OSError, http.client.HTTPException, ValueError) as e:
        die(f"download failed: {url}: {e}")
    if len(data) > limit:
        die(f"{url} is larger than {limit} bytes")
    return data


def latest_asset(api: str, pattern: str, what: str) -> tuple:
    """(release tag, file name, url, "sha256:..." or "") of the asset of a GitHub release."""
    try:
        rel = json.loads(fetch(api, 8 * 1024 * 1024))
        tag = rel["tag_name"]
        asset = next(a for a in rel["assets"] if re.fullmatch(pattern, a["name"]))
        return tag, asset["name"], asset["browser_download_url"], asset.get("digest") or ""
    except (ValueError, KeyError, TypeError, StopIteration):
        die(f"no {pattern} in the latest {what} release ({api})")


def download_portmaster() -> tuple:
    """(release tag, PortMaster.zip) of the latest PortMaster-GUI release, checked against
    the SHA-256 GitHub lists for it."""
    log("Downloading the latest PortMaster release")
    tag, _, url, digest = latest_asset(PM_LATEST, re.escape(PM_ASSET), "PortMaster")
    data = fetch(url, PM_MAX)
    if digest != "sha256:" + hashlib.sha256(data).hexdigest():
        die(f"{url}: SHA-256 is not the one GitHub lists ({digest or 'none'})")
    check_portmaster(data)
    print(f"PortMaster {tag}: {len(data)} bytes, SHA-256 OK")
    return tag, data


def check_portmaster(data: bytes):
    """Only plain files and folders under PortMaster/, and the launcher is there."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            if sum(i.file_size for i in infos) > PM_MAX:
                die(f"{PM_ASSET} is too large unpacked")
            if z.testzip():
                die(f"{PM_ASSET} is damaged")
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as e:
        die(f"{PM_ASSET}: {e}")
    for i in infos:
        parts = i.filename.rstrip("/").split("/")
        if parts[0] != "PortMaster" or ".." in parts or "" in parts or "\\" in i.filename \
                or stat.S_IFMT(i.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR):
            die(f"{PM_ASSET}: unexpected entry {i.filename}")
    names = {i.filename for i in infos}
    for f in ("PortMaster/PortMaster.sh", "PortMaster/control.txt", "PortMaster/pugwash"):
        if f not in names:
            die(f"{PM_ASSET}: {f} is missing (has PortMaster's layout changed?)")


def install_portmaster(data: bytes, ports: str):
    """What PortMaster's own installer does on AmberELEC (controlfolder /roms/ports): unzip
    there and move the launcher out of the folder, next to the ports."""
    os.makedirs(ports, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(ports)
    os.replace(f"{ports}/PortMaster/PortMaster.sh", f"{ports}/PortMaster.sh")


# ---------------------------------------------------------------------------- frontends
def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return "sha256:" + h.hexdigest()


def fetch_file(url: str, path: str, limit: int):
    """Download url to path (through path.part)."""
    if not url.startswith("https://"):
        die(f"not an https URL: {url}")
    part = f"{path}.part"
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
            total, done, shown = int(r.headers.get("Content-Length") or 0), 0, 0
            if total > limit:
                die(f"{url} is larger than {limit} bytes")
            if total > shutil.disk_usage(os.path.dirname(path)).free:
                die(f"not enough free space in {os.path.dirname(path)} for {hsize(total // S)}")
            while True:
                block = r.read(1 << 20)
                if not block:
                    break
                done += len(block)
                if done > limit:
                    die(f"{url} is larger than {limit} bytes")
                f.write(block)
                if total and done * 10 // total > shown:
                    shown = done * 10 // total
                    print(f"  {shown * 10}%")
        if total and done != total:
            die(f"download cut short: {url} ({done} of {total} bytes)")
        os.replace(part, path)
    except (OSError, http.client.HTTPException, ValueError) as e:
        die(f"download failed: {url}: {e}")
    finally:
        rm_f(part)
    if "SUDO_UID" in os.environ:
        os.chown(path, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))


def seven_zip() -> str:
    return next((t for t in ("7z", "7zz", "7za") if shutil.which(t)), "")


def download_frontend(fe: Frontend) -> tuple:
    """(release tag, archive path): the latest release, in IMGDIR (reused when its SHA-256 is
    the one GitHub lists), checked."""
    log(f"Looking up the latest {fe.name} release")
    tag, name, url, digest = latest_asset(f"https://api.github.com/repos/{fe.repo}/releases/latest",
                                          fe.asset, fe.name)
    if "/" in name or not digest:
        die(f"{fe.name} {tag}: GitHub lists no usable file or SHA-256 for {name}")
    path = f"{IMGDIR}/{name}"
    if os.path.isfile(path) and sha256_file(path) == digest:
        print(f"{name} is already in {IMGDIR}")
    else:
        log(f"Downloading {name} to {IMGDIR}")
        fetch_file(url, path, fe.max_size)
        if sha256_file(path) != digest:
            rm_f(path)
            die(f"{url}: SHA-256 is not the one GitHub lists ({digest})")
    frontend_files(fe, path)
    print(f"{fe.name} {tag}: SHA-256 OK")
    return tag, path


def frontend_entries(path: str) -> list:
    """[(name, size, is a directory, is a plain file or directory)] of an archive."""
    if path.endswith(".zip"):
        try:
            with zipfile.ZipFile(path) as z:
                return [(i.filename.rstrip("/"), i.file_size, i.is_dir(),
                         stat.S_IFMT(i.external_attr >> 16) in (0, stat.S_IFREG, stat.S_IFDIR))
                        for i in z.infolist()]
        except (zipfile.BadZipFile, OSError) as e:
            die(f"{path}: {e}")
    r = run([seven_zip() or "7z", "l", "-slt", "-ba", "-sccUTF-8", path], check=False,
            capture_output=True, text=True)
    if r.returncode:
        die(f"{path}: {r.stderr.strip() or r.stdout.strip()}")
    out = []
    for block in r.stdout.split("\n\n"):
        f = dict(ln.split(" = ", 1) for ln in block.splitlines() if " = " in ln)
        if "Path" in f:
            # Attributes: Windows letters (D = directory), then the Unix mode if stored
            win, _, unix = f.get("Attributes", "").partition(" ")
            isdir = "D" in win or unix.startswith("d")
            plain = "L" not in win and unix[:1] in ("", "-", "d") \
                and not f.get("Symbolic Link") and not f.get("Hard Link")
            out.append((f["Path"].rstrip("/"), int(f.get("Size") or 0), isdir, plain))
    return out


def frontend_files(fe: Frontend, path: str) -> dict:
    """{name in the archive: path on BASEOS} of its files, checked."""
    entries = frontend_entries(path)
    tops = {name.split("/")[0] for name, *_ in entries}
    if fe.strip and len(tops) != 1:
        die(f"{path}: expected one top folder, found {len(tops)} (has {fe.name}'s layout changed?)")
    files = {}
    for name, _, isdir, plain in entries:
        parts = name.split("/")
        if not plain or ".." in parts or "" in parts or "." in parts \
                or re.search(r'[\x00-\x1f<>:"|?*\\]', name):
            die(f"{path}: unexpected entry {name!r}")
        dst = "/".join(parts[1:] if fe.strip else parts)
        if not isdir and dst and dst not in fe.skip:
            files[name] = dst
    if sum(size for _, size, *_ in entries) > fe.max_size:
        die(f"{path} is too large unpacked")
    if fe.marker not in files.values():
        die(f"{path}: {fe.marker} is missing (has {fe.name}'s layout changed?)")
    return files


def install_frontend(fe: Frontend, path: str, dst: str):
    files = frontend_files(fe, path)
    if path.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                name = i.filename.rstrip("/")
                if i.is_dir():                      # empty folders too (Roms/..., Saves/...)
                    rel = name.split("/", 1)[1] if fe.strip and "/" in name else "" if fe.strip else name
                    os.makedirs(f"{dst}/{rel}", exist_ok=True)
                elif name in files:
                    out = f"{dst}/{files[name]}"
                    os.makedirs(os.path.dirname(out), exist_ok=True)
                    with z.open(i) as src, open(out, "wb") as f:
                        shutil.copyfileobj(src, f, 1 << 20)
    else:
        if fe.strip or fe.skip:
            die("internal: strip/skip are for zip archives")
        run([seven_zip(), "x", "-y", "-bd", "-bso0", f"-o{dst}", path])
    for out in files.values():
        if not os.path.isfile(f"{dst}/{out}"):
            die(f"{fe.name}: {out} was not unpacked")
    print(f"  {len(files)} files")


# ---------------------------------------------------------------------------- settings
# --backup DIR: each OS's Settings (system and Wi-Fi settings, not saves) from a card this
# script built, found by fstype + marker, into DIR/<os>.tar.gz (entries <role>/<path>).
# --restore DIR: on a real run, after the per-OS steps, unpacked onto the new card.
RO_OPTIONS = {"ext4": "ro,noload", "btrfs": "ro", "exfat": "ro", "vfat": "ro"}
# Our own checks (restore) instead of tarfile's filters: "data"/"tar" refuse absolute
# symlinks such as /etc/localtime, and Python 3.14 uses "data" unless told otherwise.
TAR_FILTER = {"filter": "fully_trusted"} if hasattr(tarfile, "fully_trusted_filter") else {}


def excluded(st: Settings, rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in st.exclude)


def settings_on_card(dev: str, mnt) -> dict:
    """{os key: [(Settings, partition), ...]} for the settings found on dev."""
    found, wanted = {}, {st.fstype for o in ALL_OSES for st in o.settings}
    parts = [ln.split()[0] for ln in output(["lsblk", "-lnpo", "NAME,TYPE", dev]).splitlines()
             if ln.split()[1:] == ["part"]]
    for part in parts:
        fstype = blkid(part, "TYPE")
        if fstype not in wanted:
            continue
        # prev_label: which copy of an OS it is (the boot partition comes right before it)
        num = re.search(r"\d+$", part).group()
        prev = blkid(part[:-len(num)] + str(int(num) - 1), "LABEL")
        with mounted(mnt, part, fstype, "probe", RO_OPTIONS[fstype]) as d:
            hits = [(o, st) for o in ALL_OSES for st in o.settings
                    if st.fstype == fstype and os.path.lexists(f"{d}/{st.marker}")
                    and st.prev_label in ("", prev)]
        # ROCKNIX and Arch R have the same marker: a matching prev_label is the better hit.
        hits = [h for h in hits if h[1].prev_label] or hits
        if len(hits) > 1:
            die(f"{part} looks like several OSes' settings: {', '.join(o.name for o, _ in hits)}")
        for o, st in hits:
            if any(s2.role == st.role for s2, _ in found.get(o.key, [])):
                die(f"{o.name} settings ({st.role}) found twice: on {part} and earlier")
            found.setdefault(o.key, []).append((st, part))
    return found


def backup(dev: str, outdir: str):
    if os.geteuid() != 0:
        die("run as root (sudo)")
    if not is_block(dev):
        die(f"{dev} is not a block device")
    check_card(dev)
    mnt = types.SimpleNamespace(mnt=tempfile.mkdtemp(prefix="multiboot.", dir="/tmp"))
    try:
        unmount_dev(dev)
        found = settings_on_card(dev, mnt)
        if not found:
            die(f"no OS settings found on {dev}")
        os.makedirs(outdir, exist_ok=True)
        os.chmod(outdir, 0o700)                  # Wi-Fi passwords
        owner = (int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"])) \
            if "SUDO_UID" in os.environ else None
        manifest = [f"# --backup of {dev}, {time.strftime('%Y-%m-%d %H:%M:%S')}",
                    "# os role partition entries"]
        for o in ALL_OSES:
            if o.key not in found:
                continue
            out = f"{outdir}/{o.key}.tar.gz"
            with tarfile.open(out, "w:gz") as tar:
                for st, part in found[o.key]:
                    log(f"{o.name}: settings from {part} ({st.role}) -> {out}")
                    count = 0

                    def keep(ti, st=st):
                        nonlocal count
                        if excluded(st, ti.name.split("/", 1)[1]):
                            return None
                        count += 1
                        return ti

                    with mounted(mnt, part, st.fstype, "backup", RO_OPTIONS[st.fstype]) as d:
                        for pattern in st.paths:
                            paths = sorted(glob.glob(f"{d}/{glob.escape(pattern) if not glob.has_magic(pattern) else pattern}"))
                            if not paths:
                                print(f"  not on the card: {pattern}")
                            for full in paths:
                                rel = os.path.relpath(full, d)
                                tar.add(full, arcname=f"{st.role}/{rel}", filter=keep)
                    print(f"  {count} entries")
                    manifest.append(f"{o.key} {st.role} {part} {count}")
            os.chmod(out, 0o600)
            if owner:
                os.chown(out, *owner)
        write(f"{outdir}/manifest.txt", "\n".join(manifest) + "\n")
        if owner:
            os.chown(outdir, *owner)
            os.chown(f"{outdir}/manifest.txt", *owner)
        log(f"Done: {outdir} ({', '.join(osname(k) for k in found)}). Restore on a new card "
            f"with --restore {outdir}")
    finally:
        cleanup(mnt.mnt)


def restore_archives(c: Choices) -> list:
    """(OS, archive) for the selected OSes that have a backup in --restore DIR."""
    return [(o, f"{c.restore}/{o.key}.tar.gz") for o in c.oses
            if o.settings and os.path.isfile(f"{c.restore}/{o.key}.tar.gz")]


def restore(c: Choices):
    for o, path in restore_archives(c):
        roles = {st.role: st for st in o.settings}
        with tarfile.open(path) as tar:
            by_role = {}
            links = set()
            for m in tar.getmembers():
                role, _, rest = m.name.partition("/")
                parts = rest.split("/")
                if role not in roles or not rest or m.name.startswith("/") or ".." in parts \
                        or not (m.isfile() or m.isdir() or m.issym() or m.islnk()):
                    die(f"{path}: unexpected entry {m.name}")
                if any("/".join(parts[:i]) in links for i in range(1, len(parts))):
                    die(f"{path}: {m.name} goes through a symlink in the backup")
                if m.issym():
                    links.add(rest)
                if excluded(roles[role], rest):
                    continue
                m.name = rest
                if m.islnk():
                    m.linkname = m.linkname.partition("/")[2]
                by_role.setdefault(role, []).append(m)
            for role, members in by_role.items():
                if role not in c.lay.n:
                    print(f"  {o.name}: no {role} on this card, skipped")
                    continue
                st = roles[role]
                log(f"Restoring {o.name} settings ({len(members)} entries) onto {c.part(role)}")
                with mounted(c, c.part(role), st.fstype, f"restore-{role.lower()}") as d:
                    for m in members:            # symlinks already on the card
                        parent = os.path.realpath(os.path.join(d, os.path.dirname(m.name)))
                        if not (parent + "/").startswith(d + "/"):
                            die(f"{path}: {m.name} would land outside {c.part(role)}")
                    tar.extractall(d, members=members, numeric_owner=True, **TAR_FILTER)
                    o.after_restore(c, role, d)


def preflight(c: Choices):
    """Real run: refuse anything that looks wrong before touching the card."""
    if os.geteuid() != 0:
        die("run as root (sudo)")
    if not is_block(c.dev):
        die(f"{c.dev} is not a block device")
    if not os.path.isfile(c.uboot_img):
        die(f"image not found: {c.uboot_img} (always needed on the {c.device.name}: U-Boot comes "
            f"from it, even without {c.uboot_os} in --os)")
    for f in c.images():
        if not os.path.isfile(f):
            die(f"image not found: {f}")
    for o in c.device.os_boot_ini:
        if c.sel(o) and not os.path.isfile(f"{HERE}/boot.ini.{o}"):
            die(f"missing {HERE}/boot.ini.{o}")
    if c.scr and not os.path.isfile(f"{HERE}/multiboot-next"):
        die(f"missing {HERE}/multiboot-next")
    if c.bootmode == "ini" and not os.path.isfile(KEY_FONT):
        die(f"missing {KEY_FONT}")
    if not os.path.isfile(f"{HERE}/{AUTOINSTALL}"):
        die(f"missing {HERE}/{AUTOINSTALL}")

    tools = ["sfdisk", "wipefs", "mkfs.exfat", "blkid", "partprobe"]
    if not c.amb_p1 and not c.bootmode.startswith("env-"):
        tools += ["mkfs.vfat"]                     # BOOTSEL (env-*: none)
    if c.scr:
        tools += ["mkimage"]                       # boot.cmd -> boot.scr
    for o in c.oses:
        tools += o.tools_for(c)
    for t in dict.fromkeys(tools):
        if not shutil.which(t):
            die(f"missing tool: {t}")

    # The kernel must mount these (checked now: a failed mount comes after the card is erased).
    kver = os.uname().release
    for fs in ["vfat", "ext4", "exfat"] + (["btrfs"] if c.sel("darkos") else []):
        run(["modprobe", "-q", fs], check=False)
        with open("/proc/filesystems") as f:
            if fs not in f.read().split():
                if not os.path.isdir(f"/lib/modules/{kver}"):
                    die(f"the kernel can't mount {fs}: /lib/modules/{kver} is missing (the kernel "
                        "was updated since boot); reboot and run again")
                die(f"the kernel can't mount {fs} (no {fs} module for kernel {kver})")

    if c.restore:
        if not os.path.isdir(c.restore):
            die(f"--restore: {c.restore} is not a directory")
        if not restore_archives(c):
            die(f"--restore: {c.restore} has no backup of {', '.join(c.user_os)} "
                "(<os>.tar.gz, written by --backup)")

    # The layout itself scales to the card size and refuses cards too small for the
    # selected OSes (make_layout).
    check_card(c.dev)
    size = int(output(["blockdev", "--getsize64", c.dev]))
    if not 32 * 1000**3 <= size < 2 * 1024**4:
        die(f"{c.dev} is {size} bytes, expected an SD card of 32GB to 2TiB")
    c.total = int(output(["blockdev", "--getsz", c.dev]))
    if c.sel("android") and android_apps(c)[0]:
        log("Checking andr36oid's apps ZIP")
        android_apks(android_apps(c)[0])
    if c.pmamber:                                  # last: the other checks need no network
        c.portmaster = download_portmaster()
    if c.frontend:
        c.frontend_file = download_frontend(c.frontend)


def check_card(dev: str):
    """Guard against the wrong disk: a whole removable disk (USB reader) or an SD slot
    (mmcblk), not the disk holding the running system."""
    name = os.path.basename(os.path.realpath(dev))
    sysfs = f"/sys/block/{name}"
    if not os.path.isdir(sysfs):
        die(f"{dev} is not a whole disk (give the disk, e.g. /dev/sdb, not a partition)")
    with open(f"{sysfs}/removable") as f:
        removable = f.read().strip() == "1"
    if not (removable or name.startswith("mmcblk")):
        die(f"{dev} is not a removable disk or SD card slot")
    if output(["findmnt", "-rno", "SOURCE", "/"], check=False).startswith(dev):
        die(f"{dev} holds the running root fs!")


def flash(c: Choices, boot_cfg: str):
    dev, lay = c.dev, c.lay
    run(["lsblk", "-o", "NAME,SIZE,FSTYPE,LABEL,MODEL,TRAN", dev])
    print()
    show_plan(c)
    print()
    try:
        answer = input(f"ALL DATA ON {dev} WILL BE DESTROYED. Type YES to continue: ")
    except EOFError:
        answer = ""
    if answer != "YES":
        die("aborted")

    # 1. partition table
    log(f"Unmounting and wiping {dev}")
    unmount_dev(dev)
    for part in sorted(glob.glob(f"{dev}?*")):
        if is_block(part):
            run(["wipefs", "-a", part], check=False, stdout=subprocess.DEVNULL)
    run(["wipefs", "-a", dev])
    table = c.device.table.upper()
    log(f"Writing {table} (label-id {lay.sfdisk.splitlines()[1].split()[1]})")
    run(["sfdisk", "--wipe", "always", "--wipe-partitions", "always", dev], input=lay.sfdisk, text=True)
    if run(["partprobe", dev], check=False, stderr=subprocess.DEVNULL).returncode:
        run(["blockdev", "--rereadpt", dev], check=False)
    unmount_dev(dev)
    for num in lay.numbered():
        if not is_block(c.path(num)):
            die(f"{c.path(num)} missing after partitioning")

    # 2. U-Boot
    first, end = c.device.uboot_sectors
    # Clear the gap between the partition table and U-Boot: a boot loader left there by an
    # earlier image can run instead of ours (the H700 boot ROM tries sector 16 before 512).
    gap = table_end(c.device)
    if gap < first:
        log(f"Clearing sectors {gap}-{first - 1}")
        run(["dd", "if=/dev/zero", f"of={dev}", f"bs={S}", f"seek={gap}", f"count={first - gap}",
             "conv=notrunc,fsync", "status=none"])
    log(f"Writing U-Boot (sectors {first}-{end - 1}) from {os.path.basename(c.uboot_img)}")
    run(["dd", f"if={c.uboot_img}", f"of={dev}", f"bs={S}", f"skip={first}", f"seek={first}",
         f"count={end - first}", "conv=notrunc,fsync", "status=none"])
    if c.trust:
        img, (a, b) = c.device.images[c.trust["os"]], c.trust["sectors"]
        with open(img, "rb") as f:
            f.seek(a * S)
            if f.read(4) != b"BL3X":
                die(f"no trust image (BL3X) at sector {a} of {img}")
        log(f"Writing the trust image (BL31, sectors {a}-{b - 1}) from {os.path.basename(img)}")
        run(["dd", f"if={img}", f"of={dev}", f"bs={S}", f"skip={a}", f"seek={a}",
             f"count={b - a}", "conv=notrunc,fsync", "status=none"])

    # 3. copy the OS partitions, fix their filesystems, create the ROM filesystems
    for o in c.oses:
        o.copy(c)
    unmount_dev(dev)
    for o in c.oses:
        o.fix_fs(c)
    # Stale data from an earlier layout can look like a filesystem to libblkid, and
    # mkfs.exfat (exfatprogs >= 1.4) refuses with "Device has existing signatures".
    unmount_dev(dev)
    bootsel = "BOOTSEL" in lay.n and not c.amb_p1    # a FAT32 BOOTSEL to create
    to_wipe = [c.path(p.num) for p in lay.parts if p.rom]
    if bootsel:
        to_wipe.append(c.part("BOOTSEL"))
    run(["wipefs", "-a", *to_wipe], stdout=subprocess.DEVNULL)
    if bootsel:
        log(f"Creating FAT32 BOOTSEL on {c.part('BOOTSEL')}")
        run(["mkfs.vfat", "-F", "32", "-n", "BOOTSEL", c.part("BOOTSEL")])
    for o in c.oses:
        o.format(c)
    unmount_dev(dev)

    # 4. per-OS first-boot work, then the --restore settings
    for o in c.oses:
        o.prepare(c)
    if c.restore:
        restore(c)
    install_autoinstall(c)

    # 5. shared boot config on p1
    install_boot_config(c, boot_cfg)

    # 6. verify
    log("Verification")
    run(["sfdisk", "-d", dev])
    run(["blkid", *[c.path(n) for n in lay.numbered()]])
    if bootsel:
        check_label(c, "BOOTSEL", "BOOTSEL")
    for o in c.oses:
        o.verify(c)
    labels = [blkid(c.path(n), "LABEL") for n in lay.numbered()]
    for label in c.device.unique_labels:
        if labels.count(label) > 1:
            die(f"label {label} is used twice")

    run(["sync"])
    if run(["eject", dev], check=False, stderr=subprocess.DEVNULL).returncode:
        run(["udisksctl", "power-off", "-b", dev], check=False, stderr=subprocess.DEVNULL)
    log("Done. Card is safe to remove.")
    show_plan(c)


def write_raw(part: str, data: bytes):
    """Write data to the start of a raw partition."""
    with open(part, "r+b") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def android_boot_image(kernel: bytes, o: dict) -> bytes:
    """Android boot image, header v0, kernel only (empty cmdline: bootargs come from the
    env). Same layout and id as mkbootimg: header and kernel each padded to page_size."""
    page = o["page_size"]
    ident = hashlib.sha1(kernel + struct.pack("<I", len(kernel)) + struct.pack("<I", 0)
                         + struct.pack("<I", 0)).digest()
    head = struct.pack("<8s10I16s512s32s1024s", b"ANDROID!", len(kernel), int(o["kernel_addr"], 0),
                       0, int(o["ramdisk_addr"], 0), 0, 0, int(o["tags_addr"], 0), page, 0, 0,
                       o["name"].encode(), b"", ident, b"")
    pad = lambda b: b + bytes(-len(b) % page)
    return pad(head) + pad(kernel)


def panel_of(c: Choices, os_key: str):
    """ROCKNIX and Arch R (the same panel driver) on --panel cards with os_opts panel_dtb:
    (target, panel_description lines) from the board's stock dtb (the one dArkOS boots
    with), or None."""
    if not (c.panel and c.device.opt(os_key, "panel_dtb")):
        return None
    stock = c.panel_file(c.dtb(c.device.panels["os"]))
    return panel_description(stock) if stock else None


def panel_dtb(c: Choices, os_key: str, boot: str):
    """The OS's dtb with the --panel board's panel (what mipi-panel.dtbo would apply):
    a copy named os_opts panel_dtb, which extlinux.conf.dualboot loads."""
    found = panel_of(c, os_key)
    if not found:
        die(f"no stock dtb for the {osname(os_key)} panel in {c.panel_dir}")
    target, lines = found
    src, dst = f"{boot}/{c.device.dtb[os_key]}", f"{boot}/{c.dtb(os_key)}"
    log(f"{osname(os_key)}: {os.path.basename(dst)} = {os.path.basename(src)} + the {c.panel} panel "
        f"({len(lines)} panel_description lines)")
    shutil.copyfile(src, dst)
    run(["fdtput", "-t", "s", dst, target, "compatible", "rocknix,generic-dsi"])
    run(["fdtput", "-t", "s", dst, target, "panel_description", *lines])
    if output(["fdtget", dst, target, "compatible"]).strip() != "rocknix,generic-dsi":
        die(f"could not write the panel into {dst}")


def fix_dtb(path: str, fixes: dict):
    """CubeXX ROCKNIX dtb under the vendor boot chain (fdtput edits in place):
    - a /memory node if it has none (the vendor bootm only updates the memory banks);
    - its vendor BL31 range as a no-map reserved-memory node (the dtb only reserves
      mainline TF-A's);
    - the DRAM regulator's min/max voltage removed and the regulator renamed: the
      vendor boot0 trained the DRAM at its own voltage (DDR3 or DDR4), which the
      kernel then leaves alone, and ROCKNIX's update.sh, which picks a U-Boot to write
      over the boot area by that name and voltage, finds none."""
    nodes = run(["fdtget", "-l", path, "/"], capture_output=True, text=True).stdout.split()
    if not any(n == "memory" or n.startswith("memory@") for n in nodes):
        base, size = fixes["memory"]
        node = f"/memory@{int(base, 0):x}"
        run(["fdtput", "-c", path, node])
        run(["fdtput", "-t", "s", path, node, "device_type", "memory"])
        run(["fdtput", "-t", "x", path, node, "reg", "0", f"{int(base, 0):x}", "0", f"{int(size, 0):x}"])
    base, size = fixes["no_map"]
    node = f"/reserved-memory/firmware@{int(base, 0):x}"
    run(["fdtput", "-c", path, node])
    run(["fdtput", "-t", "x", path, node, "reg", "0", f"{int(base, 0):x}", "0", f"{int(size, 0):x}"])
    run(["fdtput", path, node, "no-map"])                      # empty property
    reg = fixes["free_regulator"]
    run(["fdtput", "-d", path, reg, "regulator-min-microvolt", "regulator-max-microvolt"])
    run(["fdtput", "-t", "s", path, reg, "regulator-name", fixes["regulator_name"]])


def copy_from_darkos_boot(c: Choices, name: str, dst_dir: str):
    """Copy a file (name: a path on it) from the BOOT partition inside the dArkOS image
    (G350, R36S) to dst_dir, keeping its base name."""
    img, src = c.device.images["darkos"], c.device.src["darkos"][0]
    loop_opts = f"ro,loop,offset={src.start * S},sizelimit={src.size * S}"
    with mounted(c, img, "vfat", "drkimg", loop_opts) as drk:
        need_file(f"{drk}/{name}")
        shutil.copyfile(f"{drk}/{name}", f"{dst_dir}/{os.path.basename(name)}")


def panel_files(c: Choices) -> list:
    """Files in the chosen --panel folder (read from the image without mounting)."""
    p = c.device.panels
    img, src = c.device.images[p["os"]], c.device.src[p["os"]][0]
    files = sorted(k for k, is_dir in fat_listdir(img, src.start, c.panel_dir).items() if not is_dir)
    if not files:
        die(f"no files in {c.panel_dir} of {img}")
    return files


def install_panel(c: Choices, os_key: str, dst: str):
    """--panel files onto an OS's BOOT (mounted at dst). The panels OS (dArkOS) gets what
    its own dtb selector (dtb/select_device.ps1) does: every .dtb in the root removed, then
    the folder's files copied (not a boot.ini: the script writes its own). Other OSes
    get only their dtb (Device.dtb) from it."""
    files = panel_files(c)
    if os_key == c.device.panels["os"]:
        rm_f(*glob.glob(f"{dst}/*.dtb"))
        wanted = [f for f in files if f.lower() != "boot.ini"]
    else:
        wanted = [c.dtb(os_key)]
        if wanted[0] not in files:
            die(f"{c.panel_dir} has no {wanted[0]} (needed by {osname(os_key)})")
    log(f"{osname(os_key)}: {', '.join(wanted)} from {c.panel_dir} (--panel)")
    for f in wanted:
        copy_from_darkos_boot(c, f"{c.panel_dir}/{f}", dst)


def env_parse(blob: bytes, where: str) -> list:
    """U-Boot env (CRC32 + NUL-separated name=value, no redundant copy) -> [(name, value)]."""
    if int.from_bytes(blob[:4], "little") != zlib.crc32(blob[4:]):
        die(f"bad U-Boot env CRC in {where}")
    data = blob[4:].split(b"\0\0")[0]
    # knulli's env starts with an empty entry (a NUL); U-Boot skips it, so does this.
    return [tuple(e.decode().split("=", 1)) for e in data.split(b"\0") if e]


def env_build(pairs: list, size: int) -> bytes:
    data = b"".join(f"{k}={v}".encode() + b"\0" for k, v in pairs) + b"\0"
    if len(data) > size - 4:
        die("U-Boot env too big")
    data = data.ljust(size - 4, b"\0")
    return zlib.crc32(data).to_bytes(4, "little") + data


def env_read(path: str, offset: int, size: int) -> list:
    with open(path, "rb") as f:
        f.seek(offset)
        return env_parse(f.read(size), path)


def env_set_vars(c: Choices, boot_cfg: str):
    """env-*: the uboot_os image's env plus boot_cfg's variables -> the card's env partition."""
    start, size = c.device.env_src[0] * S, c.device.env_size
    pairs = dict(env_read(c.uboot_img, start, size))
    pairs.update(env_vars(boot_cfg))
    log(f"Writing the U-Boot env ({os.path.basename(c.uboot_img)}'s + multi-boot) to {c.part('ENV')}")
    with open(c.part("ENV"), "r+b") as f:
        f.write(env_build(list(pairs.items()), size))
        f.flush()
        os.fsync(f.fileno())
    got = dict(env_read(c.part("ENV"), 0, size))
    if got.get("boot_normal") != dict(env_vars(boot_cfg))["boot_normal"]:
        die("boot_normal not found in the written env")
    print(f"--- env: {len(got)} variables, boot_normal={got['boot_normal']}")


def install_boot_config(c: Choices, boot_cfg: str):
    if c.bootmode.startswith("env-"):
        write(f"{HERE}/boot.env.generated", boot_cfg)  # a copy for the user (gitignored)
        if os.environ.get("SUDO_USER"):
            run(["chown", f"{os.environ['SUDO_USER']}:", f"{HERE}/boot.env.generated"], check=False)
        env_set_vars(c, boot_cfg)
        return
    ini = c.bootmode == "ini"
    name = "boot.ini" if ini else "boot.cmd"
    log(f"Installing multi-boot {'boot.ini' if ini else 'boot.scr'} on {c.part('BOOTSEL')}")
    generated = f"{HERE}/{name}.generated"          # a copy for the user (gitignored)
    write(generated, boot_cfg)
    if os.environ.get("SUDO_USER"):
        run(["chown", f"{os.environ['SUDO_USER']}:", generated], check=False)
    with mounted(c, c.part("BOOTSEL"), "vfat", "p1") as p1:
        if ini:
            if c.amb_p1:
                shutil.copyfile(f"{p1}/boot.ini", f"{p1}/boot.ini.amberelec")
            shutil.copyfile(generated, f"{p1}/boot.ini")
            shutil.copyfile(generated, f"{p1}/boot.ini.dualboot")
            # U-Boot loads logo.bmp from mmc 1:1; take it from the dArkOS image's BOOT
            # partition (the --panel folder's, for its screen size, when it has one).
            panel_logo = c.panel and "logo.bmp" in panel_files(c)
            copy_from_darkos_boot(c, f"{c.panel_dir}/logo.bmp" if panel_logo else "logo.bmp", p1)
            install_key_logo(c, f"{p1}/logo.bmp")
            if c.panel:                  # and its own dtb (rg351*-uboot.dtb), as on one-OS cards
                rm_f(*glob.glob(f"{p1}/*-uboot.dtb"))
                for f in panel_files(c):
                    if f.endswith("-uboot.dtb"):
                        copy_from_darkos_boot(c, f"{c.panel_dir}/{f}", p1)
        else:
            shutil.copyfile(generated, f"{p1}/boot.cmd")
            run(["mkimage", "-A", "arm64", "-O", "linux", "-T", "script", "-C", "none",
                 "-n", f"{c.device.name} multi-boot", "-d", f"{p1}/boot.cmd", f"{p1}/boot.scr"])
        run(["ls", "-l", p1])


# ============================================================================ main
def main(argv: list):
    sys.stdout.reconfigure(line_buffering=True)   # keep our output in order with the tools'
    opts = parse_args(argv)
    if opts["backup"]:
        if opts["pmamber"]:
            die("--pmamber only works when building a card, not with --backup")
        if opts["frontend"]:
            die("--frontend only works when building a card, not with --backup")
        backup(opts["dev"], os.path.abspath(opts["backup"]))
        return
    c = Choices(opts)
    if c.plan:
        card_size_for_plan(c)
    else:
        preflight(c)
    c.lay = make_layout(c)
    boot_cfg = boot_config(c)
    if c.plan:
        print_plan(c, boot_cfg)
        return
    c.mnt = tempfile.mkdtemp(prefix="multiboot.", dir="/tmp")
    try:
        flash(c, boot_cfg)
    finally:
        cleanup(c.mnt)


if __name__ == "__main__":
    main(sys.argv[1:])
