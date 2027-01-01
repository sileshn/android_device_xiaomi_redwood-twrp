#!/usr/bin/env python3
#
# SPDX-License-Identifier: Apache-2.0
#
"""Put TWRP into the vendor_boot.img of a redwood ROM.

On redwood, recovery shares the vendor_boot ramdisk with the kernel modules
and the first stage files that a normal boot needs. This keeps everything of
the ROM's image (cmdline, dtb, lib/, first_stage_ramdisk/) and replaces only
the recovery part, so the result fits the ROM's kernel, be it 5.4 or 6.18.

It also gives TWRP the ROM's OS version and security patch levels. Keymaster
binds the encryption keys to them: with lower ones /data can't be decrypted.

With --stage it makes the recovery files for a ROM build that puts TWRP into
its own vendor_boot, instead of changing an image.
"""

import argparse
import gzip
import os
import shutil
import stat
import struct
import subprocess
import sys

MAGIC = b'VNDRBOOT'
# magic, header version, page size, kernel addr, ramdisk addr, ramdisk size,
# cmdline, tags addr, name, header size, dtb size, dtb addr
HEADER = struct.Struct('<8s5I2048sI16s2IQ')
PARTITION_SIZE = 100663296
# Leave room for the AVB footer
MAX_IMAGE_SIZE = PARTITION_SIZE - 69632
RAMDISK_SIZE_OFFSET = 24

LZ4_LEGACY = b'\x02\x21\x4c\x18'
GZIP = b'\x1f\x8b'
XZ = b'\xfd7zXZ\0'
CPIO = b'070701'

# Parts of the vendor ramdisk that belong to the ROM's kernel and first stage
ROM_DIRS = ('lib', 'first_stage_ramdisk')
PROPS = (
    'ro.build.version.release',
    'ro.build.version.security_patch',
    'ro.vendor.build.security_patch',
)

TOP = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   '../../../..'))


def die(message):
    sys.exit(f'mktwrp: {message}')


def find_lz4():
    candidates = [
        os.environ.get('LZ4'),
        os.path.join(TOP, 'prebuilts/kernel-build-tools/linux-x86/bin/lz4'),
        os.path.join(TOP, 'out/host/linux-x86/bin/lz4'),
        shutil.which('lz4'),
    ]
    for path in candidates:
        if path and os.access(path, os.X_OK):
            return path
    die('no lz4 found, install it or set LZ4 to its path')


def run_lz4(args, data):
    result = subprocess.run([find_lz4(), *args, '-', '-'], input=data,
                            capture_output=True)
    if result.returncode:
        die(f'lz4 failed: {result.stderr.decode().strip()}')
    return result.stdout


def run_xz(data):
    # Not Python's lzma: the Python that Android builds with doesn't have it
    path = os.environ.get('XZ') or shutil.which('xz')
    if not path:
        die('no xz found, install it or set XZ to its path')
    result = subprocess.run([path, '-d', '-c'], input=data, capture_output=True)
    if result.returncode:
        die(f'xz failed: {result.stderr.decode().strip()}')
    return result.stdout


def decompress(data):
    if data.startswith(LZ4_LEGACY):
        return 'lz4', run_lz4(['-d', '-c'], data)
    if data.startswith(GZIP):
        return 'gzip', gzip.decompress(data)
    if data.startswith(XZ):
        return 'xz', run_xz(data)
    if data.startswith(CPIO):
        return 'none', data
    die(f'unknown ramdisk compression: {data[:4].hex()}')


def compress(kind, data):
    if kind == 'lz4':
        # Legacy format, the only one the kernel reads
        return run_lz4(['-l', '-12', '--favor-decSpeed', '-c'], data)
    if kind == 'gzip':
        return gzip.compress(data, 9, mtime=0)
    return data


def build_image(rom, kind, cpio):
    ramdisk = compress(kind, cpio)
    header = bytearray(rom['header'])
    struct.pack_into('<I', header, RAMDISK_SIZE_OFFSET, len(ramdisk))
    image = bytes(header)
    for part in (ramdisk, rom['dtb']):
        image += part + b'\0' * (-len(part) % rom['page'])
    return image


def align(value, to):
    return (value + to - 1) // to * to


