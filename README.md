# Guitar Rig Preset Converter (Guitar Rig 4/5 to Guitar Rig 6)

A command-line tool that converts Native Instruments Guitar Rig 4 and Guitar Rig 5 presets into native Guitar Rig 6 format (`.ngrr`). Converted presets appear in the Guitar Rig 6 browser alongside factory presets, complete with optional metadata tags for genres, characters, effects types, amplifiers, and input sources.

## Usage

```bash
# Convert a directory of presets with auto-tagging
python convert.py "path/to/presets/" -o "path/to/output/" --tags

# Convert with deduplication (Guitar Rig 5 first, then Guitar Rig 4 skipping overlaps)
python convert.py "path/to/GR5-presets/" -o "path/to/output/" --tags
python convert.py "path/to/GR4-presets/" -o "path/to/output/" --tags --skip-dupes "path/to/output/"
```

Output goes into Guitar Rig 6's user preset folder, then restart or rescan:
```
<Documents>/Native Instruments/User Content/Guitar Rig 6/Rack Presets/
```

## Requirements

- **Python 3.6+** (no external dependencies — uses only the standard library)
- **Guitar Rig 6** installed (for loading the converted presets)
- **Source presets** in Guitar Rig 4 (`.ksd`) or Guitar Rig 5 (`.ngrr`) old container format

## Compatibility

This tool has only been tested for converting **Guitar Rig 4** and **Guitar Rig 5** presets to **Guitar Rig 6** format. Other versions or formats have not been tested and are not guaranteed to work. This script was built on Windows and has not been tested on any other OS.

## Command-Line Flags

| Flag | Description |
|------|-------------|
| `input` | **(required)** Path to a single preset file or a directory of presets. When a directory is given, all `.ngrr` and `.ksd` files within it (including subdirectories) are converted. |
| `-o`, `--output` | **(required)** Output directory where converted `.ngrr` files will be written. Created automatically if it does not exist. |
| `--tags` | Enables automatic metadata tagging. Infers genre from the source folder path and amplifier content, detects character traits (tone, space, color) from the signal chain, catalogs effects types and amplifiers, and determines input source (guitar or bass). Tags appear in the Guitar Rig 6 browser's filter panel. |
| `--prefix` | Adds a string prefix to both the preset name and output filename. Useful for distinguishing presets from different sources (e.g., `--prefix "GR4 - "`). |
| `--skip-dupes DIR` | Checks whether a file with the same name already exists in `DIR`. If it does, the preset is skipped. Useful when converting from multiple sources to avoid duplicates. |
| `--dry-run` | Shows what would be converted without writing any files. |
| `--verify` | After each conversion, runs structural verification on the output file to check that all binary length fields, offsets, and markers are correct. |

## How It Works

Guitar Rig 6 uses a different binary file format than Guitar Rig 4/5. Old presets are stored in NI's container format (with `-in-` markers, zlib-compressed sections), while Guitar Rig 6 uses a native `.ngrr` format with a fixed header, metadata XML, a binary "between region," inner preset data, and a 16-byte tail.

The converter works by:

1. **Parsing** the old container format to extract the compressed preset data (`prst` section) and metadata (`info` section)
2. **Injecting** the extracted preset data into a Guitar Rig 6 template file (`template.ngrr`)
3. **Generating** unique GUIDs so Guitar Rig 6 treats each preset as distinct
4. **Fixing** all binary length fields and offset references in the header and between region
5. **Optionally tagging** presets with genre, character, effects, and amplifier metadata inferred from the source folder structure and signal chain analysis

The output filename is always set to match the internal `<name>` tag in the metadata XML, as Guitar Rig 6 requires these to be identical for the preset to appear in the browser.

## Detailed Documentation

### Tag Inference

When `--tags` is enabled, the converter performs signal chain analysis on each preset to generate metadata:

#### Genres

Genres are inferred using a three-stage process:

1. **Folder path matching** — The converter looks for a parent directory whose name matches the pattern `Category GR4 (count).ksd` or `Category GR5 (count).ngrr` (e.g., `Classic Rock GR5 (125).ngrr`). The category name is mapped to a genre. Special category names like "Blues & Jazz," "Amps & Guitars," "FX Style," and "Signature" use subfolder names for finer classification. If the folder structure does not match this pattern, the converter falls back to stage 2.

