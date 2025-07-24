#!/usr/bin/env python3
#
# vmrunsudo.py - part of the FDroid server tools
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

"""Subcommand for running build specific sudo commands to setup a build VM.

This assumes that the source code has not yet been pushed into the VM,
since the sudo: script should not be able to touch the source code.
Then after the sudo: script is run, sudo is removed and the root
account is locked so the build job can no longer run anything as
sudo/root.

https://f-droid.org/docs/Build_Metadata_Reference/#build_sudo

"""

import argparse
import logging

from fdroidserver import common, metadata


def sudo_run(appid, vercode, build, virt_container_type="vagrant", verbose=False):
    if build.sudo:
        if verbose:
            logging.info(f'Running sudo metadata commands for {appid}:{vercode}')
        try:
            common.inside_exec(
                appid,
                vercode,
                [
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
                virt_container_type=virt_container_type,
                user='root',
                verbose=verbose,
            )
        except Exception as e:
            raise Exception(
                f"error running metadata sudo commands in '{appid}:{vercode}' container/VM"
            ) from e


def sudo_lock_root(appid, vercode, virt_container_type="vagrant", verbose=False):
    try:
        common.inside_exec(
            appid,
            vercode,
            ['passwd', '--lock', 'root'],
            virt_container_type=virt_container_type,
            user='root',
            verbose=verbose,
        )
        logging.info("locked root user login in build container/VM")
    except Exception as e:
        raise Exception(f"Error locking root account in {appid}:{vercode} container/VM") from e


def sudo_uninstall(appid, vercode, virt_container_type="vagrant", verbose=False):
    try:
        common.inside_exec(
            appid,
            vercode,
            ['SUDO_FORCE_REMOVE=yes', 'dpkg', '--purge', 'sudo'],
            virt_container_type=virt_container_type,
            user="root",
            verbose=verbose,
        )
        logging.info("uninstalled sudo in build container/VM")
    except Exception as e:
        raise Exception(f"Error removing sudo in {appid}:{vercode} VM") from e


def vmrunsudo(appid, vercode, app, build, virt_container_type="vagrant", verbose=False):
    logging.info(f"-- fdroid build_inside_sudo {appid}:{vercode}")
    sudo_run(
        appid, vercode, build, virt_container_type=virt_container_type, verbose=verbose
    )
    sudo_lock_root(
        appid, vercode, virt_container_type=virt_container_type, verbose=verbose
    )
    sudo_uninstall(
        appid, vercode, virt_container_type=virt_container_type, verbose=verbose
    )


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
    common.setup_virt_container_type_opts(parser)
    options = common.parse_args(parser)
    common.get_config()
    common.set_console_logging(options.verbose)

    appid, vercode = common.split_pkg_arg(options.__dict__['APPID:VERCODE'])
    common.set_build_logging(appid, vercode)

    app, build = metadata.read_build_metadata(appid, vercode)
    virt_container_type = common.get_virt_container_type_opt(options)

    # run sudo stuff
    vmrunsudo(
        appid,
        vercode,
        app,
        build,
        virt_container_type,
        verbose=options.verbose,
    )


if __name__ == "__main__":
    main()
