#!/usr/bin/env python3
#
# fetchsrc.py - part of the FDroid server tools
# Copyright (C) 2020, Hans-Christoph Steiner <hans@eds.org>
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

"""
subcommand for setting up srclibs

The 'fdroid build' gitlab-ci job uses --on-server, which does not
set up the srclibs.  This subcommand does the missing setup.
"""

import os
import sys
import pprint
import argparse
import traceback
from fdroidserver import _, common, metadata


def fetchsrc(appid, vercode):
    # TODO: clean this up so that is only reads actually requestsed stuff
    apps = common.read_app_args(
        [f'{appid}:{vercode}'],
        allow_version_codes=True,
        sort_by_time=True,
    )

    common.read_config()

    srclib_dir = os.path.join('build', 'srclib')
    os.makedirs(srclib_dir, exist_ok=True)

    srclibpaths = []
    for appid, app in apps.items():
        vcs, _ignored = common.setup_vcs(app)
        for build in app.get('Builds', []):
            vcs.gotorevision(build.commit, refresh=False)
            if build.submodules:
                vcs.initsubmodules()
            else:
                vcs.deinitsubmodules()
            for lib in build.srclibs:
                srclibpaths.append(
                    common.getsrclib(lib, srclib_dir, prepare=False, build=build),
                )


def main():
    parser = argparse.ArgumentParser(description="setup srclibs for building")
    common.setup_global_opts(parser)
    parser.add_argument(
        "APPID:VERCODE",
        nargs='+',
        help=_(
            "applicationId with optional versionCode in the form APPID[:VERCODE]",
        ),
    )
    metadata.add_metadata_arguments(parser)
    options = common.parse_args(parser)

    try:
        for appid_vercode in options.__dict__['APPID:VERCODE']:
            appid, vercode = common.split_pkg_arg(appid_vercode)
            srclib_path = fetchsrc(
                appid,
                vercode,
            )
        # TODO: decide whether we want some output here, this is what
        # fetchsrclibs used to print:
        # print('Set up srclibs:')
        # pprint.pprint(srclibpaths)
    except Exception as e:
        if options.verbose:
            traceback.print_exc()
        else:
            print(e)
        sys.exit(1)



if __name__ == "__main__":
    main()
