#!/usr/bin/env python3
#
# push.py - part of the FDroid server tools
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

"""Push files into the build setup for a given ApplicationID:versionCode.

Since this is an internal command, the strings are not localized.

"""

import os
import shutil
import tarfile
import tempfile
import subprocess
from argparse import ArgumentParser
from pathlib import Path

from . import common, metadata
from .exception import BuildException


def podman_push(paths, appid, vercode, recursive, root):
    """Push relative paths into the podman container using the tar method.

    This builds up a tar file from the supplied paths to send into
    container via put_archive(). This assumes it is running in the
    base of fdroiddata and it will push into common.BUILD_HOME in the
    container.

    This is a version of podman.api.create_tar() that builds up via
    adding paths rather than giving a base dir and an exclude list.

    """

    def _tar_perms_filter(tarinfo):
        """Force perms to something safe."""
        if '__pycache__' in tarinfo.name:
            return

        if root:
            tarinfo.uid = tarinfo.gid = 0
            tarinfo.uname = tarinfo.gname = 'root'
        else:
            tarinfo.uid = tarinfo.gid = 1000
            tarinfo.uname = tarinfo.gname = 'vagrant'

        if tarinfo.isdir():
            tarinfo.mode = 0o0755
        elif tarinfo.isfile():
            if tarinfo.mode & 0o111:
                tarinfo.mode = 0o0755
            else:
                tarinfo.mode = 0o0644
        elif not tarinfo.issym():  # symlinks shouldn't need perms set
            raise BuildException(f'{tarinfo.name} is not a file or directory!')
        return tarinfo

    if isinstance(paths, Path):
        paths = [str(paths)]
    if isinstance(paths, str):
        paths = [paths]

    container = common.get_podman_container(appid, vercode)
    with tempfile.TemporaryFile() as tf:
        with tarfile.TarFile(fileobj=tf, mode='w') as tar:
            for f in paths:
                if Path(f).is_absolute():
                    raise BuildException(f'{f} must be relative to {Path.cwd()}')
                # throw ValueError on bad path
                f = (Path.cwd() / f).resolve().relative_to(Path.cwd())
                tar.add(f, recursive=recursive, filter=_tar_perms_filter)
        tf.seek(0)
        container.put_archive(common.BUILD_HOME, tf.read())


def vagrant_push(paths, appid, vercode, recursive, root):
    """Push files into a build specific vagrant VM."""
    # TODO implement with `vagrant ssh` and rsync?

    # check whether vagrant scp is installed
    vgrntbin = shutil.which("vagrant")
    if vgrntbin is None:
        raise Exception("'vagrant' not found, make sure it's installed")

    try:
        subprocess.check_call(
            (
                vgrntbin,
                "scp",
                '--help',
            ),
            stdout=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError as e:
        raise Exception(
            "'vagrant scp' not found, make sure vagrant scp plugin is installed"
        ) from e

    vagrantfile = common.get_vagrantfile_path(appid, vercode)

    for path in paths:
        # with vagrant scp every push is recursive and they don't seem to
        # provide an option to change that, so I've added a custom check here
        if Path(path).is_dir and not recursive:
            raise Exception(
                f"tired to push '{path}', which is a directiroy, but recursive flag isn't specified"
            )

        print(f"{path}", "->", f":{common.BUILD_HOME}/{path}")
        subprocess.check_call(
            (
                vgrntbin,
                "scp",
                Path(f"{path}".lstrip(":")).absolute(),
                f':{common.BUILD_HOME}/{path}',
            ),
            cwd=vagrantfile.parent,
            stdout=subprocess.DEVNULL,
        )
        vm_user = "root" if root else "vagrant"
        subprocess.check_call(
            (
                vgrntbin,
                "ssh",
                "-c",
                f'chown --recursive {vm_user}:{vm_user} {common.BUILD_HOME}/{path}',
            ),
            cwd=vagrantfile.parent,
            stdout=subprocess.DEVNULL,
        )


# TODO split out shared code into _podman.py, _vagrant.py, etc


def push_wrapper(
    paths, appid, vercode, virt_container_type, recursive=True, root=False
):
    if virt_container_type == 'vagrant':
        vagrant_push(paths, appid, vercode, recursive, root)
    elif virt_container_type == 'podman':
        podman_push(paths, appid, vercode, recursive, root)


def make_file_list(appid, vercode):
    files = [f'build/{appid}', f'metadata/{appid}.yml']
    app_dir = f'metadata/{appid}'
    if Path(app_dir).exists():
        files.append(app_dir)
    app, build = metadata.read_build_metadata(appid, vercode, check_disabled=False)
    for lib in build.srclibs:
        srclib = common.getsrclib(lib, 'build/srclib', basepath=True, prepare=False)
        if srclib:
            # srclib metadata file
            files.append(f"srclibs/{srclib[0]}.yml")
            # srclib sourcecode
            files.append(srclib[2])
    return files


def push(appid, vercode, virt_container_type):
    if virt_container_type == "vagrant":
        subprocess.check_call(
            (
                shutil.which("vagrant"),
                "ssh",
                "-c",
                f"mkdir -p {common.BUILD_HOME}/build/extlib {common.BUILD_HOME}/build/srclib",
            ),
            cwd=common.get_vagrantfile_path(appid, vercode).parent,
            stdout=subprocess.DEVNULL,
        )
    else:
        push_wrapper(
            ['build', 'build/extlib', 'build/srclib'],
            appid,
            vercode,
            virt_container_type,
            recursive=False,
        )
    push_wrapper(
        make_file_list(appid, vercode),
        appid,
        vercode,
        virt_container_type,
    )

    # fdroidserver is pushed in every build
    os.chdir(Path(__file__).parent.parent)
    push_wrapper(
        ['fdroidserver', 'fdroid', 'gradlew-fdroid'],
        appid,
        vercode,
        virt_container_type,
        root=True,
    )


def main():
    parser = ArgumentParser(
        description="Push full build setup into the buildserver container/box."
    )
    common.setup_global_opts(parser)
    common.setup_virt_container_type_opts(parser)
    parser.add_argument(
        "APPID:VERCODE",
        help="Application ID with Version Code in the form APPID:VERCODE",
    )
    options = common.parse_args(parser)
    common.set_console_logging(options.verbose)

    appid, vercode = common.split_pkg_arg(options.__dict__['APPID:VERCODE'])

    push(
        appid,
        vercode,
        common.get_virt_container_type_opt(options),
    )


if __name__ == "__main__":
    main()
