#!/bin/zsh
# Daily 6:30 AM REA alert-email intake (Claude Duet, 12 Dec 2026, Karthik chose "Every morning").
# Read-only Gmail export via Claude Code's connector, then the existing importer. Remove with:
#   launchctl bootout gui/$(id -u)/com.priya.nsw-home-alerts-daily && rm ~/Library/LaunchAgents/com.priya.nsw-home-alerts-daily.plist
cd /Users/priya/Projects/NSW_First_Home_Hunter || exit 1
echo "=== $(date '+%Y-%m-%d %H:%M:%S')"
/opt/homebrew/bin/python3 gmail_alert_export_claude.py && /opt/homebrew/bin/python3 alert_drop_import.py
