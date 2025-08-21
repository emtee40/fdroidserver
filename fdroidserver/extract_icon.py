#!/usr/bin/env python3
#
# extract_icon.py - part of the FDroid server tools
# Copyright (C) 2025, linsui
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

"""Extract icons from APK.

This module provides tools to extract icons from APK files. Drawable icons are converted
to SVG and then PNG.
"""

import base64
import logging
import subprocess
from argparse import ArgumentParser
from pathlib import Path
from typing import Literal, Union
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

try:
    # these were moved in androguard 4.0
    from androguard.core.apk import APK
    from androguard.core.axml import ARSCParser, ARSCResTableConfig, AXMLPrinter
except ImportError:
    from androguard.core.bytecodes.apk import APK
    from androguard.core.bytecodes.axml import (
        ARSCParser,
        ARSCResTableConfig,
        AXMLPrinter,
    )

from . import common

XMLNS_ANDROID = '{http://schemas.android.com/apk/res/android}'

NO_COLOR = "#00000000"

ADAPTIVE_ICON_SIZE = 108.0


class IconExtractionException(Exception):
    """Exception for icon extraction."""

    pass


class ResourceResolverWithFramework(ARSCParser.ResourceResolver):
    """A resolver supporting resolve resources in freamework."""

    def __init__(
        self,
        android_resources: ARSCParser,
        framework_resources: Union[ARSCParser, None],
        config: Union[ARSCResTableConfig, None] = None,
    ):
        """Initialize a ResourceResolver with a framework resource."""
        super(ResourceResolverWithFramework, self).__init__(android_resources, config)
        self.framework_resources: Union[ARSCParser, None] = framework_resources

    def _resolve_into_result(
        self,
        result: list[tuple[ARSCResTableConfig, str]],
        res_id: int,
        config: Union[ARSCResTableConfig, None],
    ):
        configs = self.resources.get_res_configs(res_id, config)
        if not configs and self.framework_resources:
            configs = self.framework_resources.get_res_configs(res_id, config)

        for config, ate in configs:
            self.put_ate_value(result, ate, config)


