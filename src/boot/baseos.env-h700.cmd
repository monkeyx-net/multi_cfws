# BaseOS: stock 4.9 kernel without a ramdisk (the script unpacks it: this U-Boot does not
# gunzip), so root= picks the partition. knulli's U-Boot dtb with the gpio_keys input
# device renamed as in BaseOS's own dtb. Then its own env's setargs_mmc, plus the kernel
# options of its boot image.
fdt set /soc@03000000/gpio_keys label ANBERNIC-keys
setenv bootargs earlyprintk=${earlyprintk} initcall_debug=${initcall_debug} console=${console} loglevel=1 root=/dev/mmcblk0p@ROOT@ rootwait quiet splash init=${init} partitions=${partitions} cma=${cma} snum=${snum} mac_addr=${mac} wifi_mac=${wifi_mac} bt_mac=${bt_mac} selinux=${selinux} specialstr=${specialstr} gpt=1 rcupdate.rcu_expedited=1 rcupdate.rcu_normal_after_boot=1
sunxi_flash read 45000000 @ABOOT@
bootm 45000000