def read_cpio(data):
    """Return {path: (13 header fields, content)} of a newc archive."""
    entries = {}
    pos = 0
    while True:
        # Archives can follow each other, with zero padding in between
        while pos < len(data) and data[pos] == 0:
            pos += 1
        if pos >= len(data):
            return entries
        if data[pos:pos + 6] != CPIO:
            die(f'bad cpio header at offset {pos}')
        fields = [int(data[pos + 6 + i * 8:pos + 14 + i * 8], 16)
                  for i in range(13)]
        name_end = pos + 110 + fields[11]
        name = data[pos + 110:name_end - 1].decode()
        start = align(name_end, 4)
        end = start + fields[6]
        if end > len(data):
            die(f'truncated cpio archive at {name}')
        pos = align(end, 4)
        if name == 'TRAILER!!!':
            continue
        name = os.path.normpath(name).lstrip('/')
        if name != '.':
            entries[name] = (fields, data[start:end])


def write_cpio(entries):
    out = bytearray()

    def add(name, fields, content):
        raw = name.encode() + b'\0'
        fields = list(fields)
        fields[6] = len(content)
        fields[11] = len(raw)
        fields[12] = 0
        out.extend(CPIO + b''.join(b'%08x' % f for f in fields) + raw)
        out.extend(b'\0' * (-len(out) % 4))
        out.extend(content)
        out.extend(b'\0' * (-len(out) % 4))

    for inode, name in enumerate(sorted(entries), 300000):
        fields, content = entries[name]
        fields = list(fields)
        fields[0] = inode
        fields[4] = 1  # No hard links: each entry has its content
        fields[5] = 0
        add(name, fields, content)
    add('TRAILER!!!', [0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0], b'')
    out.extend(b'\0' * (-len(out) % 256))
    return bytes(out)


def read_vendor_boot(path):
    with open(path, 'rb') as file:
        data = file.read()
    if not data.startswith(MAGIC):
        die(f'{path} is not a vendor_boot image')
    header = HEADER.unpack_from(data)
    version, page = header[1], header[2]
    if version != 3:
        die(f'{path} has header version {version}, redwood uses 3')
    ramdisk_size, header_size, dtb_size = header[5], header[9], header[10]
    ramdisk_start = align(header_size, page)
    dtb_start = ramdisk_start + align(ramdisk_size, page)
    if dtb_start + dtb_size > len(data):
        die(f'{path} is truncated')
    if not dtb_size:
        die(f'{path} has no dtb, it is not the image of a ROM')
    return {
        'header': data[:ramdisk_start],
        'page': page,
        'cmdline': header[6].rstrip(b'\0').decode(),
        'ramdisk': data[ramdisk_start:ramdisk_start + ramdisk_size],
        'dtb': data[dtb_start:dtb_start + dtb_size],
    }


def in_rom_dirs(name):
    return name.split('/', 1)[0] in ROM_DIRS


def prop_value(text, name):
    values = [line.split('=', 1)[1] for line in text.splitlines()
              if line.startswith(name + '=')]
    return values[-1].strip() if values else None


def set_props(entries, values):
    fields, content = entries['prop.default']
    lines = [line for line in content.decode().splitlines()
             if line.split('=', 1)[0] not in values]
    lines += ['', '# The installed ROM, set by mktwrp.py']
    lines += [f'{name}={value}' for name, value in values.items()]
    entries['prop.default'] = (fields, ('\n'.join(lines) + '\n').encode())


def add_footer(path):
    avbtool = os.path.join(TOP, 'external/avb/avbtool.py')
    if not os.path.exists(avbtool):
        # The ROM's vbmeta has verification off, nothing reads the footer
        print('  no avbtool, leaving out the AVB footer')
        return
    subprocess.run([sys.executable, avbtool, 'add_hash_footer',
                    '--image', path, '--partition_name', 'vendor_boot',
                    '--partition_size', str(PARTITION_SIZE)], check=True)


