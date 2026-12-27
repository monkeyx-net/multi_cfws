  # andr36oid (Android 11): what its own boot.ini does for a normal start, without its
  # recovery, boot log, safe start, Kernel Tweaks and eMMC parts. Android finds its
  # partitions by GPT name (first-stage ramdisk), so there is no root=. Image.gz is
  # unpacked here, as its boot.ini does; if this U-Boot can't, the Image the script
  # unpacked is loaded (0x644d5241 = the arm64 Image magic, cleared first).
  setenv fdt_addr_r "0x01f00000"
  setenv kernel_addr_r "0x02000000"
  setenv ramdisk_addr_r "0x0a200000"
  setenv initrd_high "0xffffffffffffffff"
  setenv fdt_high "0xffffffffffffffff"
  setenv android "androidboot.hardware=rk30board androidboot.selinux=permissive androidboot.verifiedbootstate=green androidboot.boot_devices=ff370000.dwmmc"
  setenv android2 "androidboot.revision=${hwrev} androidboot.serialno=${serial#} cgroup.memory=nokmem init_on_alloc=0 hardened_usercopy=off audit=0"
  setenv bootargs "fw_devlink=permissive rootwait consoleblank=0 swiotlb=1 coherent_pool=1m firmware_class.path=/vendor/firmware ${android} ${android2} console=null loglevel=4 printk.time=1 vt.global_cursor_default=0 fiq_debugger.disable=1"
  load mmc 1:@BOOTX@ ${fdt_addr_r} @DTB@
  load mmc 1:@BOOTX@ ${ramdisk_addr_r} ramdisk.uimg
  mw.l 0x02000038 0
  load mmc 1:@BOOTX@ 0x07000000 Image.gz
  unzip 0x07000000 ${kernel_addr_r} 0x04000000
  if itest.l *0x02000038 -ne 0x644d5241; then
    load mmc 1:@BOOTX@ ${kernel_addr_r} Image
  fi
  booti ${kernel_addr_r} ${ramdisk_addr_r} ${fdt_addr_r}
