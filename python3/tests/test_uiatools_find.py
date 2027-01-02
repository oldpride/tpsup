import contextlib
import io
import os
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))

from tpsup import uiatools


class FakeWindow:
    def __init__(self, title, pid=1, class_name='mintty', control_type='Window',
                 auto_id='', handle=1, descendants=()):
        self.title = title
        self.pid = pid
        self.classname = class_name
        self.handle = handle
        self.element_info = types.SimpleNamespace(automation_id=auto_id, control_type=control_type)
        self._descendants = list(descendants)

    def window_text(self):
        return self.title

    def process_id(self):
        return self.pid

    def class_name(self):
        return self.classname

    def descendants(self):
        return self._descendants


class FindTests(unittest.TestCase):
    def make_env(self, windows):
        env = uiatools.UiaEnv.__new__(uiatools.UiaEnv)
        env.desktop = types.SimpleNamespace(windows=lambda: windows)
        env.top_window = windows[0] if windows else None
        env.current_window = env.top_window
        env.get_window_spec = lambda window, **kwargs: window.title
        return env

    def find_window(self, windows, **kwargs):
        app = types.SimpleNamespace(connect=lambda **kw: None, window=lambda handle: next(
            window for window in windows if window.handle == handle))
        desktop = types.SimpleNamespace(windows=lambda: windows)
        with patch.object(uiatools, 'Application', return_value=app), \
             patch.object(uiatools.pywinauto, 'Desktop', return_value=desktop):
            return uiatools.find_window(timeout=0, **kwargs)[1]

    def test_both_paths_share_matcher_for_complete_raw_title(self):
        window = FakeWindow('A' * 310 + ' vi[m] notes2')
        env = self.make_env([window])
        with patch.object(uiatools, 'window_matches_criteria', wraps=uiatools.window_matches_criteria) as matcher:
            with contextlib.redirect_stdout(io.StringIO()):
                env.locate_cmd_arg('find', 'scope=desktop title_re=notes2')
                result = self.find_window([window], title_re='notes2', include_own_shell=True)
        self.assertIs(result, window)
        self.assertGreaterEqual(matcher.call_count, 2)
        self.assertTrue(all(call.args[1].get('title_re') == 'notes2' for call in matcher.call_args_list))

    def test_criteria_and_case_are_consistent(self):
        window = FakeWindow('Notes2', pid=42, auto_id='editor')
        env = self.make_env([window])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(env.find_process_one_window(window, {
                'title': 'notes2', 'class_name': 'MINTTY', 'control_type': 'window',
                'process_id': 42, 'automation_id': 'EDITOR'}, window, None), 1)
        self.assertIs(self.find_window([window], title='notes2', pid=42, class_name='MINTTY',
                                       control_type='window', automation_id='EDITOR',
                                       include_own_shell=True), window)

    def test_title_matching_uses_raw_unicode_and_full_title(self):
        title = '文' * 310 + ' notes2'
        window = FakeWindow(title)
        self.assertTrue(uiatools.window_matches_criteria(window, {'title': title}))
        self.assertTrue(uiatools.window_matches_criteria(window, {'title_re': '文+ notes2'}))
        self.assertIs(self.find_window([window], title=title, include_own_shell=True), window)

    def test_process_and_pid_must_both_match(self):
        window = FakeWindow('notes2', pid=42)
        self.assertIs(self.find_window([window], process='42', pid=42, include_own_shell=True), window)
        with self.assertRaises(TimeoutError):
            self.find_window([window], process='43', pid=42, include_own_shell=True)

    def test_find_without_level2_does_not_match_unrelated_descendants(self):
        other = FakeWindow('', handle=2, class_name='QStackedWidget')
        root = FakeWindow('notes2', descendants=[other])
        env = self.make_env([root])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            env.locate_cmd_arg('find', 'scope=desktop title_re=notes2')
        self.assertNotIn('level 1 match', output.getvalue())
        self.assertEqual(output.getvalue().count('matched window='), 1)
        self.assertEqual(env.match_count, 1)

    def test_find_with_level2_criteria(self):
        child = FakeWindow('OK', handle=2, control_type='Button')
        root = FakeWindow('PuTTY Error', descendants=[child])
        env = self.make_env([root])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            env.locate_cmd_arg('find', 'scope=desktop title_re=PuTTY title2=OK type2=Button')
        self.assertIn('level 1 match', output.getvalue())
        self.assertIn('matched window=OK', output.getvalue())

    def test_dryrun_scope_and_level2_validation(self):
        env = self.make_env([])
        env.locate_cmd_arg('find', 'title_re=notes2', dryrun=True)
        env.locate_cmd_arg('find', 'scope=desktop pid=42', dryrun=True)
        with self.assertRaises(ValueError):
            env.locate_cmd_arg('find', 'scope=top pid=42', dryrun=True)
        with self.assertRaises(ValueError):
            env.locate_cmd_arg('find', 'scope2=child title_re=notes2', dryrun=True)
        with self.assertRaises(ValueError):
            env.locate_cmd_arg('find', 'title2=OK title_re2=OK', dryrun=True)
        with self.assertRaises(ValueError):
            env.locate_cmd_arg('find', 'title_re=notes2 action2=click', dryrun=True)

    def test_shell_filter_and_match_index(self):
        shell = FakeWindow('notes2 shell', pid=1, class_name='ConsoleWindowClass', handle=1)
        mintty = FakeWindow('notes2 mintty', pid=2, handle=2)
        process_names = {1: 'cmd.exe', 2: 'mintty.exe'}
        with patch('psutil.Process', side_effect=lambda pid: types.SimpleNamespace(name=lambda: process_names[pid])):
            self.assertIs(self.find_window([shell, mintty], title_re='notes2'), mintty)
            self.assertIs(self.find_window([shell, mintty], title_re='notes2', include_own_shell=True), shell)
            self.assertIs(self.find_window([shell, mintty], title_re='notes2', exclude_own_shell=False), shell)
            self.assertIs(self.find_window([shell, mintty], title_re='notes2', include_own_shell=True,
                                           match_index=-1), mintty)

    def test_debug_matches_reports_decisions(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.find_window([FakeWindow('notes2')], title_re='notes2', include_own_shell=True,
                             debug_matches=True)
        self.assertIn('window criteria title_re', output.getvalue())


if __name__ == '__main__':
    unittest.main()