2. **Amplifier fallback** — If the folder path does not yield a genre, the first recognized amplifier in the signal chain is used (e.g., Rammfire maps to Heavy Metal, Jazz Amp maps to Jazz). If no recognized amplifier is found, the preset defaults to Rock.

3. **Signal chain refinement** — Broad genres are refined based on the effects present. For example, a "Blues" preset with distortion pedals is reclassified as "Blues Rock," and a "Jazz" preset with multiple modulation/filter/pitch effects becomes "Fusion."

Genres are stored hierarchically (e.g., Rock > Classic Rock) and presets can appear under multiple genre umbrellas when appropriate (e.g., Blues Rock appears under both Blues and Rock).

**Note:** Character, effects type, amplifier, and input source tagging all work regardless of folder structure — only genre inference relies on folder naming conventions. If your folders do not match the expected pattern, genres will still be assigned via amplifier-based fallback.

#### Characters

Character tags describe the sonic qualities of the preset across three dimensions:

- **Tone**: Clean, Crunch, High Gain, Fuzz — based on amplifier type and distortion/overdrive pedals
- **Space**: Dry, Roomy, Spacious, Ambient — based on the count and type of reverbs and delays
- **Color**: Modulated, Filtered, Pitched, Wild — based on modulation effects, wah/filter pedals, pitch shifters, and unconventional effects

A preset can have multiple values within each dimension (e.g., both Clean and Crunch if it has a clean amp with an overdrive pedal).

#### Effects Types

Each recognized effect in the signal chain is cataloged under its category and subcategory:

- Amps & Cabinets (Clean, Crunch, Hi Gain, Bass)
- Delay (Digital, Tape, Creative)
- Distortion (Overdrive, Distortion, Fuzz)
- Dynamics (Compressor, Gate)
- EQ (Classic, Modern)
- Filter (Wah-Wah, Modulated)
- Modulation (Flanger, Chorus, Phaser, Tremolo, Rotator)
- Pitch (Pitch Shift, Vocoder, Resonator)
- Reverb (Spring, Room, Hall, Creative)

#### Amplifiers

All recognized amplifiers in the signal chain are listed as individual tags.

#### Input Sources

Detected as either Guitar or Bass, based on the presence of the Bass Pro amplifier or bass-related folder paths.

### Deduplication

Guitar Rig 6 identifies presets by their internal `<name>` metadata tag. If two preset files have the same internal name, only one will appear in the browser regardless of their filenames. This is a Guitar Rig 6 behavior, not a limitation of this tool.

The `--skip-dupes` flag addresses this by checking an existing directory of already-converted presets after conversion but before saving the final file. If a file with the same output name already exists in the specified directory, the converted file is discarded. This allows you to prioritize one source over another (e.g., prefer Guitar Rig 5 versions over Guitar Rig 4).

### File Format Details

Each output `.ngrr` file contains:

| Region | Description |
|--------|-------------|
| Header (bytes 0-321) | Fixed binary header with file size, GUIDs, length fields, and format markers |
| Metadata XML (byte 322+) | UTF-8 XML containing the preset name, author, and attribute tags |
| Between region | Binary block with DSIN entries, embedded UTF-16LE preset name, and EOF-relative offset fields |
| Inner LMX | The actual preset data (signal chain definition) wrapped in an LMX container |
| Tail (16 bytes) | Fixed trailing bytes |

The converter generates unique identifiers for each preset (two 8-byte GUIDs, a 6-byte inner GUID, and a 10-byte hash block) to prevent Guitar Rig 6 from treating different presets as duplicates, and recalculates all length/offset fields to account for differences in name length and metadata size.

### Filename Handling

Output filenames are sanitized to remove characters that are invalid on common filesystems (`/`, `\`, `:`, `"`, `?`, `*`, `<`, `>`). If two presets produce the same output filename, a numeric suffix is appended (e.g., `Preset Name (1).ngrr`).

### Limitations

- Only tested with Guitar Rig 4 and Guitar Rig 5 source presets
- Folder-based genre inference expects source directories named in the pattern `Category GR4 (count).ksd` or `Category GR5 (count).ngrr`. Presets in differently-named directories will fall back to amplifier-based genre assignment
- All other tag categories (characters, effects types, amplifiers, input sources) work regardless of folder structure
- Presets that fail to parse (e.g., corrupted files or unsupported container variants) are reported as failures and skipped
- The template file (`template.ngrr`) must be present alongside `convert.py`
