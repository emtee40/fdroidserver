#!/usr/bin/env python3
#
# up.py - part of the FDroid server tools
# Copyright (C) 2024, Hans-Christoph Steiner <hans@eds.org>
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


"""Create dedicated VM/container to run single build, destroying any existing ones.

The ApplicationID:versionCode argument from the command line should be
used as the unique identifier.  This is necessary so that the other
related processes (push, pull, destroy) can find the dedicated
container/VM without there being any other database or file lookup.

Since this is an internal command, the strings are not localized.

"""

import logging
import shutil
import textwrap
from argparse import ArgumentParser

from . import common
from .exception import BuildException


def run_podman(appid_vercode):
    """Create a Podman container env isolated for a single app build.

    This creates a Podman "pod", which is like an isolated box to
    create containers in.  Then it creates a container in that pod to
    run the actual processes.  Using the "pod" seems to be a
    requirement of Podman.  It also further isolates each app build,
    so seems fine to use.  It is confusing because these containers
    won't show up by default when listing containers using defaults.

    The container is set up with an interactive bash process to keep
    the container running.

    """
    container_name = common.get_container_name(appid_vercode)
    pod_name = common.get_pod_name(appid_vercode)
    client = common.get_podman_client()

    logging.debug(f'Pulling {common.PODMAN_BUILDSERVER_IMAGE}...')
    image = client.images.pull(common.PODMAN_BUILDSERVER_IMAGE)

    for c in client.containers.list():
        if c.name == container_name:
            logging.warning(f'Container {container_name} exists, removing!')
            c.remove(force=True)

    for p in client.pods.list():
        if p.name == pod_name:
            logging.warning(f'Pod {pod_name} exists, removing!')
            p.remove(force=True)

    pod = client.pods.create(pod_name)
    container = client.containers.create(
        image,
        command=['/bin/bash', '-e', '-i', '-l'],
        pod=pod,
        name=container_name,
        detach=True,
        remove=True,
        stdin_open=True,
    )
    pod.start()
    pod.reload()
    if container.status != 'created':
        raise BuildException(
            f'Container {container_name} failed to start ({container.status})!'
        )


def run_vagrant(appid_vercode, cpus, memory):
    import vagrant

    if cpus is None or not isinstance(cpus, int) or not cpus > 0:
        raise BuildException(f'--cpus required, "{cpus}" not a valid value!')
    if memory is None or not isinstance(memory, int) or not memory > 0:
        raise BuildException(f'--memory required, "{memory}" not a valid value!')

    # cleanup potentially still existsing vagrant VMs/dirs
    vagrantfile = common.get_vagrantfile_path(appid_vercode)
    if vagrantfile.is_file():
        v = vagrant.Vagrant(vagrantfile.parent)
        v.destroy()
    if vagrantfile.parent.exists():
        shutil.rmtree(vagrantfile.parent, ignore_errors=True)

    # if vagrantfile.parent.exists():
    #     logging.warning(f'{vagrantfile.parent} exists!')
    #     try:
    #         v = vagrant.Vagrant(vagrantfile)
    #         v.destroy(force=True)
    #     except Exception as e:
    #         logging.warning(e)
    #     # shutil.rmtree(vagrantfile.parent, ignore_errors=True)

    vagrantfile.parent.mkdir(parents=True)
    vagrantfile.write_text(
        textwrap.dedent(
            f"""# generated file, do not change.

                Vagrant.configure("2") do |config|
                  config.vm.box = "buildserver"
                  config.vm.synced_folder ".", "/vagrant", disabled: true

                  config.vm.provider :libvirt do |libvirt|
                    libvirt.cpus = {cpus}
                    libvirt.memory = {memory}
                  end
                end
            """
        )
    )

    v = vagrant.Vagrant(vagrantfile.parent)

    if not any((b for b in v.box_list() if b.name == 'buildserver')):
        raise Exception("'buildserver' box not added to vagrant")

    v.up()


def _error_on_flags(options, virt_container_type):
    """Throw error if using unsupported flags."""


def up(app_ver, virt_container_type, cpus=None, memory=None):
    if virt_container_type == 'vagrant':
        if cpus is None:
            raise BuildException(f'--cpus is required for {virt_container_type}')
        if memory is None:
            raise BuildException(f'--memory is required for {virt_container_type}')
        run_vagrant(app_ver, cpus, memory)
    elif virt_container_type == 'podman':
        if cpus is not None:
            raise BuildException(f'--cpus is invalid for {virt_container_type}')
        if memory is not None:
            raise BuildException(f'--memory is invalid for {virt_container_type}')
        run_podman(app_ver)


def main():
    parser = ArgumentParser(
        description="Create dedicated VM/container to run single build."
    )
    common.setup_global_opts(parser)
    parser.add_argument(
        "APPID:VERCODE",
        help="Application ID with Version Code in the form APPID:VERCODE",
    )
    parser.add_argument(
        "--cpus",
        default=None,
        type=int,
        help="How many CPUs the Vagrant VM should be allocated.",
    )
    parser.add_argument(
        "--memory",
        default=None,
        type=int,
        help="How many MB of RAM the Vagrant VM should be allocated.",
    )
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
    options = common.parse_args(parser)
    common.set_console_logging(options.verbose)

    if sum([options.podman, options.vagrant]) > 1:
        raise Exception("multiple container/vm overrides specified")
    elif options.podman:
        virt_container_type = 'podman'
    elif options.vagrant:
        virt_container_type = 'vagrant'
    else:
        virt_container_type = common.get_virt_container_type()

    up(
        options.__dict__['APPID:VERCODE'],
        virt_container_type,
        options.cpus,
        options.memory,
    )


if __name__ == "__main__":
    main()
