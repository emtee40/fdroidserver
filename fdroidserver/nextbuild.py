#!/usr/bin/env python3
#
# nextbuild.py - part of the FDroid server tools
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
import fdroidserver.metadata
import fdroidserver.up
import fdroidserver.build_inside_sudo
import fdroidserver.fetchsrc
import fdroidserver.push
import fdroidserver.vmprepare
import fdroidserver.vmbuild
import fdroidserver.pull
import fdroidserver.destroy


def nextbuild(
    appid,
    vercode,
    virt_container_type,
    cpus=None,
    memory=None,
    skip_destroy=False,
    verbose=False,
):
    app, build = fdroidserver.metadata.read_build_metadata(appid, vercode)

    try:
        logging.info(f"-- fdroid up {appid}:{vercode}")
        fdroidserver.up.up(
            appid, vercode, virt_container_type, cpus=cpus, memory=memory,
        )

        logging.info(f"-- fdroid build_inside_sudo {appid}:{vercode}")
        fdroidserver.build_inside_sudo.vmrunsudo(
            appid, vercode, app, build, virt_container_type, verbose=verbose,
        )

        logging.info(f"-- fdroid fetchsrc {appid}:{vercode}")
        fdroidserver.fetchsrc.fetchsrc(appid, vercode)

        logging.info(f"-- fdroid push {appid}:{vercode}")
        fdroidserver.push.vmpush(appid, vercode, virt_container_type, verbose)

        logging.info(f"-- fdroid vmprepare {appid}:{vercode}")
        fdroidserver.vmprepare.vmprepare(appid, vercode, virt_container_type, verbose)

        logging.info("TODO: implement scanner")

        logging.info(f"-- fdroid vmbuild {appid}:{vercode}")
        fdroidserver.vmbuild.vmbuild(
            appid,
            vercode,
            virt_container_type=virt_container_type,
            verbose=verbose,
        )

        logging.info("TODO: implement scanner --binary")

        logging.info(f"-- fdroid pull {appid}:{vercode}")
        fdroidserver.pull.vmpull(appid, vercode, virt_container_type, verbose)
    finally:
        if not skip_destroy:
            logging.info(f"-- fdroid destroy {appid}:{vercode}")
            fdroidserver.destroy.destroy(appid, vercode, virt_container_type)


def main():
    parser = argparse.ArgumentParser(
        description=_("""Run app build inside a fdroid managed vm/container"""),
    )
    fdroidserver.common.setup_global_opts(parser)
    fdroidserver.common.setup_virt_container_type_opts(parser)
    parser.add_argument(
        "APPID:VERCODE",
        help="Application ID with Version Code in the form APPID:VERCODE",
    )
    parser.add_argument(
        "--cpus",
        default=None,
        type=int,
        help="number of CPUs vagrant should allocate",
    )
    parser.add_argument(
        "--memory",
        type=int,
        help="MB of RAM vagrand should allocate",
        default=None,
    )
    parser.add_argument(
        "--skip-destroy",
        default=False,
        action="store_true",
        help="skip destroying vm/container after build finished/crashed",
    )

    # fdroid args/opts boilerplate
    options = fdroidserver.common.parse_args(parser)
    fdroidserver.common.set_console_logging(options.verbose)

    try:
        appid, vercode = fdroidserver.common.split_pkg_arg(
            options.__dict__['APPID:VERCODE']
        )
        fdroidserver.common.set_build_logging(appid, vercode, reset=True)
        nextbuild(
            appid,
            vercode,
            fdroidserver.common.get_virt_container_type_opt(options),
            cpus=fdroidserver.common.get_virt_cpus_opt(options),
            memory=fdroidserver.common.get_virt_memory_opt(options),
            skip_destroy=options.skip_destroy,
            verbose=options.verbose,
        )
    except Exception as e:
        if options.verbose:
            logging.error(traceback.format_exc())
        else:
            logging.error(e)
        sys.exit(1)


if __name__ == "__main__":
    main()
