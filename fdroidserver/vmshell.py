import subprocess
from argparse import ArgumentParser

from . import common, metadata, up


def main():
    parser = ArgumentParser(description="start interactive shell in VM")
    common.setup_global_opts(parser)
    up.setup_virt_container_type_opts(parser)
    parser.add_argument(
        "APPID:VERCODE",
        help="Application ID with Version Code in the form APPID:VERCODE",
    )
    options = common.parse_args(parser)
    common.set_console_logging(options.verbose)

    virt_container_type = up.get_virt_container_type_opt(options)
    if virt_container_type == "vagrant":
        vagrantfile = common.get_vagrantfile_path(options.__dict__['APPID:VERCODE'])
        subprocess.check_call(("vagrant", "ssh"), cwd=vagrantfile.parent)
    else:
        print(f"'{virt_container_type}' not supported")
        sys.exit(1)


if __name__ == "__main__":
    main()
