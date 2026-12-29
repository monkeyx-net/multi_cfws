- [`wiki/Partition-layouts.md`](Partition-layouts): diagrams (Mermaid) of each device's full card: partitions, which OS owns them, which key boots what
- `src/flash-dualboot.py`: builds the card (see Usage); one class per OS
- `src/devices/<device>.json`: per-device data: image file names (with `*`), the
  partitions copied from each image (by partition number), dtbs, key pins, filesystem UUIDs (used only when the image is missing), which U-Boot is used
  (`g350`, `rgb30`, `cubexx`, `r36s`; the R36S reuses the G350 layout and adds `panels` for `--panel` and
  `variants`: the fields that change on cards with an OS, GPT with `android` (also on the G350))
- `src/boot/<os>.<bootmode>.cmd`: each OS's U-Boot commands in the shared boot script
  (`env-h700`: in the CubeXX env, one variable per OS);
  `src/boot/keys.<bootmode>.cmd`: the key reading; `src/boot/rocknix.ini.cmd`: ROCKNIX from
  `boot.ini` (R36S, with dArkOS's U-Boot); `src/boot/android.ini.cmd`: andr36oid (R36S, G350);
  `src/boot/archr.ini.cmd`, `archr.extlinux.conf` and `archr.mount-storage.sh`: Arch R (R36S; on the G350 with `archr.scr-g350.cmd`), the last
  one for its initramfs (mounts its STORAGE and ROMs, turns off what would change the card); `src/boot/rocknix.extlinux.conf`: the
  `extlinux.conf.dualboot` written on ROCKNIX's partition (G350, R36S; on the R36S it loads
  `rk3326-gameconsole-r36s-panel.dtb`, ROCKNIX's dtb with the `--panel` board's panel)
- `src/boot.ini.generated` (not in git): the shared boot script from the last run,
  installed on p1 as `boot.ini` and `boot.ini.dualboot`
- `src/boot.cmd.generated` (not in git): the RGB30 boot script source from the last
  run, installed on p1 as `boot.cmd` and compiled to `boot.scr`
- `src/boot.env.generated` (not in git): the CubeXX env variables from the last run,
  added to the env on p1
- `src/boot.ini.darkos`: template for dArkOS's own `/boot/boot.ini` (`@BOOT@`/`@ROOT@`/`@ROOT2@`/`@DTB@`
  are filled in by the script; G350 and R36S)
- `src/boot.ini.arkos`: the same for ArkOS's `/boot/boot.ini` on the G350
- `src/boot.ini.mustardos`: template for the MustardOS-only `boot.ini`, installed on
  MustardOS BOOT for reference
- `src/keys-font.pgm`: the letters (Liberation Mono Bold, drawn as pixels) for the [key picture](Usage#key-picture)
- `src/multiboot-next`: template for the [`multiboot-next`](Booting-another-OS-once)
  helper installed on each OS (`@PARTUUID@` etc. are filled in by the script)
- `src/multiboot-autoinstall`: the [PortMaster autoinstall](PortMaster-autoinstall) script,
  installed unchanged on each OS beside the card's `autoinstall.json`
- `src/autoinstall.json.generated` (not in git): that card's `autoinstall.json` from the last
  run, for using `multiboot-autoinstall` from a PC
- `src/plans.py`: test script: saves the `--plan` output of 266 OS combinations (all devices), to
  compare before and after a change
- `src/r36s_sfdisk.py`: test script: checks the layout of every R36S combination, and every G350 one with
  `android`, with `sfdisk`
- `docs/banner.png`: the README and wiki Home banner (the wiki loads it from `main`): an
  R36S drawing with the OS logos, which are their projects' own artwork, taken from their
  images and, for ROCKNIX, Arch R and andr36oid, their repositories
- `wiki/`: the source of this wiki; `.github/workflows/wiki.yml` publishes it on every push to
  `main`. Edit the pages there: changes made on the website are overwritten
