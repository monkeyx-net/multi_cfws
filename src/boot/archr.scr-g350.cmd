  # Arch R: as its own boot.scr does; extlinux.conf.dualboot is written by the script
  # (G350 dtb, which has the panel built in). It mounts its partitions by label.
  setenv kernel_addr_r "0x09000000"
  setenv fdtoverlay_addr_r "0x08000000"
  sysboot ${devtype} ${devnum}:@BOOTX@ any 0x100000 /extlinux/extlinux.conf.dualboot
