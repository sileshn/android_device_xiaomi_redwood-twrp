# TWRP device tree for the POCO X5 Pro 5G / Redmi Note 12 Pro Speed (redwood)

For Android 17 ROMs, based on [TWRP-Test](https://github.com/TWRP-Test/platform_manifest_twrp_aosp)'s `twrp-16.0`, the newest TWRP base there is.

TWRP-Test's new interface calls itself YARP:

<img src="images/twrp.gif" alt="The pages of TWRP on redwood" width="270">

## Disclaimer

**You use this at your own risk.** Flashing a recovery, and what you do in it, can go wrong. Among other things it can lead to:

- a phone that doesn't boot, boots over and over or only starts in fastboot
- the loss of everything on internal storage, for example with Format Data or a failed decryption
- backups that are incomplete or can't be restored
- a voided warranty, or banking and other apps that refuse to run on an unlocked phone

I'm not responsible for bricked phones, lost data or any other damage that comes from using this tree, its tools or images built from it. It comes without any warranty.

Before you start:

- copy everything you can't lose to another device; a TWRP backup on the phone itself is not enough
- keep the `vendor_boot.img` of your ROM at hand, flashing it from fastboot brings back the ROM's recovery
- only use this on redwood, with an unlocked bootloader
- if you don't understand a step, ask before you do it

## How it works

Redwood has no recovery partition: recovery shares the ramdisk in `vendor_boot` with the kernel modules and the files a normal boot needs. So this tree has no kernel and only builds that ramdisk. `tools/mktwrp.py` then puts it into the `vendor_boot.img` of the ROM you run:

- cmdline, dtb, modules and first stage files stay the ROM's, so the same TWRP build works with the 5.4 and the 6.18 kernel
- `boot` isn't touched: the ROM's kernel, and root in it, stay
- TWRP gets the ROM's OS version and security patch levels, which Keymaster needs to decrypt `/data`

The image only fits the ROM build it was made from. Make a new one after each ROM update, which overwrites `vendor_boot` anyway.

A ROM can also have TWRP in its own `vendor_boot`, so updates keep it: build the ROM from `android_device_xiaomi_redwood` with `REDWOOD_RECOVERY=twrp` exported. It has a prebuilt TWRP, which its `prebuilts/twrp/update.sh` takes from this tree's build output.

## Sync

`repo` has to be installed, and git needs your name and email for the patches.

```bash
mkdir -p ~/android/twrp && cd ~/android/twrp
repo init --depth=1 -u https://github.com/TWRP-Test/platform_manifest_twrp_aosp.git -b twrp-16.0
repo sync -c -j$(nproc) --no-clone-bundle --no-tags

git clone -b twrp-16.0 https://github.com/sileshn/android_device_xiaomi_redwood-twrp device/xiaomi/redwood

# After each repo sync, which drops them
device/xiaomi/redwood/patches/apply.sh
```

## Build

```bash
cd ~/android/twrp
. build/envsetup.sh
lunch twrp_redwood-bp2a-eng
m vendorramdisk
```

This makes `out/target/product/redwood/vendor_ramdisk.img`, which goes into the ROM's image below. Don't flash a `vendor_boot.img` from `out/`: it has no dtb and modules.

## Make the image

```bash
device/xiaomi/redwood/tools/mktwrp.py /path/to/rom/vendor_boot.img -o twrp-vendor_boot.img
```

The ROM's `vendor_boot.img` comes from its build output or the `payload.bin` of its zip.

## Install

```bash
fastboot getvar current-slot
fastboot flash vendor_boot_<slot> twrp-vendor_boot.img
fastboot reboot recovery
```

To go back, flash the ROM's own `vendor_boot.img` the same way.

## Backups

They go to `Backups` on internal storage instead of `TWRP`, which apps look for as a sign of root. That is a patch for `bootable/recovery`, in `patches/`. TWRP can also rename the folder in its settings, but that is lost with Format Data.

## Sideload

`adb reboot sideload` and `adb reboot sideload-auto-reboot` go straight to the sideload, as in Lineage recovery. The latter reboots when it succeeded. The screen stays on during an install, backup or other operation.

## Credits

- [brigudav](https://github.com/brigudav/android_device_xiaomi_redwood_twrp): the first redwood TWRP tree and its set of crypto blobs
- [menzpro8-alt](https://github.com/menzpro8-alt/device_xiaomi_redwood-ofox): OrangeFox for redwood, UFS headers
- [EzerXDA](https://github.com/EzerXDA/ofox_xpeng): decryption with Keymaster 4.1 on the `twrp-16.0` base
- [LineageOS](https://github.com/LineageOS/android_hardware_qcom_bootctrl): the QTI boot control HAL
- TeamWin and TWRP-Test
