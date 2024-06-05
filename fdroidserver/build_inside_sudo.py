#!/usr/bin/env python3
#
# build_inside_sudo.py - part of the FDroid server tools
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

"""Before doing anything, run the sudo commands to setup the VM.

This assumes that the source code has not yet been pushed into the VM,
since the sudo: script should not be able to touch the source code.
Then after the sudo: script is run, sudo is removed and the root
account is locked so the build job can no longer run anything as
sudo/root.

https://f-droid.org/docs/Build_Metadata_Reference/#build_sudo

"""

import argparse
import logging
import sys

from fdroidserver import common, metadata


def sudo_run(appid_vercode, build):
    if build.sudo:
        logging.info(f'Running sudo commands for {appid_vercode}')
        sys.exit(
            common.inside_exec(
                appid_vercode,
                [
                    'sudo',
                    'DEBIAN_FRONTEND=noninteractive',
                    'bash',
                    '-e',
                    '-u',
                    '-o',
                    'pipefail',
                    '-x',
                    '-c',
                    '; '.join(build.sudo),
                ],
            )
        )


def sudo_lock_root(appid_vercode):
    r = common.inside_exec(appid_vercode, ['sudo', 'passwd', '--lock', 'root'])
    if r != 0:
        sys.exit(f"Error locking root account for {appid_vercode}")


def sudo_uninstall(appid_vercode):
    r = common.inside_exec(
        appid_vercode,
        ['echo', 'sudo', 'SUDO_FORCE_REMOVE=yes', 'dpkg', '--purge', 'sudo'],
    )
    if r != 0:
        sys.exit(f"Error removing sudo for {appid_vercode}")


def main():
    parser = argparse.ArgumentParser(
        description="Execute sudo: script inside the VM and remove root access."
    )
    parser.add_argument(
        "APPID:VERCODE",
        help="Application ID with Version Code in the form APPID:VERCODE",
    )

    # fdroid args/opts boilerplate
    common.setup_global_opts(parser)
    options = common.parse_args(parser)
    common.get_config()

    appid_vercode = options.__dict__['APPID:VERCODE']
    appid, version_code = common.split_pkg_arg(appid_vercode)
    app, build = metadata.read_build_metadata(appid, version_code)

    # run sudo stuff
    sudo_run(appid_vercode, build)
    sudo_lock_root(appid_vercode)
    sudo_uninstall(appid_vercode)


if __name__ == "__main__":
    main()
