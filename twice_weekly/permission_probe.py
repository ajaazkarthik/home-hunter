"""One-off check that launchd-started Python may drive Brave (Automation + Accessibility).
Run only via the temporary LaunchAgent com.priya.nsw-permission-probe so macOS shows its prompts
for the same Python the scheduled jobs use. Presses no keys in any app except a harmless fn key."""
import subprocess, datetime, pathlib
log = pathlib.Path('/Users/priya/Projects/NSW_First_Home_Hunter/reports/permission_probe.log')
def osa(s):
    r = subprocess.run(['/usr/bin/osascript', '-e', s], capture_output=True, text=True, timeout=120)
    return r.returncode, (r.stdout or r.stderr).strip()
out = [datetime.datetime.now().isoformat(timespec='seconds')]
out.append('automation %s %s' % osa('tell application "System Events" to get name of first application process whose frontmost is true'))
out.append('accessibility %s %s' % osa('tell application "System Events" to key code 63'))
log.write_text('\n'.join(out) + '\n')
