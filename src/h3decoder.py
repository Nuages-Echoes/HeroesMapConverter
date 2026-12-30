"""
H3M File Parser and Writer for Heroes of Might and Magic III

This module reads and writes .h3m files (which are gzip-compressed) and extracts/stores
information into a structured dictionary format based on the specification from
h3m_description.english.txt and the reference implementation from the VCMI project.

The H3M format uses LITTLE-ENDIAN for multi-byte integers.
Header layout differs between RoE, AB and SoD versions and is handled accordingly.
"""

import gzip
import struct
import zlib
from collections import OrderedDict
from io import BytesIO


def read_string(buffer, length):
    """Read a string of specified length from buffer."""
    if length <= 0:
        return ""
    raw = buffer.read(length)
    if len(raw) < length:
        raw = raw.ljust(length, b'\x00')
    cleaned = raw.rstrip(b'\x00')
    try:
        return cleaned.decode('cp1252')
    except:
        return cleaned.decode('latin-1', errors='replace')


def safe_read(buffer, size, default=b'\x00'):
    """Safely read bytes from buffer, return default if EOF."""
    data = buffer.read(size)
    if len(data) < size:
        data = data.ljust(size, default[:size])
    return data


def _find_h3m_events_offset(raw, has_human_affected):
    """
    Locate the global timed events table inside the raw object section.

    The table is the last section of the file, after the object instances
    and their metadata, but the object walker does not necessarily stop
    exactly at its first byte. Scan for an offset from which a well-formed
    events table decodes cleanly up to the end of the buffer (count in
    1..256, zero padding bytes, only zero bytes left afterwards). When
    several offsets qualify, the latest one wins: the events table is at
    the very end of the file. Returns None when no table is present.
    """
    n = len(raw)
    if n < 4:
        return None
    best = None
    zero16 = bytes(16)
    for start in range(0, n - 3):
        count = struct.unpack_from('<I', raw, start)[0]
        if not 1 <= count <= 256:
            continue
        pos = start + 4
        ok = True
        for _ in range(count):
            if pos + 4 > n:
                ok = False
                break
            name_len = struct.unpack_from('<i', raw, pos)[0]
            pos += 4
            if name_len < 0 or name_len > 4096 or pos + name_len > n:
                ok = False
                break
            pos += name_len
            if pos + 4 > n:
                ok = False
                break
            msg_len = struct.unpack_from('<i', raw, pos)[0]
            pos += 4
            if msg_len < 0 or msg_len > 1000000 or pos + msg_len > n:
                ok = False
                break
            pos += msg_len
            pos += 28  # resources (7 x i32)
            pos += 1   # players mask
            if has_human_affected:
                pos += 1  # applies to human
            pos += 1   # applies to computer
            pos += 4   # first occurrence (u16) + repeat period (u16)
            if pos + 16 > n:
                ok = False
                break
            if raw[pos:pos + 16] != zero16:
                ok = False
                break
            pos += 16
        if ok and not any(raw[pos:]):
            best = start
    return best


def parse_h3m_events(raw, has_human_affected=True):
    """
    Parse the global timed events table of an h3m map (the bytes at the
    very end of the file, after the object instances and their metadata).
    Layout per event: u32 name length + name, u32 message length + message,
    7 x i32 resource amounts (wood, mercury, ore, sulfur, crystal, gems,
    gold; negative = taken away), u8 players bitmask (bit 0 = first player
    color), u8 applies-to-human (SoD and later only), u8
    applies-to-computer, u16 first occurrence (0-based: 0 = calendar day
    1), u16 repeat period in days (0 = one-time), 16 reserved zero bytes.
    """
    result = OrderedDict([
        ('Number of Events', 0),
        ('Events', []),
        ('Human Flag Present', bool(has_human_affected)),
        ('Raw Data', raw.hex() if raw else ''),
    ])
    if len(raw) < 4:
        return result
    buffer = BytesIO(raw)
    count = struct.unpack('<I', safe_read(buffer, 4))[0]
    events = []
    for _ in range(min(count, 256)):
        name_len_data = safe_read(buffer, 4)
        if len(name_len_data) < 4:
            break
        name_len = struct.unpack('<i', name_len_data)[0]
        name = read_string(buffer, name_len) if name_len > 0 else ''
        msg_len_data = safe_read(buffer, 4)
        if len(msg_len_data) < 4:
            break
        msg_len = struct.unpack('<i', msg_len_data)[0]
        message = read_string(buffer, msg_len) if msg_len > 0 else ''
        res_data = safe_read(buffer, 28)
        if len(res_data) < 28:
            break
        resources = struct.unpack('<7i', res_data)
        event = OrderedDict([
            ('Name', name),
            ('Message', message),
            ('Resources', OrderedDict([
                ('wood', resources[0]), ('mercury', resources[1]),
                ('ore', resources[2]), ('sulfur', resources[3]),
                ('crystal', resources[4]), ('gems', resources[5]),
                ('gold', resources[6]),
            ])),
            ('Players Mask', safe_read(buffer, 1)[0]),
        ])
        if has_human_affected:
            event['Applies to Human'] = bool(safe_read(buffer, 1)[0])
        event['Applies to Computer'] = bool(safe_read(buffer, 1)[0])
        first_data = safe_read(buffer, 2)
        event['First Occurrence Day'] = struct.unpack('<H', first_data)[0] if len(first_data) == 2 else 0
        repeat_data = safe_read(buffer, 2)
        event['Repeat Period In Days'] = struct.unpack('<H', repeat_data)[0] if len(repeat_data) == 2 else 0
        safe_read(buffer, 16)
        events.append(event)
    result['Number of Events'] = count
    result['Events'] = events
    return result


def write_h3m_events(buffer, events_section):
    """Write the timed events section (raw passthrough when available).

    Always writes at least the u32 event count — the game reads this
    after the object instances and crashes on buffer underrun when it
    is missing (0-event maps)."""
    raw = events_section.get('Raw Data', '')
    if raw:
        buffer.write(bytes.fromhex(raw))
        return
    events = events_section.get('Events', [])
    has_human = events_section.get('Human Flag Present', True)
    buffer.write(struct.pack('<I', events_section.get('Number of Events', len(events))))
    if not events:
        return
    for event in events:
        name_bytes = event.get('Name', '').encode('cp1252', errors='replace')
        msg_bytes = event.get('Message', '').encode('cp1252', errors='replace')
        buffer.write(struct.pack('<i', len(name_bytes)))
        buffer.write(name_bytes)
        buffer.write(struct.pack('<i', len(msg_bytes)))
        buffer.write(msg_bytes)
        resources = event.get('Resources', {})
        buffer.write(struct.pack('<7i', *[int(resources.get(k, 0)) for k in
                                          ('wood', 'mercury', 'ore', 'sulfur',
                                           'crystal', 'gems', 'gold')]))
        buffer.write(struct.pack('<B', event.get('Players Mask', 0)))
        if has_human:
            buffer.write(struct.pack('<B', 1 if event.get('Applies to Human') else 0))
        buffer.write(struct.pack('<B', 1 if event.get('Applies to Computer') else 0))
        buffer.write(struct.pack('<H', int(event.get('First Occurrence Day', 0)) & 0xFFFF))
        buffer.write(struct.pack('<H', int(event.get('Repeat Period In Days', 0)) & 0xFFFF))
        buffer.write(b'\x00' * 16)


