# multi_cfws: Arch R's initramfs (init, mount_storage) sources this file from its boot
# partition instead of mounting STORAGE itself; the root is already on /sysroot. Its own
# code expects STORAGE on p3 and the ROMs on p4, which on this card are another OS's.
# Its updates (pacman) leave this file alone.
mount_part "$disk" "/storage" "rw,noatime"

# Nothing may write its U-Boot: the card's boot area is shared by every OS.
update_bootloader() { :; }

# init's mount_roms, with this card's partition number.
mount_roms() {
  local sdev part flags state opts="${ROMS_MOUNT_OPTS:-noatime}"

  sdev=$(awk '$2 == "/storage" { d = $1 } END { print d }' /proc/mounts)
  part="${sdev%p*}p@ROMS@"
  [ -b "${part}" ] || return 0
  [ "$(/usr/sbin/blkid -o value -s TYPE "${part}" 2>/dev/null)" = "exfat" ] || return 0
  [ "$(/usr/sbin/blkid -o value -s LABEL "${part}" 2>/dev/null)" = "@ROMS_LABEL@" ] || return 0

  flags=$(dd if="${part}" bs=1 skip=106 count=1 2>/dev/null | tr '\000\001\004\005' 'CCCC')
  state=clean
  if [ "${flags}" != "C" ]; then
    progress "Checking ROMs partition ${part}"
    /usr/sbin/fsck.exfat -p "${part}" >>/dev/fsck.log 2>&1
    case $? in
      0) state=checked ;;
      1 | 2) state=repaired ;;
      *) state=errors; opts="${opts},ro" ;;
    esac
  fi
  mkdir -p /storage/roms
  mount -t exfat -o "${opts}" "${part}" /storage/roms || state=failed
  mkdir -p /run/archr
  echo "${state}" >/run/archr/roms-fs
}

# archr-roms-migrate resizes partition 3 and adds a partition 4, and update.sh writes
# U-Boot: replaced on every start, as an update may bring them back.
rm -f /storage/.roms-migrate
multi_cfws_stub() {
  grep -q multi_cfws "$1" 2>/dev/null && return 0
  printf '%s\n' '#!/bin/sh' '# multi_cfws: turned off, it would change the shared card' "$2" >"$1"
  chmod 755 "$1"
}
multi_cfws_stub /sysroot/usr/bin/archr-roms-migrate 'echo LAYOUT=exfat; echo RESULT=already; exit 2'
multi_cfws_stub /sysroot/usr/share/bootloader/update.sh 'exit 0'
