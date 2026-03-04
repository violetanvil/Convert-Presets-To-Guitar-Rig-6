"""
Guitar Rig 4/5 → Guitar Rig 6 Preset Converter

Converts old NI container format (-in-) presets to native GR6 NGRR format
using a template-based approach.

Usage:
    python convert.py <input_file_or_dir> <output_dir> [--dry-run]
"""

import sys
import io
import struct
import zlib
import os
import re
import html
import argparse

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

TEMPLATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'template.ngrr')

# Template constants (offsets verified against factory + user presets)
HEADER_SIZE = 322                # bytes 0-321 are the fixed header
META_LMX_POS = 310               # ' LMX' marker for metadata
XML_START = 322                   # <?xml always starts here
GUID1_OFFSET = 24                # 8-byte unique preset GUID
GUID1_SIZE = 8
GUID2_OFFSET = 32                # 8-byte unique preset GUID 2
GUID2_SIZE = 8
INNER_GUID_OFFSET = 234          # 6-byte unique inner GUID
INNER_GUID_SIZE = 6
HASH_BLOCK_OFFSET = 240          # 10-byte hash/UUID block
HASH_BLOCK_SIZE = 10
LMX_VERSION_OFFSET = 314          # must always be 1

TEMPLATE_NAME = "empty"

# === Tagging constants (used when --tags is enabled) ===

FIX_COMPONENT_IDS = {100, 2000, 4000, 6000, 12000, 55000, 63000, 66000, 69000,
                     70000, 83000, 89000, 99000, 141000, 153000}
ROUTING_IDS = {7000, 8000, 9000, 50000, 51000, 52000, 138000, 139000, 140000}
SKIP_IDS = FIX_COMPONENT_IDS | ROUTING_IDS

AMPS = {'AC Box', 'Bass Pro', 'Citrus', 'Cool Plex', 'Gratifier', 'High White',
        'Hot Plex', 'Hot Solo+', 'Jazz Amp', 'Jump', 'Lead 800', 'Plex',
        'Rammfire', 'Twang Reverb', 'Tweed Delight', 'Tweedman', 'Ultrasonic',
        'Van 51'}

CLEAN_AMPS = {'Jazz Amp', 'Twang Reverb', 'Tweed Delight', 'Tweedman', 'AC Box'}
HIGH_GAIN_AMPS = {'Rammfire', 'Jump', 'Lead 800', 'Ultrasonic', 'Hot Solo+'}
DRIVE_PEDALS = {'Skreamer', 'Treble Booster', 'Gain Booster', 'TransAmp'}
HEAVY_DISTORTION = {'Distortion', 'Sledgehammer', 'MeZone', 'Demon', 'Cat'}
FUZZ_PEDALS = {'Fuzz', 'Big Fuzz'}
ALL_DISTORTION = DRIVE_PEDALS | HEAVY_DISTORTION | FUZZ_PEDALS

REVERBS = {'Spring Reverb', 'Studio Reverb', 'IceVerb', 'Octaverb', 'Reflektor',
           'Little Reflektor', 'Vintage Verb', 'Traktor Reverb'}
BIG_REVERBS = {'IceVerb', 'Octaverb', 'Reflektor'}
DELAYS = {'Delay Man', 'PsycheDelay', 'Quad Delay', 'Tape Echo', 'Twin Delay',
          'Traktor Delay'}
MODULATION = {'Flanger', 'Electric Lady', 'Ensemble', 'Stoned Phaser', 'Phaser Nine',
              'Tremolo', 'Rotator', 'Stereo Tune'}
FILTERS = {'Wahwah', 'Cry Wah', 'Talk Wah', 'AutoFilter', 'Pro-Filter', 'Real Wah',
           'Peak Filter'}
PITCH = {'Pitch Pedal', 'Oktaver', 'Harmonic Synthesizer', 'Resochord',
         'Transpose Stretch'}
WILD = {'Ring Modulator', 'Grain Delay'}

