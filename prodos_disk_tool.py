#!/usr/bin/env python3
"""
ProDOS .2mg Disk Image Tool
Creates ProDOS-formatted disk images and adds text files to them.
Designed for transferring text files to Apple IIgs via ADTPro.

"""

import struct
import datetime
import argparse
import os

# ProDOS constants
BLOCK_SIZE = 512
BLOCKS_PER_3_5_DISK = 1600  # 800KB

# File types
FILE_TYPE_TXT = 0x04
FILE_TYPE_BIN = 0x06
FILE_TYPE_DIR = 0x0F
FILE_TYPE_SYS = 0xFF

# Storage types
STORAGE_DELETED = 0x0
STORAGE_SEEDLING = 0x1  # 1 data block
STORAGE_SAPLING = 0x2   # Index block -> up to 256 data blocks
STORAGE_TREE = 0x3      # Master index -> sub-indexes -> data blocks
STORAGE_SUBDIR_HEADER = 0xE
STORAGE_VOLUME_HEADER = 0xF


def create_2mg_header(total_blocks):
    """Create a 64-byte 2IMG header."""
    header = bytearray(64)
    
    # Magic number: "2IMG"
    header[0:4] = b'2IMG'
    
    # Creator: "PYTH" (Python)
    header[4:8] = b'PYTH'
    
    # Header size: 64
    struct.pack_into('<H', header, 8, 64)
    
    # Version: 1
    struct.pack_into('<H', header, 10, 1)
    
    # Image format: 1 = ProDOS order
    struct.pack_into('<I', header, 12, 1)
    
    # Flags: 0
    struct.pack_into('<I', header, 16, 0)
    
    # ProDOS blocks
    struct.pack_into('<I', header, 20, total_blocks)
    
    # Data offset: 64 (right after header)
    struct.pack_into('<I', header, 24, 64)
    
    # Data length: total_blocks * 512
    struct.pack_into('<I', header, 28, total_blocks * BLOCK_SIZE)
    
    return bytes(header)


def prodos_date_time(dt=None):
    """Convert datetime to ProDOS date/time format (4 bytes)."""
    if dt is None:
        dt = datetime.datetime.now()
    
    # ProDOS date: bits 15-9 = year-1900, bits 8-5 = month, bits 4-0 = day
    # ProDOS time: bits 15-8 = hour, bits 7-0 = minute (actually bits 12-8 hour, 5-0 minute)
    
    year = dt.year - 1900
    if year > 127:
        year = 127  # ProDOS Y2K issue - cap at 2027
    
    date_word = ((year & 0x7F) << 9) | ((dt.month & 0x0F) << 5) | (dt.day & 0x1F)
    time_word = ((dt.hour & 0x1F) << 8) | (dt.minute & 0x3F)
    
    return struct.pack('<HH', date_word, time_word)


def create_volume_bitmap(total_blocks, used_blocks_set):
    """Create volume bitmap. Bit=1 means FREE, bit=0 means USED."""
    bitmap_bytes_needed = (total_blocks + 7) // 8
    bitmap_blocks_needed = (bitmap_bytes_needed + BLOCK_SIZE - 1) // BLOCK_SIZE
    
    bitmap = bytearray(bitmap_blocks_needed * BLOCK_SIZE)
    
    for block in range(total_blocks):
        byte_idx = block // 8
        bit_idx = 7 - (block % 8)  # High bit = low block number
        
        if block not in used_blocks_set:
            bitmap[byte_idx] |= (1 << bit_idx)  # Set bit = free
    
    return bytes(bitmap), bitmap_blocks_needed


