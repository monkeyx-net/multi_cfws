Rebuilding a card erases every OS's settings. To keep the **system and Wi-Fi settings**
(not saves, ROMs, RetroArch or emulator configs beyond those listed), copy them off
the old card first, then hand them to the new build:

```sh
sudo python3 src/flash-dualboot.py --backup backups/2026-11-28 /dev/sdb     # read-only
sudo python3 src/flash-dualboot.py --os ... --restore backups/2026-11-28 /dev/sdb
```

- `--backup DIR` needs no `--os`: it finds each OS's settings on the card by its
  filesystem and a file only that OS has, so it works on any card this script built,
  whatever its layout. It writes `DIR/<os>.tar.gz` and `DIR/manifest.txt`, readable only
  by you (the archives hold Wi-Fi passwords; `backups/` is git-ignored).
  Shut each OS down cleanly before the backup (MustardOS and knulli write some
  settings at shutdown).
- `--restore DIR` unpacks the backup of each `--os` OS onto the new card after the
  script's own setup; OSes without a backup start fresh. Card-specific values the script
  sets are put back afterwards (ROCKNIX `system.gamesdevice`, `updates.enabled`), and
  version stamps, first-boot flags, machine ids and partition numbers are never backed up.
  Restore onto the same device: settings files differ between devices.

| OS            | What is kept                                                                                                                                                                                             | Wi-Fi                                                                                                           |
| ------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| AmberELEC     | `distribution.conf`, EmulationStation settings and input, Bluetooth, timezone                                                                                                                            | connman networks                                                                                                |
| ArkOS, dArkOS | what its own _Backup Settings_ keeps, minus RetroArch/Kodi/savestates: EmulationStation settings and collections, its `~/.config` option flags, timezone, mupen64plus/drastic config, volume, brightness | NetworkManager connections                                                                                      |
| BaseOS | Bluetooth pairings, SSH host keys, timezone (not `baseos.conf` or the frontend, which are on its BASEOS partition) | not kept (the frontend stores it) |
| knulli        | `knulli.conf`, EmulationStation settings and input, Bluetooth pairings                                                                                                                                   | from `knulli.conf`, also copied to `knulli-boot.conf` so it connects on the first boot                          |
| MustardOS     | `/opt/muos/config` (without version, boot and device state)                                                                                                                                              | the current network, as a `wifi.conf` its first boot imports (it formats ROMS, losing the other saved profiles) |
| ROCKNIX       | `system.cfg`, EmulationStation settings and input, Bluetooth, timezone                                                                                                                                   | NetworkManager / iwd connections                                                                                |
| Arch R        | `system.cfg`, launcher and EmulationStation settings, Bluetooth | iwd / connman networks |

Tested only on directories standing in for the partitions, not yet on a card.
