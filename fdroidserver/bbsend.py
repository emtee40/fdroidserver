#!/usr/bin/env python3
#
# build.py - part of the FDroid server tools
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


import os
import sys
import json
import shutil
import argparse
import subprocess

from fdroidserver import _
import fdroidserver.common


def send_to_buildbot(package_name, version_code):
    git_revision = str(
        subprocess.check_output(["git", "-C", ".", "describe", "--always"]),
        encoding="utf=8",
    ).strip()
    print(git_revision)
    cmd = [
        shutil.which("buildbot"),
        "sendchange",
        "--master={}".format("127.0.0.1:9999"),
        "--auth={}".format(os.getenv('auth')),
        "--branch=master",
        "--repository='https://gitlab.com/fdroid/fdroiddata'",
        "--revision={}".format(git_revision),
        "--category=build",
        "--who={}:{}".format(package_name, version_code),
        "--project={}".format(package_name),
        "--property=versionCode:{}".format(version_code),
        "--property=packageName:{}".format(package_name),
        "metadata/{}.yml".format(package_name),
    ]
    print("cmd", cmd)
    subprocess.call(cmd)


def main():
    parser = argparse.ArgumentParser(
        description=_(
            "send changenotifications to buildbot for kicking off app builds"
        ),
    )
    parser.add_argument(
        '--stdin',
        "-i",
        default=False,
        action="store_true",
        help="read JSON schedule data from stdin. (typically created by `fdroid schedule_build`)",
    )
    parser.add_argument(
            "APPID:VERCODE",
        nargs="*",
        help=_("app id and version code tuple 'APPID:VERCODE'"),
    )

    # fdroid args/opts boilerplate
    fdroidserver.common.setup_global_opts(parser)
    options = fdroidserver.common.parse_args(parser)
    config = fdroidserver.common.get_config()

    config  # silence pyflakes

    if not options.stdin and len(options.__dict__['APPID:VERCODE']) <= 0:
        print("error: either specify APPID:VERCODE or -i (see -h for help)")
        sys.exit(1)

    if options.stdin and len(options.__dict__['APPID:VERCODE']) > 0:
        print(
            "error: you can not specify both APPID:VERCODE and -i at the same time (see -h for help)"
        )
        sys.exit(1)

    for appver in options.__dict__['APPID:VERCODE']:
        package_name, version_code = fdroidserver.common.split_pkg_arg(appver)
        # app, build = fdroidserver.metadata.read_build_metadata(package_name, version_code)

        send_to_buildbot(package_name, version_code)

    if options.stdin:
        json_input = json.loads(sys.stdin.read())
        for appver in json_input:
            send_to_buildbot(appver["applicationId"], appver["versionCode"])


if __name__ == "__main__":
    main()