# FX Type mapping: component name → (category, subcategory)
FX_TYPE_MAP = {
    # Amps & Cabinets
    'Jazz Amp': ('Amps & Cabinets', 'Clean'), 'Twang Reverb': ('Amps & Cabinets', 'Clean'),
    'Tweed Delight': ('Amps & Cabinets', 'Clean'), 'Tweedman': ('Amps & Cabinets', 'Clean'),
    'AC Box': ('Amps & Cabinets', 'Clean'),
    'Plex': ('Amps & Cabinets', 'Crunch'), 'Hot Plex': ('Amps & Cabinets', 'Crunch'),
    'Cool Plex': ('Amps & Cabinets', 'Crunch'), 'Citrus': ('Amps & Cabinets', 'Crunch'),
    'High White': ('Amps & Cabinets', 'Crunch'), 'Van 51': ('Amps & Cabinets', 'Crunch'),
    'Gratifier': ('Amps & Cabinets', 'Hi Gain'), 'Lead 800': ('Amps & Cabinets', 'Hi Gain'),
    'Ultrasonic': ('Amps & Cabinets', 'Hi Gain'), 'Jump': ('Amps & Cabinets', 'Hi Gain'),
    'Rammfire': ('Amps & Cabinets', 'Hi Gain'), 'Hot Solo+': ('Amps & Cabinets', 'Hi Gain'),
    'Bass Pro': ('Amps & Cabinets', 'Bass'),
    # Delay
    'Delay Man': ('Delay', 'Digital'), 'Twin Delay': ('Delay', 'Digital'),
    'Quad Delay': ('Delay', 'Digital'), 'Traktor Delay': ('Delay', 'Digital'),
    'Tape Echo': ('Delay', 'Tape'),
    'PsycheDelay': ('Delay', 'Creative'), 'Grain Delay': ('Delay', 'Creative'),
    # Distortion
    'Skreamer': ('Distortion', 'Overdrive'), 'Treble Booster': ('Distortion', 'Overdrive'),
    'Gain Booster': ('Distortion', 'Overdrive'), 'TransAmp': ('Distortion', 'Overdrive'),
    'Distortion': ('Distortion', 'Distortion'), 'Sledgehammer': ('Distortion', 'Distortion'),
    'MeZone': ('Distortion', 'Distortion'), 'Cat': ('Distortion', 'Distortion'),
    'Demon': ('Distortion', 'Distortion'),
    'Fuzz': ('Distortion', 'Fuzz'), 'Big Fuzz': ('Distortion', 'Fuzz'),
    # Dynamics
    'Tube Compressor': ('Dynamics', 'Compressor'), 'Stomp Compressor': ('Dynamics', 'Compressor'),
    'Fast Comp': ('Dynamics', 'Compressor'), 'Solid Buscomp': ('Dynamics', 'Compressor'),
    'Solid Dynamics': ('Dynamics', 'Compressor'), 'VC 76': ('Dynamics', 'Compressor'),
    'VC 2A': ('Dynamics', 'Compressor'), 'VC 160': ('Dynamics', 'Compressor'),
    'Limiter': ('Dynamics', 'Compressor'), 'Transient Master': ('Dynamics', 'Compressor'),
    'Noise Gate': ('Dynamics', 'Gate'), 'Noise Reduction': ('Dynamics', 'Gate'),
    # EQ
    'EQ Parametric': ('EQ', 'Classic'), 'EQ Graphic': ('EQ', 'Classic'),
    'EQ Shelving': ('EQ', 'Classic'),
    'Solid EQ': ('EQ', 'Modern'), 'Custom EQ': ('EQ', 'Modern'),
    # Filter
    'Wahwah': ('Filter', 'Wah-Wah'), 'Cry Wah': ('Filter', 'Wah-Wah'),
    'Real Wah': ('Filter', 'Wah-Wah'), 'Talk Wah': ('Filter', 'Wah-Wah'),
    'AutoFilter': ('Filter', 'Modulated'), 'Pro-Filter': ('Filter', 'Modulated'),
    'Peak Filter': ('Filter', 'Modulated'),
    # Modulation
    'Flanger': ('Modulation', 'Flanger'), 'Electric Lady': ('Modulation', 'Flanger'),
    'Ensemble': ('Modulation', 'Chorus'), 'Stereo Tune': ('Modulation', 'Chorus'),
    'Stoned Phaser': ('Modulation', 'Phaser'), 'Phaser Nine': ('Modulation', 'Phaser'),
    'Tremolo': ('Modulation', 'Tremolo'),
    'Rotator': ('Modulation', 'Rotator'),
    # Pitch
    'Pitch Pedal': ('Pitch', 'Pitch Shift'), 'Oktaver': ('Pitch', 'Pitch Shift'),
    'Transpose Stretch': ('Pitch', 'Pitch Shift'),
    'Harmonic Synthesizer': ('Pitch', 'Vocoder'),
    'Resochord': ('Pitch', 'Resonator'),
    'Ring Modulator': ('Pitch', 'Pitch Shift'),
    # Reverb
    'Spring Reverb': ('Reverb', 'Spring'),
    'Studio Reverb': ('Reverb', 'Room'), 'Traktor Reverb': ('Reverb', 'Room'),
    'IceVerb': ('Reverb', 'Creative'), 'Octaverb': ('Reverb', 'Creative'),
    'Reflektor': ('Reverb', 'Hall'), 'Little Reflektor': ('Reverb', 'Hall'),
    'Vintage Verb': ('Reverb', 'Hall'),
}

# Genre from folder name (top-level category)
FOLDER_GENRE_MAP = {
    'Acoustic': 'Acoustic',
    'Alternative Rock': 'Alternative Rock',
    'Black Metal': 'Black Metal',
    'Classic Rock': 'Classic Rock',
    'Country Rock': 'Country',
    'Garage': 'Garage',
    'Grunge': 'Grunge',
    'Hard Rock': 'Hard Rock',
    'Heavy Metal': 'Heavy Metal',
    'Rockabilly': 'Rockabilly',
    'Wah-Wah': 'Funk',
    'Ukulele': 'Acoustic',
}

# Amps & Guitars subfolder → genre
AMPS_GUITARS_GENRE = {
    'Marshall': 'Hard Rock', 'Mesa': 'Heavy Metal', 'Vox': 'Classic Rock',
    'Various Amps': 'Rock',
    'Fender Strat': 'Blues', 'Fender Tele': 'Country',
    'Gibson LP': 'Classic Rock', 'Gibson ES Series': 'Jazz',
    'Gibson ES': 'Jazz', 'Gibson Herb': 'Jazz',
    'Gibson Herb Hellis': 'Jazz', 'Gibson Herb Hellis Tones': 'Jazz',
}