def stage(entries, directory):
    """Write the entries as files. Their owner and mode don't matter much,
    mkbootfs sets them."""
    if os.path.lexists(directory) and os.listdir(directory):
        die(f'{directory} is not empty')
    os.makedirs(directory, exist_ok=True)
    # Sorted, so directories come before what they contain
    for name in sorted(entries):
        fields, content = entries[name]
        mode = fields[1]
        path = os.path.join(directory, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if stat.S_ISDIR(mode):
            os.makedirs(path, exist_ok=True)
        elif stat.S_ISLNK(mode):
            os.symlink(content.decode(), path)
        elif stat.S_ISREG(mode):
            with open(path, 'wb') as file:
                file.write(content)
            os.chmod(path, stat.S_IMODE(mode) | 0o600)
        else:
            die(f'{name} is neither a file, a directory nor a link')


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('rom', help="the installed ROM's vendor_boot.img, or "
                        "with --stage the ROM build's recovery/root")
    parser.add_argument('twrp', nargs='?',
                        default=os.path.join(
                            TOP, 'out/target/product/redwood/vendor_ramdisk.img'),
                        help='the built vendor_ramdisk.img (default: %(default)s)')
    parser.add_argument('--ramdisk', metavar='FILE',
                        help='the same, for when more arguments follow')
    parser.add_argument('-o', '--output', default='twrp-vendor_boot.img')
    parser.add_argument('--stage', metavar='DIR',
                        help='write the recovery files to this directory')
    for name, prop in (('release', PROPS[0]), ('patch', PROPS[1]),
                       ('vendor-patch', PROPS[2])):
        parser.add_argument(f'--{name}', help=f'override {prop}')
    args = parser.parse_args()
    args.twrp = args.ramdisk or args.twrp

    rom_image = args.rom
    if args.stage:
        rom_image = os.path.join(args.rom, 'prop.default')
    for path in (rom_image, args.twrp):
        if not os.path.isfile(path):
            die(f'{path} does not exist')
        if not args.stage and os.path.exists(args.output) and os.path.samefile(path, args.output):
            die(f'refusing to overwrite the input {path}')

    if args.stage:
        with open(rom_image, encoding='utf-8') as file:
            rom_props = file.read()
    else:
        rom = read_vendor_boot(args.rom)
        kind, rom_cpio = decompress(rom['ramdisk'])
        rom_files = read_cpio(rom_cpio)
        if not any(name.endswith('/fstab.default') for name in rom_files):
            die(f'{args.rom} has no first stage fstab, it is not the image of '
                'a ROM')
        # A ROM built with TWRP has these too, so its TWRP can be replaced
        rom_props = rom_files.get('prop.default', (None, b''))[1].decode()

    with open(args.twrp, 'rb') as file:
        twrp_files = read_cpio(decompress(file.read())[1])
    for needed in ('system/bin/recovery', 'prop.default',
                   'system/bin/redwood_decrypt.sh', 'system/bin/twrp'):
        if needed not in twrp_files:
            die(f'{args.twrp} has no {needed}, it is not a TWRP ramdisk')

    overrides = (args.release, args.patch, args.vendor_patch)
    values = {}
    for name, override in zip(PROPS, overrides):
        values[name] = override or prop_value(rom_props, name)
        if not values[name]:
            die(f"{args.rom} doesn't tell {name}, pass it, see --help")

    recovery = {n: e for n, e in twrp_files.items() if not in_rom_dirs(n)}
    set_props(recovery, values)
    if args.stage:
        stage(recovery, args.stage)
        return

    merged = {n: e for n, e in rom_files.items() if in_rom_dirs(n)}
    kept = len(merged)
    merged.update(recovery)

    cpio = write_cpio(merged)
    image = build_image(rom, kind, cpio)
    if len(image) > MAX_IMAGE_SIZE and kind != 'gzip':
        print(f'too big with {kind} ({len(image) / 1048576:.1f} MiB), using gzip')
        kind = 'gzip'
        image = build_image(rom, kind, cpio)
    if len(image) > MAX_IMAGE_SIZE:
        die(f'the image is too big: {len(image)} bytes, the partition has '
            f'{PARTITION_SIZE}')

    temporary = args.output + '.tmp'
    with open(temporary, 'wb') as file:
        file.write(image)
    modules = sum(name.endswith('.ko') for name in merged)
    print(f'{args.output}:')
    print(f'  {kept} entries of the ROM ({modules} modules), '
          f'{len(merged) - kept} of TWRP')
    print(f'  {kind} ramdisk, {len(image) / 1048576:.1f} of '
          f'{PARTITION_SIZE / 1048576:.0f} MiB used')
    for name, value in values.items():
        print(f'  {name}={value}')
    add_footer(temporary)
    os.replace(temporary, args.output)


if __name__ == '__main__':
    main()
