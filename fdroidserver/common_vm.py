#!/usr/bin/env python3
#
# common_vm.py - part of the FDroid server tools
#
# Copyright (C) 2024, Hans-Christoph Steiner <hans@eds.org>
# Copyright (C) 2024, Michael Pöhn <michael.poehn@fsfe.org>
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
#
# common.py is imported by all modules, so do not import third-party
# libraries here as they will become a requirement for all commands.

import shutil
from pathlib import Path

from . import common


def setup_virt_container_type_opts(parser):
    parser.add_argument(
        "--vagrant",
        default=False,
        action="store_true",
        help="overrides 'virt_container_type' setting to 'vagrant'",
    )
    parser.add_argument(
        "--podman",
        default=False,
        action="store_true",
        help="overrides 'virt_container_type' setting to 'podman'",
    )


def get_virt_container_type_opt(options):
    """read options/config and deduce seleceted container type"""
    if sum([options.podman, options.vagrant]) > 1:
        raise Exception("multiple container/vm overrides specified")
    elif options.podman:
        virt_container_type = 'podman'
    elif options.vagrant:
        virt_container_type = 'vagrant'
    else:
        virt_container_type = get_virt_container_type()

    if virt_container_type not in ("podman", "vagrant"):
        raise Exception(
            f"'{virt_container_type}' not supported, currently supported: podman, vagrant"
        )

    if shutil.which(virt_container_type) is None:
        raise Exception(f"'{virt_container_type}' not found, make sure it's installed")

    return virt_container_type


def get_virt_container_type(default='vagrant'):
    return common.get_config().get('virt_container_type', default)


def get_vagrantfile_path(appid_vercode):
    """Return the path for the unique VM for a given build."""
    # TODO: usually cash folders should be safe to remove at any time, this is
    # not ture for vagrant folders. So we might want to move this to a folder
    # that's not going to be deleted at random points in time.
    cachedir = Path(common.get_default_cachedir()) / 'buildserver'
    cachedir.mkdir(exist_ok=True)
    # vagrant doesn't support ':' in VM names, so replace with
    return Path(cachedir, appid_vercode.replace(":", "_"), 'Vagrantfile')


def vagrant_exec(appid_vercode, command, verbose=False):
    vagrantfile = common.get_vagrantfile_path(appid_vercode)
    o = subprocess.STDOUT if verbose else subprocess.DEVNULL
    e = subprocess.STDERR if verbose else subprocess.DEVNULL
    subprocess.check_call(
        (
            shutil.which('vagrant'),
            'ssh',
            '-c',
            command,
        ),
        cwd=vagrantfile.parent,
        stdout=o,
        stderr=e,
    )


def vagrant_destroy(appid_vercode):
    import vagrant

    vagrantfile = get_vagrantfile_path(appid_vercode)

    if vagrantfile.is_file():
        v = vagrant.Vagrant(vagrantfile.parent)
        v.destroy()
    if vagrantfile.parent.exists():
        shutil.rmtree(vagrantfile.parent, ignore_errors=True)
