import copy
import json
import sys
import uuid

sys.path.insert(0, 'src')
from hommoedecoder import parse_hommoe, write_hommoe

SRC = 'output/HEROES.map'
DESC = 'Five heroes vie for control of a familiar land.'

def load():
    return parse_hommoe(SRC)

def blocks_by_name(m):
    return {b['name']: b for b in m['blocks']}

def fresh_identity(m, title, filestem):
    h = uuid.uuid4().hex
    m['headerHash'] = h
    bs = blocks_by_name(m)
    scen = bs['scenario']['data']
    adv = bs['adventure']['data']
    scen['hashSum'] = h
    scen['title'] = title
    adv['fileMapName'] = filestem
    adv['mapName'] = title
    bs['scenario']['raw'] = None
    bs['adventure']['raw'] = None
    return bs

def make_descblocks():
    return {'blocks': [
        {'type': 'text', 'p': [DESC]},
        {'type': 'spacer', 'p': []},
        {'type': 'win_con', 'p': ['winCondition_Classic', 'win_condition_sum_1']},
        {'type': 'spacer', 'p': []},
        {'type': 'size', 'p': ['size_1', 'template_map_desc_size_2', '112', '112']},
        {'type': 'spacer', 'p': []},
        {'type': 'difficulty', 'p': ['difficulty_2', 'template_map_desc_diff_4']},
        {'type': 'spacer', 'p': []},
        {'type': 'time', 'p': ['other_2', 'template_map_desc_game_time_0', '60', '120']},
        {'type': 'spacer', 'p': []},
        {'type': 'players', 'p': ['type_Classic', 'template_map_desc_hero', '1', '5']},
        {'type': 'spacer', 'p': []},
        {'type': 'tags', 'p': ['map_tags_1,map_tags_2,map_tags_4,map_tags_6,map_tags_10,map_tags_12,map_tags_15']},
    ]}

def add_descblocks(bs):
    db = make_descblocks()
    bs['scenario']['data']['descBlocks'] = copy.deepcopy(db)
    bs['adventure']['data']['descBlocks'] = copy.deepcopy(db)

def set_desc_flags(bs, value):
    bs['scenario']['data']['descFromLocalization'] = value
    bs['adventure']['data']['mapDescFromLoc'] = value

# V1: descBlocks + literal text, flags unchanged (False), version 0.72.30
m = load()
bs = fresh_identity(m, 'Heroes V1', 'HEROES_V1')
add_descblocks(bs)
write_hommoe(m, '/tmp/desctest/HEROES_V1.map')

# V2: V1 + descFromLocalization/mapDescFromLoc = True
m = load()
bs = fresh_identity(m, 'Heroes V2', 'HEROES_V2')
add_descblocks(bs)
set_desc_flags(bs, True)
write_hommoe(m, '/tmp/desctest/HEROES_V2.map')

# V3: no descBlocks, only desc flags True
m = load()
bs = fresh_identity(m, 'Heroes V3', 'HEROES_V3')
set_desc_flags(bs, True)
write_hommoe(m, '/tmp/desctest/HEROES_V3.map')

# V4: V1 + version bumped to 0.82.08
m = load()
bs = fresh_identity(m, 'Heroes V4', 'HEROES_V4')
add_descblocks(bs)
m['version'] = '0.82.08'
write_hommoe(m, '/tmp/desctest/HEROES_V4.map')

print('built V1-V4')
