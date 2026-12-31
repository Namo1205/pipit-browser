#!/bin/bash
# Run all tests with a private profile, away from your own Pipit data.
# With Xvfb and xdotool installed the browser tests use a hidden display and
# press real keys; without them a window opens and those tests are skipped.
# Arguments pick browser tests by name: tests/run.sh -k suspend -k download
cd "$(dirname "$0")/.." || exit 1
python3 -m unittest tests.test_core tests.test_core_tools || exit 1

profile=$(mktemp -d)
display=""
trap '[ -n "$display" ] && kill "$display"; rm -rf "$profile"' EXIT
export PIPIT_TEST_PROFILE=$profile
export XDG_CONFIG_HOME=$profile/config XDG_DATA_HOME=$profile/data XDG_CACHE_HOME=$profile/cache
mkdir -p "$XDG_CONFIG_HOME" "$profile/Downloads"
echo "XDG_DOWNLOAD_DIR=\"$profile/Downloads\"" > "$XDG_CONFIG_HOME/user-dirs.dirs"
# A keyring service of its own, so that your saved passwords are never touched.
mkdir -p "$profile/services" "$profile/run"
chmod 700 "$profile/run"
export XDG_RUNTIME_DIR=$profile/run
service() { printf '[D-BUS Service]\nName=%s\nExec=%s\n' "$1" "$2" > "$profile/services/$1.service"; }
service org.freedesktop.secrets "/usr/bin/env HOME=$profile /usr/bin/gnome-keyring-daemon --foreground --components=secrets"
service org.gnome.keyring.SystemPrompter /usr/libexec/gcr-prompter
cat > "$profile/bus.conf" <<CONF
<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen><auth>EXTERNAL</auth>
<servicedir>$profile/services</servicedir>
<policy context="default"><allow send_destination="*" eavesdrop="true"/>
<allow eavesdrop="true"/><allow own="*"/></policy></busconfig>
CONF

if [ "$(command -v Xvfb xdotool | wc -l)" = 2 ]; then
    number=$((90 + RANDOM % 900))
    Xvfb ":$number" -screen 0 1200x850x24 >/dev/null 2>&1 &
    display=$!
    sleep 1
    export DISPLAY=":$number" GDK_BACKEND=x11 PIPIT_TEST_KEYS=1
    unset WAYLAND_DISPLAY
fi
export GTK_A11Y=none
dbus-run-session --config-file="$profile/bus.conf" -- \
    timeout 600 python3 -m unittest -v tests.test_browser tests.test_features tests.test_logins \
    tests.test_attacks "$@"
