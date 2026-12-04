"""Living-world AI stategraphs: the XML sources in miscload.big and their compiled .stategraph form.

A compiled stategraph is the XML element tree with includes expanded and comments dropped, written
depth first: tag NUL, big-endian u32 attribute count, per attribute name NUL value NUL and 5
bytes (value_bytes: float value, true flag), a u32 child count, then the children. Checked by reproducing Skate 3's own Pedestrian.stategraph
from its Pedestrian.xml (tools/test_stategraph.py).
"""
from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET


def expand(text: str, read, base: str):
    """Parse an XML source and inline every <include filename=.../> (paths relative to base)."""
    def fragment(source):
        # Include files may hold several top-level elements; the XML declaration is dropped.
        source = re.sub(r'<\?xml[^>]*\?>', '', source)
        return list(ET.fromstring('<fragment>' + source + '</fragment>'))

    def walk(node):
        out = []
        for child in list(node):
            if child.tag == 'include':
                name = child.get('filename').replace('\\', '/')
                for inner in fragment(read(base + name)):
                    out.append(walk(inner))
            else:
                out.append(walk(child))
        node[:] = out
        return node

    roots = fragment(text)
    if len(roots) != 1:
        raise ValueError(f'stategraph source has {len(roots)} top-level elements')
    return walk(roots[0])


def value_bytes(value: str) -> bytes:
    """The 5 bytes after each attribute: its value as a float (0 if not numeric), then 1 for 'true'."""
    try:
        number = float(value)
    except ValueError:
        number = 0.0
    return struct.pack('>fB', number, value.strip().lower() == 'true')


def compile_tree(root) -> bytes:
    out = bytearray()

    def emit(node):
        out.extend(node.tag.encode('ascii') + b'\0')
        attrs = list(node.attrib.items())
        out.extend(struct.pack('>I', len(attrs)))
        for k, v in attrs:
            out.extend(k.encode('ascii') + b'\0' + v.encode('ascii') + b'\0' + value_bytes(v))
        out.extend(struct.pack('>I', len(node)))
        for child in node:
            emit(child)

    emit(root)
    return bytes(out)


def parse(data: bytes):
    """Compiled stategraph -> ElementTree element (for diffs and checks)."""
    pos = 0

    def cstr():
        nonlocal pos
        end = data.index(b'\0', pos)
        s = data[pos:end].decode('ascii')
        pos = end + 1
        return s

    def node():
        nonlocal pos
        tag = cstr()
        n = struct.unpack_from('>I', data, pos)[0]
        pos += 4
        attrs = {}
        for _ in range(n):
            k = cstr()
            attrs[k] = cstr()
            if data[pos:pos + 5] != value_bytes(attrs[k]):
                raise ValueError(f'attribute {k}="{attrs[k]}" of {tag}: value bytes {data[pos:pos + 5].hex()}')
            pos += 5
        count = struct.unpack_from('>I', data, pos)[0]
        pos += 4
        e = ET.Element(tag, attrs)
        for _ in range(count):
            e.append(node())
        return e

    root = node()
    if pos != len(data):
        raise ValueError(f'{len(data) - pos} trailing bytes in stategraph')
    return root