# FX Style subfolder → genre
FX_STYLE_GENRE = {
    'Ambient FX': 'Ambient', 'Ambient': 'Ambient',
    'Crazy FX': 'Experimental', 'Crazy': 'Experimental',
    'Weird FX': 'Experimental', 'Weird': 'Experimental',
    'Octaver FX': 'Experimental', 'Octaver': 'Experimental',
    'Psychedelic FX': 'Psychedelic', 'Psychedelic': 'Psychedelic',
    'Rotating Sound FX': 'Psychedelic', 'Rotating Sound': 'Psychedelic',
    'Rotating': 'Psychedelic',
    'Mild FX': 'Rock', 'Mild': 'Rock',
    'FX Emulations': 'Rock', 'Emulations': 'Rock',
}

# Amp → genre (Stage 2 fallback)
AMP_GENRE_MAP = {
    'Rammfire': 'Heavy Metal',
    'Jump': 'Hard Rock', 'Ultrasonic': 'Hard Rock', 'Hot Solo+': 'Hard Rock',
    'Lead 800': 'Classic Rock', 'Citrus': 'Classic Rock', 'Van 51': 'Classic Rock',
    'Gratifier': 'Modern Rock', 'High White': 'Modern Rock',
    'Bass Pro': 'Rock',
    'Plex': 'Classic Rock', 'Hot Plex': 'Classic Rock', 'Cool Plex': 'Classic Rock',
    'AC Box': 'Classic Rock',
    'Jazz Amp': 'Jazz',
    'Twang Reverb': 'Blues', 'Tweed Delight': 'Blues', 'Tweedman': 'Blues',
}

# Genre hierarchy: flat genre → (primary_umbrella, sub_genre, [secondary_umbrellas])
# Sub-genre appears under both primary and each secondary umbrella.
GENRE_HIERARCHY = {
    # Rock sub-genres
    'Classic Rock':    ('Rock', 'Classic Rock', []),
    'Garage':          ('Rock', 'Garage Rock', ['Alternative']),
    'Rockabilly':      ('Rock', 'Rockabilly', ['Country']),
    'Southern Rock':   ('Rock', 'Southern Rock', ['Country']),
    'Modern Rock':     ('Rock', 'Modern Rock', []),
    'Post-Rock':       ('Rock', 'Post-Rock', ['Ambient']),
    'Rock':            ('Rock', None, []),
    # Alternative sub-genres
    'Alternative Rock':('Alternative', 'Alternative Rock', ['Rock']),
    'Grunge':          ('Alternative', 'Grunge', ['Rock']),
    # Metal sub-genres
    'Hard Rock':       ('Metal', 'Hard Rock', ['Rock']),
    'Heavy Metal':     ('Metal', 'Heavy Metal', []),
    'Black Metal':     ('Metal', 'Black Metal', []),
    # Blues sub-genres
    'Blues':            ('Blues', None, []),
    'Blues Rock':       ('Blues', 'Blues Rock', ['Rock']),
    # Experimental sub-genres
    'Psychedelic':     ('Experimental', 'Psychedelic', ['Rock']),
    'Experimental':    ('Experimental', None, []),
    # Top-level only (no sub-genres)
    'Jazz':            ('Jazz', None, []),
    'Fusion':          ('Fusion', None, []),
    'Country':         ('Country', None, []),
    'Acoustic':        ('Acoustic', None, []),
    'Funk':            ('Funk', None, []),
    'Ambient':         ('Ambient', None, []),
}

# Effects used for Fusion detection (beyond basic amp+reverb setup)
FUSION_FX = MODULATION | FILTERS | PITCH | DELAYS | DRIVE_PEDALS


def parse_old_format(data):
    """Parse an old NI container (-in-) format file, return prst and info sections."""
    if data[24:28] != b'-in-':
        # Try other known positions
        if data[0:4] == b'-in-' or b'-in-' in data[:64]:
            pass  # will try parsing anyway
        else:
            return None, None

    pos = 60
    sections = {}
    while pos < len(data) - 24:
        if data[pos:pos+4] != b'atad':
            break
        sec_type = data[pos+8:pos+12]
        comp_size = struct.unpack_from('<I', data, pos+16)[0]
        sec_data = data[pos+24:pos+24+comp_size]
        type_name = sec_type[::-1].decode('latin-1').rstrip('\x00')

        if 'prst' in type_name:
            try:
                sections['prst'] = zlib.decompress(sec_data)
            except zlib.error:
                pass
        elif 'info' in type_name:
            try:
                sections['info'] = zlib.decompress(sec_data)
            except zlib.error:
                pass

        pos += 24 + comp_size

    return sections.get('prst'), sections.get('info')


def extract_preset_data(prst_data):
    """Extract the <gr-instrument-chunk> XML from a decompressed prst section."""
    # LMX format: ' LMX' (4) + version (4) + length (4) + content
    if prst_data[0:4] != b' LMX':
        # Some presets might not have the LMX wrapper
        return prst_data

    inner_len = struct.unpack_from('<I', prst_data, 8)[0]
    return prst_data[12:12+inner_len]


def extract_name_author(info_data, fallback_name):
    """Extract name and author from the decompressed info section XML."""
    name = fallback_name
    author = ''
    if info_data:
        info_str = info_data.decode('utf-8', errors='replace')
        m = re.search(r'<name>(.*?)</name>', info_str)
        if m:
            name = m.group(1)
        m = re.search(r'<author>(.*?)</author>', info_str)
        if m:
            author = m.group(1)
    return name, author


