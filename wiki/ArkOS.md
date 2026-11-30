**Boots on a G350** (with dArkOS's U-Boot and dtb, see below). Not tested with the ROCKNIX
U-Boot or on the RGB30 (`--plan` warns). ArkOS is dArkOS's parent and works the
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