def parse_h3m(file_path):
    """
    Parse a Heroes of Might and Magic III map file (.h3m).

    Supports the RoE, AB and SoD header variants.

    Args:
        file_path: Path to the .h3m file

    Returns:
        OrderedDict: A structured dictionary containing map information.
    """
    data = OrderedDict()

    DIFFICULTY_MAP = {0: 'Easy', 1: 'Normal', 2: 'Hard', 3: 'Expert', 4: 'Impossible'}
    BEHAVIOR_MAP = {0: 'Random', 1: 'Warrior', 2: 'Builder', 3: 'Explorer'}

    TERRAIN_MAP = {
        0x00: "Dirt", 0x01: "Sand", 0x02: "Grass", 0x03: "Snow",
        0x04: "Swamp", 0x05: "Rough", 0x06: "Subterranean", 0x07: "Lava",
        0x08: "Water", 0x09: "Rock"
    }

    RIVER_MAP = {0x00: "None", 0x01: "Clear", 0x02: "Icy", 0x03: "Muddy", 0x04: "Lava"}
    ROAD_MAP = {0x00: "None", 0x01: "Dirt", 0x02: "Gravel", 0x03: "Cobblestone"}

    PLAYER_COLORS = ['Red', 'Blue', 'Tan', 'Green', 'Orange', 'Purple', 'Teal', 'Pink']
    TOWN_TYPES = ['Castle', 'Rampart', 'Tower', 'Inferno', 'Necropolis',
                  'Dungeon', 'Stronghold', 'Fortress', 'Conflux']

    MAX_RUMORS = 100
    MAX_OBJECTS = 10000
    MAX_HEROES_PER_PLAYER = 768

    with gzip.open(file_path, 'rb') as f:
        all_data = f.read()

    buffer = BytesIO(all_data)

    # === Format version ===
    format_id = safe_read(buffer, 4)
    version = struct.unpack('<I', format_id)[0]
    if version == 0x0E:
        level_ab = False
        level_sod = False
        version_name = 'RoE (Restoration of Erathia)'
        factions_bytes = 1
        heroes_bytes = 16
        artifacts_bytes = 0
        spells_bytes = 0
        skills_bytes = 0
        artifact_id_bytes = 1
        creature_id_bytes = 1
        artifact_slots = 18
    elif version == 0x15:
        level_ab = True
        level_sod = False
        version_name = 'AB (Armageddon Blade)'
        factions_bytes = 2
        heroes_bytes = 20
        artifacts_bytes = 17
        spells_bytes = 0
        skills_bytes = 0
        artifact_id_bytes = 2
        creature_id_bytes = 2
        artifact_slots = 18
    elif version == 0x1C:
        level_ab = True
        level_sod = True
        version_name = 'SoD (Shadow of Death)'
        factions_bytes = 2
        heroes_bytes = 20
        artifacts_bytes = 18
        spells_bytes = 9
        skills_bytes = 4
        artifact_id_bytes = 2
        creature_id_bytes = 2
        artifact_slots = 19
    else:
        raise ValueError("Unsupported map format identifier: " + format_id.hex().upper())

    towns_in_format = 8 if not level_ab else 9

    # === Basic Map Parameters ===
    section_basic = OrderedDict()
    section_basic['Format Identifier'] = format_id.hex().upper()
    section_basic['Version'] = version_name

    section_basic['Has Hero'] = bool(struct.unpack('<B', safe_read(buffer, 1))[0])
    map_size = struct.unpack('<i', safe_read(buffer, 4))[0]
    section_basic['Map Size'] = map_size
    map_level = struct.unpack('<B', safe_read(buffer, 1))[0]
    section_basic['Map Level'] = 'Two-level' if map_level else 'Single-level'
    section_basic['Has Underground'] = bool(map_level)

    name_length = struct.unpack('<i', safe_read(buffer, 4))[0]
    section_basic['Map Name'] = read_string(buffer, name_length)

    desc_length = struct.unpack('<i', safe_read(buffer, 4))[0]
    section_basic['Map Description'] = read_string(buffer, desc_length)

    difficulty = struct.unpack('<B', safe_read(buffer, 1))[0]
    section_basic['Difficulty'] = DIFFICULTY_MAP.get(difficulty, 'Unknown')

    if level_ab:
        section_basic['Heroes Mastery Level Cap'] = struct.unpack('<B', safe_read(buffer, 1))[0]

    data['Basic Parameters'] = section_basic

    # === Players' Attributes (includes each player's main hero) ===
    section_players = OrderedDict()
    players_list = []
    section_heroes = OrderedDict()
    player_heroes_list = []

    for color in PLAYER_COLORS:
        player = OrderedDict()
        player['Color'] = color
        hero_info = OrderedDict()
        hero_info['Color'] = color
        player['Human Playable'] = bool(struct.unpack('<B', safe_read(buffer, 1))[0])
        player['AI Playable'] = bool(struct.unpack('<B', safe_read(buffer, 1))[0])
        behavior = struct.unpack('<B', safe_read(buffer, 1))[0]
        player['Behavior'] = BEHAVIOR_MAP.get(behavior, 'Unknown')

        if level_sod:
            safe_read(buffer, 1)  # whether factions are selectable

        if level_ab and not level_sod:
            # AB has town_types (1 byte) + town_conflux (1 byte).
            town_types_byte = safe_read(buffer, 1)[0]
            safe_read(buffer, 1)  # town_conflux
            owned_towns_bits = town_types_byte
        else:
            owned_towns_bits = struct.unpack('<H', safe_read(buffer, factions_bytes).ljust(2, b'\x00'))[0] if factions_bytes == 2 else safe_read(buffer, 1)[0] if factions_bytes == 1 else 0
        player['Has Defined Towns'] = owned_towns_bits != 0
        player['Owned Towns'] = OrderedDict()
        for i in range(towns_in_format):
            player['Owned Towns'][TOWN_TYPES[i]] = bool(owned_towns_bits & (1 << i))

        player['Owns Random Town'] = bool(struct.unpack('<B', safe_read(buffer, 1))[0])

        player['Main Town'] = bool(struct.unpack('<B', safe_read(buffer, 1))[0])
        if player['Main Town']:
            if level_ab:
                player['Generate Hero At Main Town'] = bool(struct.unpack('<B', safe_read(buffer, 1))[0])
                safe_read(buffer, 1)  # unused starting town type
            player['Castle X'] = struct.unpack('<B', safe_read(buffer, 1))[0]
            player['Castle Y'] = struct.unpack('<B', safe_read(buffer, 1))[0]
            player['Castle Z'] = struct.unpack('<B', safe_read(buffer, 1))[0]
        else:
            player['Castle X'] = None
            player['Castle Y'] = None
            player['Castle Z'] = None

        hero_info['Has Random Hero'] = bool(struct.unpack('<B', safe_read(buffer, 1))[0])
        hero_type = struct.unpack('<B', safe_read(buffer, 1))[0]
        hero_info['Hero Type'] = hero_type if hero_type != 0xFF else None

        if hero_type != 0xFF:
            # The face and name are only stored when a custom hero is
            # set (VCMI: mainCustomHeroId != NONE), on every format.
            hero_info['Hero Face'] = struct.unpack('<B', safe_read(buffer, 1))[0]
            name_len = struct.unpack('<I', safe_read(buffer, 4))[0]
            hero_info['Hero Name'] = read_string(buffer, name_len)
            if not level_ab:
                safe_read(buffer, 1)  # unknown byte (RoE only)

        if level_ab:
            safe_read(buffer, 1)  # number of hero placeholders (unused)
            num_heroes = struct.unpack('<I', safe_read(buffer, 4))[0]
            hero_info['Number of Heroes'] = num_heroes
            num_heroes = min(num_heroes, MAX_HEROES_PER_PLAYER)
            for _ in range(num_heroes):
                safe_read(buffer, 1)  # hero identifier
                name_len = struct.unpack('<I', safe_read(buffer, 4))[0]
                read_string(buffer, name_len)

        players_list.append(player)
        player_heroes_list.append(hero_info)

    section_players['Players'] = players_list
    data['Players Attributes'] = section_players
    section_heroes['Player Heroes'] = player_heroes_list
    data['Player Heroes'] = section_heroes

    # === Special Victory Condition ===
    vic_type = struct.unpack('<b', safe_read(buffer, 1, b'\xff'))[0]
    if vic_type == -1:
        data['Victory Condition'] = OrderedDict([('Type', 'None')])
    else:
        safe_read(buffer, 2)  # allow normal victory + applies to AI
        detail_size = {
            0: artifact_id_bytes, 1: creature_id_bytes + 4, 2: 5,
            3: 5, 4: 3, 5: 3, 6: 3, 7: 3, 8: 0, 9: 0, 10: 4
        }.get(vic_type, 6)
        detail = safe_read(buffer, detail_size)
        vic_entry = OrderedDict([('Type', hex(vic_type))])
        if detail:
            vic_entry['Detail'] = detail.hex()
        data['Victory Condition'] = vic_entry

    # === Special Loss Condition ===
    loss_type = struct.unpack('<b', safe_read(buffer, 1, b'\xff'))[0]
    if loss_type == -1:
        data['Loss Condition'] = OrderedDict([('Type', 'None')])
    else:
        detail_size = {0: 3, 1: 3, 2: 2}.get(loss_type, 3)
        detail = safe_read(buffer, detail_size)
        loss_entry = OrderedDict([('Type', hex(loss_type))])
        if detail:
            loss_entry['Detail'] = detail.hex()
        data['Loss Condition'] = loss_entry

    # === Teams ===
    num_teams = struct.unpack('<B', safe_read(buffer, 1))[0]
    teams = OrderedDict([('Number of Teams', num_teams)])
    if num_teams > 0:
        assignments = OrderedDict()
        for color in PLAYER_COLORS:
            assignments[color] = struct.unpack('<B', safe_read(buffer, 1))[0]
        teams['Team Assignments'] = assignments
    data['Teams'] = teams

    # === Available Heroes ===
    avail_bytes = safe_read(buffer, heroes_bytes)
    data['Available Heroes'] = OrderedDict([('Bitfield', avail_bytes.hex())])
    if level_ab:
        placeholders_qty = struct.unpack('<I', safe_read(buffer, 4))[0]
        for _ in range(min(placeholders_qty, 156)):
            safe_read(buffer, 1)  # reserved campaign hero identifier

    # === Disposed Heroes (SoD only) ===
    if level_sod:
        disposed = struct.unpack('<B', safe_read(buffer, 1))[0]
        for _ in range(disposed):
            safe_read(buffer, 2)  # hero identifier + portrait
            name_len = struct.unpack('<I', safe_read(buffer, 4))[0]
            read_string(buffer, name_len)
            safe_read(buffer, 1)  # players bitfield

    # === Reserved Bytes ===
    reserved = safe_read(buffer, 31)
    data['Reserved Bytes'] = reserved.hex()

    # === Random Artifacts (AB and later) ===
    if level_ab:
        artifacts_bytes_data = safe_read(buffer, artifacts_bytes)
        data['Random Artifacts'] = OrderedDict([('Bitfield', artifacts_bytes_data.hex())])

    # === Allowed Spells and Abilities (SoD only) ===
    if level_sod:
        spells_mask = safe_read(buffer, spells_bytes)
        skills_mask = safe_read(buffer, skills_bytes)
        data['Allowed Spells'] = OrderedDict([('Bitfield', spells_mask.hex())])
        data['Allowed Abilities'] = OrderedDict([('Bitfield', skills_mask.hex())])

    # === Rumors ===
    num_rumors = struct.unpack('<I', safe_read(buffer, 4))[0]
    num_rumors = min(num_rumors, MAX_RUMORS)
    rumors_list = []
    for _ in range(num_rumors):
        name_len = struct.unpack('<I', safe_read(buffer, 4))[0]
        name = read_string(buffer, name_len)
        text_len = struct.unpack('<I', safe_read(buffer, 4))[0]
        text = read_string(buffer, text_len)
        rumors_list.append(OrderedDict([('Name', name), ('Text', text)]))
    data['Rumors'] = OrderedDict([('Number of Rumors', num_rumors), ('Rumors', rumors_list)])

    # === Predefined Heroes (SoD only) ===
    if level_sod:
        from correspondence import H3M_HERO_NAMES
        hero_settings = []
        for hero_id in range(156):
            has_settings = struct.unpack('<B', safe_read(buffer, 1))[0]
            if not has_settings:
                continue
            settings = OrderedDict()
            settings['Hero Id'] = hero_id
            settings['Hero Name'] = (H3M_HERO_NAMES[hero_id]
                                     if hero_id < len(H3M_HERO_NAMES) else 'Unknown')
            has_exp = struct.unpack('<B', safe_read(buffer, 1))[0]
            if has_exp:
                settings['Experience'] = struct.unpack('<I', safe_read(buffer, 4))[0]
            has_sec_skills = struct.unpack('<B', safe_read(buffer, 1))[0]
            if has_sec_skills:
                skill_count = struct.unpack('<I', safe_read(buffer, 4))[0]
                skills = []
                for _skill in range(min(skill_count, 8)):
                    skill_id = struct.unpack('<B', safe_read(buffer, 1))[0]
                    skill_level = struct.unpack('<B', safe_read(buffer, 1))[0]
                    skills.append(OrderedDict([('Id', skill_id), ('Level', skill_level)]))
                settings['Secondary Skills'] = skills
                # any malformed extra skill bytes are skipped to stay aligned
                remaining = skill_count - min(skill_count, 8)
                if remaining > 0:
                    safe_read(buffer, remaining * 2)
            has_art_set = struct.unpack('<B', safe_read(buffer, 1))[0]
            if has_art_set:
                settings['Artifacts'] = [
                    struct.unpack('<H' if artifact_id_bytes == 2 else '<B',
                                  safe_read(buffer, artifact_id_bytes))[0]
                    for _slot in range(artifact_slots)
                ]
                bag_count = struct.unpack('<H', safe_read(buffer, 2))[0]
                settings['Artifact Bag'] = [
                    struct.unpack('<H' if artifact_id_bytes == 2 else '<B',
                                  safe_read(buffer, artifact_id_bytes))[0]
                    for _art in range(min(bag_count, 64))
                ]
                remaining = bag_count - min(bag_count, 64)
                if remaining > 0:
                    safe_read(buffer, remaining * artifact_id_bytes)
            has_custom_bio = struct.unpack('<B', safe_read(buffer, 1))[0]
            if has_custom_bio:
                bio_len = struct.unpack('<I', safe_read(buffer, 4))[0]
                settings['Bio'] = read_string(buffer, bio_len)
            safe_read(buffer, 1)  # gender
            has_custom_spells = struct.unpack('<B', safe_read(buffer, 1))[0]
            if has_custom_spells:
                settings['Spells'] = safe_read(buffer, spells_bytes).hex()
            has_custom_prim_skills = struct.unpack('<B', safe_read(buffer, 1))[0]
            if has_custom_prim_skills:
                settings['Primary Skills'] = list(struct.unpack('<4B', safe_read(buffer, 4)))
            hero_settings.append(settings)
        data['Hero Settings'] = OrderedDict([
            ('Number of Heroes', len(hero_settings)),
            ('Heroes', hero_settings),
        ])

    # === Surface Map ===
    section_surface = OrderedDict()
    surface_size = map_size * map_size * 7
    surface_raw = safe_read(buffer, surface_size)

    section_surface['Size'] = surface_size
    section_surface['Raw Data Length'] = len(surface_raw)

    grid = []
    cells_to_parse = min(map_size * map_size, len(surface_raw) // 7)
    for i in range(cells_to_parse):
        offset = i * 7
        cell = OrderedDict()
        cell['X'] = i % map_size
        cell['Y'] = i // map_size
        cell['Z'] = 0
        cell['Terrain Type'] = TERRAIN_MAP.get(surface_raw[offset], 'Unknown (0x' + format(surface_raw[offset], '02X') + ')')
        cell['Terrain Picture'] = surface_raw[offset + 1]
        cell['River Type'] = RIVER_MAP.get(surface_raw[offset + 2], 'Unknown (0x' + format(surface_raw[offset + 2], '02X') + ')')
        cell['River Properties'] = surface_raw[offset + 3]
        cell['Road Type'] = ROAD_MAP.get(surface_raw[offset + 4], 'Unknown (0x' + format(surface_raw[offset + 4], '02X') + ')')
        cell['Road Properties'] = surface_raw[offset + 5]
        cell['Mirroring'] = '0x' + format(surface_raw[offset + 6], '02X')
        grid.append(cell)

    section_surface['Grid'] = grid
    data['Surface Map'] = section_surface

    # === Underground Map ===
    if section_basic['Has Underground']:
        section_underground = OrderedDict()
        underground_size = map_size * map_size * 7
        underground_raw = safe_read(buffer, underground_size)

        section_underground['Size'] = underground_size
        section_underground['Raw Data Length'] = len(underground_raw)

        grid = []
        cells_to_parse = min(map_size * map_size, len(underground_raw) // 7)
        for i in range(cells_to_parse):
            offset = i * 7
            cell = OrderedDict()
            cell['X'] = i % map_size
            cell['Y'] = i // map_size
            cell['Z'] = 1
            cell['Terrain Type'] = TERRAIN_MAP.get(underground_raw[offset], 'Unknown (0x' + format(underground_raw[offset], '02X') + ')')
            cell['Terrain Picture'] = underground_raw[offset + 1]
            cell['River Type'] = RIVER_MAP.get(underground_raw[offset + 2], 'Unknown (0x' + format(underground_raw[offset + 2], '02X') + ')')
            cell['River Properties'] = underground_raw[offset + 3]
            cell['Road Type'] = ROAD_MAP.get(underground_raw[offset + 4], 'Unknown (0x' + format(underground_raw[offset + 4], '02X') + ')')
            cell['Road Properties'] = underground_raw[offset + 5]
            cell['Mirroring'] = '0x' + format(underground_raw[offset + 6], '02X')
            grid.append(cell)

        section_underground['Grid'] = grid
        data['Underground Map'] = section_underground

    # === Objects ===
    num_objects_data = safe_read(buffer, 4)
    if len(num_objects_data) == 4:
        num_objects = struct.unpack('<I', num_objects_data)[0]
        full_raw = num_objects_data + safe_read(buffer, buffer.getbuffer().nbytes - buffer.tell())
        tiles = parse_h3m_objects(full_raw, level_ab, level_sod,
                                  artifact_id_bytes,
                                  creature_id_bytes, artifact_slots)
        # The global timed events table is the last section of the file;
        # locate it precisely (the object walk does not necessarily stop
        # exactly at its first byte).
        events_offset = _find_h3m_events_offset(full_raw, level_sod)
        if events_offset is not None:
            objects_raw = full_raw[:events_offset]
            data['Events'] = parse_h3m_events(full_raw[events_offset:], level_sod)
        else:
            objects_raw = full_raw
        data['Objects'] = OrderedDict([
            ('Number of Objects', num_objects),
            ('Raw Data', objects_raw.hex()),
            ('Tiles', tiles)
        ])
    else:
        data['Objects'] = OrderedDict([('Note', 'End of file')])

    return data


def print_map_summary(map_data):
    """Print a summary of the map data."""
    basic = map_data.get('Basic Parameters', {})

    print("=" * 60)
    print("H3M MAP SUMMARY")
    print("=" * 60)
    print("Version: " + str(basic.get('Version', 'Unknown')))
    print("Map Name: " + str(basic.get('Map Name', 'Unknown')))
    print("Map Size: " + str(basic.get('Map Size', 'Unknown')) + "x" + str(basic.get('Map Size', 'Unknown')))
    print("Map Level: " + str(basic.get('Map Level', 'Unknown')))
    print("Difficulty: " + str(basic.get('Difficulty', 'Unknown')))
    print()

    players = map_data.get('Players Attributes', {}).get('Players', [])
    print("Players: " + str(len(players)))
    for p in players:
        print("  " + str(p.get('Color')) + ": Human=" + str(p.get('Human Playable')) + ", AI=" + str(p.get('AI Playable')))
    print()

    surface = map_data.get('Surface Map', {})
    print("Terrain cells (surface): " + str(len(surface.get('Grid', []))))
    if 'Underground Map' in map_data:
        print("Terrain cells (underground): " + str(len(map_data['Underground Map'].get('Grid', []))))


def write_h3m(map_data, output_path):
    """
    Write map data to a Heroes of Might and Magic III map file (.h3m).

    Mirrors the layout expected by parse_h3m for the map's format version.

    Args:
        map_data: OrderedDict containing map information (from parse_h3m)
        output_path: Path to save the .h3m file

    Returns:
        None
    """
    VERSION_INVERSE = {
        'RoE (Restoration of Erathia)': b'\x0E\x00\x00\x00',
        'AB (Armageddon Blade)': b'\x15\x00\x00\x00',
        'SoD (Shadow of Death)': b'\x1C\x00\x00\x00'
    }

    DIFFICULTY_INVERSE = {'Easy': 0, 'Normal': 1, 'Hard': 2, 'Expert': 3, 'Impossible': 4}
    BEHAVIOR_INVERSE = {'Random': 0, 'Warrior': 1, 'Builder': 2, 'Explorer': 3}

    TERRAIN_INVERSE = {
        'Dirt': 0x00, 'Sand': 0x01, 'Grass': 0x02, 'Snow': 0x03,
        'Swamp': 0x04, 'Rough': 0x05, 'Subterranean': 0x06, 'Lava': 0x07,
        'Water': 0x08, 'Rock': 0x09
    }

    RIVER_INVERSE = {'None': 0x00, 'Clear': 0x01, 'Icy': 0x02, 'Muddy': 0x03, 'Lava': 0x04}
    ROAD_INVERSE = {'None': 0x00, 'Dirt': 0x01, 'Gravel': 0x02, 'Cobblestone': 0x03}

    PLAYER_COLORS = ['Red', 'Blue', 'Tan', 'Green', 'Orange', 'Purple', 'Teal', 'Pink']
    TOWN_TYPES = ['Castle', 'Rampart', 'Tower', 'Inferno', 'Necropolis',
                  'Dungeon', 'Stronghold', 'Fortress', 'Conflux']

    buffer = BytesIO()

    basic = map_data.get('Basic Parameters', {})
    players_attr = map_data.get('Players Attributes', {}).get('Players', [])
    player_heroes = map_data.get('Player Heroes', {}).get('Player Heroes', [])
    heroes_by_color = {ph.get('Color'): ph for ph in player_heroes}

    version_str = basic.get('Version', 'RoE (Restoration of Erathia)')
    format_id = VERSION_INVERSE.get(version_str, b'\x0E\x00\x00\x00')
    version = struct.unpack('<I', format_id)[0]
    level_ab = version >= 0x15
    level_sod = version >= 0x1C
    factions_bytes = 1 if version == 0x0E else 2
    heroes_bytes = 16 if version == 0x0E else 20
    artifacts_bytes = {0x0E: 0, 0x15: 17, 0x1C: 18}.get(version, 18)
    spells_bytes = 9 if level_sod else 0
    skills_bytes = 4 if level_sod else 0
    artifact_id_bytes = 1 if not level_ab else 2
    artifact_slots = 19 if level_sod else 18
    towns_in_format = 8 if not level_ab else 9

    # === Basic Map Parameters ===
    buffer.write(format_id)
    buffer.write(struct.pack('<B', 1 if basic.get('Has Hero', False) else 0))
    buffer.write(struct.pack('<i', basic.get('Map Size', 72)))
    has_underground = basic.get('Has Underground', False)
    buffer.write(struct.pack('<B', 1 if has_underground else 0))

    map_name = basic.get('Map Name', '')
    name_bytes = map_name.encode('cp1252', errors='replace')
    buffer.write(struct.pack('<i', len(name_bytes)))
    buffer.write(name_bytes)

    map_desc = basic.get('Map Description', '')
    desc_bytes = map_desc.encode('cp1252', errors='replace')
    buffer.write(struct.pack('<i', len(desc_bytes)))
    buffer.write(desc_bytes)

    buffer.write(struct.pack('<B', DIFFICULTY_INVERSE.get(basic.get('Difficulty', 'Normal'), 1)))

    if level_ab:
        buffer.write(struct.pack('<B', basic.get('Heroes Mastery Level Cap', 0)))

    # === Players' Attributes ===
    for player in players_attr:
        buffer.write(struct.pack('<B', 1 if player.get('Human Playable', False) else 0))
        buffer.write(struct.pack('<B', 1 if player.get('AI Playable', False) else 0))
        buffer.write(struct.pack('<B', BEHAVIOR_INVERSE.get(player.get('Behavior', 'Random'), 0)))

        if level_sod:
            buffer.write(struct.pack('<B', 1 if player.get('Has Defined Towns', False) else 0))

        owned_towns = player.get('Owned Towns', {})
        towns_bits = 0
        for i in range(towns_in_format):
            if owned_towns.get(TOWN_TYPES[i], False):
                towns_bits |= (1 << i)
        buffer.write(towns_bits.to_bytes(factions_bytes, 'little'))

        buffer.write(struct.pack('<B', 1 if player.get('Owns Random Town', False) else 0))

        main_town = player.get('Main Town', False)
        buffer.write(struct.pack('<B', 1 if main_town else 0))
        if main_town:
            if level_ab:
                buffer.write(struct.pack('<B', 1 if player.get('Generate Hero At Main Town', True) else 0))
                buffer.write(struct.pack('<B', 0))
            buffer.write(struct.pack('<B', player.get('Castle X', 0) or 0))
            buffer.write(struct.pack('<B', player.get('Castle Y', 0) or 0))
            buffer.write(struct.pack('<B', player.get('Castle Z', 0) or 0))

        ph = heroes_by_color.get(player.get('Color'), {})
        buffer.write(struct.pack('<B', 1 if ph.get('Has Random Hero', False) else 0))

        hero_type = ph.get('Hero Type', None)
        hero_type_byte = 0xFF if hero_type is None else hero_type
        buffer.write(struct.pack('<B', hero_type_byte))

        if hero_type is not None:
            # The face and name are only stored when a custom hero is
            # set (VCMI: mainCustomHeroId != NONE), on every format;
            # RoE adds one unknown byte after the name.
            buffer.write(struct.pack('<B', ph.get('Hero Face', 0xFF)))
            hero_name = ph.get('Hero Name', '') or ''
            hero_name_bytes = hero_name.encode('cp1252', errors='replace')
            buffer.write(struct.pack('<I', len(hero_name_bytes)))
            buffer.write(hero_name_bytes)
            if not level_ab:
                buffer.write(struct.pack('<B', 0))

        if level_ab:
            # The AB/SoD "additional info" (placeholder count + hero
            # name list) is stored for every player.
            buffer.write(struct.pack('<B', 0))
            buffer.write(struct.pack('<I', ph.get('Number of Heroes', 0) or 0))

    # === Special Victory Condition ===
    vic = map_data.get('Victory Condition', {})
    vic_type = vic.get('Type', 'None')
    if vic_type == 'None':
        buffer.write(struct.pack('<B', 0xFF))
    else:
        if isinstance(vic_type, str) and vic_type.startswith('0x'):
            vic_byte = int(vic_type, 16)
        else:
            vic_byte = 0
        buffer.write(struct.pack('<B', vic_byte))
        buffer.write(struct.pack('<B', 1 if vic.get('Allow Normal Victory', True) else 0))
        buffer.write(struct.pack('<B', 1 if vic.get('Applies To AI', True) else 0))
        artifact_id_bytes = 1 if not level_ab else 2
        creature_id_bytes = 1 if not level_ab else 2
        detail_size = {
            0: artifact_id_bytes, 1: creature_id_bytes + 4, 2: 5,
            3: 5, 4: 3, 5: 3, 6: 3, 7: 3, 8: 0, 9: 0, 10: 4
        }.get(vic_byte, 6)
        detail = vic.get('Detail')
        if isinstance(detail, str) and detail:
            buffer.write(bytes.fromhex(detail).ljust(detail_size, b'\x00')[:detail_size])
        else:
            buffer.write(b'\x00' * detail_size)

    # === Special Loss Condition ===
    loss = map_data.get('Loss Condition', {})
    loss_type = loss.get('Type', 'None')
    if loss_type == 'None':
        buffer.write(struct.pack('<B', 0xFF))
    else:
        if isinstance(loss_type, str) and loss_type.startswith('0x'):
            loss_byte = int(loss_type, 16)
        else:
            loss_byte = 0
        buffer.write(struct.pack('<B', loss_byte))
        detail_size = {0: 3, 1: 3, 2: 2}.get(loss_byte, 3)
        detail = loss.get('Detail')
        if isinstance(detail, str) and detail:
            buffer.write(bytes.fromhex(detail).ljust(detail_size, b'\x00')[:detail_size])
        else:
            buffer.write(b'\x00' * detail_size)

    # === Teams ===
    teams = map_data.get('Teams', {})
    num_teams = teams.get('Number of Teams', 0)
    buffer.write(struct.pack('<B', num_teams))

    if num_teams > 0:
        assignments = teams.get('Team Assignments', {})
        for color in PLAYER_COLORS:
            buffer.write(struct.pack('<B', assignments.get(color, 0)))

    # === Available Heroes ===
    avail_heroes = map_data.get('Available Heroes', {})
    bitfield = avail_heroes.get('Bitfield', '')
    if bitfield:
        buffer.write(bytes.fromhex(bitfield).ljust(heroes_bytes, b'\x00')[:heroes_bytes])
    else:
        buffer.write(b'\x00' * heroes_bytes)

    if level_ab:
        buffer.write(struct.pack('<I', 0))

    # === Disposed Heroes (SoD only) ===
    if level_sod:
        buffer.write(struct.pack('<B', 0))

    # === Reserved Bytes ===
    reserved = map_data.get('Reserved Bytes', '')
    if reserved:
        buffer.write(bytes.fromhex(reserved).ljust(31, b'\x00')[:31])
    else:
        buffer.write(b'\x00' * 31)

    # === Random Artifacts (AB and later) ===
    if level_ab:
        rand_artifacts = map_data.get('Random Artifacts', {})
        bitfield = rand_artifacts.get('Bitfield', '')
        if bitfield:
            buffer.write(bytes.fromhex(bitfield).ljust(artifacts_bytes, b'\x00')[:artifacts_bytes])
        else:
            buffer.write(b'\x00' * artifacts_bytes)

    # === Allowed Spells and Abilities (SoD only) ===
    if level_sod:
        spells = map_data.get('Allowed Spells', {}).get('Bitfield', '')
        if spells:
            buffer.write(bytes.fromhex(spells).ljust(spells_bytes, b'\x00')[:spells_bytes])
        else:
            buffer.write(b'\x00' * spells_bytes)
        skills = map_data.get('Allowed Abilities', {}).get('Bitfield', '')
        if skills:
            buffer.write(bytes.fromhex(skills).ljust(skills_bytes, b'\x00')[:skills_bytes])
        else:
            buffer.write(b'\x00' * skills_bytes)

    # === Rumors ===
    rumors = map_data.get('Rumors', {})
    rumors_list = rumors.get('Rumors', [])
    buffer.write(struct.pack('<I', len(rumors_list)))

    for rumor in rumors_list:
        name = rumor.get('Name', '')
        name_bytes = name.encode('cp1252', errors='replace')
        buffer.write(struct.pack('<I', len(name_bytes)))
        buffer.write(name_bytes)

        text = rumor.get('Text', '')
        text_bytes = text.encode('cp1252', errors='replace')
        buffer.write(struct.pack('<I', len(text_bytes)))
        buffer.write(text_bytes)

    # === Predefined Heroes (SoD only) ===
    if level_sod:
        hero_settings = map_data.get('Hero Settings', {}).get('Heroes', [])
        settings_by_id = {entry.get('Hero Id'): entry for entry in hero_settings}
        for hero_id in range(156):
            entry = settings_by_id.get(hero_id)
            if entry is None:
                buffer.write(struct.pack('<B', 0))
                continue
            buffer.write(struct.pack('<B', 1))
            if 'Experience' in entry:
                buffer.write(struct.pack('<B', 1))
                buffer.write(struct.pack('<I', entry['Experience']))
            else:
                buffer.write(struct.pack('<B', 0))
            skills = entry.get('Secondary Skills', [])
            if skills:
                buffer.write(struct.pack('<B', 1))
                buffer.write(struct.pack('<I', len(skills)))
                for skill in skills:
                    buffer.write(struct.pack('<BB', skill.get('Id', 0), skill.get('Level', 0)))
            else:
                buffer.write(struct.pack('<B', 0))
            artifacts = entry.get('Artifacts')
            if artifacts is not None:
                buffer.write(struct.pack('<B', 1))
                for artifact in artifacts:
                    if artifact_id_bytes == 2:
                        buffer.write(struct.pack('<H', artifact))
                    else:
                        buffer.write(struct.pack('<B', artifact))
                bag = entry.get('Artifact Bag', [])
                buffer.write(struct.pack('<H', len(bag)))
                for artifact in bag:
                    if artifact_id_bytes == 2:
                        buffer.write(struct.pack('<H', artifact))
                    else:
                        buffer.write(struct.pack('<B', artifact))
            else:
                buffer.write(struct.pack('<B', 0))
            if 'Bio' in entry:
                buffer.write(struct.pack('<B', 1))
                bio_bytes = entry['Bio'].encode('cp1252', errors='replace')
                buffer.write(struct.pack('<I', len(bio_bytes)))
                buffer.write(bio_bytes)
            else:
                buffer.write(struct.pack('<B', 0))
            buffer.write(struct.pack('<B', entry.get('Gender', 0)))
            if 'Spells' in entry:
                buffer.write(struct.pack('<B', 1))
                buffer.write(bytes.fromhex(entry['Spells']).ljust(spells_bytes, b'\x00')[:spells_bytes])
            else:
                buffer.write(struct.pack('<B', 0))
            if 'Primary Skills' in entry:
                buffer.write(struct.pack('<B', 1))
                buffer.write(struct.pack('<4B', *entry['Primary Skills']))
            else:
                buffer.write(struct.pack('<B', 0))

    # === Terrain grids ===
    def write_grid(grid, default_z):
        cell_map = OrderedDict()
        for cell in grid:
            x = cell.get('X', 0)
            y = cell.get('Y', 0)
            cell_map[(x, y)] = cell
        map_size = basic.get('Map Size', 72)
        for y in range(map_size):
            for x in range(map_size):
                cell = cell_map.get((x, y), OrderedDict())
                terrain_str = cell.get('Terrain Type', 'Dirt')
                terrain = TERRAIN_INVERSE.get(terrain_str, 0x00)
                if isinstance(terrain_str, str) and '0x' in terrain_str:
                    try:
                        terrain = int(terrain_str.split('0x')[1].split(')')[0], 16)
                    except:
                        terrain = 0x00
                buffer.write(struct.pack('<B', terrain))
                buffer.write(struct.pack('<B', cell.get('Terrain Picture', 0)))
                river_str = cell.get('River Type', 'None')
                river = RIVER_INVERSE.get(river_str, 0x00)
                if isinstance(river_str, str) and '0x' in river_str:
                    try:
                        river = int(river_str.split('0x')[1].split(')')[0], 16)
                    except:
                        river = 0x00
                buffer.write(struct.pack('<B', river))
                buffer.write(struct.pack('<B', cell.get('River Properties', 0)))
                road_str = cell.get('Road Type', 'None')
                road = ROAD_INVERSE.get(road_str, 0x00)
                if isinstance(road_str, str) and '0x' in road_str:
                    try:
                        road = int(road_str.split('0x')[1].split(')')[0], 16)
                    except:
                        road = 0x00
                buffer.write(struct.pack('<B', road))
                buffer.write(struct.pack('<B', cell.get('Road Properties', 0)))
                mirroring_str = cell.get('Mirroring', '0x00')
                if isinstance(mirroring_str, str) and mirroring_str.startswith('0x'):
                    mirroring = int(mirroring_str, 16)
                else:
                    mirroring = 0
                buffer.write(struct.pack('<B', mirroring))

    surface = map_data.get('Surface Map', {})
    write_grid(surface.get('Grid', []), 0)

    if has_underground:
        underground = map_data.get('Underground Map', {})
        write_grid(underground.get('Grid', []), 1)

    # === Objects ===
    objects = map_data.get('Objects', {})
    raw_data = objects.get('Raw Data', '')
    if raw_data:
        buffer.write(bytes.fromhex(raw_data))
    else:
        # Empty objects section: catalog count + instance count (both 0).
        # Writing only a single u32 here causes the events section that
        # follows to be misread as object instances with invalid catalog
        # indices, crashing the game/editor.
        buffer.write(struct.pack('<I', 0))  # catalog count
        buffer.write(struct.pack('<I', 0))  # instance count

    # === Timed events ===
    # Always write at least the u32 event count — the game reads this
    # after the object instances and crashes when it is missing.
    events_section = map_data.get('Events') or {
        'Number of Events': 0, 'Events': [], 'Raw Data': '',
    }
    write_h3m_events(buffer, events_section)

    all_data = buffer.getvalue()

    compressor = zlib.compressobj(6, zlib.DEFLATED, -15)
    deflated = compressor.compress(all_data) + compressor.flush()
    crc = zlib.crc32(all_data) & 0xFFFFFFFF

    with open(output_path, 'wb') as f:
        f.write(b'\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x0b')
        f.write(deflated)
        f.write(struct.pack('<II', crc, len(all_data) & 0xFFFFFFFF))

    print("H3M file written to " + output_path)


# Object classes (OBJECTS.TXT) mapped to the object details factories of the
# reference h3m2json implementation, used to know how to decode each object's
# data. Classes not listed here have no per-object data ('none').
OBJECT_CLASS_KINDS = {

    # ground events and pandora boxes
    6: 'pandoraBox', 26: 'event',
    # mines and dwellings (ownable)
    53: 'ownable', 17: 'ownable', 18: 'ownable',
    19: 'ownable', 20: 'ownable', 42: 'ownable', 87: 'ownable',
    220: 'abandonedMine',
    # signs
    59: 'sign', 91: 'sign',
    # heroes
    62: 'hero', 34: 'hero', 70: 'hero', 214: 'heroPlaceholder',
    # towns
    98: 'town', 77: 'town',
    # random dwellings
    216: 'randomDwelling', 217: 'randomDwelling', 218: 'randomDwelling',
    # monsters
    54: 'monster', 71: 'monster', 72: 'monster', 73: 'monster',
    74: 'monster', 75: 'monster', 162: 'monster', 163: 'monster',
    164: 'monster',
    # artifacts and scrolls
    5: 'artifact', 65: 'artifact', 66: 'artifact',
    67: 'artifact', 68: 'artifact', 69: 'artifact', 93: 'scroll',
    # resources
    79: 'resource', 76: 'resource',
    # garrisons
    33: 'garrison', 219: 'garrison',
    # grail
    36: 'grail',
    # shrines
    88: 'shrine', 89: 'shrine', 90: 'shrine',
    # witch huts
    113: 'witchHut',
    # seer huts and quest guards
    83: 'seerHut', 215: 'questGuard',
    # scholars
    81: 'scholar',
    # banks
    16: 'bank', 24: 'bank', 25: 'bank', 84: 'bank', 85: 'bank',
}


# Object classes with no per-object data ('none' factory of h3m2json):
# these objects only carry the 5 unknown bytes after their position header.
OBJECT_NONE_CLASSES = {
    8, 124, 21, 46, 125, 176, 175, 222, 224, 225, 226, 227, 228, 229, 231,
    223, 230, 139, 141, 142, 144, 145, 146, 0, 40, 114, 115, 116, 117, 118,
    119, 120, 121, 122, 123, 126, 127, 128, 129, 130, 131, 132, 133, 134, 135,
    136, 137, 138, 143, 147, 148, 149, 150, 151, 152, 153, 154, 155, 156, 157,
    158, 159, 160, 161, 165, 166, 167, 168, 169, 170, 171, 172, 173, 174, 177,
    178, 179, 180, 181, 182, 183, 184, 185, 186, 187, 188, 189, 190, 191, 192,
    193, 194, 195, 196, 197, 198, 199, 200, 201, 202, 203, 204, 205, 206, 207,
    208, 209, 210, 211, 2, 3, 4, 7, 13, 11, 14, 15, 22, 23, 27, 28, 30, 31,
    32, 35, 37, 38, 39, 41, 47, 48, 49, 51, 52, 55, 56, 57, 58, 60, 61, 64, 9,
    10, 78, 80, 92, 94, 95, 96, 97, 99, 100, 102, 104, 105, 106, 107, 108,
    109, 110, 111, 112, 50, 1, 221, 63, 212, 213, 43, 44, 12, 29, 82, 86, 101,
    45, 103,
}

# h3m object class -> fh2m-style object group (Maps::ObjectGroup enum)
H3M_CLASS_TO_GROUP = {
    6: 'ADVENTURE_MISCELLANEOUS',   # pandora box
    26: 'ADVENTURE_MISCELLANEOUS',   # event
    5: 'ADVENTURE_ARTIFACTS',
    65: 'ADVENTURE_ARTIFACTS',       # random artifact
    66: 'ADVENTURE_ARTIFACTS',
    67: 'ADVENTURE_ARTIFACTS',
    68: 'ADVENTURE_ARTIFACTS',
    69: 'ADVENTURE_ARTIFACTS',
    17: 'ADVENTURE_DWELLINGS',
    18: 'ADVENTURE_DWELLINGS',
    19: 'ADVENTURE_DWELLINGS',
    20: 'ADVENTURE_DWELLINGS',
    42: 'ADVENTURE_MINES',
    53: 'ADVENTURE_MINES',
    87: 'ADVENTURE_MINES',
    59: 'ADVENTURE_MISCELLANEOUS',   # sign
    91: 'ADVENTURE_MISCELLANEOUS',   # sign
    34: 'KINGDOM_HEROES',
    70: 'KINGDOM_HEROES',            # random hero
    62: 'KINGDOM_HEROES',            # prison
    214: 'KINGDOM_HEROES',           # hero placeholder
    98: 'KINGDOM_TOWNS',
    77: 'KINGDOM_TOWNS',             # random town
    54: 'MONSTERS',
    71: 'MONSTERS',                  # random monster
    72: 'MONSTERS',
    73: 'MONSTERS',
    74: 'MONSTERS',
    75: 'MONSTERS',
    162: 'MONSTERS',
    163: 'MONSTERS',
    164: 'MONSTERS',
    79: 'ADVENTURE_TREASURES',       # resource
    76: 'ADVENTURE_TREASURES',       # random resource
    33: 'ADVENTURE_MISCELLANEOUS',   # garrison
    217: 'ADVENTURE_MISCELLANEOUS',
    218: 'ADVENTURE_MISCELLANEOUS',
    219: 'ADVENTURE_MISCELLANEOUS',
    220: 'ADVENTURE_MISCELLANEOUS',
    221: 'ADVENTURE_MISCELLANEOUS',
    113: 'ADVENTURE_MISCELLANEOUS',  # event
    88: 'ADVENTURE_POWER_UPS',   # shrine of magic incantation
    89: 'ADVENTURE_POWER_UPS',   # shrine of magic gesture
    90: 'ADVENTURE_POWER_UPS',   # shrine of magic thought
    36: 'ADVENTURE_MISCELLANEOUS',   # witch hut
    # 51 (mercenary camp) stays UNDEFINED_ so the interactive
    # table routes it to the fh2m Mercenary Camp; the class
    # carries no per-instance data.
    83: 'ADVENTURE_MISCELLANEOUS',   # seer hut
    215: 'ADVENTURE_MISCELLANEOUS',  # quest guard / gate
    81: 'ADVENTURE_MISCELLANEOUS',  # scholar
    16: 'ADVENTURE_DWELLINGS',      # creature bank
    24: 'ADVENTURE_DWELLINGS',
    25: 'ADVENTURE_DWELLINGS',
    84: 'ADVENTURE_DWELLINGS',
    85: 'ADVENTURE_DWELLINGS',
}


def parse_h3m_objects(raw_objects, level_ab, level_sod, artifact_id_bytes,
                      creature_id_bytes, artifact_slots):
    """
    Decode the object section of an h3m map into an fh2m-like structure:
    objects are stored per tile (x_y_z key) with separate metadata maps
    keyed by object id, as the fh2m format does.

    Args:
        raw_objects: Raw bytes of the object section (definitions + instances).
        level_ab: Whether the map is Armageddon's Blade or later.
        level_sod: Whether the map is Shadow of Death or later.
        artifact_id_bytes: 1 for RoE, 2 for AB and later.
        creature_id_bytes: 1 for RoE, 2 for AB and later.
        artifact_slots: Number of artifact slots (18 RoE/AB, 19 SoD).

    Returns:
        OrderedDict with 'tiles' (tile key -> object list) and the decoded
        metadata maps, or None when the section cannot be decoded reliably.
    """
    buffer = BytesIO(raw_objects)

    # --- Object definitions (catalog) ---
    defs_count_data = safe_read(buffer, 4)
    if len(defs_count_data) < 4:
        return None
    defs_count = struct.unpack('<I', defs_count_data)[0]
    if defs_count > 10000:
        return None

    catalog = []
    for _ in range(defs_count):
        name_length_data = safe_read(buffer, 4)
        if len(name_length_data) < 4:
            return None
        name_length = struct.unpack('<i', name_length_data)[0]
        if name_length < 0 or name_length > 260:
            return None
        sprite_name = safe_read(buffer, name_length)
        rest = safe_read(buffer, 42)
        if len(rest) < 42:
            return None
        # rest = 6 passability + 6 actionability + 2 allowedLandscapes +
        #        2 landscapeGroups + 4 class + 4 subclass + 1 group +
        #        1 ground + 16 unknown
        obj_class = struct.unpack('<I', rest[16:20])[0]
        obj_subclass = struct.unpack('<I', rest[20:24])[0]
        catalog.append(OrderedDict([
            ('sprite name', sprite_name),
            ('class', obj_class),
            ('subclass', obj_subclass),
        ]))

    # --- Object instances ---
    count_data = safe_read(buffer, 4)
    if len(count_data) < 4:
        return None
    object_count = struct.unpack('<I', count_data)[0]
    object_count = min(object_count, 10000)

    tiles = OrderedDict()
    monster_metadata = OrderedDict()
    resource_metadata = OrderedDict()
    artifact_metadata = OrderedDict()
    hero_metadata = OrderedDict()
    sign_metadata = OrderedDict()
    ownable_metadata = OrderedDict()
    random_dwelling_metadata = OrderedDict()
    town_metadata = OrderedDict()
    event_metadata = OrderedDict()
    shrine_metadata = OrderedDict()
    garrison_metadata = OrderedDict()
    witchhut_metadata = OrderedDict()
    scholar_metadata = OrderedDict()
    pandora_metadata = OrderedDict()
    seer_metadata = OrderedDict()

    for object_id in range(object_count):
        header = safe_read(buffer, 7)
        if len(header) < 7:
            break
        x, y, z = struct.unpack('<BBB', header[:3])
        kind = struct.unpack('<I', header[3:])[0]
        if kind >= len(catalog):
            break

        obj_class = catalog[kind]['class']
        obj_subclass = catalog[kind]['subclass']
        kind_name = OBJECT_CLASS_KINDS.get(obj_class)
        group = H3M_CLASS_TO_GROUP.get(obj_class)


        obj = OrderedDict()
        obj['id'] = object_id
        obj['group'] = group if group else 'UNDEFINED_{}'.format(obj_class)
        obj['index'] = kind
        # The catalog entry of the instance: the sprite name carries the
        # terrain variant of the multi-def classes (the class 53 mines)
        # and the subclass is the object subtype within the class.
        obj['sprite'] = catalog[kind]['sprite name'].decode('latin1')
        obj['class'] = obj_class
        obj['subclass'] = obj_subclass

        # Every object carries 5 unknown bytes before its details.
        safe_read(buffer, 5)

        # --- Object-specific data ---
        if kind_name == 'monster':
            if level_ab:
                safe_read(buffer, 4)  # objectID
            count2 = safe_read(buffer, 3)
            if len(count2) < 3:
                break
            count, _disposition = struct.unpack('<HB', count2)
            monster_metadata[str(object_id)] = OrderedDict([
                ('count', count if count else None),
                ('creature', None if obj_class in (71, 72, 73, 74, 75, 162, 163, 164) else obj_subclass),
                ('monsterClass', obj_class),
            ])
            has_treasure = safe_read(buffer, 1)[0]
            if has_treasure:
                msg_len = struct.unpack('<i', safe_read(buffer, 4))[0]
                monster_metadata[str(object_id)]['message'] = read_string(buffer, msg_len)
                resources = struct.unpack('<7i', safe_read(buffer, 4 * 7))
                monster_metadata[str(object_id)]['resources'] = OrderedDict([
                    ('wood', resources[0]), ('mercury', resources[1]),
                    ('ore', resources[2]), ('sulfur', resources[3]),
                    ('crystal', resources[4]), ('gems', resources[5]),
                    ('gold', resources[6]),
                ])
                artifact_data = safe_read(buffer, artifact_id_bytes)
                if len(artifact_data) < artifact_id_bytes:
                    break
                artifact = struct.unpack('<H' if artifact_id_bytes == 2 else '<B', artifact_data)[0]
                monster_metadata[str(object_id)]['artifact'] = (
                    None if artifact in (0xFFFF, 0xFF) else artifact)
            if x == 0 and y == 0 and z == 0 and obj_class in (71, 72, 73, 74, 75, 162, 163, 164):
                # Editor ghost objects ("two objects that don't ever appear
                # on the map", placed at 0,0,0) carry no canFlee/canGrow
                # tail: they end right after the hasTreasure byte.
                pass
            else:
                safe_read(buffer, 4)  # canFlee/canGrow + 2 unknown
        elif kind_name == 'resource':
            # Guarded object: an optional guard comes first.
            is_guarded = safe_read(buffer, 1)[0]
            if is_guarded:
                if _parse_h3m_guarded(buffer, creature_id_bytes) is None:
                    break
            qty_data = safe_read(buffer, 4 + 4)
            if len(qty_data) < 8:
                break
            qty = struct.unpack('<I', qty_data[:4])[0]
            resource_metadata[str(object_id)] = OrderedDict([
                ('count', qty if qty else None),
                ('resource', None if obj_class == 76 else obj_subclass),
            ])
        elif kind_name == 'sign':
            msg_len_data = safe_read(buffer, 4)
            if len(msg_len_data) < 4:
                break
            msg_len = struct.unpack('<i', msg_len_data)[0]
            message = read_string(buffer, msg_len)
            safe_read(buffer, 4)
            sign_metadata[str(object_id)] = OrderedDict([('message', message)])
        elif kind_name == 'artifact':
            # All artifacts carry an optional guard first (isGuarded byte),
            # even fixed ones (class 5).
            is_guarded = safe_read(buffer, 1)[0]
            if is_guarded:
                if _parse_h3m_guarded(buffer, creature_id_bytes) is None:
                    break
            artifact_metadata[str(object_id)] = OrderedDict([
                ('artifact', obj_subclass if obj_class == 5 else None),
            ])
        elif kind_name == 'hero':
            if level_ab:
                safe_read(buffer, 4)  # objectID
            hero_meta = _parse_h3m_hero_object(buffer, level_ab,
                                               artifact_id_bytes,
                                               creature_id_bytes,
                                               artifact_slots)
            if hero_meta is None:
                break
            hero_metadata[str(object_id)] = hero_meta
        elif kind_name == 'heroPlaceholder':
            safe_read(buffer, 1)
        elif kind_name == 'ownable':
            owner_data = safe_read(buffer, 4)
            if len(owner_data) < 4:
                break
            ownable_metadata[str(object_id)] = OrderedDict([
                ('owner', struct.unpack('<I', owner_data)[0]),
            ])
        elif kind_name == 'town':
            town_absod = None
            if level_ab:
                absod_data = safe_read(buffer, 4)  # objectID (absod id; random dwellings reference it)
                if len(absod_data) < 4:
                    break
                town_absod = struct.unpack('<I', absod_data)[0]
            owner_data = safe_read(buffer, 1)
            if len(owner_data) < 1:
                break
            has_name = safe_read(buffer, 1)[0]
            if has_name:
                name_len = struct.unpack('<i', safe_read(buffer, 4))[0]
                town_name = read_string(buffer, name_len)
            else:
                town_name = None
            town_meta = OrderedDict([
                ('owner', None if owner_data[0] == 0xFF else owner_data[0]),
                ('customName', town_name),
                ('type', obj_subclass if obj_class == 98 else None),
            ])
            if town_absod is not None:
                town_meta['objectID'] = town_absod
            has_creatures = safe_read(buffer, 1)[0]
            if has_creatures:
                creatures = []
                for _slot in range(7):
                    slot_data = safe_read(buffer, creature_id_bytes + 2)
                    if len(slot_data) < creature_id_bytes + 2:
                        break
                    creature = struct.unpack('<H' if creature_id_bytes == 2 else '<B',
                                             slot_data[:creature_id_bytes])[0]
                    count = struct.unpack('<H', slot_data[creature_id_bytes:creature_id_bytes + 2])[0]
                    creatures.append(OrderedDict([
                        ('creature', creature if creature not in (0xFFFF, 0xFF) else None),
                        ('count', count),
                    ]))
                town_meta['garrison'] = creatures
            town_meta['formation'] = safe_read(buffer, 1)[0]
            has_buildings = safe_read(buffer, 1)[0]
            if has_buildings:
                town_meta['builtBuildings'] = safe_read(buffer, 6).hex()
                town_meta['disabledBuildings'] = safe_read(buffer, 6).hex()
                town_meta['hasFort'] = True
            else:
                town_meta['hasFort'] = bool(safe_read(buffer, 1)[0])
            if level_ab:
                town_meta['existingSpells'] = safe_read(buffer, 9).hex()
            town_meta['impossibleSpells'] = safe_read(buffer, 9).hex()
            event_count = struct.unpack('<I', safe_read(buffer, 4))[0]
            town_events = []
            for _evt in range(min(event_count, 100)):
                evt = OrderedDict()
                evt_name_len = struct.unpack('<i', safe_read(buffer, 4))[0]
                evt['name'] = read_string(buffer, evt_name_len)
                evt_msg_len = struct.unpack('<i', safe_read(buffer, 4))[0]
                evt['message'] = read_string(buffer, evt_msg_len)
                resources = struct.unpack('<7i', safe_read(buffer, 4 * 7))
                evt['resources'] = OrderedDict([
                    ('wood', resources[0]), ('mercury', resources[1]),
                    ('ore', resources[2]), ('sulfur', resources[3]),
                    ('crystal', resources[4]), ('gems', resources[5]),
                    ('gold', resources[6]),
                ])
                evt['players'] = safe_read(buffer, 1)[0]
                if level_sod:
                    evt['appliesToHuman'] = bool(safe_read(buffer, 1)[0])
                evt['appliesToComputer'] = bool(safe_read(buffer, 1)[0])
                evt['daysUntilFirstOccurrence'] = struct.unpack('<H', safe_read(buffer, 2))[0]
                evt['repeatAfterDays'] = safe_read(buffer, 1)[0]
                safe_read(buffer, 17)  # unknown (should be 0s)
                evt['newBuildings'] = safe_read(buffer, 6).hex()
                evt['extraCreatureGrowth'] = list(struct.unpack('<7H', safe_read(buffer, 14)))
                safe_read(buffer, 4)  # unknown
                town_events.append(evt)
            if town_events:
                town_meta['events'] = town_events
            if level_sod:
                town_meta['alignment'] = safe_read(buffer, 1)[0]
            safe_read(buffer, 3)
            town_metadata[str(object_id)] = town_meta
        elif kind_name == 'pandoraBox':
            # guard (optional), then bonuses: experience, spell points,
            # morale, luck, resources, skills, artifacts, spells, creatures.
            is_guarded = safe_read(buffer, 1)[0]
            guard = None
            if is_guarded:
                guard_msg_len = struct.unpack('<i', safe_read(buffer, 4))[0]
                guard_message = read_string(buffer, guard_msg_len)
                has_creatures = safe_read(buffer, 1)[0]
                guard_creatures = []
                if has_creatures:
                    for _slot in range(7):
                        slot_data = safe_read(buffer, creature_id_bytes + 2)
                        if len(slot_data) < creature_id_bytes + 2:
                            break
                        creature = struct.unpack('<H' if creature_id_bytes == 2 else '<B',
                                                 slot_data[:creature_id_bytes])[0]
                        count = struct.unpack('<H', slot_data[creature_id_bytes:creature_id_bytes + 2])[0]
                        guard_creatures.append(OrderedDict([
                            ('creature', creature if creature not in (0xFFFF, 0xFF) else None),
                            ('count', count),
                        ]))
                safe_read(buffer, 4)
                guard = OrderedDict([
                    ('message', guard_message),
                    ('creatures', guard_creatures),
                ])
            exp_data = struct.unpack('<I', safe_read(buffer, 4))[0]
            mana_data = struct.unpack('<H', safe_read(buffer, 2))[0]
            morale_data = struct.unpack('<b', safe_read(buffer, 1))[0]
            luck_data = struct.unpack('<b', safe_read(buffer, 1))[0]
            resources = struct.unpack('<7h', safe_read(buffer, 2 * 7))
            primaries = struct.unpack('<4B', safe_read(buffer, 4))
            skill_count = safe_read(buffer, 1)[0]
            skills = []
            for _sk in range(min(skill_count, 8)):
                skill_id = safe_read(buffer, 1)[0]
                skill_level = safe_read(buffer, 1)[0]
                skills.append(OrderedDict([('id', skill_id), ('level', skill_level)]))
            if skill_count > 8:
                safe_read(buffer, (skill_count - 8) * 2)
            artifact_count = safe_read(buffer, 1)[0]
            artifacts = []
            for _art in range(min(artifact_count, 16)):
                art_data = safe_read(buffer, artifact_id_bytes)
                artifacts.append(struct.unpack('<H' if artifact_id_bytes == 2 else '<B', art_data)[0])
            if artifact_count > 16:
                safe_read(buffer, (artifact_count - 16) * artifact_id_bytes)
            spell_count = safe_read(buffer, 1)[0]
            spells = list(safe_read(buffer, min(spell_count, 9)))
            if spell_count > 9:
                safe_read(buffer, spell_count - 9)
            creature_count = safe_read(buffer, 1)[0]
            creatures = []
            for _cr in range(min(creature_count, 7)):
                slot_data = safe_read(buffer, creature_id_bytes + 2)
                if len(slot_data) < creature_id_bytes + 2:
                    break
                creature = struct.unpack('<H' if creature_id_bytes == 2 else '<B',
                                         slot_data[:creature_id_bytes])[0]
                count = struct.unpack('<H', slot_data[creature_id_bytes:creature_id_bytes + 2])[0]
                creatures.append(OrderedDict([
                    ('creature', creature if creature not in (0xFFFF, 0xFF) else None),
                    ('count', count),
                ]))
            if creature_count > 7:
                safe_read(buffer, (creature_count - 7) * (creature_id_bytes + 2))
            safe_read(buffer, 8)  # unknown
            pandora_metadata[str(object_id)] = OrderedDict([
                ('guard', guard),
                ('experience', exp_data),
                ('mana', mana_data),
                ('morale', morale_data),
                ('luck', luck_data),
                ('resources', OrderedDict([
                    ('wood', resources[0]), ('mercury', resources[1]),
                    ('ore', resources[2]), ('sulfur', resources[3]),
                    ('crystal', resources[4]), ('gems', resources[5]),
                    ('gold', resources[6]),
                ])),
                ('primarySkills', OrderedDict([
                    ('attack', primaries[0]), ('defense', primaries[1]),
                    ('spellPower', primaries[2]), ('knowledge', primaries[3]),
                ])),
                ('secondarySkills', skills),
                ('artifacts', artifacts),
                ('spells', spells),
                ('creatures', creatures),
            ])
        elif kind_name == 'event':
            # Ground event: the pandora box layout (isGuarded byte,
            # guard with the event message, then the bonuses), then
            # players, applyToComputer, removeAfterVisit. The event
            # message is carried by the Guarded structure.
            evt = OrderedDict()
            is_guarded = safe_read(buffer, 1)[0]
            if is_guarded:
                guard_msg_len = struct.unpack('<i', safe_read(buffer, 4))[0]
                evt['message'] = read_string(buffer, guard_msg_len)
                has_creatures = safe_read(buffer, 1)[0]
                if has_creatures:
                    for _slot in range(7):
                        safe_read(buffer, creature_id_bytes + 2)
                safe_read(buffer, 4)
            experience = struct.unpack('<I', safe_read(buffer, 4))[0]
            evt['experience'] = experience or None
            evt['mana'] = struct.unpack('<H', safe_read(buffer, 2))[0]
            evt['morale'] = struct.unpack('<b', safe_read(buffer, 1))[0]
            evt['luck'] = struct.unpack('<b', safe_read(buffer, 1))[0]
            # No separate message length here: the event message is the
            # guard block's message (pandora layout); the earlier
            # msg_len_data reference was a stale variable from the sign
            # branch and read nothing.
            resources = struct.unpack('<7h', safe_read(buffer, 2 * 7))
            evt['resources'] = OrderedDict([
                ('wood', resources[0]), ('mercury', resources[1]),
                ('ore', resources[2]), ('sulfur', resources[3]),
                ('crystal', resources[4]), ('gems', resources[5]),
                ('gold', resources[6]),
            ])
            primaries = struct.unpack('<4B', safe_read(buffer, 4))
            evt['primarySkills'] = OrderedDict([
                ('attack', primaries[0]), ('defense', primaries[1]),
                ('spellPower', primaries[2]), ('knowledge', primaries[3]),
            ])
            skill_count = safe_read(buffer, 1)[0]
            skills = []
            for _sk in range(min(skill_count, 8)):
                skill_id = safe_read(buffer, 1)[0]
                skill_level = safe_read(buffer, 1)[0]
                skills.append(OrderedDict([('id', skill_id), ('level', skill_level)]))
            if skill_count > 8:
                safe_read(buffer, (skill_count - 8) * 2)
            evt['secondarySkills'] = skills
            artifact_count = safe_read(buffer, 1)[0]
            artifacts = []
            for _art in range(min(artifact_count, 16)):
                art_data = safe_read(buffer, artifact_id_bytes)
                artifacts.append(struct.unpack('<H' if artifact_id_bytes == 2 else '<B', art_data)[0])
            if artifact_count > 16:
                safe_read(buffer, (artifact_count - 16) * artifact_id_bytes)
            evt['artifacts'] = artifacts
            spell_count = safe_read(buffer, 1)[0]
            evt['spells'] = list(safe_read(buffer, min(spell_count, 9)))
            if spell_count > 9:
                safe_read(buffer, spell_count - 9)
            creature_count = safe_read(buffer, 1)[0]
            creatures = []
            for _cr in range(min(creature_count, 7)):
                slot_data = safe_read(buffer, creature_id_bytes + 2)
                if len(slot_data) < creature_id_bytes + 2:
                    break
                creature = struct.unpack('<H' if creature_id_bytes == 2 else '<B',
                                         slot_data[:creature_id_bytes])[0]
                count = struct.unpack('<H', slot_data[creature_id_bytes:creature_id_bytes + 2])[0]
                creatures.append(OrderedDict([
                    ('creature', creature if creature not in (0xFFFF, 0xFF) else None),
                    ('count', count),
                ]))
            if creature_count > 7:
                safe_read(buffer, (creature_count - 7) * (creature_id_bytes + 2))
            evt['creatures'] = creatures
            safe_read(buffer, 8)  # unknown tail of the pandora layout
            evt['players'] = safe_read(buffer, 1)[0]
            evt['applyToComputer'] = bool(safe_read(buffer, 1)[0])
            evt['removeAfterVisit'] = bool(safe_read(buffer, 1)[0])
            safe_read(buffer, 4)
            event_metadata[str(object_id)] = evt
        elif kind_name == 'garrison':
            owner_data = safe_read(buffer, 4)
            if len(owner_data) < 4:
                break
            creatures = []
            for _slot in range(7):
                slot_data = safe_read(buffer, creature_id_bytes + 2)
                if len(slot_data) < creature_id_bytes + 2:
                    break
                creature = struct.unpack('<H' if creature_id_bytes == 2 else '<B',
                                         slot_data[:creature_id_bytes])[0]
                count = struct.unpack('<H', slot_data[creature_id_bytes:creature_id_bytes + 2])[0]
                creatures.append(OrderedDict([
                    ('creature', creature if creature not in (0xFFFF, 0xFF) else None),
                    ('count', count),
                ]))
            can_take = None
            if level_ab:
                can_take = safe_read(buffer, 1)[0]
            safe_read(buffer, 8)
            garrison_metadata[str(object_id)] = OrderedDict([
                ('owner', struct.unpack('<I', owner_data)[0]),
                ('creatures', creatures),
                ('canTake', can_take if can_take is None else bool(can_take)),
            ])
        elif kind_name == 'witchHut':
            if level_ab:
                skill_data = safe_read(buffer, 4)
                if len(skill_data) < 4:
                    break
                witchhut_metadata[str(object_id)] = OrderedDict([
                    ('skill', None if struct.unpack('<I', skill_data)[0] == 0xFFFFFFFF
                     else struct.unpack('<I', skill_data)[0]),
                ])
            else:
                # RoE witch huts carry no skill bytes: emit an entry
                # with no fixed skill so the object still converts
                # (the Heroes II engine draws the skill at start).
                witchhut_metadata[str(object_id)] = OrderedDict([
                    ('skill', None),
                ])
        elif kind_name == 'shrine':
            spell_data = safe_read(buffer, 4)
            if len(spell_data) < 4:
                break
            shrine_metadata[str(object_id)] = OrderedDict([
                ('spell', None if struct.unpack('<I', spell_data)[0] == 0xFF else struct.unpack('<I', spell_data)[0]),
                # 88 Incantation (level 1), 89 Gesture (level 2),
                # 90 Thought (level 3).
                ('shrineClass', obj_class),
            ])
        elif kind_name is None and obj_class in OBJECT_NONE_CLASSES:
            # No per-object data: nothing more to read.
            pass
        elif kind_name is None:
            # Unknown object class: decoding cannot continue safely.
            break
        elif kind_name == 'grail':
            safe_read(buffer, 4)  # radius
        elif kind_name == 'scroll':
            # Spell scroll: optional guard, then the spell.
            is_guarded = safe_read(buffer, 1)[0]
            if is_guarded:
                if _parse_h3m_guarded(buffer, creature_id_bytes) is None:
                    break
            spell_data = safe_read(buffer, 4)
            if len(spell_data) < 4:
                break
            artifact_metadata[str(object_id)] = OrderedDict([
                ('spell', None if struct.unpack('<I', spell_data)[0] == 0xFF else struct.unpack('<I', spell_data)[0]),
            ])
        elif kind_name == 'randomDwelling':
            # Payload kept in randomDwellingMetadata so the OE writer can
            # resolve the faction (castle_absod_id -> town, else the towns
            # bitfield) and tier (min/max level) and the player link (owner)
            # when converting to an OE barracks_* object.
            rd_meta = OrderedDict()
            owner_data = safe_read(buffer, 4)  # owner (0xFF none)
            if len(owner_data) < 4:
                break
            rd_meta['owner'] = struct.unpack('<I', owner_data)[0]
            if obj_class in (216, 217):
                object_id_data = safe_read(buffer, 4)
                if len(object_id_data) < 4:
                    break
                rd_meta['castleAbsodId'] = struct.unpack('<I', object_id_data)[0]
                if rd_meta['castleAbsodId'] == 0:
                    bf_data = safe_read(buffer, 2)  # towns bitfield
                    if len(bf_data) < 2:
                        break
                    rd_meta['townBitfield'] = struct.unpack('<H', bf_data)[0]
            if obj_class in (216, 218):
                lvl_data = safe_read(buffer, 2)  # minLevel, maxLevel
                if len(lvl_data) < 2:
                    break
                rd_meta['minLevel'], rd_meta['maxLevel'] = struct.unpack('<BB', lvl_data)
            random_dwelling_metadata[str(object_id)] = rd_meta
        elif kind_name == 'abandonedMine':
            safe_read(buffer, 4)  # owner
            safe_read(buffer, 4)  # potentialResources bitfield
        elif kind_name in ('seerHut', 'questGuard'):
            # quest (RoE seer huts read an artifact quest instead) then reward.
            seer_meta = OrderedDict()
            if kind_name == 'seerHut' and not level_ab:
                quest_artifact = safe_read(buffer, 1)[0]
                if quest_artifact != 0xFF:
                    seer_meta['questArtifact'] = quest_artifact
            else:
                quest = _parse_h3m_quest(buffer, level_ab, artifact_id_bytes,
                                         creature_id_bytes)
                if quest is not None:
                    seer_meta['quest'] = quest
            reward = _parse_h3m_reward(buffer, artifact_id_bytes,
                                       creature_id_bytes)
            if reward is not None:
                seer_meta['reward'] = reward
            if kind_name == 'seerHut':
                safe_read(buffer, 2)
            seer_metadata[str(object_id)] = seer_meta
        elif kind_name == 'scholar':
            # Scholar rewards (scholarReward factory) are different from the
            # standard rewards: 0 primarySkill, 1 skill, 2 spell - each with a
            # 1-byte payload. 0xFF means random reward.
            reward_type_data = safe_read(buffer, 1)
            if len(reward_type_data) < 1:
                break
            reward_value = None
            if reward_type_data[0] == 0xFF:
                reward_value = safe_read(buffer, 1)[0]
            elif reward_type_data[0] in (0, 1, 2):
                reward_value = safe_read(buffer, 1)[0]
            safe_read(buffer, 6)
            scholar_metadata[str(object_id)] = OrderedDict([
                ('rewardType', reward_type_data[0]),
                ('rewardValue', reward_value),
            ])
        elif kind_name == 'bank':
            # Banks have no per-object data outside of HotA.
            pass
        else:
            # Any remaining kind with a variable per-object payload that is
            # not decoded yet: stop to stay aligned.
            break

        tile_key = '{}_{}_{}'.format(x, y, z)
        if tile_key not in tiles:
            tiles[tile_key] = []
        tiles[tile_key].append(obj)

    result = OrderedDict()
    result['tiles'] = tiles
    if monster_metadata:
        result['monsterMetadata'] = monster_metadata
    if resource_metadata:
        result['resourceMetadata'] = resource_metadata
    if artifact_metadata:
        result['artifactMetadata'] = artifact_metadata
    if hero_metadata:
        result['heroMetadata'] = hero_metadata
    if sign_metadata:
        result['signMetadata'] = sign_metadata
    if ownable_metadata:
        result['ownableMetadata'] = ownable_metadata
    if random_dwelling_metadata:
        result['randomDwellingMetadata'] = random_dwelling_metadata
    if town_metadata:
        result['townMetadata'] = town_metadata
    if event_metadata:
        result['eventMetadata'] = event_metadata
    if shrine_metadata:
        result['shrineMetadata'] = shrine_metadata
    if garrison_metadata:
        result['garrisonMetadata'] = garrison_metadata
    if witchhut_metadata:
        result['witchhutMetadata'] = witchhut_metadata
    if scholar_metadata:
        result['scholarMetadata'] = scholar_metadata
    if pandora_metadata:
        result['pandoraMetadata'] = pandora_metadata
    if seer_metadata:
        result['seerMetadata'] = seer_metadata
    return result


def _parse_h3m_guarded(buffer, creature_id_bytes):
    """
    Parse a Guarded structure: a message, an optional monster stack
    (7 slots) and 4 unknown bytes.
    """
    msg_len_data = safe_read(buffer, 4)
    if len(msg_len_data) < 4:
        return None
    msg_len = struct.unpack('<i', msg_len_data)[0]
    safe_read(buffer, msg_len)
    has_creatures = safe_read(buffer, 1)[0]
    if has_creatures:
        for _slot in range(7):
            safe_read(buffer, creature_id_bytes + 2)
    safe_read(buffer, 4)
    return OrderedDict([('message', None)])


def _parse_h3m_hero_object(buffer, level_ab, artifact_id_bytes,
                           creature_id_bytes, artifact_slots):
    """
    Parse the data of a hero object instance (Hero, Random hero and
    Prison objects): owner, type, then the customization flags (name,
    experience, face, skills, creatures, formation, artifacts, patrol
    radius and the AB+ fields).
    """
    level_sod = artifact_slots >= 19
    meta = OrderedDict()
    owner_data = safe_read(buffer, 1)
    if len(owner_data) < 1:
        return None
    meta['owner'] = owner_data[0]

    type_data = safe_read(buffer, 1)
    if len(type_data) < 1:
        return None
    meta['type'] = None if type_data[0] == 0xFF else type_data[0]

    if safe_read(buffer, 1)[0]:
        name_len = struct.unpack('<i', safe_read(buffer, 4))[0]
        meta['name'] = read_string(buffer, name_len)

    if level_sod:
        if safe_read(buffer, 1)[0]:
            meta['experience'] = struct.unpack('<I', safe_read(buffer, 4))[0]
    else:
        # Before SoD the experience is always present, no flag byte.
        meta['experience'] = struct.unpack('<I', safe_read(buffer, 4))[0]

    if safe_read(buffer, 1)[0]:
        meta['face'] = safe_read(buffer, 1)[0]

    if safe_read(buffer, 1)[0]:
        skill_count = struct.unpack('<I', safe_read(buffer, 4))[0]
        skills = []
        for _sk in range(min(skill_count, 8)):
            skill_id = safe_read(buffer, 1)[0]
            skill_level = safe_read(buffer, 1)[0]
            skills.append(OrderedDict([('id', skill_id), ('level', skill_level)]))
        if skill_count > 8:
            safe_read(buffer, (skill_count - 8) * 2)
        meta['skills'] = skills

    if safe_read(buffer, 1)[0]:
        creatures = []
        for _slot in range(7):
            slot_data = safe_read(buffer, creature_id_bytes + 2)
            if len(slot_data) < creature_id_bytes + 2:
                break
            creature = struct.unpack('<H' if creature_id_bytes == 2 else '<B',
                                     slot_data[:creature_id_bytes])[0]
            count = struct.unpack('<H', slot_data[creature_id_bytes:creature_id_bytes + 2])[0]
            creatures.append(OrderedDict([
                ('creature', creature if creature not in (0xFFFF, 0xFF) else None),
                ('count', count),
            ]))
        meta['creatures'] = creatures

    meta['formation'] = safe_read(buffer, 1)[0]

    if safe_read(buffer, 1)[0]:
        artifacts = []
        for _slot in range(artifact_slots):
            art_data = safe_read(buffer, artifact_id_bytes)
            if len(art_data) < artifact_id_bytes:
                break
            artifacts.append(struct.unpack('<H' if artifact_id_bytes == 2 else '<B', art_data)[0])
        bag_count = struct.unpack('<H', safe_read(buffer, 2))[0]
        bag = []
        for _art in range(min(bag_count, 64)):
            art_data = safe_read(buffer, artifact_id_bytes)
            if len(art_data) < artifact_id_bytes:
                break
            bag.append(struct.unpack('<H' if artifact_id_bytes == 2 else '<B', art_data)[0])
        if bag_count > 64:
            safe_read(buffer, (bag_count - 64) * artifact_id_bytes)
        meta['artifacts'] = artifacts
        meta['artifactBag'] = bag

    meta['patrolRadius'] = safe_read(buffer, 1)[0]

    if level_ab:
        if safe_read(buffer, 1)[0]:
            bio_len = struct.unpack('<i', safe_read(buffer, 4))[0]
            meta['biography'] = read_string(buffer, bio_len)
        gender = safe_read(buffer, 1)[0]
        meta['gender'] = None if gender == 0xFF else gender
        if level_sod:
            if safe_read(buffer, 1)[0]:
                meta['spells'] = safe_read(buffer, 9).hex()
        else:
            meta['spells'] = safe_read(buffer, 1)[0]
        if level_sod:
            if safe_read(buffer, 1)[0]:
                meta['primarySkills'] = list(struct.unpack('<4B', safe_read(buffer, 4)))

    # 16 unknown bytes close the hero object (default 0s). The reference
    # h3mlib reader (parse_od_hero.c) reads them LAST, after the AB/SOD
    # fields -- reading them here, right after the patrol radius, misaligns
    # the object stream whenever a hero carries post-patrol content
    # (custom spells, biography, primary skills).
    safe_read(buffer, 16)

    return meta


def _parse_h3m_quest(buffer, level_ab, artifact_id_bytes, creature_id_bytes):
    """
    Parse a quest (QuestGuard / SeerHut, AB+). Returns an OrderedDict
    with the quest data, or None when the quest is empty (type 0).
    """
    type_data = safe_read(buffer, 1)
    if len(type_data) < 1:
        return None
    quest_type = type_data[0]
    if quest_type == 0:
        return None
    quest = OrderedDict([('type', quest_type)])
    if quest_type == 1:  # reach level
        quest['level'] = struct.unpack('<I', safe_read(buffer, 4))[0]
    elif quest_type == 2:  # primary skills
        skills = struct.unpack('<4B', safe_read(buffer, 4))
        quest['primarySkills'] = OrderedDict([
            ('attack', skills[0]), ('defense', skills[1]),
            ('spellPower', skills[2]), ('knowledge', skills[3]),
        ])
    elif quest_type == 3:  # defeat hero (objectID AB+)
        if level_ab:
            quest['heroObjectID'] = struct.unpack('<I', safe_read(buffer, 4))[0]
    elif quest_type == 4:  # defeat monster (objectID AB+)
        if level_ab:
            quest['monsterObjectID'] = struct.unpack('<I', safe_read(buffer, 4))[0]
    elif quest_type == 5:  # collect artifacts (count + list)
        count = safe_read(buffer, 1)[0]
        quest['artifacts'] = [
            struct.unpack('<H' if artifact_id_bytes == 2 else '<B',
                          safe_read(buffer, artifact_id_bytes))[0]
            for _art in range(min(count, 16))
        ]
        if count > 16:
            safe_read(buffer, (count - 16) * artifact_id_bytes)
    elif quest_type == 6:  # collect creatures
        count = safe_read(buffer, 1)[0]
        creatures = []
        for _cr in range(min(count, 7)):
            slot_data = safe_read(buffer, creature_id_bytes + 2)
            if len(slot_data) < creature_id_bytes + 2:
                break
            creature = struct.unpack('<H' if creature_id_bytes == 2 else '<B',
                                     slot_data[:creature_id_bytes])[0]
            count_v = struct.unpack('<H', slot_data[creature_id_bytes:creature_id_bytes + 2])[0]
            creatures.append(OrderedDict([
                ('creature', creature if creature not in (0xFFFF, 0xFF) else None),
                ('count', count_v),
            ]))
        if count > 7:
            safe_read(buffer, (count - 7) * (creature_id_bytes + 2))
        quest['creatures'] = creatures
    elif quest_type == 7:  # collect resources
        resources = struct.unpack('<7i', safe_read(buffer, 4 * 7))
        quest['resources'] = OrderedDict([
            ('wood', resources[0]), ('mercury', resources[1]),
            ('ore', resources[2]), ('sulfur', resources[3]),
            ('crystal', resources[4]), ('gems', resources[5]),
            ('gold', resources[6]),
        ])
    elif quest_type == 8:  # be a specific hero
        quest['hero'] = safe_read(buffer, 1)[0]
    elif quest_type == 9:  # be a specific player
        quest['player'] = safe_read(buffer, 1)[0]
    else:
        return None

    # deadline + messages
    quest['deadline'] = struct.unpack('<I', safe_read(buffer, 4))[0]
    for msg_name in ('firstVisitMessage', 'nextVisitMessage', 'completedMessage'):
        msg_len_data = safe_read(buffer, 4)
        if len(msg_len_data) < 4:
            return None
        msg_len = struct.unpack('<i', msg_len_data)[0]
        quest[msg_name] = read_string(buffer, msg_len)
    return quest


def _parse_h3m_reward(buffer, artifact_id_bytes, creature_id_bytes):
    """
    Parse a reward (SeerHut). Returns an OrderedDict with the reward
    data, or None when there is no reward (type 0).
    """
    type_data = safe_read(buffer, 1)
    if len(type_data) < 1:
        return None
    reward_type = type_data[0]
    if reward_type in (0, 0xFF):
        return None
    reward = OrderedDict([('type', reward_type)])
    if reward_type == 1:  # experience
        reward['experience'] = struct.unpack('<I', safe_read(buffer, 4))[0]
    elif reward_type == 2:  # spell points
        reward['spellPoints'] = struct.unpack('<I', safe_read(buffer, 4))[0]
    elif reward_type == 3:  # morale
        reward['morale'] = safe_read(buffer, 1)[0]
    elif reward_type == 4:  # luck
        reward['luck'] = safe_read(buffer, 1)[0]
    elif reward_type == 5:  # resource
        reward['resourceType'] = safe_read(buffer, 1)[0]
        reward['amount'] = struct.unpack('<I', safe_read(buffer, 4))[0]
    elif reward_type == 6:  # primary skill
        reward['primarySkill'] = safe_read(buffer, 1)[0]
        reward['value'] = safe_read(buffer, 1)[0]
    elif reward_type == 7:  # secondary skill
        reward['secondarySkill'] = safe_read(buffer, 1)[0]
        reward['level'] = safe_read(buffer, 1)[0]
    elif reward_type == 8:  # artifact
        reward['artifact'] = struct.unpack('<H' if artifact_id_bytes == 2 else '<B',
                                          safe_read(buffer, artifact_id_bytes))[0]
    elif reward_type == 9:  # spell
        reward['spell'] = safe_read(buffer, 1)[0]
    elif reward_type == 10:  # creature
        slot_data = safe_read(buffer, creature_id_bytes + 2)
        creature = struct.unpack('<H' if creature_id_bytes == 2 else '<B',
                                 slot_data[:creature_id_bytes])[0]
        reward['creature'] = creature if creature not in (0xFFFF, 0xFF) else None
        reward['count'] = struct.unpack('<H', slot_data[creature_id_bytes:creature_id_bytes + 2])[0]
    else:
        return None
    return reward