def extract_components(inner_xml):
    """Extract signal chain components from inner XML bytes.

    Returns list of (name, id) tuples, excluding fix-components and routing.
    """
    xml_str = inner_xml.decode('utf-8', errors='replace')
    components = []
    for m in re.finditer(r'<component\s[^>]*?id="(\d+)"[^>]*?name="([^"]*)"', xml_str):
        cid = int(m.group(1))
        cname = m.group(2)
        if cid in SKIP_IDS:
            continue
        if cname == 'Rammfier':
            cname = 'Rammfire'
        components.append((cname, cid))
    # Also try name before id (attribute order varies)
    for m in re.finditer(r'<component\s[^>]*?name="([^"]*)"[^>]*?id="(\d+)"', xml_str):
        cid = int(m.group(2))
        cname = m.group(1)
        if cid in SKIP_IDS:
            continue
        if cname == 'Rammfier':
            cname = 'Rammfire'
        pair = (cname, cid)
        if pair not in components:
            components.append(pair)
    return components


def infer_genre(src_path, components):
    """Infer genre from source file path, falling back to amp-based inference."""
    parts = src_path.replace('\\', '/').split('/')

    # Find the top-level category folder by stripping GR4/GR5 suffix pattern
    category = None
    subfolder_parts = []
    for i, part in enumerate(parts):
        # Match folders like "Blues & Jazz GR5 (125) .ngrr" or "Acoustic GR4 (140) .ksd"
        m = re.match(r'^(.+?)\s+GR[45]\s*\(\d+\)\s*\.(?:ngrr|ksd)$', part)
        if m:
            category = m.group(1).strip()
            subfolder_parts = parts[i+1:]
            break
    if category is None:
        return _genre_from_amps(components)

    # Direct genre folders
    if category in FOLDER_GENRE_MAP:
        return FOLDER_GENRE_MAP[category]

    # Blues & Jazz — split by subfolder
    if category == 'Blues & Jazz':
        for sp in subfolder_parts:
            if 'Jazz' in sp:
                return 'Jazz'
        return 'Blues'

    # Signature — check sub-genre folder
    if category == 'Signature':
        for sp in subfolder_parts:
            sp_lower = sp.lower()
            if 'harder rock' in sp_lower or 'hard rock' in sp_lower:
                return 'Hard Rock'
            if "rock'n roll" in sp_lower or "rock`n roll" in sp_lower or sp_lower == 'rock':
                return 'Classic Rock'
        # Various Performers / Alphabetically — fall through to amp inference
        return _genre_from_amps(components)

    # Amps & Guitars — use subfolder for amp brand
    if category.startswith('Amps & Guitars') or category.startswith('Amps &amp; Guitars'):
        for sp in subfolder_parts:
            for key, genre in AMPS_GUITARS_GENRE.items():
                if key in sp:
                    return genre
        return _genre_from_amps(components)

    # FX Style — use subfolder
    if category == 'FX Style':
        for sp in subfolder_parts:
            for key, genre in FX_STYLE_GENRE.items():
                if key in sp:
                    return genre
        return 'Experimental'

    # Non-genre folders: Bass, Clean, Crunchy, Lead — amp inference
    return _genre_from_amps(components)


def _genre_from_amps(components):
    """Infer genre from the first amp found in the component list."""
    for name, _ in components:
        if name in AMP_GENRE_MAP:
            return AMP_GENRE_MAP[name]
    return 'Rock'


def refine_genre(genre, components):
    """Refine broad genre using signal chain analysis for sub-genre detection."""
    names = {name for name, _ in components}
    amp_names = names & AMPS

    if genre == 'Blues':
        if names & ALL_DISTORTION:
            return 'Blues Rock'
        return 'Blues'

    if genre == 'Jazz':
        if len(names & FUSION_FX) >= 2:
            return 'Fusion'
        return 'Jazz'

    if genre == 'Country':
        if names & ALL_DISTORTION:
            return 'Southern Rock'
        return 'Country'

    if genre == 'Rock':
        if (not amp_names or amp_names <= CLEAN_AMPS) and \
           (names & BIG_REVERBS or (names & REVERBS and names & DELAYS)):
            return 'Post-Rock'
        return 'Rock'

    return genre


def detect_characters(components):
    """Detect character tags from signal chain components.

    Returns {level1: set(level2_values)}. Additive — multiple level-2
    tags per level-1 category are allowed.
    """
    names = {name for name, _ in components}
    result = {}

    # === Tone ===
    tone = set()
    has_drive = bool(names & DRIVE_PEDALS)
    has_heavy = bool(names & HEAVY_DISTORTION)
    has_fuzz = bool(names & FUZZ_PEDALS)
    has_hg_amp = bool(names & HIGH_GAIN_AMPS)
    amp_names = names & AMPS

    # Clean is based on the amp — a clean amp foundation is still "clean"
    if not amp_names or amp_names <= CLEAN_AMPS:
        tone.add('Clean')
    if has_drive:
        tone.add('Crunch')
    if has_hg_amp or has_heavy:
        tone.add('High Gain')
    if has_fuzz:
        tone.add('Fuzz')
    if not tone:
        tone.add('Clean')
    result['Tone'] = tone

    # === Space ===
    space = set()
    rev_count = len(names & REVERBS)
    delay_count = len(names & DELAYS)
    has_big_rev = bool(names & BIG_REVERBS)

    if rev_count == 0 and delay_count == 0:
        space.add('Dry')
    if rev_count >= 1 and delay_count == 0:
        space.add('Roomy')
    if rev_count >= 1 and delay_count >= 1:
        space.add('Spacious')
    if rev_count == 0 and delay_count >= 1:
        space.add('Spacious')
    if rev_count >= 2 or has_big_rev or delay_count >= 2:
        space.add('Ambient')
    result['Space'] = space

    # === Color ===
    color = set()
    if names & MODULATION:
        color.add('Modulated')
    if names & FILTERS:
        color.add('Filtered')
    if names & PITCH:
        color.add('Pitched')
    has_wild = bool(names & WILD)
    has_psyche = 'PsycheDelay' in names
    has_mod_ctrl = bool(names & {'LFO', 'Step Sequencer', 'Analog Sequencer'})
    if has_wild or (has_psyche and has_mod_ctrl):
        color.add('Wild')
    if color:
        result['Color'] = color

    return result