def create_volume_directory(volume_name, total_blocks, bitmap_block, file_entries):
    """Create volume directory blocks (2-5 for standard volume)."""
    # Volume directory spans blocks 2-5 (4 blocks)
    dir_blocks = [bytearray(BLOCK_SIZE) for _ in range(4)]
    
    # Link the directory blocks
    # Block 2: prev=0, next=3
    struct.pack_into('<HH', dir_blocks[0], 0, 0, 3)
    # Block 3: prev=2, next=4
    struct.pack_into('<HH', dir_blocks[1], 0, 2, 4)
    # Block 4: prev=3, next=5
    struct.pack_into('<HH', dir_blocks[2], 0, 3, 5)
    # Block 5: prev=4, next=0
    struct.pack_into('<HH', dir_blocks[3], 0, 4, 0)
    
    # Volume directory header (first entry in block 2)
    # Storage type (F) | name length in high/low nibbles
    vname = volume_name.upper()[:15]
    dir_blocks[0][4] = (STORAGE_VOLUME_HEADER << 4) | len(vname)
    dir_blocks[0][5:5+len(vname)] = vname.encode('ascii')
    
    # Reserved (8 bytes at offset 0x14)
    # Creation date/time at offset 0x1C
    dir_blocks[0][0x1C:0x20] = prodos_date_time()
    
    # Version at 0x20
    dir_blocks[0][0x20] = 0  # Version
    dir_blocks[0][0x21] = 0  # Min version
    
    # Access at 0x22
    dir_blocks[0][0x22] = 0xC3  # Full access
    
    # Entry length at 0x23
    dir_blocks[0][0x23] = 0x27  # 39 bytes per entry
    
    # Entries per block at 0x24
    dir_blocks[0][0x24] = 0x0D  # 13 entries per block
    
    # Active file count at 0x25 (2 bytes)
    struct.pack_into('<H', dir_blocks[0], 0x25, len(file_entries))
    
    # Bitmap pointer at 0x27 (2 bytes)
    struct.pack_into('<H', dir_blocks[0], 0x27, bitmap_block)
    
    # Total blocks at 0x29 (2 bytes)
    struct.pack_into('<H', dir_blocks[0], 0x29, total_blocks)
    
    # Now add file entries starting at entry 1 (offset 0x2B)
    ENTRY_SIZE = 0x27  # 39 bytes
    
    entry_idx = 1  # Start after volume header
    for fentry in file_entries:
        # Calculate which block and offset
        block_idx = entry_idx // 13
        entry_in_block = entry_idx % 13
        offset = 4 + (entry_in_block * ENTRY_SIZE)
        
        if block_idx >= 4:
            raise ValueError("Too many files for volume directory!")
        
        fname = fentry['name'].upper()[:15]
        storage_type = fentry['storage_type']
        
        # Storage type | name length
        dir_blocks[block_idx][offset] = (storage_type << 4) | len(fname)
        
        # File name
        dir_blocks[block_idx][offset+1:offset+1+len(fname)] = fname.encode('ascii')
        
        # File type at +0x10
        dir_blocks[block_idx][offset + 0x10] = fentry['file_type']
        
        # Key pointer at +0x11 (2 bytes)
        struct.pack_into('<H', dir_blocks[block_idx], offset + 0x11, fentry['key_block'])
        
        # Blocks used at +0x13 (2 bytes)
        struct.pack_into('<H', dir_blocks[block_idx], offset + 0x13, fentry['blocks_used'])
        
        # EOF at +0x15 (3 bytes)
        eof = fentry['eof']
        dir_blocks[block_idx][offset + 0x15] = eof & 0xFF
        dir_blocks[block_idx][offset + 0x16] = (eof >> 8) & 0xFF
        dir_blocks[block_idx][offset + 0x17] = (eof >> 16) & 0xFF
        
        # Creation date/time at +0x18 (4 bytes)
        dir_blocks[block_idx][offset + 0x18:offset + 0x1C] = prodos_date_time()
        
        # Version at +0x1C
        dir_blocks[block_idx][offset + 0x1C] = 0
        
        # Min version at +0x1D
        dir_blocks[block_idx][offset + 0x1D] = 0
        
        # Access at +0x1E
        dir_blocks[block_idx][offset + 0x1E] = 0xC3
        
        # Aux type at +0x1F (2 bytes)
        struct.pack_into('<H', dir_blocks[block_idx], offset + 0x1F, fentry.get('aux_type', 0))
        
        # Last mod at +0x21 (4 bytes)
        dir_blocks[block_idx][offset + 0x21:offset + 0x25] = prodos_date_time()
        
        # Header pointer at +0x25 (2 bytes) - points to volume dir block
        struct.pack_into('<H', dir_blocks[block_idx], offset + 0x25, 2)
        
        entry_idx += 1
    
    return [bytes(b) for b in dir_blocks]


