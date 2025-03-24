#!/usr/bin/env python3
#
# vmprepare.py - part of the FDroid server tools
# Copyright (C) 2024, Michael Pöhn <michael@poehn.at>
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


import sys
import logging
import argparse
import traceback

from fdroidserver import _
import fdroidserver.common


def vmprepare(appid, vercode, virt_container_type='vagrant', verbose=False):
    logging.info(f"-- fdroid vmprepare {appid}:{vercode}")
    cmd = [
        "/home/vagrant/fdroidserver/fdroid",
        "build_local_prepare",
        f"{appid}:{vercode}",
    ]
    if verbose:
        cmd.append("--verbose")
    fdroidserver.common.inside_exec(
        appid,
        vercode,
        cmd,
        virt_container_type=virt_container_type,
        user=fdroidserver.common.BUILD_USER,
        verbose=verbose,
    )


def main():
    parser = argparse.ArgumentParser(
        description=_("prepare a build inside a fdroid managed build vm/container"),
    )
    # fdroid args/opts boilerplate
    fdroidserver.common.setup_global_opts(parser)
    fdroidserver.common.setup_virt_container_type_opts(parser)
    parser.add_argument(
        "APPID:VERCODE",
        help=_("app id and version code tuple 'APPID:VERCODE'"),
    )

    options = fdroidserver.common.parse_args(parser)
    config = fdroidserver.common.get_config()

    config  # silence pyflakes

    try:
        appid, vercode = fdroidserver.common.split_pkg_arg(
            options.__dict__['APPID:VERCODE']
        )
        fdroidserver.common.set_build_logging(appid, vercode)
        vmprepare(
            appid,
            vercode,
            fdroidserver.common.get_virt_container_type_opt(options),
            options.verbose,
        )
    except Exception as e:
        if options.verbose:
            logging.error(traceback.format_exc())
        else:
            logging.error(e)
        sys.exit(1)


if __name__ == "__main__":
    main()
