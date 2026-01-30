# ProDOS Disk Tool

A simple utility for getting text files from a modern computer onto an Apple IIgs.

## What This Does

This tool creates Apple IIgs-compatible floppy disk images (.2mg files) containing your text files. Once created, you can transfer these disk images to a real IIgs using ADTPro's audio transfer feature.

The tool automatically handles the technical differences between modern computers and the IIgs:
- Converts line endings to Apple format
- Creates a properly formatted ProDOS disk image
- Sets the correct file type so the IIgs recognizes it as a text file

## Requirements

- Python 3 (comes pre-installed on Mac and most Linux systems; download from python.org for Windows)
- No additional libraries needed - it's all standard Python

## Quick Start

### Step 1: Create Your Text File

Write or save your text in any plain text editor (Notepad, TextEdit, etc.) and save it as a `.txt` file. For example: `my_document.txt`

### Step 2: Create the Disk Image

Open a command prompt (Windows) or terminal (Mac/Linux) and run:

```
python prodos_disk_tool.py create --name MYDOC --input my_document.txt --output transfer.2mg
```

This creates a file called `transfer.2mg` containing your text file.

**Note about filenames:** ProDOS filenames must be:
- Maximum 15 characters
- Letters, numbers, and periods only
- The tool will automatically convert to uppercase

### Step 3: Transfer to Your IIgs

Use ADTPro's audio transfer to send `transfer.2mg` to your IIgs. The IIgs will receive it as a standard 3.5" floppy disk.

### Step 4: Open in Beagle Writer

Once transferred, you can open the text file in Beagle Writer or any other IIgs text application. The file will appear as a standard TXT file.

## Command Reference

### Create a disk image with a text file
```
python prodos_disk_tool.py create --name FILENAME --input yourfile.txt --output diskimage.2mg
```

Options:
- `--name` or `-n`: The filename as it will appear on the IIgs (required)
- `--input` or `-i`: Your text file on the modern computer (required)
- `--output` or `-o`: The .2mg file to create (required)
- `--volume` or `-v`: The disk's volume name (optional, defaults to "TRANSFER")

### List files on a disk image
```
python prodos_disk_tool.py list diskimage.2mg
```

### Extract a text file from a disk image
```
python prodos_disk_tool.py extract --image diskimage.2mg --name FILENAME
```

## Examples

**Create a disk with a letter:**
```
python prodos_disk_tool.py create --name LETTER --input letter_to_grandma.txt --output letter.2mg
```

**Create a disk with a custom volume name:**
```
python prodos_disk_tool.py create --volume STORIES --name CHAPTER1 --input chapter1.txt --output book.2mg
```

**Check what's on a disk image:**
```
python prodos_disk_tool.py list mydisk.2mg
```

## Troubleshooting

**"python is not recognized"**  
On Windows, you may need to use `python3` instead of `python`, or add Python to your system PATH during installation.

**File appears garbled on the IIgs**  
Make sure your source file is plain text (.txt), not a Word document (.docx) or rich text (.rtf).

**Filename too long error**  
ProDOS only supports 15-character filenames. Use a shorter name with the `--name` option.

## Technical Notes

- Creates standard 800KB 3.5" ProDOS disk images
- Text files are stored as ProDOS file type $04 (TXT)
- Line endings are automatically converted to carriage returns (CR)
- Maximum file size is approximately 128KB per file

## Credits

Hats off to Claude, who fixed a bunch of glitches before I knew I'd even created them.