def detect_input_source(src_path, components):
    """Detect input source from folder path and components."""
    names = {name for name, _ in components}
    if 'Bass Pro' in names:
        return 'Bass'
    path_lower = src_path.replace('\\', '/').lower()
    if '/bass ' in path_lower or '/bass/' in path_lower:
        return 'Bass'
    return 'Guitar'


def build_attributes_xml(genre, characters, fx_types, amplifiers, input_source,
                         extra_genre_umbrellas=None):
    """Build the <attributes>...</attributes> XML block with deduplication.

    Args:
        genre: genre string (e.g. 'Blues Rock') — looked up in GENRE_HIERARCHY
        characters: dict {level1: set(level2)} (e.g. {'Tone': {'Clean'}, 'Space': {'Dry'}})
        fx_types: list of (category, subcategory) tuples
        amplifiers: list of amp name strings
        input_source: 'Guitar' or 'Bass'
        extra_genre_umbrellas: optional list of extra umbrella names for conditional secondaries
    """
    # Collect all leaf tag paths
    paths = set()

    # Genre — hierarchical 3-segment paths (RP://Genres\tUmbrella\tSub-genre)
    if genre:
        entry = GENRE_HIERARCHY.get(genre)
        if entry:
            primary, sub, secondaries = entry
            if sub:
                paths.add(f'RP://Genres\t{primary}\t{sub}')
                for sec in secondaries:
                    paths.add(f'RP://Genres\t{sec}\t{sub}')
                if extra_genre_umbrellas:
                    for umbrella in extra_genre_umbrellas:
                        paths.add(f'RP://Genres\t{umbrella}\t{sub}')
            else:
                paths.add(f'RP://Genres\t{primary}')
            if extra_genre_umbrellas and not sub:
                for umbrella in extra_genre_umbrellas:
                    paths.add(f'RP://Genres\t{umbrella}')
        else:
            paths.add(f'RP://Genres\t{genre}')

    # Characters (2 levels)
    for level1, level2_set in characters.items():
        for level2 in level2_set:
            paths.add(f'RP://Characters\t{level1}\t{level2}')

    # FX Types (2 levels under FX Types)
    for cat, subcat in fx_types:
        paths.add(f'RP://FX Types\t{cat}\t{subcat}')

    # Amplifiers
    for amp in amplifiers:
        paths.add(f'RP://Amplifiers\t{amp}')

    # Input Sources
    if input_source:
        paths.add(f'RP://Input Sources\t{input_source}')

    # Expand parent prefixes so GR6 can properly index the tag hierarchy
    all_paths = set()
    for path in paths:
        all_paths.add(path)
        parts = path.split('\t')
        for i in range(1, len(parts)):
            all_paths.add('\t'.join(parts[:i]))
    sorted_paths = sorted(all_paths)

    # Group paths by display value — GR6 requires each <value> to be unique.
    # When the same word (e.g. "Clean") maps to multiple taxonomy paths,
    # merge them into a single <attribute> using \t+\t in <user-set>.
    from collections import defaultdict
    value_to_paths = defaultdict(list)
    for path in sorted_paths:
        segments = path.split('\t')
        value = segments[-1]
        if value.startswith('RP://'):
            value = value[5:]
        value_to_paths[value].append(path)

    # Build XML entries
    indent = '      '
    sub_indent = '        '
    lines = [f'{indent}<attribute>', f'{sub_indent}<value>Effect</value>',
             f'{indent}</attribute>']

    seen_values = set()
    for path in sorted_paths:
        segments = path.split('\t')
        value = segments[-1]
        if value.startswith('RP://'):
            value = value[5:]
        if value in seen_values:
            continue  # already emitted as part of a merge
        seen_values.add(value)
        value_esc = html.escape(value)
        group = value_to_paths[value]
        if len(group) == 1:
            path_esc = path.replace('&', '&amp;').replace('\t', '&#9;')
            lines.append(f'{indent}<attribute>')
            lines.append(f'{sub_indent}<value>{value_esc}</value>')
            lines.append(f'{sub_indent}<user-set>{path_esc}</user-set>')
            lines.append(f'{indent}</attribute>')
        else:
            # Merge multiple paths with + separator (NI factory format)
            merged = '\t+\t'.join(group)
            merged_esc = merged.replace('&', '&amp;').replace('\t', '&#9;')
            lines.append(f'{indent}<attribute>')
            lines.append(f'{sub_indent}<value>{value_esc}</value>')
            lines.append(f'{sub_indent}<user-set>{merged_esc}</user-set>')
            lines.append(f'{indent}</attribute>')

    return '<attributes>\n' + '\n'.join(lines) + '\n    </attributes>'


