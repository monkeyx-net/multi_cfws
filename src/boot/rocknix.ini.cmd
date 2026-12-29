  # ROCKNIX: as its own boot.scr does; extlinux.conf.dualboot is written by the script
  # (the device's dtb, boot=UUID=@RNX_BOOT_UUID@ disk=UUID=@RNX_STOR_UUID@).
  # Run by dArkOS's Hardkernel U-Boot (R36S; G350 with Android), which sets no fdt_addr_r.
  setenv kernel_addr_r "0x09000000"
  setenv fdt_addr_r "0x01f00000"
  sysboot mmc 1:@BOOTX@ any 0x100000 /extlinux/extlinux.conf.dualboot