class IconExtractor:
    """Extract icons from APK."""

    def __init__(self):
        """Initialize a IconExtractor."""
        self.apkobject: Union[APK, None] = None
        self.arsc: Union[ARSCParser, None] = None
        self.framework_res_apk: Union[APK, None] = None
        self.framework_res_arsc: Union[ARSCParser, None] = None
        self.xmlns: str = XMLNS_ANDROID
        self.defs: dict[str, Element] = {}
        self.drawables: dict[str, bytes] = {}
        self.svg2png: Literal['resvg', 'cairosvg', 'no'] = 'resvg'
        self.dpi: int = 640
        self.id_count: int = 0

    def reset(self):
        """Reset status for new APK."""
        self.id_count = 0
        self.defs = {}
        self.drawables = {}
        self.xmlns = XMLNS_ANDROID

    def load_framework_res(self, framework_res_apkfile: str):
        """Load framework-res.apk file."""
        self.framework_res_apk = common.get_androguard_APK(framework_res_apkfile)
        self.framework_res_arsc = self.framework_res_apk.get_android_resources()

    def load_apk(self, apkfile: str) -> str:
        """Load APK file to extract icons."""
        self.apkobject = common.get_androguard_APK(apkfile)
        self.reset()
        if not self.apkobject.is_valid_APK():
            logging.error(f"Invalid APK: {apkfile}")
            raise IconExtractionException()

        return self.apkobject.get_package()

    @staticmethod
    def xml2str(xml: Element) -> bytes:
        """Convert XML element to string with indend."""
        ElementTree.indent(xml)
        return ElementTree.tostring(xml)

    def add_to_defs(self, svg: Element, id: Union[str, None] = None) -> str:
        """Add an SVG element to defs.

        If id is not provided a incremental one is generated.
        """
        if not id:
            id = svg.get('id')
        if not id:
            id = f"FD{self.id_count:06X}"
            self.id_count += 1
        svg.set('id', id)
        self.defs[id] = svg
        return id

    def set_svg2png(self, svg2png: Literal['resvg', 'cairosvg', 'no']):
        """Set svg2png method."""
        self.svg2png = svg2png

    def set_dpi(self, dpi: int):
        """Set DPI of the PNG."""
        self.dpi = dpi

    def map_drawable(self, drawable: Element) -> Element:
        """Map a drawable to an SVG element."""
        if drawable.tag == 'adaptive-icon':
            return self.map_adaptive_icon(drawable)
        elif drawable.tag == 'vector':
            return self.map_vector(drawable)
        elif drawable.tag == 'gradient':
            return self.map_gradient(drawable)
        elif drawable.tag == 'layer-list':
            return self.map_layer_list(drawable)
        elif drawable.tag == 'selector':
            return self.map_selector(drawable)
        elif drawable.tag == 'color':
            return self.map_color_drawable(drawable)
        elif drawable.tag == 'shape':
            return self.map_shape(drawable)
        elif drawable.tag == 'bitmap':
            return self.map_bitmap(drawable)
        elif drawable.tag == 'inset':
            return self.map_inset(drawable)
        elif drawable.tag == 'resources':
            return self.map_resources(drawable)
        else:
            logging.error(f"Unsupported drawable vector type: {drawable.tag}")
            logging.error(self.xml2str(drawable))
            raise IconExtractionException

    def map_color_drawable(self, drawable: Element) -> Element:
        """Map a color drawable to an SVG element."""
        if color := drawable.get(self.xmlns + 'color'):
            if color[0] == "@":
                color = self.get_res_from_id(color)
            if isinstance(color, str):
                return self.map_color_to_rect(self.map_color(color))
            else:
                logging.error(
                    f"Unsupported src of bitmap drawable: {self.xml2str(color)}"
                )
                raise IconExtractionException()
        else:
            logging.error(f"Unsupported color drawable: {self.xml2str(drawable)}")
            raise IconExtractionException()

    def map_bitmap(self, drawable: Element) -> Element:
        """Map a bitmap drawable to an SVG element."""
        if src := drawable.get(self.xmlns + 'src'):
            path = self.get_res_from_id(src)
            if isinstance(path, str):
                return self.map_image(path)
            else:
                logging.error(
                    f"Unsupported src of bitmap drawable: {self.xml2str(path)}"
                )
                raise IconExtractionException()
        else:
            logging.error(f"Unsupported bitmap drawable: {self.xml2str(drawable)}")
            raise IconExtractionException()

    def map_adaptive_icon(self, drawable: Element) -> Element:
        """Map an adaptive-icon drawable to an SVG element."""
        svg = Element('svg')

        svg.set('viewBox', f"0 0 {ADAPTIVE_ICON_SIZE} {ADAPTIVE_ICON_SIZE}")

        for tag in ['background', 'foreground']:
            if (item := drawable.find(tag)) is not None:
                if res_id := item.get(self.xmlns + 'drawable'):
                    if res_id.startswith('@'):
                        # Theme-dependent attr resource starts with '?' which depends on
                        # the runtime theme
                        child = self.map_res_to_drawable(res_id)
                    elif res_id.startswith('?'):
                        continue
                    else:
                        logging.error(
                            f"""Unsupported {tag} in adaptive-icon drawable: {
                                self.xml2str(item)
                            }"""
                        )
                        raise IconExtractionException()
                elif len(item) == 1:
                    child = self.map_drawable(item[0])
                else:
                    logging.error(
                        f"""Unsupported {tag} in adaptive-icon drawable: {
                            self.xml2str(item)
                        }"""
                    )
                    raise IconExtractionException()

                # In adaptive-icon the foreground and background are scaled to fill the
                # viewport
                child.set('width', self.format_size(100))
                child.set('height', self.format_size(100))
                child.set('preserveAspectRatio', 'none')
                svg.append(child)

        return svg

    def map_vector(self, drawable: Element) -> Element:
        """Map a vector drawable to an SVG element.

        See https://developer.android.com/reference/android/graphics/drawable/VectorDrawable.
        """
        # TODO: Support autoMirrored feature
        svg = Element('svg')

        if width := drawable.get(self.xmlns + "width"):
            svg.set('width', self.format_size(self.map_size(width)))
        else:
            svg.set('width', self.format_size(100))

        if height := drawable.get(self.xmlns + "width"):
            svg.set('height', self.format_size(self.map_size(height)))
        else:
            svg.set('height', self.format_size(100))

        for vd_node in drawable:
            svg.append(self.map_node(vd_node))
        # Add ADAPTIVE_ICON_SIZE as the default value because some weird APK has
        # drawables without the viewport set. This doesn't make sense but without it SVG
        # can't be rendered.
        svg.set(
            'viewBox',
            f"""0 0 {
                float(drawable.get(self.xmlns + 'viewportWidth', ADAPTIVE_ICON_SIZE))
            } {
                float(drawable.get(self.xmlns + 'viewportHeight', ADAPTIVE_ICON_SIZE))
            }""",
        )
        if alpha := drawable.get(self.xmlns + 'alpha'):
            svg.set('opacity', alpha)

        if tint := drawable.get(self.xmlns + 'tint'):
            # Don't render tint if it's a runtime value
            if not tint.startswith('?'):
                tint_mode = drawable.get(self.xmlns + 'tintMode')
                svg.set(
                    'filter',
                    f"url(#{self.add_to_defs(self.map_tint(tint, tint_mode))})",
                )

        return svg

    def map_layer_list(self, drawable: Element) -> Element:
        """Map a layer-list drawable to an SVG element.

        See https://developer.android.com/guide/topics/resources/drawable-resource.
        """
        # See core/res/res/values/attrs.xml in platform_frameworks_base.
        GRAVITY_MAP = {
            0x30: "top",
            0x50: "bottom",
            0x03: "left",
            0x05: "right",
            0x10: "center_vertical",
            0x70: "fill_vertical",
            0x01: "center_horizontal",
            0x07: "fill_horizontal",
            0x11: "center",
            0x77: "fill",
            0x80: "clip_vertical",
            0x08: "clip_horizontal",
            0x00800003: "start",
            0x00800005: "end",
        }

        svg = Element('g')
        for item in drawable:
            if item.tag == 'item':
                child = Element('svg')
                width = self.format_size(100)
                height = self.format_size(100)
                if gravity := item.get(self.xmlns + 'gravity'):
                    if gravity := GRAVITY_MAP.get(int(gravity, 0)) == 'center':
                        width = self.map_size(item.get(self.xmlns + 'width', '100%'))
                        height = self.map_size(item.get(self.xmlns + 'height', '100%'))
                        child.set('x', f"{50 - width / 2}")
                        child.set('y', f"{50 - height / 2}")
                        width = self.format_size(width)
                        height = self.format_size(height)
                    else:
                        logging.error(f"Unsupported gravity: {gravity}")
                else:
                    # TODO: Also support bottom and right
                    top = self.map_size(item.get(self.xmlns + 'top', '0%'))
                    left = self.map_size(item.get(self.xmlns + 'left', '0%'))
                    child.set('x', self.format_size(left))
                    child.set('y', self.format_size(top))

                    width = self.format_size(100)
                    height = self.format_size(100)
                if res_id := item.get(self.xmlns + 'drawable'):
                    child.append(self.map_res_to_drawable(res_id))
                else:
                    child.append(self.map_drawable(item[0]))

                child.set('width', width)
                child.set('height', height)
                svg.append(child)
        return svg

    def map_selector(self, drawable: Element) -> Element:
        """Map a selector drawable to an SVG element.

        See https://developer.android.com/guide/topics/resources/drawable-resource.
        """
        for item in drawable:
            if item.tag == 'item':
                if res_id := item.get(self.xmlns + 'drawable'):
                    return self.map_res_to_drawable(res_id)
                else:
                    return self.map_drawable(item[0])
            else:
                logging.error(
                    f"Unsupported selector drawable: {self.xml2str(drawable)}"
                )
                raise IconExtractionException
        else:
            logging.error(f"Unsupported selector drawable: {self.xml2str(drawable)}")
            raise IconExtractionException

    def map_shape(self, drawable: Element) -> Element:
        """Map a shape drawable to an SVG element.

        See https://developer.android.com/guide/topics/resources/drawable-resource.
        """
        # See core/res/res/values/attrs.xml in platform_frameworks_base.
        shape = drawable.get(self.xmlns + 'shape', '0')
        if shape == '0':  # rectangle
            svg = self.map_color_to_rect(NO_COLOR)
            for item in drawable:
                if item.tag == 'solid':
                    svg.set(
                        'fill', self.map_color(item.get(self.xmlns + 'color', NO_COLOR))
                    )
                elif item.tag == 'gradient':
                    id = self.add_to_defs(self.map_gradient(item, in_shape=True))
                    svg.set('fill', f"url(#{id})")
                elif item.tag == 'size':
                    for k in ('width', 'height'):
                        if v := item.get(self.xmlns + k):
                            svg.set(
                                k,
                                self.format_size(self.map_size(v)),
                            )
                        else:
                            logging.error(
                                f"""Unsupported size item in shape drawable: {
                                    self.xml2str(item)
                                }"""
                            )
                            raise IconExtractionException()
                elif item.tag == 'corners':
                    if radius := item.get(self.xmlns + 'radius'):
                        svg.set(
                            'rx',
                            self.format_size(self.map_size(radius)),
                        )
                    else:
                        logging.error(
                            f"""Unsupported corners item in shape drawable: {
                                self.xml2str(item)
                            }"""
                        )
                        raise IconExtractionException()
                else:
                    logging.warning(
                        f"""Unsupported item for rectangle shape drawable: {
                            self.xml2str(item)
                        }"""
                    )
        elif shape == '1':  # oval
            color = NO_COLOR
            width = 100
            height = 100
            for item in drawable:
                if item.tag == 'solid':
                    color = self.map_color(item.get(self.xmlns + 'color', NO_COLOR))
                elif item.tag == 'gradient':
                    id = self.add_to_defs(self.map_gradient(item, in_shape=True))
                    color = f"url(#{id})"
                elif item.tag == 'size':
                    if (w := item.get(self.xmlns + 'width')) and (
                        h := item.get(self.xmlns + 'height')
                    ):
                        width = self.map_size(w)
                        height = self.map_size(h)
                    else:
                        logging.error(
                            f"""Unsupported size item in shape drawable: {
                                self.xml2str(item)
                            }"""
                        )
                        raise IconExtractionException()
            svg = Element('ellipse')
            svg.set('fill', color)
            svg.set('rx', self.format_size(width / 2))
            svg.set('ry', self.format_size(height / 2))
            svg.set('cx', self.format_size(width / 2))
            svg.set('cy', self.format_size(height / 2))
        elif shape == '2':  # line
            svg = Element('line')
            # Line shape in drawable is horizontal over the width of the view so set a
            # larger width in case it's rotated
            svg.set('x1', self.format_size(-100))
            svg.set('x2', self.format_size(200))
            color = NO_COLOR
            for item in drawable:
                if item.tag == 'stroke':
                    color = self.map_color(item.get(self.xmlns + 'color', NO_COLOR))
                    if width := item.get(self.xmlns + 'width'):
                        svg.set(
                            'stroke-width',
                            self.format_size(self.map_size(width)),
                        )
                    else:
                        logging.error(
                            f"""Unsupported stroke item in shape drawable: {
                                self.xml2str(item)
                            }"""
                        )
                        raise IconExtractionException()
                    dash_gap = item.get(self.xmlns + 'dashGap')
                    dash_width = item.get(self.xmlns + 'dashWidth')
                    if dash_gap and dash_width:
                        svg.set(
                            'stroke-dasharray',
                            f"{self.map_size(dash_width)} {self.map_size(dash_gap)}",
                        )
                elif item.tag == 'gradient':
                    id = self.add_to_defs(self.map_gradient(item, in_shape=True))
                    color = f"url(#{id})"
                elif item.tag == 'size':
                    # size should be ignored in line shape. It doesn't have effect
                    continue
            svg.set('stroke', color)
        elif shape == '3':  # ring
            logging.error(f"Unsupported shape: ring {self.xml2str(drawable)}")
            raise IconExtractionException
        else:
            logging.error(f"Invalid shape: {shape} {self.xml2str(drawable)}")
            raise IconExtractionException

        return svg

    def map_inset(self, drawable: Element) -> Element:
        """Map a inset drawable to an SVG element.

        See https://developer.android.com/guide/topics/resources/drawable-resource.
        """
        inner = Element('svg')
        inner.set('viewBox', f"0 0 {ADAPTIVE_ICON_SIZE} {ADAPTIVE_ICON_SIZE}")

        inset = drawable.get(self.xmlns + 'inset', '0')
        left = self.map_size(drawable.get(self.xmlns + 'insetLeft', inset))
        right = self.map_size(drawable.get(self.xmlns + 'insetRight', inset))
        top = self.map_size(drawable.get(self.xmlns + 'insetTop', inset))
        bottom = self.map_size(drawable.get(self.xmlns + 'insetBottom', inset))

        inner.set('x', self.format_size(left))
        inner.set('y', self.format_size(top))
        inner.set('width', self.format_size(100 - left - right))
        inner.set('height', self.format_size(100 - top - bottom))

        if res_id := drawable.get(self.xmlns + 'drawable'):
            item = self.map_res_to_drawable(res_id)
            item.set('width', '100%')
            item.set('height', '100%')
            inner.append(item)
        for item in drawable:
            item = self.map_drawable(item)
            item.set('width', '100%')
            item.set('height', '100%')
            inner.append(item)

        svg = Element('svg')
        svg.set('viewBox', f"0 0 {ADAPTIVE_ICON_SIZE} {ADAPTIVE_ICON_SIZE}")
        svg.append(inner)

        return svg

    def map_resources(self, drawable: Element) -> Element:
        """Map a resources xml to color.

        See https://developer.android.com/guide/topics/resources/providing-resources.
        """
        if (
            len(drawable) == 1
            and drawable[0].tag == 'color'
            and (color := drawable[0].text)
        ):
            return self.map_color_to_rect(self.map_color(color))
        else:
            logging.error(
                f"Unsupported item in resources drawable: {self.xml2str(drawable)}"
            )
            raise IconExtractionException

    def map_res_to_drawable(self, res_id: str) -> Element:
        """Map a resource to a drawable."""
        res = self.get_res_from_id(res_id)

        if isinstance(res, str):
            if res.startswith('#'):
                svg = self.map_color_to_rect(self.map_color(res))
            else:
                svg = self.map_image(res)
        else:
            svg = self.map_drawable(res)

        svg.set('id', res_id)

        return svg

    def get_res_from_id(self, res_id: str) -> Union[Element, str]:
        """Get the resource from resource id.

        For drawable resource the XML element is returned.
        For color resource the value is returned.
        For image resource the path is returned.
        """
        res_id_int, package = ARSCParser.parse_id(res_id)
        resolver = ResourceResolverWithFramework(self.arsc, self.framework_res_arsc)
        if res_configs := resolver.resolve(res_id_int):
            res_configs = sorted(
                res_configs,
                key=lambda config_res_list: (res_configs[0].screenType & 0xFFFF0000)
                >> 16,
                reverse=True,
            )

            res = res_configs[0][1]
            # TODO: check res_type to return bitmap
        else:
            if self.framework_res_arsc:
                logging.error(
                    f"Resource {res_id} not found. Please load a framework-res.apk and retry."
                )
            else:
                logging.error(f"Resource {res_id} not found.")
            raise IconExtractionException()

        if res.split('.')[-1] == 'xml':
            apkobject = (
                self.framework_res_apk if package == 'android' else self.apkobject
            )
            if not apkobject:
                raise IconExtractionException()
            res = AXMLPrinter(apkobject.get_file(res)).get_xml_obj()
            self.drawables[res_id] = self.xml2str(res)

        return res

    def map_color(self, vd_color: str) -> str:
        """Map the color in attributes.

        This handles the color format transformation and resource resolution.
        """
        if vd_color[0] == '#':
            return '#' + vd_color[3:] + vd_color[1:3]
        elif vd_color[0] == '@':
            res = self.get_res_from_id(vd_color)
            if isinstance(res, str):
                return self.map_color(res)
            else:
                self.add_to_defs(self.map_drawable(res), vd_color)
                return f"url(#{vd_color})"
        elif vd_color[0] == '?':
            return NO_COLOR
        else:
            logging.error(f"Unsupported color: {vd_color}")
            raise IconExtractionException

    def map_color_to_rect(self, color: str) -> Element:
        """Map a color to a rect element generally as the background.

        This is supported better than color stype attribute.
        """
        svg = Element('rect')
        svg.set('fill', color)
        svg.set('width', self.format_size(100))
        svg.set('height', self.format_size(100))

        return svg

    def map_transform(self, trans_dict: dict[str, str]) -> str:
        """Build transform attribute from a dict.

        The transformations are defined in the same coordinates as the viewport.
        And the transformations are applied in the order of scale, rotate then
        translate. In SVG, if a list of transforms is provided, then the net effect is
        as if each transform had been specified separately in the order provided,
        which means the transforms are applied from right to left.
        """
        trans_list: list[str] = []

        if trans_dict.get('scaleX') or trans_dict.get('scaleY'):
            trans_list.append(
                f'scale({trans_dict.get("scaleX", 1)} {trans_dict.get("scaleY", 1)})'
            )

        if trans_dict.get('rotation'):
            trans_list.append(f'rotate({trans_dict["rotation"]})')

        if trans_dict.get('translateX') or trans_dict.get('translateY'):
            trans_list.append(
                f"""translate({trans_dict.get("translateX", 0)} {
                    trans_dict.get("translateY", 0)
                })"""
            )

        trans_list.reverse()

        return ' '.join(trans_list)

    def map_tint(self, tint: str, tint_mode: Union[str, None]) -> Element:
        """Map tint to SVG filter."""

        def generate_matrix(
            sa: float,
            sc: list[float],
            saDaRa: int = 0,
            saRa: int = 0,
            daRa: int = 0,
            scDcRc: int = 0,
            saDcRc: int = 0,
            scDaRc: int = 0,
            scRc: int = 0,
            dcRc: int = 0,
        ) -> str:
            matrix: list[float] = [0] * 20
            matrix[0], matrix[6], matrix[12] = [
                scDcRc * x + saDcRc * sa + dcRc for x in sc
            ]
            matrix[3], matrix[8], matrix[13] = [scDaRc * x for x in sc]
            matrix[4], matrix[9], matrix[14] = [scRc * x for x in sc]
            matrix[18] = saDaRa * sa + daRa
            matrix[19] = saRa * sa

            return ' '.join([f"{float(x)}" for x in matrix])

        # See core/res/res/values/attrs.xml in platform_frameworks_base.
        TINT_MODE_MAP = {
            # src_over: [Sa + (1 - Sa)*Da, Rc = Sc + (1 - Sa)*Dc]
            '3': {
                'saRa': 1,
                'daRa': 1,
                'saDaRa': -1,
                'scRc': 1,
                'dcRc': 1,
                'saDcRc': -1,
            },
            # src_in: [Sa * Da, Sc * Da]
            '5': {'saDaRa': 1, 'scDaRc': 1},
            # src_atop: [Da, Sc * Da + (1 - Sa) * Dc]
            '9': {'daRa': 1, 'scDaRc': 1, 'dcRc': 1, 'saDcRc': -1},
            # multiply: [Sa * Da, Sc * Dc]
            '14': {'saDaRa': 1, 'scDcRc': 1},
            # screen: [Sa + Da - Sa * Da, Sc + Dc - Sc * Dc]
            '15': {
                'saRa': 1,
                'daRa': 1,
                'saDaRa': -1,
                'scRc': 1,
                'dcRc': 1,
                'scDcRc': -1,
            },
            # Saturate(S + D)
            '16': {'saRa': 1, 'daRa': 1, 'scRc': 1, 'dcRc': 1},
        }
        tint_mode = tint_mode or '5'

        tint = self.map_color(tint)
        sc = [int(color, 16) / 255 for color in [tint[1:3], tint[3:5], tint[5:7]]]
        sa = int(tint[7:], 16) / 255

        filter = Element('filter')
        matrix = Element('feColorMatrix')
        matrix_value = TINT_MODE_MAP.get(tint_mode)
        if not matrix_value:
            logging.error(f"Unsupported tint mode: {tint_mode}")
            raise IconExtractionException()
        matrix.set('values', generate_matrix(sa, sc, **matrix_value))
        matrix.set('type', 'matrix')
        filter.append(matrix)

        return filter

    def map_size(self, size: str) -> float:
        """Map size in drawable to percentage.

        Adaptive icon requires every layer has 108dp width and height. Sometimes the
        size use dp as the unit which is not supported in SVG. A float is returned for
        the convenience of calculation.
        """
        if size.startswith('@'):
            res = self.get_res_from_id(size)
            if isinstance(res, str):
                return self.map_size(res)
            else:
                logging.error(f"Unsupported size: {self.xml2str(res)}")
                raise IconExtractionException()
        if size.endswith('%'):
            try:
                return float(size[:-1])
            except Exception:
                logging.error(f"Invalid size: {size}")
        elif size.endswith('%p'):
            # %p suffix provides a size relative to some parent container
            try:
                return float(size[:-2])
            except Exception:
                logging.error(f"Invalid size: {size}")
        elif size.endswith('dp') or size.endswith('sp'):
            try:
                return 100 * float(size[:-2]) / ADAPTIVE_ICON_SIZE
            except Exception:
                logging.error(f"Invalid size: {size}")
        elif size.endswith('dip'):
            try:
                return 100 * float(size[:-3]) / ADAPTIVE_ICON_SIZE
            except Exception:
                logging.error(f"Invalid size: {size}")
        else:
            try:
                return 100 * float(size)
            except Exception:
                logging.error(f"Unsupported size: {size}")
        raise IconExtractionException()

    def format_size(self, size: Union[float, int]) -> str:
        """Format the size to a percentage string.

        This is used to make the output more consistent.
        """
        return f"{size:.6f}%"

    def map_gradient(self, drawable: Element, in_shape: bool = False) -> Element:
        """Map a gradient drawable or gradient item in shape drawable to an SVG element.

        See https://developer.android.google.cn/reference/android/graphics/drawable/VectorDrawable#gradient-support
        for gradient in vector drawable. See https://developer.android.google.cn/reference/android/graphics/drawable/GradientDrawable.html
        for gradient in shape drawable.
        """
        ATTRS_KEY_MAP = {
            'startX': 'x1',
            'startY': 'y1',
            'endX': 'x2',
            'endY': 'y2',
            'centerX': 'cx',
            'centerY': 'cy',
            'gradientRadius': 'r',
        }

        # See core/res/res/values/attrs.xml in platform_frameworks_base.
        TILE_MODE_MAP = {
            '0': 'pad',  # clamp
            '1': 'repeat',  # repeat
            '2': 'reflect',  # mirror
        }

        gradient_type = drawable.get(self.xmlns + 'type', '0')
        # See core/res/res/values/attrs.xml in platform_frameworks_base.
        if gradient_type == '0':
            svg = Element('linearGradient')
        elif gradient_type == '1':
            svg = Element('radialGradient')
        else:
            # Sweep gradient is not supported in SVG
            logging.warning(f"Unsupported gradient type: {gradient_type}")
            raise IconExtractionException

        if not in_shape:
            svg.set('gradientUnits', 'userSpaceOnUse')

        for k, v in drawable.items():
            k = k.split('}')[1]
            if ATTRS_KEY_MAP.get(k):
                svg.set(
                    ATTRS_KEY_MAP[k],
                    self.format_size(self.map_size(v)) if in_shape else v,
                )

        if (
            in_shape
            and gradient_type == '0'
            and (angle := drawable.get(self.xmlns + 'angle'))
        ):
            # Gradient in shape drawable use angle instead of coordinates of the start
            # and end. Angle is also set in vector drawable but it's always 0 and
            # doesn't take effect.
            x1, y1, x2, y2 = map(
                lambda n: str(float((float(angle) / 45 + n) % 8 > 4)), (2, 4, 6, 0)
            )
            for k, v in zip(('x1', 'y1', 'x2', 'y2'), (x1, y1, x2, y2)):
                svg.set(k, v)

        has_color_item = False
        for item in drawable:
            if item.tag == 'item':
                has_color_item = True
                stop = Element('stop')
                if offset := item.get(self.xmlns + 'offset'):
                    stop.set('offset', offset)
                if color := item.get(self.xmlns + 'color'):
                    stop.set('stop-color', self.map_color(color))
                svg.append(stop)
        if not has_color_item:
            if color := drawable.get(self.xmlns + 'startColor'):
                stop = Element('stop')
                stop.set('offset', '0.0')
                stop.set('stop-color', self.map_color(color))
                svg.append(stop)
            if color := drawable.get(self.xmlns + 'centerColor'):
                stop = Element('stop')
                stop.set('offset', '0.5')
                stop.set('stop-color', self.map_color(color))
                svg.append(stop)
            if color := drawable.get(self.xmlns + 'endColor'):
                stop = Element('stop')
                stop.set('offset', '1.0')
                stop.set('stop-color', self.map_color(color))
                svg.append(stop)

        if tile_mode := drawable.get(self.xmlns + 'tileMode'):
            svg.set('spreadMethod', TILE_MODE_MAP[tile_mode])

        return svg

    def map_image(self, path: str) -> Element:
        """Map an image file to an SVG image element with base64 string."""
        file_type = path.split('.')[-1]
        if file_type == 'jpg':
            file_type = 'jpeg'
        if not self.apkobject:
            raise IconExtractionException()
        res = self.apkobject.get_file(path)
        svg = Element('image')
        svg.set(
            'href',
            f"data:image/{file_type};base64,{base64.b64encode(res).decode()}",
        )
        svg.set('width', self.format_size(100))
        svg.set('height', self.format_size(100))

        return svg

    def map_node(self, vd_node: Element) -> Element:
        """Map a node in vector drawable to a node in SVG."""
        # trimPathStart, trimPathEnd, trimPathOffset are not supported in SVG and they
        # are mostly used for animation
        ATTRS_KEY_MAP = {
            'pathData': 'd',
            'fillColor': 'fill',
            'strokeColor': 'stroke',
            'strokeWidth': 'stroke-width',
            'strokeAlpha': 'stroke-opacity',
            'fillAlpha': 'fill-opacity',
            'strokeLineCap': 'stroke-linecap',
            'strokeLineJoin': 'stroke-linejoin',
            'strokeMiterLimit': 'stroke-miterlimit',
            'fillType': 'fill-rule',
        }

        # See core/res/res/values/attrs.xml in platform_frameworks_base.
        STROKE_LINE_CAP_MAP = {
            '0': 'butt',
            '1': 'round',
            '2': 'square',
        }
        STROKE_LINE_JOIN_MAP = {
            '0': 'miter',
            '1': 'round',
            '2': 'bevel',
        }
        FILL_TYPE_MAP = {
            '0': 'nonzero',
            '1': 'evenodd',
        }

        ATTRS_VALUE_MAP = {
            'fillColor': self.map_color,
            'strokeColor': self.map_color,
            'fillType': FILL_TYPE_MAP.get,
            'strokeLineCap': STROKE_LINE_CAP_MAP.get,
            'strokeLineJoin': STROKE_LINE_JOIN_MAP.get,
        }

        # SVG has different default values
        DEFALUT_VALUE_MAP = {
            'fillColor': NO_COLOR,
            'strokeColor': NO_COLOR,
        }

        if vd_node.tag == 'group':
            TRANSFORM = [
                'rotation',
                'scaleX',
                'scaleY',
                'translateX',
                'translateY',
            ]
            svg_node = Element('g')

            transform: dict[str, str] = dict()

            for k, v in vd_node.items():
                k = k.split('}')[1]
                if k in TRANSFORM:
                    transform[k] = v
                else:
                    if ATTRS_KEY_MAP.get(k):
                        svg_node.set(ATTRS_KEY_MAP[k], v)

            # SVG doesn't support pivot so use translate twice instead.
            pivot_x = vd_node.get('pivotX', 0)
            pivot_y = vd_node.get('pivotY', 0)
            if pivot_x or pivot_y:
                svg_node.set('transform-origin', f"{pivot_x} {pivot_y}")

            if transform:
                svg_node.set('transform', self.map_transform(transform))

            for vd_child in vd_node:
                svg_child = self.map_node(vd_child)
                if svg_child.tag == 'clipPath':
                    svg_node.set('clip-path', f'url(#{self.add_to_defs(svg_child)})')
                else:
                    svg_node.append(svg_child)

        elif vd_node.tag == 'path':
            svg_node = Element('path')

            for k, v in DEFALUT_VALUE_MAP.items():
                svg_node.set(ATTRS_KEY_MAP[k], v)

            for k, v in vd_node.items():
                k = k.split('}')[1]
                svg_attr_name = ATTRS_KEY_MAP.get(k)
                if svg_attr_name:
                    if mapper := ATTRS_VALUE_MAP.get(k):
                        if mapped_v := mapper(v):
                            svg_node.set(svg_attr_name, mapped_v)
                        else:
                            logging.error(f"Unsupported {k} value: {v}")
                            raise IconExtractionException()
                    else:
                        svg_node.set(svg_attr_name, v)

        elif vd_node.tag == 'clip-path':
            svg_node = Element('clipPath')
            svg_child = Element('path')

            for k, v in vd_node.items():
                k = k.split('}')[1]
                svg_attr_name = ATTRS_KEY_MAP.get(k)
                if svg_attr_name:
                    if mapper := ATTRS_VALUE_MAP.get(k):
                        if mapped_v := mapper(v):
                            svg_child.set(svg_attr_name, mapped_v)
                        else:
                            logging.error(f"Unsupported {k} value: {v}")
                            raise IconExtractionException()
                    else:
                        svg_child.set(svg_attr_name, v)
            svg_node.append(svg_child)

        else:
            logging.error(f"Unsupported node {vd_node.tag}")
            raise IconExtractionException

        return svg_node

    def extract(
        self, apkobject: Union[APK, None] = None
    ) -> dict[int, dict[str, bytes]]:
        """Extract the icons from an APK.

        Returns
        -------
        A dict of icons: density -> svg,png -> bytes
        """
        if apkobject:
            self.apkobject = apkobject
        elif self.apkobject:
            pass
        else:
            logging.error("No APK is provided to extract icons")
            raise IconExtractionException
        self.reset()
        icons: dict[int, dict[str, bytes]] = {}
        self.arsc = self.apkobject.get_android_resources()

        res_id = self.apkobject.get_attribute_value('application', 'icon')
        if not res_id:
            logging.warning("No icon found")
            return {}
        res_id_int, package = ARSCParser.parse_id(res_id)
        resolver = ResourceResolverWithFramework(self.arsc, self.framework_res_arsc)
        res_configs = resolver.resolve(res_id_int)
        if not res_configs:
            if not self.framework_res_arsc:
                logging.error(
                    f"Resource {res_id} not found. Please load a framework-res.apk and retry."
                )
            else:
                logging.error(f"Resource {res_id} not found.")
            raise IconExtractionException()
        if package == 'android':
            if not self.framework_res_apk:
                logging.error(
                    f"Resource {res_id} not found. Please load a framework-res.apk and retry."
                )
                raise IconExtractionException()
            apkobject = self.framework_res_apk
        else:
            apkobject = self.apkobject

        for config, path in res_configs:
            density = (config.screenType & 0xFFFF0000) >> 16
            icons[density] = {}
            if path.endswith('.png'):
                icons[density]['png'] = apkobject.get_file(path)
            if path.endswith('.xml'):
                icon = AXMLPrinter(apkobject.get_file(path)).get_xml_obj()
                for k, _ in icon.items():
                    if k.startswith(XMLNS_ANDROID):
                        self.xmlns = XMLNS_ANDROID
                        break
                else:
                    # strange but sometimes the namespace is only in the child elements. This is seen
                    # in com.vgorcum.minedmonero and com.vonglasow.michael.voltagedrop
                    for item in icon:
                        for k, _ in item.items():
                            if k.startswith(XMLNS_ANDROID):
                                self.xmlns = XMLNS_ANDROID
                                break
                        else:
                            continue
                        break
                    else:
                        # strange but sometimes the namespace is blank.  This seems to
                        # only happen with the Bromite/Chromium APKs
                        self.xmlns = '{}'

                try:
                    self.drawables[res_id] = self.xml2str(icon)
                    self.defs = {}
                    svg = self.map_drawable(icon)
                except Exception:
                    logging.exception(
                        f"Failed to extract icon for {config.get_qualifier()}"
                    )
                    continue

                if svg.tag != 'svg':
                    child = svg
                    svg = Element('svg')
                    svg.append(child)
                svg.set('xmlns', 'http://www.w3.org/2000/svg')
                svg.set('width', '108')
                svg.set('height', '108')

                if self.defs:
                    defs = Element('defs')
                    for item in self.defs.values():
                        defs.append(item)
                    svg.append(defs)
                svg = self.xml2str(svg)
                icons[density]['svg'] = svg
                if self.svg2png == 'cairosvg':
                    from cairosvg import svg2png

                    png = svg2png(bytestring=svg, dpi=self.dpi)
                    icons[density]['png'] = png
                elif self.svg2png == 'resvg':
                    p = subprocess.run(
                        [
                            'resvg',
                            '-',
                            '-c',
                            '--dpi',
                            f"{self.dpi}",
                            '--resources-dir',
                            '/tmp',
                        ],
                        input=svg,
                        capture_output=True,
                        check=True,
                    )
                    png = p.stdout
                    if p.stderr:
                        logging.error(f"resvg: {p.stderr.decode('utf-8')}")
                    icons[density]['png'] = png

        return icons


