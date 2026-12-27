On the RGB30, and on the G350 with ROCKNIX or Arch R, a script running in one OS can pick the
OS for the next boot only, without a key:

```sh
multiboot-next rocknix && reboot      # boots ROCKNIX once, then back to normal
multiboot-next --show                 # pending request (prints nothing if none)
multiboot-next --clear                # cancel it
```

It needs root and does not reboot by itself. The OS names are the `--os` names. The
script installs it on every OS of the card, here (`--plan` prints the list too):

| OS                       | Path                                                                          |
| ------------------------ | ----------------------------------------------------------------------------- |
| ArkOS, dArkOS, MustardOS | `/usr/local/bin/multiboot-next`                                               |
| AmberELEC, ROCKNIX, Arch R | `/storage/bin/multiboot-next`                                                 |
| knulli                   | `/userdata/multiboot-next` (exFAT: run it with `sh /userdata/multiboot-next`) |

How it works: it writes `next=<os>` (one line, LF) to `nextboot.txt` on the partition
holding `boot.scr` (p1 on the G350, `BOOTSEL` on the RGB30), which it finds by its fixed
PARTUUID (or by the disk ID when `/dev/disk/by-partuuid` is missing). If that partition is
mounted read-only, as AmberELEC's `/flash` is, it is remounted read-write for the write
and back to read-only. Your own tools can write the file directly instead. At power-on,
`boot.scr` loads the file, overwrites it with `next=` (so the request is used once) and
boots that OS. A held volume key still wins, and an empty, missing or unknown value
gives the normal boot.

Not available yet on the G350 without ROCKNIX or Arch R: its old U-Boot (`boot.ini`) may lack
`fatwrite`, which clearing the request needs. That still has to be tested on a device.
This feature has not been tested on a device yet either.
