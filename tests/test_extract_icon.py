#!/usr/bin/env python3

import base64
import json
import textwrap
import unittest
from pathlib import Path
from typing import Any, Union
from unittest import mock
from xml.etree.ElementTree import Element

import fdroidserver.extract_icon


def compare_element(x: Element, y: Element) -> tuple[bool, str]:
    """Compare two XML Element."""
    if x.tag != y.tag:
        return False, f"Different tag:\ngot:    {x.tag}\nexpect: {y.tag}"
    if x.attrib != y.attrib:
        return False, f"Different attributes:\ngot:    {x.attrib}\nexpect: {y.attrib}"
    if len(x) != len(y):
        return (
            False,
            textwrap.dedent(
                f"""Different number of child elements:
                got:    {[c.tag for c in x]}
                expect: {[c.tag for c in y]}"""
            ),
        )
    for i in range(len(x)):
        result, msg = compare_element(x[i], y[i])
        if not result:
            return False, f"Different child {i}: {msg}"
    return True, ''


test_data_json: dict[str, dict[str, Any]] = json.loads(
    (Path(__file__).parent / 'extract_icon_testdata.json').read_text()
)
test_data: dict[str, dict[str, Element]] = {}
resources: dict[str, Union[str, bytes, Element]] = {}


def generate_element(
    tag: str = '',
    android_xmlns: bool = False,
    attrib: Union[dict[str, str], None] = None,
    child: Union[list[Element], None] = None,
    text: Union[str, None] = None,
    reference: Union[str, None] = None,
) -> Element:
    """Generate elements from test data in json.

    attrib: xml attributes.
    child: child elements.
    text: element text.
    reference: reference to other svg element.
    """
    e = Element(tag)
    if reference:
        if ref_e := test_data.get(reference):
            return ref_e['svg']
        else:
            return generate_element(
                android_xmlns=android_xmlns, **test_data_json[reference]['svg']
            )
    if attrib:
        if android_xmlns:
            e.attrib = {
                fdroidserver.extract_icon.XMLNS_ANDROID + k if android_xmlns else k: v
                for k, v in attrib.items()
            }
        else:
            e.attrib = attrib
    if child:
        for c in child:
            e.append(generate_element(android_xmlns=android_xmlns, **c))
    if text:
        e.text = text

    return e


class IconExtractor(fdroidserver.extract_icon.IconExtractor):
    def get_res_from_id(self, res_id: str) -> Union[Element, str]:
        """Override to return resource from test data."""
        if not res_id.startswith('@'):
            print(res_id)
            raise ValueError()

        res = resources[res_id]
        if isinstance(res, Element):
            self.drawables[res_id] = self.xml2str(res)

        return res


for k, v in test_data_json.items():
    if v['type'] == 'string':
        resources[f"@{k}"] = v['value']
    elif v['type'] == 'file':
        resources[f"@{k}"] = v['path']
        resources[v['path']] = base64.b64decode(v['content'])
    elif v['type'] == 'xml':
        test_data[k] = {}
        test_data[k]['drawable'] = generate_element(android_xmlns=True, **v['drawable'])
        test_data[k]['svg'] = generate_element(android_xmlns=False, **v['svg'])
        if v.get('defs'):
            test_data[k]['defs'] = {}
            for def_k, def_v in v['defs'].items():
                def_v = generate_element(android_xmlns=False, **def_v)
                def_v.set('id', def_k)
                test_data[k]['defs'][def_k] = def_v
        resources[f"@{k}"] = test_data[k]['drawable']