def build_metadata_xml(name, author=''):
    """Build the GR6 metadata XML block."""
    name_escaped = html.escape(name)
    author_tag = ''
    if author:
        author_tag = '\n      <author>' + html.escape(author) + '</author>'
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n'
        '<guitarrig6-database-info>\n'
        '  <soundinfo version="400">\n'
        '    <properties>\n'
        '      <name>' + name_escaped + '</name>' + author_tag + '\n'
        '    </properties>\n'
        '    <banks/>\n'
        '    <components/>\n'
        '    <attributes/>\n'
        '  </soundinfo>\n'
        '  <preset-ordering-collection/>\n'
        '  <identifier-triple component-pack-id="1970496882" framework-id="0" preset-pack-id="1970496882"/>\n'
        '</guitarrig6-database-info>'
    )
    return xml.encode('utf-8')


def replace_utf16le_name(between, old_name, new_name):
    """Replace the UTF-16LE preset name in the between region.

    Format: uint32 char_count + char_count * 2 bytes of UTF-16LE data
    """
    old_encoded = old_name.encode('utf-16-le')
    old_char_count = len(old_name)
    old_prefix = struct.pack('<I', old_char_count)

    # Find the name by searching for the length-prefixed pattern
    search = old_prefix + old_encoded
    idx = between.find(search)
    if idx < 0:
        return between, 0  # name not found, no change

    new_encoded = new_name.encode('utf-16-le')
    new_char_count = len(new_name)
    new_prefix = struct.pack('<I', new_char_count)
    replacement = new_prefix + new_encoded

    result = between[:idx] + replacement + between[idx+len(search):]
    byte_delta = len(replacement) - len(search)
    return result, byte_delta


def fix_between_region(between, name_byte_delta, new_file_size, between_abs_start):
    """Fix all length fields in the between region.

    The between region contains DSIN blocks. Three of them have EOF-relative
    values (DSINe, DSINt, DSINm) where: abs_offset + 8 + value = file_size

    Also DSINl at between[180] needs adjustment by name_byte_delta.
    """
    between = bytearray(between)

    # Find all DSIN markers and fix EOF-relative ones
    pos = 0
    while pos < len(between) - 12:
        if between[pos:pos+4] == b'DSIN':
            dsin_type = chr(between[pos+4])
            val_offset = pos + 8  # value is at DSIN + 8
            abs_offset = between_abs_start + pos

            if dsin_type in ('e', 't', 'm'):
                # Check if this is the first occurrence (EOF-relative)
                # vs second occurrence (fixed value like 1)
                old_val = struct.unpack_from('<I', between, val_offset)[0]
                if old_val > 1000:  # EOF-relative values are large
                    new_val = new_file_size - abs_offset - 8
                    struct.pack_into('<I', between, val_offset, new_val)

            elif dsin_type == 'l':
                old_val = struct.unpack_from('<I', between, val_offset)[0]
                if old_val > 100:  # the payload length, not version
                    struct.pack_into('<I', between, val_offset, old_val + name_byte_delta)

        pos += 1

    return bytes(between)