def convert_text_to_apple(text):
    """Convert modern text to Apple II format (CR line endings, strip high bit)."""
    # Replace Windows and Unix line endings with CR
    text = text.replace('\r\n', '\r').replace('\n', '\r')
    
    # Convert to bytes (ASCII only, CR = 0x0D)
    result = bytearray()
    for char in text:
        if char == '\r':
            result.append(0x0D)
        elif 32 <= ord(char) < 127:
            result.append(ord(char))
        elif ord(char) >= 127:
            result.append(ord('?'))  # Replace non-ASCII
    
    return bytes(result)


def create_prodos_disk_with_text(volume_name, text_filename, text_content, output_path):
    """
    Create a new ProDOS .2mg disk image with a single text file.
    
    Args:
        volume_name: ProDOS volume name (max 15 chars, uppercase)
        text_filename: Filename for the text file (max 15 chars)
        text_content: The text content to write (will be converted to Apple format)
        output_path: Where to save the .2mg file
    """
    total_blocks = BLOCKS_PER_3_5_DISK
    
    # Convert text to Apple II format
    apple_text = convert_text_to_apple(text_content)
    text_eof = len(apple_text)
    
    # Calculate how many data blocks we need
    data_blocks_needed = (text_eof + BLOCK_SIZE - 1) // BLOCK_SIZE
    if data_blocks_needed == 0:
        data_blocks_needed = 1  # At least one block
    
    # Determine storage type
    if data_blocks_needed == 1:
        storage_type = STORAGE_SEEDLING
        index_blocks_needed = 0
    elif data_blocks_needed <= 256:
        storage_type = STORAGE_SAPLING
        index_blocks_needed = 1
    else:
        storage_type = STORAGE_TREE
        # This gets complex, let's limit to sapling for now
        raise ValueError("File too large (max ~128KB for this tool)")
    
    # Layout the disk:
    # Block 0-1: Boot blocks (we'll leave empty for now)
    # Block 2-5: Volume directory (4 blocks)
    # Block 6+: Bitmap (need ceil(1600/4096) = 1 block for 800KB disk)
    # Block 7+: File data
    
    bitmap_block = 6
    bitmap_blocks = 1  # 1 block covers 4096 blocks, we only have 1600
    
    first_data_block = bitmap_block + bitmap_blocks  # Block 7
    
    # Allocate blocks for the file
    if storage_type == STORAGE_SEEDLING:
        key_block = first_data_block
        file_blocks = [key_block]
        blocks_used = 1
    else:  # SAPLING
        key_block = first_data_block  # Index block
        data_start = first_data_block + 1
        file_blocks = [key_block] + list(range(data_start, data_start + data_blocks_needed))
        blocks_used = 1 + data_blocks_needed
    
    # Track all used blocks
    used_blocks = {0, 1, 2, 3, 4, 5, bitmap_block}  # Boot + directory + bitmap
    used_blocks.update(file_blocks)
    
    # Create the disk image
    disk = bytearray(total_blocks * BLOCK_SIZE)
    
    # Create and write bitmap
    bitmap_data, _ = create_volume_bitmap(total_blocks, used_blocks)
    disk[bitmap_block * BLOCK_SIZE:(bitmap_block + bitmap_blocks) * BLOCK_SIZE] = bitmap_data[:bitmap_blocks * BLOCK_SIZE]
    
    # Create file entry
    file_entry = {
        'name': text_filename.upper()[:15],
        'storage_type': storage_type,
        'file_type': FILE_TYPE_TXT,
        'key_block': key_block,
        'blocks_used': blocks_used,
        'eof': text_eof,
        'aux_type': 0x0000,  # TXT files often have aux_type = 0
    }
    
    # Create and write volume directory
    dir_blocks = create_volume_directory(volume_name, total_blocks, bitmap_block, [file_entry])
    for i, block_data in enumerate(dir_blocks):
        disk[(2 + i) * BLOCK_SIZE:(3 + i) * BLOCK_SIZE] = block_data
    
    # Write file data
    if storage_type == STORAGE_SEEDLING:
        # Direct data in key block
        disk[key_block * BLOCK_SIZE:key_block * BLOCK_SIZE + text_eof] = apple_text
    else:  # SAPLING
        # Create index block
        index_block = bytearray(BLOCK_SIZE)
        for i, data_blk in enumerate(file_blocks[1:]):  # Skip the index block itself
            index_block[i] = data_blk & 0xFF
            index_block[256 + i] = (data_blk >> 8) & 0xFF
        disk[key_block * BLOCK_SIZE:(key_block + 1) * BLOCK_SIZE] = index_block
        
        # Write data blocks
        for i, data_blk in enumerate(file_blocks[1:]):
            start_byte = i * BLOCK_SIZE
            end_byte = min(start_byte + BLOCK_SIZE, text_eof)
            chunk = apple_text[start_byte:end_byte]
            disk[data_blk * BLOCK_SIZE:data_blk * BLOCK_SIZE + len(chunk)] = chunk
    
    # Create 2mg header
    header = create_2mg_header(total_blocks)
    
    # Write output file
    with open(output_path, 'wb') as f:
        f.write(header)
        f.write(disk)
    
    print(f"Created {output_path}")
    print(f"  Volume: /{volume_name}/")
    print(f"  File: {text_filename} ({text_eof} bytes)")
    print(f"  Storage type: {'seedling' if storage_type == 1 else 'sapling'}")
    print(f"  Blocks used: {blocks_used}")
    print(f"  Free blocks: {total_blocks - len(used_blocks)}")
    
    return output_path