class IconExtractorTest(unittest.TestCase):
    def setUp(self):
        self.extractor = IconExtractor()
        self.extractor.xmlns = fdroidserver.extract_icon.XMLNS_ANDROID
        self.extractor.apkobject = mock.Mock()
        self.extractor.apkobject.get_file = resources.get

    def test_map_color(self):
        for drawable, svg in [
            ('#FF000000', '#000000FF'),
            ('@black', '#000000FF'),
            ('@linear_vector_gradient', 'url(#@linear_vector_gradient)'),
            ('?nocolor', '#00000000'),
        ]:
            self.assertEqual(self.extractor.map_color(drawable), svg)

    def test_map_size(self):
        for drawable, svg in [
            ('108dp', 100.0),
            ('90.77%', 90.77),
            ('108dip', 100.0),
            ('108sp', 100.0),
            ('1', 100.0),
            ('@adaptive_icon_size', 100.0),
        ]:
            self.assertEqual(self.extractor.map_size(drawable), svg)

    def test_map_gradient(self):
        for k, v in test_data.items():
            if k.endswith('gradient_vector'):
                result, msg = compare_element(
                    self.extractor.map_gradient(v['drawable']), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")
            elif k.endswith('gradient_shape'):
                result, msg = compare_element(
                    self.extractor.map_gradient(v['drawable'], in_shape=True), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")

    def test_map_tint(self):
        for k, v in test_data.items():
            if k.endswith('tint_vector'):
                self.extractor.reset()
                result, msg = compare_element(
                    self.extractor.map_vector(v['drawable']), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")
                for def_k in self.extractor.defs:
                    result, msg = compare_element(
                        self.extractor.defs[def_k], v['defs'][def_k]
                    )
                    self.assertTrue(result, f"{k}: defs: {def_k}: {msg}")

    def test_map_image(self):
        for k, v in test_data.items():
            if k.endswith('bitmap'):
                result, msg = compare_element(
                    self.extractor.map_image(
                        resources[
                            v['drawable'].get(
                                fdroidserver.extract_icon.XMLNS_ANDROID + 'src'
                            )
                        ]
                    ),
                    v['svg'],
                )
                self.assertTrue(result, f"{k}: {msg}")

    def test_map_transform(self):
        self.assertEqual(self.extractor.map_transform({}), '')
        self.assertEqual(
            self.extractor.map_transform(
                {
                    'rotation': '90',
                    'scaleX': '2.0',
                    'scaleY': '3.0',
                    'translateX': '100',
                    'translateY': '200',
                }
            ),
            'translate(100 200) rotate(90) scale(2.0 3.0)',
        )

    def test_map_node(self):
        for k, v in test_data.items():
            if k.endswith('node'):
                self.extractor.reset()
                result, msg = compare_element(
                    self.extractor.map_node(v['drawable']), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")
                for def_k in self.extractor.defs:
                    result, msg = compare_element(
                        self.extractor.defs[def_k], v['defs'][def_k]
                    )
                    self.assertTrue(result, f"{k}: defs: {def_k}: {msg}")

    def test_map_vector(self):
        for k, v in test_data.items():
            if k.endswith('vector'):
                self.extractor.reset()
                result, msg = compare_element(
                    self.extractor.map_vector(v['drawable']), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")
                for def_k in self.extractor.defs:
                    result, msg = compare_element(
                        self.extractor.defs[def_k], v['defs'][def_k]
                    )
                    self.assertTrue(result, f"{k}: defs: {def_k}: {msg}")

    def test_map_resources(self):
        for k, v in test_data.items():
            if k.endswith('resources'):
                self.extractor.reset()
                result, msg = compare_element(
                    self.extractor.map_resources(v['drawable']), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")
                for def_k in self.extractor.defs:
                    result, msg = compare_element(
                        self.extractor.defs[def_k], v['defs'][def_k]
                    )
                    self.assertTrue(result, f"{k}: defs: {def_k}: {msg}")

    def test_map_shape(self):
        for k, v in test_data.items():
            if k.endswith('shape'):
                self.extractor.reset()
                result, msg = compare_element(
                    self.extractor.map_shape(v['drawable']), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")
                for def_k in self.extractor.defs:
                    result, msg = compare_element(
                        self.extractor.defs[def_k], v['defs'][def_k]
                    )
                    self.assertTrue(result, f"{k}: defs: {def_k}: {msg}")

    def test_map_inset(self):
        for k, v in test_data.items():
            if k.endswith('inset'):
                self.extractor.reset()
                result, msg = compare_element(
                    self.extractor.map_inset(v['drawable']), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")
                for def_k in self.extractor.defs:
                    result, msg = compare_element(
                        self.extractor.defs[def_k], v['defs'][def_k]
                    )
                    self.assertTrue(result, f"{k}: defs: {def_k}: {msg}")

    def test_map_selector(self):
        for k, v in test_data.items():
            if k.endswith('selector'):
                self.extractor.reset()
                result, msg = compare_element(
                    self.extractor.map_selector(v['drawable']), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")
                for def_k in self.extractor.defs:
                    result, msg = compare_element(
                        self.extractor.defs[def_k], v['defs'][def_k]
                    )
                    self.assertTrue(result, f"{k}: defs: {def_k}: {msg}")

    def test_map_layer_list(self):
        for k, v in test_data.items():
            if k.endswith('layer_list'):
                self.extractor.reset()
                result, msg = compare_element(
                    self.extractor.map_layer_list(v['drawable']), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")
                for def_k in self.extractor.defs:
                    result, msg = compare_element(
                        self.extractor.defs[def_k], v['defs'][def_k]
                    )
                    self.assertTrue(result, f"{k}: defs: {def_k}: {msg}")

    def test_map_adaptive_icon(self):
        for k, v in test_data.items():
            if k.endswith('adaptive_icon'):
                self.extractor.reset()
                result, msg = compare_element(
                    self.extractor.map_adaptive_icon(v['drawable']), v['svg']
                )
                self.assertTrue(result, f"{k}: {msg}")
                for def_k in self.extractor.defs:
                    result, msg = compare_element(
                        self.extractor.defs[def_k], v['defs'][def_k]
                    )
                    self.assertTrue(result, f"{k}: defs: {def_k}: {msg}")
