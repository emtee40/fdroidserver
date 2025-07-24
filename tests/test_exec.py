#!/usr/bin/env python3

import os
import unittest

from pathlib import Path
from unittest import mock, skipUnless

from fdroidserver import common, exec
from .testcommon import mkdtemp, APPID, VERCODE, APPID_VERCODE


class ExecTest(unittest.TestCase):
    def setUp(self):
        self._td = mkdtemp()
        self.testdir = self._td.name
        os.chdir(self.testdir)
        common.config = dict()

    def tearDown(self):
        self._td.cleanup()
        common.config = None


class Push_main(ExecTest):
    @mock.patch('sys.argv', ['fdroid exec', APPID_VERCODE])
    @mock.patch('fdroidserver.common.get_default_cachedir')
    @mock.patch('fdroidserver.common.podman_exec')
    def test_podman(self, podman_exec, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        common.config['virt_container_type'] = 'podman'
        exec.main()
        podman_exec.assert_called_once()


@skipUnless(os.path.isdir('/run/podman'), 'Requires Podman to run.')
class Push_podman_exec(ExecTest):
    def test_no_existing_container(self):
        appid = 'should.never.exist'
        f = Path(f'metadata/{appid}.yml')
        f.parent.mkdir()
        f.write_text(f.name)
        with self.assertRaises(SystemExit):
            common.podman_exec(f'{appid}:9999')

    # TODO mock sys.stdin to run some commands successfully
    def test_clean_run(self):
        common.podman_exec(APPID, VERCODE)

    # TODO mock sys.stdin to include `\nfalse\n` at the end
    def test_error_run(self):
        with self.assertRaises(SystemExit) as e:
            common.podman_exec(APPID, VERCODE)
        self.assertEqual(e.exception.code, 1)