def extract_text_from_2mg(image_path, filename):
    """Extract a text file from an existing .2mg image."""
    with open(image_path, 'rb') as f:
        header = f.read(64)
        disk_data = f.read()
    
    def read_block(block_num):
        return disk_data[block_num * BLOCK_SIZE:(block_num + 1) * BLOCK_SIZE]
    
    # Search directory for file
    ENTRY_SIZE = 0x27
    block_num = 2
    
    while block_num != 0:
        block = read_block(block_num)
        start_entry = 1 if block_num == 2 else 0
        
        for i in range(start_entry, 13):
            offset = 4 + (i * ENTRY_SIZE)
            if offset + ENTRY_SIZE > BLOCK_SIZE:
                break
            
            entry = block[offset:offset + ENTRY_SIZE]
            storage_type = (entry[0] >> 4) & 0x0F
            name_len = entry[0] & 0x0F
            
            if storage_type == 0 or name_len == 0:
                continue
            
            name = entry[1:1 + name_len].decode('ascii', errors='replace')
            
            if name.upper() == filename.upper():
                key_block = struct.unpack('<H', entry[0x11:0x13])[0]
                eof = entry[0x15] | (entry[0x16] << 8) | (entry[0x17] << 16)
                
                # Read file content
                if storage_type == STORAGE_SEEDLING:
                    content = read_block(key_block)[:eof]
                elif storage_type == STORAGE_SAPLING:
                    index = read_block(key_block)
                    content = b''
                    for j in range((eof + BLOCK_SIZE - 1) // BLOCK_SIZE):
                        data_blk = index[j] | (index[256 + j] << 8)
                        if data_blk == 0:
                            break
                        content += read_block(data_blk)
                    content = content[:eof]
                else:
                    raise ValueError(f"Unsupported storage type: {storage_type}")
                
                # Convert to modern text
                text = ''
                for b in content:
                    c = b & 0x7F
                    if c == 0x0D:
                        text += '\n'
                    elif 32 <= c < 127:
                        text += chr(c)
                
                return text
        
        block_num = struct.unpack('<H', block[2:4])[0]
    
    raise FileNotFoundError(f"File '{filename}' not found in image")


def main():
    parser = argparse.ArgumentParser(description='ProDOS .2mg Disk Tool')
    subparsers = parser.add_subparsers(dest='command', help='Commands')
    
    # Create command
    create_parser = subparsers.add_parser('create', help='Create new disk with text file')
    create_parser.add_argument('--volume', '-v', default='TRANSFER', help='Volume name (default: TRANSFER)')
    create_parser.add_argument('--name', '-n', required=True, help='Filename on disk')
    create_parser.add_argument('--input', '-i', required=True, help='Input text file')
    create_parser.add_argument('--output', '-o', required=True, help='Output .2mg file')
    
    # Extract command
    extract_parser = subparsers.add_parser('extract', help='Extract text file from disk')
    extract_parser.add_argument('--image', '-d', required=True, help='Input .2mg file')
    extract_parser.add_argument('--name', '-n', required=True, help='Filename to extract')
    extract_parser.add_argument('--output', '-o', help='Output file (default: stdout)')
    
    # List command
    list_parser = subparsers.add_parser('list', help='List files on disk')
    list_parser.add_argument('image', help='.2mg file to list')
    
    args = parser.parse_args()
    
    if args.command == 'create':
        with open(args.input, 'r', encoding='utf-8') as f:
            text_content = f.read()
        create_prodos_disk_with_text(args.volume, args.name, text_content, args.output)
    
    elif args.command == 'extract':
        text = extract_text_from_2mg(args.image, args.name)
        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                f.write(text)
            print(f"Extracted to {args.output}")
        else:
            print(text)
    
    elif args.command == 'list':
        # Quick list implementation
        with open(args.image, 'rb') as f:
            f.seek(64)
            disk_data = f.read()
        
        def read_block(n):
            return disk_data[n * BLOCK_SIZE:(n + 1) * BLOCK_SIZE]
        
        vol_dir = read_block(2)
        name_len = vol_dir[4] & 0x0F
        vol_name = vol_dir[5:5 + name_len].decode('ascii')
        print(f"Volume: /{vol_name}/")
        print("-" * 50)
        
        ENTRY_SIZE = 0x27
        FILE_TYPES = {0x04: 'TXT', 0x06: 'BIN', 0x0F: 'DIR', 0xFF: 'SYS', 0xFC: 'BAS'}
        
        block_num = 2
        while block_num != 0:
            block = read_block(block_num)
            for i in range(1 if block_num == 2 else 0, 13):
                offset = 4 + (i * ENTRY_SIZE)
                entry = block[offset:offset + ENTRY_SIZE]
                st = (entry[0] >> 4) & 0x0F
                nl = entry[0] & 0x0F
                if st == 0 or nl == 0:
                    continue
                name = entry[1:1 + nl].decode('ascii', errors='replace')
                ft = entry[0x10]
                eof = entry[0x15] | (entry[0x16] << 8) | (entry[0x17] << 16)
                ft_str = FILE_TYPES.get(ft, f'${ft:02X}')
                if st == 0x0D:
                    print(f"  [DIR]  {name}/")
                else:
                    print(f"  {ft_str:5}  {name:20} {eof:8} bytes")
            block_num = struct.unpack('<H', block[2:4])[0]
    
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