def convert_old_to_gr6(old_path, out_path, template, dry_run=False, name_prefix='',
                       tags=False, src_path=None):
    """Convert an old format preset to native GR6 format."""
    with open(old_path, 'rb') as f:
        old_data = f.read()

    # Parse old format
    prst_data, info_data = parse_old_format(old_data)
    if prst_data is None:
        return False, "No prst section found", None

    # Extract preset content
    inner_xml = extract_preset_data(prst_data)

    # Extract name/author
    fallback_name = os.path.splitext(os.path.basename(old_path))[0]
    name, author = extract_name_author(info_data, fallback_name)
    name = name_prefix + name  # Apply prefix to metadata name (must match filename)

    if dry_run:
        return True, f"Would convert: {name} (by {author})", name

    # === Build tag attributes if --tags is enabled ===
    attrs_xml = None
    if tags:
        components = extract_components(inner_xml)
        names = {cname for cname, _ in components}
        genre = infer_genre(src_path or old_path, components)
        genre = refine_genre(genre, components)
        characters = detect_characters(components)
        fx_types = []
        amps_found = []
        for cname, _ in components:
            if cname in FX_TYPE_MAP:
                entry = FX_TYPE_MAP[cname]
                if entry not in fx_types:
                    fx_types.append(entry)
            if cname in AMPS:
                if cname not in amps_found:
                    amps_found.append(cname)
        input_src = detect_input_source(src_path or old_path, components)
        # Conditional secondary genre umbrellas
        extra_umbrellas = []
        amp_names = names & AMPS
        if genre == 'Classic Rock' and amp_names & {'Twang Reverb', 'Tweed Delight', 'Tweedman'}:
            extra_umbrellas.append('Blues')
        if genre == 'Acoustic' and names & REVERBS:
            extra_umbrellas.append('Ambient')
        attrs_xml = build_attributes_xml(genre, characters, fx_types, amps_found, input_src,
                                         extra_genre_umbrellas=extra_umbrellas or None)

    # === Build metadata XML by modifying template's XML (preserves exact structure) ===
    # CRITICAL: GR6 rejects files with generated-from-scratch metadata XML.
    # We must modify the template's XML in-place, matching build_round10.py's proven approach.
    tmpl_xml_end = template.find(b'</guitarrig6-database-info>') + len(b'</guitarrig6-database-info>')
    tmpl_xml_trailing = tmpl_xml_end + 1  # skip the trailing \n
    tmpl_meta_str = template[XML_START:tmpl_xml_trailing - 1].decode('utf-8')
    new_meta_str = tmpl_meta_str.replace('<name>empty</name>', '<name>' + html.escape(name) + '</name>')

    # Replace attributes section if tags are enabled
    if attrs_xml:
        new_meta_str = re.sub(r'<attributes>.*?</attributes>', attrs_xml, new_meta_str, flags=re.DOTALL)
    new_xml_bytes = new_meta_str.encode('utf-8')
    new_xml_content_len = len(new_xml_bytes) + 1  # +1 for trailing \n

    tmpl_inner_lmx = template.find(b' LMX', tmpl_xml_trailing)
    tmpl_inner_content_start = tmpl_inner_lmx + 12
    tmpl_inner_len = struct.unpack_from('<I', template, tmpl_inner_lmx + 8)[0]
    tmpl_inner_content_end = tmpl_inner_content_start + tmpl_inner_len

    # === Extract and fix the between region ===
    between_raw = bytearray(template[tmpl_xml_trailing:tmpl_inner_lmx])

    # Replace the embedded preset name (UTF-16LE)
    between_fixed, name_byte_delta = replace_utf16le_name(between_raw, TEMPLATE_NAME, name)

    # === Assemble the file ===
    header = bytearray(template[:XML_START])                   # 0..321
    meta_xml = new_xml_bytes + b'\x0a'                         # XML + trailing \n
    between_bytes = bytearray(between_fixed)                   # between region
    inner_lmx_header = bytearray(template[tmpl_inner_lmx:tmpl_inner_content_start])  # ' LMX' + ver + len
    inner_content = inner_xml                                  # preset data
    tail = bytearray(template[tmpl_inner_content_end:])        # 16-byte tail

    new_data = bytearray(header + meta_xml + between_bytes + inner_lmx_header + inner_content + tail)

    # === Generate unique GUIDs ===
    new_data[GUID1_OFFSET:GUID1_OFFSET+GUID1_SIZE] = os.urandom(GUID1_SIZE)
    new_data[GUID2_OFFSET:GUID2_OFFSET+GUID2_SIZE] = os.urandom(GUID2_SIZE)
    new_data[INNER_GUID_OFFSET:INNER_GUID_OFFSET+INNER_GUID_SIZE] = os.urandom(INNER_GUID_SIZE)
    new_data[HASH_BLOCK_OFFSET:HASH_BLOCK_OFFSET+HASH_BLOCK_SIZE] = os.urandom(HASH_BLOCK_SIZE)

    # === Fix header length fields ===
    new_file_size = len(new_data)
    struct.pack_into('<I', new_data, 0, new_file_size)         # file size
    struct.pack_into('<I', new_data, 318, new_xml_content_len)              # XML content len
    struct.pack_into('<I', new_data, 302, new_xml_content_len + 12)         # outer LMX block
    struct.pack_into('<I', new_data, 250, new_xml_content_len + 76)         # field_FA
    struct.pack_into('<I', new_data, 210, new_xml_content_len + 124)        # DSIN_h payload
    struct.pack_into('<I', new_data, LMX_VERSION_OFFSET, 1)    # LMX version (always 1)

    # === Fix between-region length fields ===
    between_abs_start = len(header) + len(meta_xml)
    between_start_in_new = between_abs_start
    between_end_in_new = between_start_in_new + len(between_bytes)

    # Fix EOF-relative DSIN fields and DSINl in-place
    fixed_between = fix_between_region(
        new_data[between_start_in_new:between_end_in_new],
        name_byte_delta,
        new_file_size,
        between_start_in_new
    )
    new_data[between_start_in_new:between_end_in_new] = fixed_between

    # === Fix inner LMX content length ===
    inner_lmx_abs = between_end_in_new
    struct.pack_into('<I', new_data, inner_lmx_abs + 8, len(inner_xml))

    # === Fix inner block size field (CRITICAL — at inner_lmx_abs - 8) ===
    # This uint32 must equal file_size - inner_lmx_abs - 16
    # Without this fix, any inner XML size change from template causes scan rejection
    block_size = len(new_data) - inner_lmx_abs - 16
    struct.pack_into('<I', new_data, inner_lmx_abs - 8, block_size)

    # === Recalculate file size after all modifications ===
    struct.pack_into('<I', new_data, 0, len(new_data))

    # === Write output ===
    with open(out_path, 'wb') as f:
        f.write(new_data)

    return True, f"{name} ({len(new_data)} bytes)", name


