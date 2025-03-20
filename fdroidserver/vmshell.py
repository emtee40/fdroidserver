#!/usr/bin/env python3
#
# up.py - part of the FDroid server tools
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
import traceback
import subprocess
from argparse import ArgumentParser

from . import common


def vmshell(appid, vercode, virt_container_type="vagrant", verbose=False):
    if virt_container_type == "vagrant":
        vagrantfile = common.get_vagrantfile_path(appid, vercode)
        subprocess.check_call(("vagrant", "ssh"), cwd=vagrantfile.parent)
    elif virt_container_type == "podman":
        container_name = common.get_container_name(appid, vercode)
        subprocess.check_call(["podman", "exec", "-it", container_name, "/bin/bash"])
    else:
        raise Exception(f"'{virt_container_type}' not supported")


def main():
    parser = ArgumentParser(description="start interactive shell in VM")
    common.setup_global_opts(parser)
    common.setup_virt_container_type_opts(parser)
    parser.add_argument(
        "APPID:VERCODE",
        help="Application ID with Version Code in the form APPID:VERCODE",
    )
    options = common.parse_args(parser)
    common.set_console_logging(options.verbose)

    try:
        appid, vercode = common.split_pkg_arg(options.__dict__['APPID:VERCODE'])
        vmshell(
            appid,
            vercode,
            virt_container_type=common.get_virt_container_type_opt(options),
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
