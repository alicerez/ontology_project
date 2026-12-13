"""Compression distance baseline. Raw scores are never clipped to [0,1]."""
import bz2
from functools import lru_cache
import unicodedata
import zlib

COMPRESSORS = ('zlib-9', 'bz2-9')
PREPROCESSING = 'unicode-nfc-whitespace-v1'


def normalize(text):
    if not isinstance(text, str): raise ValueError('Expected text')
    value = ' '.join(unicodedata.normalize('NFC', text).split())
    if not value: raise ValueError('Empty text after preprocessing')
    return value


@lru_cache(maxsize=4096)
def compressed_length(data, compressor):
    if compressor == 'zlib-9': return len(zlib.compress(data, level=9))
    if compressor == 'bz2-9': return len(bz2.compress(data, compresslevel=9))
    raise ValueError('Unsupported compressor')


def distance(left, right, compressor='zlib-9'):
    x, y = normalize(left).encode('utf-8'), normalize(right).encode('utf-8')
    cx, cy = compressed_length(x, compressor), compressed_length(y, compressor)
    cxy, cyx = compressed_length(x + y, compressor), compressed_length(y + x, compressor)
    denominator = max(cx, cy)
    xy, yx = (cxy - min(cx, cy)) / denominator, (cyx - min(cx, cy)) / denominator
    return {'ncd_xy': xy, 'ncd_yx': yx, 'ncd_symmetric_mean': (xy + yx) / 2,
            'direction_gap': abs(xy - yx), 'C_x': cx, 'C_y': cy, 'C_xy': cxy, 'C_yx': cyx,
            'C_empty': compressed_length(b'', compressor), 'x_utf8_bytes': len(x), 'y_utf8_bytes': len(y)}


def rank(query, definitions, compressor='zlib-9'):
    rows = []
    for d in definitions:
        measure = distance(query, d['search_description'], compressor)
        rows.append({'definition_id': d['definition_id'], 'label': d['label'], **measure})
    return sorted(rows, key=lambda r: (r['ncd_symmetric_mean'], r['definition_id']))