def verify_output(path):
    """Verify a converted preset has correct structure."""
    with open(path, 'rb') as f:
        data = f.read()

    errors = []
    file_size = len(data)

    # Check file size field
    if struct.unpack_from('<I', data, 0)[0] != file_size:
        errors.append(f"File size mismatch: header={struct.unpack_from('<I', data, 0)[0]}, actual={file_size}")

    # Check <?xml at 322
    if data[322:327] != b'<?xml':
        errors.append(f"<?xml not at offset 322, found at {data.find(b'<?xml')}")

    # Check LMX version
    if struct.unpack_from('<I', data, 314)[0] != 1:
        errors.append(f"LMX version={struct.unpack_from('<I', data, 314)[0]}, expected 1")

    # Check metadata length consistency
    v318 = struct.unpack_from('<I', data, 318)[0]
    v302 = struct.unpack_from('<I', data, 302)[0]
    v250 = struct.unpack_from('<I', data, 250)[0]
    v210 = struct.unpack_from('<I', data, 210)[0]

    if v302 != v318 + 12:
        errors.append(f"302({v302}) != 318({v318})+12={v318+12}")
    if v250 != v318 + 76:
        errors.append(f"250({v250}) != 318({v318})+76={v318+76}")
    if v210 != v318 + 124:
        errors.append(f"210({v210}) != 318({v318})+124={v318+124}")

    # Check EOF-relative DSIN fields in between region
    xml_end_tag = data.find(b'</guitarrig6-database-info>')
    if xml_end_tag > 0:
        between_start = xml_end_tag + len(b'</guitarrig6-database-info>') + 1
        inner_lmx = data.find(b' LMX', between_start)
        if inner_lmx > 0:
            # Check inner block size field at inner_lmx - 8
            block_field = struct.unpack_from('<I', data, inner_lmx - 8)[0]
            block_expected = file_size - inner_lmx - 16
            if block_field != block_expected:
                errors.append(f"Block size at {inner_lmx-8}: val={block_field}, expected={block_expected}")

            # Check inner LMX content length + tail = block size + 4
            inner_content_len = struct.unpack_from('<I', data, inner_lmx + 8)[0]
            tail_size = file_size - (inner_lmx + 12 + inner_content_len)
            if tail_size != 16:
                errors.append(f"Tail size={tail_size}, expected=16")

            # Scan for EOF-relative DSINe/t/m
            pos = between_start
            while pos < inner_lmx - 12:
                if data[pos:pos+4] == b'DSIN' and chr(data[pos+4]) in ('e', 't', 'm'):
                    val = struct.unpack_from('<I', data, pos+8)[0]
                    if val > 1000:
                        expected = file_size - pos - 8
                        if val != expected:
                            errors.append(f"DSIN{chr(data[pos+4])} at {pos}: val={val}, expected={expected}")
                pos += 1

    return errors


def main():
    parser = argparse.ArgumentParser(description='Convert GR4/GR5 presets to GR6 format')
    parser.add_argument('input', help='Input file or directory')
    parser.add_argument('-o', '--output', required=True, help='Output directory')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be converted')
    parser.add_argument('--verify', action='store_true', help='Verify output files after conversion')
    parser.add_argument('--prefix', default='', help='Prefix for output filenames (e.g. "GR4 - ")')
    parser.add_argument('--tags', action='store_true', help='Inject genre/character/FX tags from folder path and signal chain')
    parser.add_argument('--skip-dupes', metavar='DIR', help='Skip presets whose output name already exists in DIR')
    args = parser.parse_args()

    # Load template
    with open(TEMPLATE_PATH, 'rb') as f:
        template = f.read()

    # Collect input files
    input_files = []
    if os.path.isfile(args.input):
        input_files.append(args.input)
    elif os.path.isdir(args.input):
        for root, dirs, files in os.walk(args.input):
            for fn in files:
                if fn.lower().endswith(('.ngrr', '.ksd')):
                    input_files.append(os.path.join(root, fn))
    else:
        print(f'Error: {args.input} not found')
        sys.exit(1)

    os.makedirs(args.output, exist_ok=True)

    success = 0
    failed = 0
    skipped = 0
    collisions = 0
    for i, src in enumerate(input_files):
        # Write to temp path first, then rename to match metadata name
        # GR6 REQUIRES filename to match the <name> tag in metadata XML
        tmp_path = os.path.join(args.output, '__converting__.ngrr')

        ok, msg, meta_name = convert_old_to_gr6(src, tmp_path, template, dry_run=args.dry_run, name_prefix=args.prefix, tags=args.tags, src_path=src)
        status = 'OK' if ok else 'FAIL'

        if ok and not args.dry_run:
            # Build final filename from metadata name (must match <name> tag)
            # meta_name already includes any prefix (applied inside convert_old_to_gr6)
            safe_name = meta_name.replace('/', '-').replace('\\', '-').replace(':', '-').replace('"', "'").replace('?', '').replace('*', '').replace('<', '(').replace('>', ')')
            final_name = safe_name + '.ngrr'
            final_path = os.path.join(args.output, final_name)

            # Skip if duplicate exists in skip-dupes directory
            if args.skip_dupes:
                skip_path = os.path.join(args.skip_dupes, final_name)
                if os.path.exists(skip_path):
                    skipped += 1
                    os.remove(tmp_path)
                    continue

            # Handle filename collisions
            if os.path.exists(final_path):
                collisions += 1
                base = safe_name
                n = 1
                while os.path.exists(os.path.join(args.output, f'{base} ({n}).ngrr')):
                    n += 1
                final_path = os.path.join(args.output, f'{base} ({n}).ngrr')

            os.replace(tmp_path, final_path)

            if args.verify:
                errors = verify_output(final_path)
                if errors:
                    status = 'VERIFY_FAIL'
                    msg += ' | ' + '; '.join(errors)

        if (i + 1) % 100 == 0 or not ok or i < 5:
            print(f'  [{i+1}/{len(input_files)}] {status}: {msg}')

        if ok:
            success += 1
        else:
            failed += 1

    collision_note = f', {collisions} filename collisions' if collisions else ''
    skip_note = f', {skipped} skipped (dupes)' if skipped else ''
    print(f'\nDone: {success} converted, {failed} failed out of {len(input_files)} total{collision_note}{skip_note}')


if __name__ == '__main__':
    main()
