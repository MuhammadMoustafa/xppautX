"""Unit tests of tools/checkrun.py (W901): a check's started programs stop with the check, and a dead check's are
stopped by the next run. Real child processes; no xppautX."""
import json, os, shutil, signal, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import checkrun

BLOCK = 'import threading; threading.Event().wait()'  # a program that runs until it is stopped: no wait of the check's own
SLEEPER = [sys.executable, '-c', BLOCK]
PROGRAM = os.path.basename(sys.executable)
# a bound on a wait for a condition, never a timing assertion: the wait returns as soon as the condition holds
SAFETY_SECONDS = 60


def parent_script(record_dir, body):
    """a check that starts SLEEPER through checkrun, prints its PID, then runs body"""
    return ('import sys; sys.path.insert(0, %r); import checkrun; checkrun.RECORD_DIR = %r\n'
            'p = checkrun.launch(%r)\n'
            'print(p.pid, flush=True)\n%s') % (HERE, record_dir, SLEEPER, body)


def gone(pid):
    return checkrun.command_line(pid) is None


class Stops(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='checkrun-test')
        checkrun.RECORD_DIR = self.dir
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def test_normal_exit_stops_the_program(self):
        # the check ends on its own: atexit stops what it started
        parent = subprocess.Popen([sys.executable, '-c', parent_script(self.dir, '')], stdout=subprocess.PIPE, text=True)
        child = int(parent.stdout.readline())
        parent.wait(timeout=SAFETY_SECONDS)
        self.assertTrue(gone(child), 'the program of a check that ended normally is still running')

    def test_threads_launch_and_stop_side_by_side(self):
        # autoxcompare's pool launches and stops from several threads at once: every update of the one record must succeed
        # (verify.sh 2026-11-28: "File exists" from two threads' saves crossing), and the record names what still runs
        from concurrent.futures import ThreadPoolExecutor
        short = [sys.executable, '-c', 'pass']
        def one(_):
            checkrun.stop(checkrun.launch(short))
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(one, range(64)))
        self.assertEqual(checkrun.owned, [])
        self.assertFalse(os.path.exists(checkrun.record_path()), 'a record is left with nothing running')

    @unittest.skipIf(checkrun.WINDOWS, 'SIGTERM is not a signal Windows delivers to a process')
    def test_sigterm_stops_the_program_and_keeps_the_signal(self):
        # without checkrun (a plain Popen), the program outlives the check: this test fails
        parent = subprocess.Popen([sys.executable, '-c', parent_script(self.dir, BLOCK)],
                                  stdout=subprocess.PIPE, text=True)
        child = int(parent.stdout.readline())
        parent.send_signal(signal.SIGTERM)
        parent.wait(timeout=SAFETY_SECONDS)
        self.assertEqual(parent.returncode, 128 + signal.SIGTERM, 'the exit status does not say the signal')
        self.assertTrue(gone(child), 'the program outlived the check that started it')
        self.assertEqual(os.listdir(self.dir), [], 'the run left its record behind')

    @unittest.skipIf(checkrun.WINDOWS, 'SIGTERM is not a signal Windows delivers to a process')
    def test_sigterm_removes_the_folders_the_check_made(self):
        # a scratch folder made through own_folder goes with the check, after its program is stopped
        folder = tempfile.mkdtemp(prefix='checkrun-folder', dir=self.dir)
        parent = subprocess.Popen([sys.executable, '-c', parent_script(self.dir, BLOCK).replace(
            'import checkrun;', 'import checkrun; checkrun.own_folder(%r);' % folder)], stdout=subprocess.PIPE, text=True)
        child = int(parent.stdout.readline())
        parent.send_signal(signal.SIGTERM)
        parent.wait(timeout=SAFETY_SECONDS)
        self.assertTrue(gone(child))
        self.assertFalse(os.path.exists(folder), 'the check left its folder behind')

    def test_a_dead_checks_program_is_stopped_by_the_next_run(self):
        dead = subprocess.Popen([sys.executable, '-c', 'pass'])
        dead.wait()
        child = subprocess.Popen(SLEEPER, start_new_session=not checkrun.WINDOWS)  # a leader of its own group, as launch makes it
        try:
            record = Path(self.dir) / ('%s%d.json' % (checkrun.RECORD_PREFIX, dead.pid))
            record.write_text(json.dumps({'owner': dead.pid, 'groups': [{'pid': child.pid, 'name': PROGRAM}]}))
            checkrun.clean_stale()
            child.wait(timeout=SAFETY_SECONDS)  # a kill: the wait returns once it is gone
            self.assertFalse(record.exists(), 'the stale record was kept')
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()

    def test_a_pid_now_running_another_program_is_not_stopped(self):
        # the record's PID was reused: the program there does not name the recorded one, so it is left alone
        dead = subprocess.Popen([sys.executable, '-c', 'pass'])
        dead.wait()
        other = subprocess.Popen(SLEEPER, start_new_session=not checkrun.WINDOWS)
        try:
            Path(self.dir, '%s%d.json' % (checkrun.RECORD_PREFIX, dead.pid)).write_text(
                json.dumps({'owner': dead.pid, 'groups': [{'pid': other.pid, 'name': 'no-such-program-w901'}]}))
            checkrun.clean_stale()
            self.assertIsNone(other.poll(), 'a program the record does not name was stopped')
        finally:
            other.kill()
            other.wait()

    def test_a_live_check_keeps_its_record(self):
        # side-by-side checks: a record whose check still runs is not stale
        live = subprocess.Popen(SLEEPER)
        child = subprocess.Popen(SLEEPER, start_new_session=not checkrun.WINDOWS)
        try:
            record = Path(self.dir, '%s%d.json' % (checkrun.RECORD_PREFIX, live.pid))
            record.write_text(json.dumps({'owner': live.pid, 'groups': [{'pid': child.pid, 'name': PROGRAM}]}))
            checkrun.clean_stale()
            self.assertIsNone(child.poll(), 'a live check lost a program')
            self.assertTrue(record.exists(), 'a live check lost its record')
        finally:
            for p in (live, child):
                p.kill()
                p.wait()


if __name__ == '__main__':
    unittest.main()