def main():
    """Command-line interface to extract icon from APK."""
    parser = ArgumentParser(usage="%(prog)s [options] path/to.apk ...]")
    common.setup_global_opts(parser)
    parser.add_argument(
        "apk",
        nargs='*',
        help="APK file path",
    )
    parser.add_argument(
        "--svg2png",
        help="Covert SVG to PNG",
        choices=['resvg', 'cairosvg', 'no'],
        default='resvg',
    )
    parser.add_argument("--repodir")
    parser.add_argument(
        "--framework", help="framework-res.apk file path", default="framework-res.apk"
    )

    options = parser.parse_args()
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s: %(message)s",
        handlers=[logging.FileHandler("icons.log"), logging.StreamHandler()],
    )
    if options.verbose:
        logging.getLogger().setLevel(logging.INFO)

    apks = options.apk
    if options.repodir:
        repodir = Path(options.repodir)
        apks = list(repodir.glob('*.apk'))
        latest_apks: dict[str, int] = {}
        for apk in apks:
            try:
                id, code = apk.stem.rsplit('_', 1)
                code = int(code)
            except Exception:
                continue
            if not (latest_apks.get(id) and code < latest_apks[id]):
                latest_apks[id] = code
        apks = [repodir / f"{id}_{code}.apk" for id, code in latest_apks.items()]

    icon_extractor = IconExtractor()
    icon_extractor.load_framework_res(options.framework)
    icon_extractor.set_svg2png(options.svg2png)
    num = len(apks)
    current = 1
    for apkfile in apks:
        apkfile = Path(apkfile)
        logging.info(f"progress: {current} / {num}")
        current += 1
        if not apkfile.exists():
            continue
        appid = icon_extractor.load_apk(str(apkfile))
        logging.info(f"Extracting icon from {appid}")
        try:
            icons = icon_extractor.extract()
        except Exception as e:
            logging.exception(f"Failed to extract icon from {appid}: {e}")
            continue
        if not icons:
            continue

        outdir = Path('.') / 'icons' / appid
        outdir.mkdir(parents=True, exist_ok=True)
        for icon in outdir.iterdir():
            icon.unlink()

        for density in icons:
            for ext in icons[density]:
                if isinstance((icon := icons[density][ext]), str):
                    (outdir / f"{density}.{ext}").write_text(icon)
                else:
                    (outdir / f"{density}.{ext}").write_bytes(icon)
        for id, drawable in icon_extractor.drawables.items():
            if isinstance(drawable, str):
                (outdir / f"{id}.xml").write_text(drawable)
            else:
                (outdir / f"{id}.xml").write_bytes(drawable)


if __name__ == "__main__":
    main()
